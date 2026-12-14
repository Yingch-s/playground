"""Publish a deterministic, immutable starter game after validating the upload."""
import json
import time
from io import BytesIO
from pathlib import Path

from minio.error import S3Error
from psycopg.types.json import Jsonb
from urllib3.exceptions import HTTPError

from services import BUCKET, connect, digest, read_object, store

BASE = Path(__file__).parent
GAME = "sky-mail"
TYPES = {
    ".html": "text/html", ".js": "application/javascript", ".json": "application/json",
    ".svg": "image/svg+xml", ".png": "image/png", ".txt": "text/plain",
}


def describe(name, data):
    return {"size": len(data), "type": TYPES[Path(name).suffix], "sha256": digest(data)}


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False).encode()


def bundle():
    sample = BASE / "sample"
    data = {p.relative_to(sample).as_posix(): p.read_bytes()
            for p in sorted(sample.rglob("*")) if p.is_file()}
    files = {k: describe(k, v) for k, v in data.items()}
    required = {"index.html", "game.js", "phaser.min.js", "cover.png", "assets/pilot.svg"}
    if not required.issubset(files):
        raise ValueError(f"Missing files: {required - files.keys()}")
    manifest = {"schema": 1, "game": GAME, "entry": "index.html", "files": files}
    version = digest(encode(manifest))[:20]
    manifest["version"] = version
    data["manifest.json"] = encode(manifest)
    files["manifest.json"] = describe("manifest.json", data["manifest.json"])
    return version, files, data


def prepare_bucket(client):
    for attempt in range(30):
        try:
            if not client.bucket_exists(BUCKET):
                client.make_bucket(BUCKET)
            return
        except (HTTPError, S3Error, OSError):
            if attempt == 29:
                raise
            time.sleep(1)


def publish():
    client = store()
    prepare_bucket(client)
    version, files, data = bundle()
    prefix = f"games/{GAME}/{version}/"
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(710409)")
        db.execute((BASE / "schema.sql").read_text("utf-8"))
        for name, spec in files.items():
            key = prefix + name
            client.put_object(BUCKET, key, BytesIO(data[name]), len(data[name]), content_type=spec["type"])
            read_object(client, key, spec)
        db.execute("""
            INSERT INTO games(id, title, author, description, tags, controls)
            VALUES (%s, '云端邮差', '阿澈', '驾驶小飞机穿越浮空岛，把信件送往云海彼端。',
                    ARRAY['冒险','飞行'], '按 ↑ ↓ 或上下拖动飞机，收集 10 封信。避开雷云，撞到 3 次就会返航。飞行时点 Ⅱ 或按空格暂停。')
            ON CONFLICT (id) DO UPDATE SET controls = EXCLUDED.controls
            WHERE games.status <> 'withdrawn' AND games.published_version_id IS DISTINCT FROM %s
        """, (GAME, version))
        db.execute("""
            INSERT INTO game_versions(game_id, id, prefix, files)
            VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING
        """, (GAME, version, prefix, Jsonb(files)))
        # A repeated bootstrap must never make a withdrawn game visible.
        db.execute("""
            UPDATE games SET published_version_id = %s, status = 'published', published_at = now()
            WHERE id = %s AND status <> 'withdrawn' AND published_version_id IS DISTINCT FROM %s
        """, (version, GAME, version))
    print(f"Verified {len(files)} objects under {prefix}")


if __name__ == "__main__":
    publish()

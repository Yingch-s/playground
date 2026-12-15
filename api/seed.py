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


def examples():
    yield GAME, {"title":"云端邮差","author":"阿澈","description":"驾驶小飞机穿越浮空岛，把信件送往云海彼端。",
                 "tags":["冒险","飞行"],"controls":"按 ↑ ↓ 或上下拖动飞机，收集 10 封信。避开雷云，撞到 3 次就会返航。飞行时点 Ⅱ 或按空格暂停。"}, bundle()
    for name in ("moon-garden","star-post","moon-bay","reef","river","grove","kite","lift"):
        folder = BASE/"examples"/name
        details = json.loads((folder/"details.json").read_text("utf8"))
        data = {"manifest.json": (folder/"manifest.json").read_bytes()}
        manifest = json.loads(data["manifest.json"])
        version = manifest.pop("version")
        if digest(encode(manifest))[:20] != version:
            raise ValueError("Invalid archived manifest")
        for key in manifest["files"]:
            root = BASE/"sample" if key in {"phaser.min.js","phaser-LICENSE.txt"} else folder
            if not (root/key).resolve().is_relative_to(root.resolve()):
                raise ValueError("Invalid example path")
            data[key] = (root/key).read_bytes()
            if describe(key,data[key]) != manifest["files"][key]:
                raise ValueError("Example integrity mismatch: "+key)
        files = {key:describe(key,body) for key,body in data.items()}
        yield manifest["game"], details, (version, files, data)


def publish():
    client = store()
    prepare_bucket(client)
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(710409)")
        db.execute((BASE / "schema.sql").read_text("utf-8"))
        for game, meta, (version,files,data) in examples():
            # Already imported, curated or author-owned games keep their metadata and public pointer.
            row = db.execute("SELECT owner_id FROM games WHERE id=%s FOR UPDATE",(game,)).fetchone()
            if row and row["owner_id"]:
                continue
            prefix = f"games/{game}/{version}/"
            for name,spec in files.items():
                client.put_object(BUCKET,prefix+name,BytesIO(data[name]),len(data[name]),content_type=spec["type"])
                read_object(client,prefix+name,spec)
            if not row:
                db.execute("""INSERT INTO games(id,title,author,description,tags,controls)
                           VALUES (%s,%s,%s,%s,%s,%s)""",
                           (game,meta["title"],meta["author"],meta["description"],meta["tags"],meta["controls"]))
                db.execute("""INSERT INTO game_versions(game_id,id,prefix,files,metadata,released_at)
                           VALUES (%s,%s,%s,%s,%s,now())""",(game,version,prefix,Jsonb(files),Jsonb(meta)))
                db.execute("""UPDATE games SET published_version_id=%s,status='published',published_at=now()
                           WHERE id=%s""",(version,game))
            print(f"Verified {len(files)} objects under {prefix}")
        if db.execute("INSERT INTO catalog_settings DEFAULT VALUES ON CONFLICT DO NOTHING RETURNING revision").fetchone():
            if not db.execute("SELECT 1 FROM games WHERE featured_rank IS NOT NULL").fetchone():
                for rank,slug in enumerate(("sky-mail","kite","reef"),1):
                    db.execute("""UPDATE games SET featured_rank=%s WHERE id=%s AND owner_id IS NULL
                        AND id IN (SELECT id FROM published_games)""",(rank,slug))


if __name__ == "__main__":
    publish()

"""Integration checks for the running Compose stack. Run in the content service."""
import json
import sys
import time
import unittest
from contextlib import contextmanager
from io import BytesIO
from urllib.error import HTTPError
from urllib.request import urlopen
from uuid import uuid4

from psycopg.types.json import Jsonb

from seed import GAME, bundle, describe, encode, examples
from services import BUCKET, WEB_PORT, configured_origins, connect, digest, read_object, store

API = "http://api:8000/games"
CONTENT = "http://content:8000"


def get(url):
    with urlopen(url, timeout=8) as response:
        return response.read()


def hidden(url):
    try:
        get(url)
    except HTTPError as exc:
        return exc.code
    return 200


@contextmanager
def incomplete_game():
    """Use a unique test prefix. Never replace a real object's bytes or version pointer."""
    game = "check-" + uuid4().hex[:12]
    version, files, data = bundle()
    prefix = f"games/{game}/{version}/"
    manifest = json.loads(data["manifest.json"])
    manifest["game"] = game
    data["manifest.json"] = encode(manifest)
    files["manifest.json"] = describe("manifest.json", data["manifest.json"])
    client = store()
    written = []
    try:
        for name, payload in data.items():
            if name == "assets/mail.svg":
                continue
            client.put_object(BUCKET, prefix + name, BytesIO(payload), len(payload),
                              content_type=files[name]["type"])
            written.append(prefix + name)
        with connect() as db:
            db.execute("""
                INSERT INTO games(id,title,author,description,tags,controls)
                VALUES (%s,'缺失文件测试','测试','缺失信件贴图',ARRAY['测试'],'应显示错误提示')
            """, (game,))
            db.execute("INSERT INTO game_versions(game_id,id,prefix,files) VALUES (%s,%s,%s,%s)",
                       (game, version, prefix, Jsonb(files)))
            db.execute("""
                UPDATE games SET status='published', published_version_id=%s, published_at=now()
                WHERE id=%s
            """, (version, game))
        yield game, prefix
    finally:
        with connect() as db:
            db.execute("UPDATE games SET status='draft',published_version_id=NULL WHERE id=%s", (game,))
            db.execute("DELETE FROM game_versions WHERE game_id=%s", (game,))
            db.execute("DELETE FROM games WHERE id=%s", (game,))
        for key in written:
            client.remove_object(BUCKET, key)


class Contract(unittest.TestCase):
    def test_demo_origins_are_explicit_and_separate(self):
        site, games = "https://demo.example.org", "https://games.example.org"
        self.assertEqual(configured_origins(site, games), ([site], games))
        for invalid in [None, site, "http://games.example.org", games + "/path", games + ";", "*"]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                configured_origins(site, invalid)

    def test_01_published_game(self):
        with connect() as db:
            row = db.execute("SELECT * FROM published_games WHERE id=%s", (GAME,)).fetchone()
        listing = json.loads(get(API))["games"]
        response = json.loads(get(API + "/" + GAME))
        detail = response["game"]
        origin = response["content_origin"]
        self.assertEqual(origin, f"http://games.localhost:{response['content_port']}")
        self.assertIn(detail, listing)
        self.assertEqual(row["version"], detail["version"])
        for field in ["cover", "title", "author", "description", "tags", "published_at"]:
            self.assertTrue(detail[field])
        with urlopen(CONTENT + detail["manifest"], timeout=8) as response:
            manifest = json.load(response)
        self.assertEqual((manifest["game"], manifest["version"]), (GAME, row["version"]))
        self.assertEqual(manifest["entry"], "index.html")
        self.assertEqual(manifest["files"].keys() | {"manifest.json"}, row["files"].keys())
        client = store()
        for name, spec in row["files"].items():
            with self.subTest(name=name):
                key = row["prefix"] + name
                obj = read_object(client, key, spec)
                with urlopen(CONTENT + "/" + key, timeout=8) as r:
                    self.assertEqual(r.read(), obj)
                    self.assertEqual(r.geturl(),CONTENT+"/"+key)
                    self.assertEqual(r.headers["Cache-Control"],"no-store")
                    self.assertIn("sandbox allow-scripts",r.headers["Content-Security-Policy"])
                    self.assertIn("script-src "+origin+"/"+row["prefix"],r.headers["Content-Security-Policy"])
                    self.assertNotIn("script-src 'unsafe-inline'",r.headers["Content-Security-Policy"])
                    self.assertNotIn("allow-same-origin", r.headers["Content-Security-Policy"])
                    self.assertIsNone(r.headers.get("Set-Cookie"))
                if name != "manifest.json":
                    self.assertEqual(manifest["files"][name]["sha256"], digest(obj))

    def test_immutable_library(self):
        body=bundle()[2]["phaser.min.js"]
        url=CONTENT+"/engine/"+digest(body)+"/phaser.min.js"
        with urlopen(url,timeout=8) as response:
            self.assertEqual(response.read(),body)
            self.assertIn("immutable",response.headers["Cache-Control"])
            self.assertEqual(response.headers["Content-Security-Policy"],"default-src 'none'; sandbox")
            self.assertIsNone(response.headers.get("Set-Cookie"))
        self.assertEqual(hidden(url.replace(digest(body),"wrong")),404)
        self.assertEqual(hidden(url.replace("phaser.min.js","game.js")),404)

    def test_archived_examples(self):
        packages=list(examples())
        self.assertEqual(len(packages),9)
        self.assertEqual({version for _,_,(version,_,_) in packages[1:]},
                         {"8ba9ec61a0867940cec1","dd898e98111ce142b98c","8c9250a091cec1bfd5a5",
                        "c1283f5fef9b3d4caa8f","f33b61d0b77dc4d79b38","536c0a02ed90dbbbe436",
                        "d7e0535c04a3d4e8c0e8","c4ec4cc3031fb436b4a7"})
        for game,_,(version,files,data) in packages:
            manifest=json.loads(data["manifest.json"])
            self.assertEqual((manifest["game"],manifest["version"]),(game,version))
            self.assertEqual(set(files),set(manifest["files"])|{"manifest.json"})
            for name,spec in files.items():
                self.assertEqual(describe(name,data[name]),spec)

    def test_02_unlisted_paths(self):
        game = json.loads(get(API + "/" + GAME))["game"]
        folder = CONTENT + game["manifest"].rsplit("/", 1)[0]
        self.assertEqual(hidden(API + "/missing"), 404)
        self.assertEqual(hidden(folder + "/secret.txt"), 404)
        self.assertEqual(hidden(CONTENT + "/games/sky-mail/not-published/game.js"), 404)
        with connect() as db:
            previous = db.execute("""
                SELECT prefix FROM game_versions
                WHERE game_id = %s AND id <> %s
            """, (GAME, game["version"])).fetchall()
        for version in previous:
            self.assertEqual(hidden(CONTENT + "/" + version["prefix"] + "game.js"), 404)

    def test_03_missing_and_withdrawn(self):
        with incomplete_game() as (game, prefix):
            path = CONTENT + "/" + prefix
            preview = CONTENT + "/covers/" + prefix.split("/", 1)[1].rstrip("/") + ".webp"
            self.assertEqual(get(preview)[8:12], b"WEBP")
            self.assertEqual(hidden(path + "assets/mail.svg"), 502)
            self.assertEqual(hidden(path + "game.js"), 200)
            with connect() as db:
                db.execute("UPDATE games SET status='withdrawn' WHERE id=%s", (game,))
            self.assertNotIn(game, [g["id"] for g in json.loads(get(API))["games"]])
            self.assertEqual(hidden(API + "/" + game), 404)
            self.assertEqual(hidden(path + "game.js"), 404)
            self.assertEqual(hidden(path + "cover.png"), 404)
            self.assertEqual(hidden(preview), 404)


if __name__ == "__main__":
    if sys.argv[1:] == ["--demo-missing"]:
        with incomplete_game() as (game, _):
            print(f"Open http://127.0.0.1:{WEB_PORT}/play/{game} within 90s", flush=True)
            time.sleep(90)
        print("Temporary check data removed.")
    else:
        unittest.main()

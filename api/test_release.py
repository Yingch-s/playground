"""Integration tests for creator approval, limited preview and public release."""
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
import secrets
import unittest
from urllib.parse import urlsplit
from uuid import uuid4

from psycopg.types.json import Jsonb

import test_auth
from seed import bundle, describe, encode
from services import BUCKET, connect, digest, store
from test_contract import API, CONTENT, get, hidden


class Accounts(unittest.TestCase):
    call = test_auth.Authentication.call
    sign = test_auth.Authentication.sign

    def setUp(self):
        test_auth.Authentication.setUp(self)
        self.owner=self.sign()
        self.admin=self.sign(email=self.other)
        with connect() as db:
            self.uid=db.execute("SELECT id FROM users WHERE email=%s",(self.email,)).fetchone()["id"]
            self.aid=db.execute("UPDATE users SET role='maintainer' WHERE email=%s RETURNING id",
                                (self.other,)).fetchone()["id"]

    def req(self,path,payload=None,status=200,who=None):
        return self.call("/api/"+path,status,payload,who or self.owner,direct=True)[0]

    def tearDown(self):
        with connect() as db:
            db.execute("DELETE FROM maintenance_log WHERE actor IN (%s,%s)",(self.uid,self.aid))
        test_auth.Authentication.tearDown(self)


class Release(Accounts):
    def setUp(self):
        super().setUp()
        self.storage=store()
        self.game="review-"+uuid4().hex
        with connect() as db:
            db.execute("""INSERT INTO games(id,owner_id,title,author,description,controls,tags)
                        VALUES(%s,%s,'Demo','Private','Demo game','Tap',ARRAY['Test'])""",(self.game,self.uid))
        self.version,self.job=self.draft(1)
        self.path="jobs/"+self.job
        self.args=dict(author="纸灯玩家",title="纸灯",description="收集三盏灯",controls="点击灯笼",tag="益智",
                       version=self.version,revision=0,request_id=str(uuid4()))

    def draft(self,n):
        _,_,data=bundle()
        data["game.js"]+=f"\n// revision {n}".encode()
        data.pop("manifest.json")
        files={k:describe(k,v) for k,v in data.items()}
        manifest={"schema":1,"game":self.game,"files":dict(files),"entry":"index.html"}
        version=digest(encode(manifest))[:20]
        data["manifest.json"]=encode({**manifest,"version":version})
        files["manifest.json"]=describe("manifest.json",data["manifest.json"])
        prefix=f"games/{self.game}/{version}/"
        for name,payload in data.items():
            self.storage.put_object(BUCKET,prefix+name,BytesIO(payload),len(payload),content_type=files[name]["type"])
        with connect() as db:
            db.execute("""INSERT INTO game_versions(game_id,id,prefix,files,metadata)
                       VALUES (%s,%s,%s,%s,%s)""",(self.game,version,prefix,Jsonb(files),
                          Jsonb(dict(title="Demo",description="收集灯笼",controls="点击",tags=["益智"]))))
            job=db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,status,step,game_id,
                         version_id,evidence,completed_at) VALUES(%s,gen_random_uuid(),'private-brief','succeeded',
                        'done',%s,%s,%s,now()) RETURNING id""",(self.uid,self.game,version,
                        Jsonb(dict(manifest=files["manifest.json"]["sha256"],verdict="pass")))).fetchone()
        return version,str(job["id"])

    def tearDown(self):
        with connect() as db:
            db.execute("DELETE FROM publication_requests WHERE game_id=%s",(self.game,))
            db.execute("DELETE FROM share_links WHERE game_id=%s",(self.game,))
            db.execute("DELETE FROM preview_grants WHERE game_id=%s",(self.game,))
            db.execute("DELETE FROM generation_jobs WHERE game_id=%s",(self.game,))
            db.execute("UPDATE games SET status='draft',published_version_id=NULL WHERE id=%s",(self.game,))
            db.execute("DELETE FROM game_versions WHERE game_id=%s",(self.game,))
            db.execute("DELETE FROM games WHERE id=%s",(self.game,))
        for obj in self.storage.list_objects(BUCKET,prefix=f"games/{self.game}/",recursive=True):
            self.storage.remove_object(BUCKET,obj.object_name)
        super().tearDown()

    def open(self,path,who):
        link=self.req(path+"/preview",{},who=who)["manifest"]
        url=CONTENT+urlsplit(link).path
        self.assertEqual(hidden(url),200)
        self.assertEqual(hidden(url.replace("manifest.json","index.html")),200)
        return url

    def submit(self):
        self.open(self.path,self.owner)
        rid=self.req(self.path+"/review",self.args,201)["id"]
        self.ticket="admin/reviews/"+rid
        return rid

    def decide(self,action="approve",status=200,**args):
        return self.req(self.ticket+"/decision",{"action":action,**args},status,self.admin)

    def test_boundaries_and_revocation(self):
        me=self.req("auth/me")["user"]
        self.assertNotIn(self.email.split("@")[0],me["display_name"])
        self.req(self.path+"/review",self.args,409)
        self.req(self.path+"/review",self.args,404,self.admin)
        self.req(self.path+"/publish",{k:self.args[k] for k in ("title","description","tag","version","revision")},409)
        rid=self.submit()
        self.assertEqual(self.req(self.path+"/review",self.args,201)["id"],rid)
        self.req(self.path+"/review",{**self.args,"author":"other"},409)
        self.req(self.path+"/review",{**self.args,"request_id":str(uuid4())},409)
        self.req("admin/reviews",status=403)
        self.req(self.ticket+"/preview",{},403)
        self.req("reviews/"+rid+"/withdraw",{},404,self.admin)
        self.decide(status=409)
        self.assertEqual(hidden(API+"/"+self.game),404)
        listing=self.req("admin/reviews",who=self.admin)
        self.assertNotIn("private-brief",str(listing))
        self.assertNotIn(self.email,str(listing))
        with connect() as db:
            db.execute("UPDATE users SET role='maintainer' WHERE id=%s",(self.uid,))
        self.req(self.ticket+"/preview",{},403)
        self.req(self.ticket+"/decision",{"action":"approve"},403)
        link=self.open(self.ticket,self.admin)
        self.req("reviews/"+rid+"/withdraw",{})
        self.assertEqual(hidden(link),404)
        self.decide(status=409)
        self.assertEqual(self.req(self.path)["review"]["status"],"cancelled")

    def test_approved_version_only_and_feedback(self):
        self.submit()
        link=self.open(self.ticket,self.admin)
        self.decide()
        self.assertEqual(hidden(link),404)
        self.assertEqual(self.req("inbox")[0]["status"],"approved")
        self.assertEqual(self.req(self.path)["publication"],"published")
        live=API+"/"+self.game
        self.assertEqual(json.loads(get(live))["game"]["author"],self.args["author"])
        initial=self.version
        self.version,job=self.draft(2)
        self.path="jobs/"+job
        self.args.update(revision=1,version=self.version,title="纸灯 2",request_id=str(uuid4()))
        self.submit()
        self.assertEqual(hidden(CONTENT+f"/games/{self.game}/{self.version}/index.html"),404)
        self.assertEqual(json.loads(get(live))["game"]["version"],initial)
        self.decide("reject",422)
        self.decide("reject",reason="请更换封面",note="internal-only")
        creator=self.req(self.path)
        self.assertEqual(creator["review"]["reason"],"请更换封面")
        self.assertNotIn("internal-only",str(creator))
        self.assertEqual(json.loads(get(live))["game"]["version"],initial)
        self.args["request_id"]=str(uuid4())
        self.submit()
        self.draft(3)
        self.open(self.ticket,self.admin)
        self.decide()
        self.assertEqual(json.loads(get(live))["game"]["version"],self.version)
        self.assertEqual(hidden(CONTENT+f"/games/{self.game}/{initial}/game.js"),404)
        cmd=dict(game_id=self.game,version=self.version,revision=2,reason="test")
        self.req("admin/actions",{**cmd,"action":"metadata","title":"bypass"},409,self.admin)
        self.req("admin/actions",{**cmd,"action":"withdraw"},200,self.admin)
        self.assertEqual(hidden(live),404)
        self.req("admin/actions",{**cmd,"action":"restore","revision":3},200,self.admin)
        self.assertEqual(hidden(live),200)

    def test_changed_file_and_quarantine(self):
        self.submit()
        link=self.open(self.ticket,self.admin)
        self.storage.remove_object(BUCKET,f"games/{self.game}/{self.version}/game.js")
        self.decide(status=409)
        self.req("admin/actions",dict(game_id=self.game,version=self.version,revision=0,
                                      action="quarantine",reason="缺少文件"),who=self.admin)
        self.assertEqual(hidden(link),404)
        self.assertEqual(self.req(self.path)["review"]["status"],"outdated")
        self.decide(status=409)

    def test_one_decision_survives_concurrency(self):
        self.submit()
        self.open(self.ticket,self.admin)
        def decide(_):
            from http.client import HTTPConnection
            conn=HTTPConnection("api",8000,timeout=15)
            conn.request("POST","/api/"+self.ticket+"/decision",'{"action":"approve"}',
                         {"Cookie":self.admin,"Origin":test_auth.ORIGIN,"X-Playground-Request":"1",
                          "Content-Type":"application/json"})
            response=conn.getresponse()
            response.read()
            conn.close()
            return response.status
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(decide,range(2))),[200,409])
        self.assertEqual(self.req(self.path)["revision"],1)

    def test_review_grant_requires_maintainer_session(self):
        self.submit()
        link=self.open(self.ticket,self.admin)
        self.req("auth/logout",{},204,self.admin)
        self.assertEqual(hidden(link),404)

    def test_restricted_access_rotation_and_update(self):
        self.args.update(visibility="link")
        self.submit()
        create=dict(action="create",job_id=self.job,observed=None)
        self.req("shares/manage",create,404)
        self.open(self.ticket,self.admin)
        self.decide()
        self.req("shares/manage",create,404,self.admin)
        first=self.req("shares/manage",create)
        self.req("shares/manage",create,409)
        self.assertNotIn(first["token"],json.dumps(self.req(self.path)))
        self.assertEqual(hidden(API+"/"+self.game),404)
        anon=lambda token,expected=200:self.call("/api/shares/resolve",expected,dict(token=token),direct=True)[0]
        one=anon(first["token"])
        self.assertNotIn(first["token"],one["manifest"])
        path=CONTENT+urlsplit(one["manifest"]).path
        self.assertEqual(hidden(path),200)
        self.assertEqual(hidden(CONTENT+path.split(one["access"])[1]),404)
        self.assertEqual(hidden(path.replace("manifest.json","game.js")),200)
        self.req("reports",dict(game_id=self.game,version=self.version,reason="test"),404)
        second=self.req("shares/manage",{**create,"action":"rotate","observed":first["link_id"]})
        anon(first["token"],404)
        self.assertEqual(hidden(path),404)
        two=anon(second["token"])
        self.assertEqual(two["version"],self.version)
        self.version,self.job=self.draft(2)
        self.path="jobs/"+self.job
        self.args.update(version=self.version,request_id=str(uuid4()),revision=1)
        self.submit()
        self.assertEqual(anon(second["token"])["version"],one["version"])
        self.open(self.ticket,self.admin)
        self.decide()
        self.assertEqual(anon(second["token"])["version"],self.version)
        self.assertEqual(hidden(CONTENT+urlsplit(two["manifest"]).path),404)
        self.req("shares/manage",dict(action="revoke",job_id=self.job,observed=second["link_id"]))
        anon(second["token"],404)
        self.assertEqual(hidden(API+"/"+self.game),404)

    def test_legacy_quarantine_of_unrelated_draft(self):
        from pathlib import Path
        with connect() as db:
            db.execute("""UPDATE games SET status='published',published_version_id=%s,published_at=now()
                          WHERE id=%s""",(self.version,self.game))
            # Run the idempotent data migration only for this test game.
            migration=Path("schema.sql").read_text().split("-- Keep an existing live game")[1]
            sql=migration[migration.index("INSERT INTO publication_requests"):].split("ON CONFLICT DO NOTHING;")[0]
            for _ in range(2):
                db.execute(sql+" AND g.id=%s ON CONFLICT DO NOTHING",(self.game,))
            [legacy]=db.execute("SELECT * FROM publication_requests WHERE game_id=%s",(self.game,)).fetchall()
        self.assertTrue(legacy["legacy"])
        self.assertEqual(legacy["status"],"pending")
        version,_=self.draft(2)
        self.req("admin/actions",dict(game_id=self.game,version=version,revision=0,reason="test",action="quarantine"),200,self.admin)
        self.ticket="admin/reviews/"+str(legacy["id"])
        self.open(self.ticket,self.admin)
        self.decide()
        self.assertEqual(hidden(API+"/"+self.game),200)

    def test_visitor_metrics_exclude_owner_and_old_starts(self):
        visit=dict(game_id=self.game,version=self.version,device="touch",source="discover",
                   visit=str(uuid4()),events=["open","loaded","ready","start","complete","replay"],feedback="hard")
        def post(expected=200,**fields):
            return self.call("/api/play/events",expected,{**visit,**fields},direct=True)[0]
        post(404)
        self.submit()
        self.open(self.ticket,self.admin)
        self.decide()
        self.assertFalse(self.req("play/events",visit)["recorded"])
        self.assertFalse(self.req("play/events",visit,who=self.admin)["recorded"])
        post(422,events=["open","complete"])
        post(422,events=["open","next"])
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual([v["recorded"] for v in pool.map(lambda _:post(),range(2))],[True,True])
        post(409,feedback="unclear")
        post(feedback=None,events=["open"])
        post(visit=str(uuid4()),feedback="stuck",events=["open","failed"],device="desktop")
        [m]=self.req("audience",{"game_id":self.game})
        self.assertEqual([m[k] for k in ("opened","loaded","ready","started","completed","replayed",
                        "touch","failed","hard","stuck")],[2,1,1,None,1,1,1,1,1,1])
        self.assertEqual(self.req(self.path)["feedback_count"],2)

    def test_metrics_for_supported_runtime_and_feature_rotation(self):
        with connect() as db:
            db.execute("""UPDATE game_versions SET metadata=metadata||'{"signals":2}'::jsonb
                          WHERE game_id=%s""",(self.game,))
            occupied=db.execute("SELECT id FROM games WHERE featured_rank=1").fetchone()
        rank=dict(game_id=self.game,version=self.version,reason="推荐",rank=1,expected=occupied and occupied["id"])
        self.req("admin/feature",rank,403)
        self.req("admin/feature",rank,409,self.admin)
        self.submit()
        self.open(self.ticket,self.admin)
        self.decide()
        # Exercise slot changes inside a transaction rolled back after testing. Leave the live slot untouched.
        from engagement import Feature,feature
        from unittest.mock import patch
        from contextlib import nullcontext
        with connect() as db,patch("engagement.connect",return_value=nullcontext(db)):
            feature(Feature(**rank),{"id":self.aid})
            self.assertEqual(db.execute("SELECT id FROM published_games WHERE featured_rank=1").fetchone()["id"],self.game)
            db.rollback()
        payload=dict(game_id=self.game,version=self.version,device="desktop",source="next",
                   visit=str(uuid4()),events=["open","loaded","ready","start","complete","next"])
        self.call("/api/play/events",200,payload,direct=True)
        [row]=self.req("audience",{"game_id":self.game})
        self.assertEqual((row["started"],row["recommended"],row["continued"]),(1,1,1))
        self.req("admin/actions",dict(game_id=self.game,version=self.version,revision=1,reason="test",action="withdraw"),
                 who=self.admin)
        self.call("/api/play/events",404,payload,direct=True)
        self.req("admin/feature",rank,409,self.admin)

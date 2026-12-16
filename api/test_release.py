"""Integration tests for creator approval, limited preview and public release."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from io import BytesIO
import hashlib
import json
import secrets
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb

import reviews
from roles import change_role

import test_auth
from seed import bundle, describe, encode
from services import BUCKET, connect, digest, store
from test_contract import API, CONTENT, get, hidden


class Accounts(unittest.TestCase):
    call = test_auth.Authentication.call
    sign = test_auth.Authentication.sign
    admin_login = test_auth.Authentication.admin_login

    def setUp(self):
        test_auth.Authentication.setUp(self)
        self.owner=self.sign()
        self.sign(email=self.other)
        with connect() as db:
            self.uid=db.execute("SELECT id FROM users WHERE email=%s",(self.email,)).fetchone()["id"]
            self.aid=db.execute("UPDATE users SET role='maintainer' WHERE email=%s RETURNING id",
                                (self.other,)).fetchone()["id"]

        self.admin=self.admin_login()

    def peer(self):
        # A second player is authenticated but cannot use the author's private records.
        address="peer-"+uuid4().hex+"@example.com"
        def cleanup():
            with connect() as db:
                db.execute("DELETE FROM users WHERE email=%s",(address,))
                db.execute("DELETE FROM auth_attempts WHERE bucket=%s",
                           (hashlib.sha256(("email:"+address).encode()).digest(),))
        self.addCleanup(cleanup)
        return self.sign(email=address)

    def req(self,path,payload=None,status=200,who=None):
        return self.call("/api/"+path,status,payload,who or self.owner,direct=True)[0]

    def tearDown(self):
        with connect() as db:
            db.execute("DELETE FROM maintenance_log WHERE actor IN (%s,%s)",(self.uid,self.aid))
        test_auth.Authentication.tearDown(self)


class Support(Accounts):
    def test_guest_receipt_never_grants_access_to_a_member(self):
        guest=dict(receipt=secrets.token_hex(24),category="access",message="请问如何申请加入")
        self.call("/api/support/send",401,{**guest,"category":"closure"})
        item=self.call("/api/support/send",201,guest)[0]
        try:
            self.assertEqual(item,self.call("/api/support/send",201,guest)[0])
            self.call("/api/support/status",404,dict(receipt=secrets.token_hex(24)))
            self.call("/api/admin/support",401,cookie=self.owner)
            self.call("/api/admin/support",404,cookie=self.owner,management=False)
            self.call("/api/support/mine",401)
            self.assertEqual(self.req("support/mine"),[])
            path="admin/support/"+item["id"]+"/answer"
            reply=dict(reply="请联系邀请人")
            self.req(path,reply,401)
            self.req(path,reply,who=self.admin)
            self.req(path,reply,409,self.admin)
            result=self.call("/api/support/status",200,dict(receipt=guest["receipt"]))[0]
            self.assertEqual(result["reply"],reply["reply"])
            self.assertNotIn("receipt",str(result))
            self.assertNotIn("answered_by",result)
        finally:
            with connect() as db:
                db.execute("DELETE FROM support_tickets WHERE id=%s",(item["id"],))

    def test_signed_tickets_are_private(self):
        ticket=dict(receipt=secrets.token_hex(24),category="closure",message="希望了解注销方式")
        item=self.req("support/send",ticket,201)
        self.req("support/status",dict(receipt=ticket["receipt"]),404)
        self.assertEqual(self.req("support/mine",who=self.peer()),[])
        self.assertEqual(self.req("support/mine")[0]["id"],item["id"])
        admin=self.req("admin/support",who=self.admin)
        data=next(t for t in admin if t["id"]==item["id"])
        self.assertNotIn("receipt_hash",data)
        self.assertEqual(data["owner_id"],str(self.uid))
        self.assertTrue(self.req("auth/me")["user"])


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

    @contextmanager
    def isolated_policy(self):
        # Shadow the singleton for this connection only. Never change the site's real mode.
        with connect() as db:
            db.execute("""CREATE TEMP TABLE publication_policy
                (LIKE public.publication_policy INCLUDING ALL) ON COMMIT DROP""")
            db.execute("INSERT INTO publication_policy DEFAULT VALUES")
            with patch.object(reviews,"connect",return_value=nullcontext(db)):
                yield db
            db.rollback()

    def change_policy(self,automatic=True,revision=0,operator=None):
        data=reviews.PolicyChange(automatic=automatic,revision=revision)
        return reviews.set_review_policy(data,{"id":operator or self.aid})

    def try_submit(self,**fields):
        request=SimpleNamespace(cookies=dict([self.owner.split("=",1)]))
        data=reviews.Submission(**{**self.args,"policy_revision":1,**fields})
        return reviews.submit(UUID(self.job),data,request,{"id":self.uid})

    def test_password_rotation_ends_both_previews(self):
        other=self.sign(login=True)
        links=[self.open(self.path,token) for token in (self.owner,other)]
        new=secrets.token_urlsafe(24)
        _,headers=self.call("/api/auth/password",200,
            dict(current_password=self.password,new_password=new,confirm_password=new),self.owner)
        for link in links:
            self.assertEqual(hidden(link),404)
        self.open(self.path,headers.get("Set-Cookie").split(";")[0])

    def test_approval_policy_access_and_revision(self):
        change={"automatic":True,"revision":0}
        self.req("admin/review-policy",change,401)
        self.call("/api/admin/review-policy",401,change)
        with self.isolated_policy() as db:
            with self.assertRaises(HTTPException) as exc:
                self.change_policy(operator=self.uid)
            self.assertEqual(exc.exception.status_code,403)
            self.assertEqual(self.change_policy(),{"automatic":True,"revision":1})
            self.assertEqual(self.change_policy(True,1)["revision"],1)
            with self.assertRaises(HTTPException) as exc:
                self.change_policy(False,0)
            self.assertEqual(exc.exception.status_code,409)
            self.assertEqual(self.change_policy(False,1),{"automatic":False,"revision":2})
            self.assertEqual(db.execute("""SELECT count(*) AS n FROM maintenance_log
                WHERE actor=%s AND action='review_policy'""",(self.aid,)).fetchone()["n"],2)

    def test_auto_requires_current_preview_and_publishes_once(self):
        with self.isolated_policy():
            self.change_policy()
            with self.assertRaises(HTTPException) as exc:
                self.try_submit()
            self.assertIn("试玩",exc.exception.detail)
        self.open(self.path,self.owner)
        with self.isolated_policy() as db:
            self.change_policy()
            with self.assertRaises(HTTPException) as exc:
                self.try_submit(policy_revision=0)
            self.assertIn("审批方式",exc.exception.detail)
            result=self.try_submit(visibility="link")
            self.assertEqual(result["status"],"approved")
            self.assertEqual(self.try_submit(visibility="link"),result)
            row=db.execute("""SELECT g.published_version_id,g.visibility,r.reviewer_id,r.auto_revision,
                g.revision,r.decided_at FROM games g JOIN publication_requests r ON r.game_id=g.id
                WHERE r.id=%s""",(result["id"],)).fetchone()
            self.assertIsNotNone(row.pop("decided_at"))
            self.assertEqual(row,dict(published_version_id=self.version,visibility="link",
                                      reviewer_id=None,auto_revision=1,revision=1))
            self.assertEqual(db.execute("""SELECT actor FROM maintenance_log
                WHERE action='auto_approved' AND game_id=%s""",(self.game,)).fetchall(),[{"actor":self.aid}])

    def test_automatic_rejects_incomplete_version_metadata(self):
        self.open(self.path,self.owner)
        for key in ("cover.png","manifest.json"):
            with self.subTest(key=key), self.isolated_policy() as db:
                self.change_policy()
                db.execute("UPDATE game_versions SET files=files-%s::text WHERE game_id=%s AND id=%s",
                           (key,self.game,self.version))
                with self.assertRaises(HTTPException) as exc:
                    self.try_submit()
                self.assertEqual(exc.exception.status_code,409)
                self.assertIsNone(db.execute("SELECT 1 FROM publication_requests WHERE game_id=%s",
                                             (self.game,)).fetchone())

    def test_automatic_failure_keeps_private_draft(self):
        self.open(self.path,self.owner)
        self.storage.remove_object(BUCKET,f"games/{self.game}/{self.version}/game.js")
        with self.isolated_policy() as db:
            self.change_policy()
            with self.assertRaises(HTTPException) as exc, db.transaction():
                self.try_submit()
            self.assertEqual(exc.exception.status_code,409)
            self.assertIn("游戏文件完整",exc.exception.detail)
            self.assertIsNone(db.execute("SELECT 1 FROM publication_requests WHERE game_id=%s",
                                        (self.game,)).fetchone())
            self.assertIsNone(db.execute("SELECT 1 FROM maintenance_log WHERE game_id=%s",
                                        (self.game,)).fetchone())
            self.assertIsNone(db.execute("SELECT published_version_id FROM games WHERE id=%s",
                                        (self.game,)).fetchone()["published_version_id"])

    def test_automatic_never_self_approves_and_demoting_operator_disables(self):
        self.open(self.path,self.owner)
        with self.isolated_policy() as db:
            db.execute("UPDATE users SET role='maintainer' WHERE id=%s",(self.uid,))
            self.change_policy(operator=self.uid)
            self.assertEqual(self.try_submit()["status"],"pending")
            change_role(db,self.uid,"creator","撤销维护权限",self.aid)
            self.assertEqual(db.execute("SELECT enabled_by,revision FROM publication_policy").fetchone(),
                             {"enabled_by":None,"revision":2})

    def test_switch_does_not_reprocess_existing_submission(self):
        ticket=self.submit()
        with self.isolated_policy() as db:
            self.change_policy()
            self.assertEqual(self.try_submit(),{"id":UUID(ticket),"status":"pending"})
            self.assertIsNone(db.execute("SELECT published_version_id FROM games WHERE id=%s",
                                        (self.game,)).fetchone()["published_version_id"])

    def test_boundaries_and_revocation(self):
        me=self.req("auth/me")["user"]
        self.assertNotIn(self.email.split("@")[0],me["display_name"])
        self.req(self.path+"/review",self.args,409)
        peer=self.peer()
        self.req(self.path+"/review",self.args,404,peer)
        self.req(self.path+"/review",self.args,401,self.admin)
        self.req(self.path+"/publish",{k:self.args[k] for k in ("title","description","tag","version","revision")},409)
        rid=self.submit()
        self.assertEqual(self.req(self.path+"/review",self.args,201)["id"],rid)
        self.req(self.path+"/review",{**self.args,"author":"other"},409)
        self.req(self.path+"/review",{**self.args,"request_id":str(uuid4())},409)
        self.req("admin/reviews",status=401)
        self.req(self.ticket+"/preview",{},401)
        self.req("reviews/"+rid+"/withdraw",{},404,peer)
        self.req("reviews/"+rid+"/withdraw",{},401,self.admin)
        self.decide(status=409)
        self.assertEqual(hidden(API+"/"+self.game),404)
        listing=self.req("admin/reviews",who=self.admin)
        self.assertNotIn("private-brief",str(listing))
        self.assertNotIn(self.email,str(listing))
        with connect() as db:
            change_role(db,self.uid,"maintainer","审核身份测试",self.aid)
        own_admin=self.admin_login(self.email)
        self.req(self.ticket+"/preview",{},403,own_admin)
        self.req(self.ticket+"/decision",{"action":"approve"},403,own_admin)
        with connect() as db:
            change_role(db,self.uid,"creator","恢复作者身份",self.aid)
        self.req("admin/desk",status=401,who=own_admin)
        self.owner=self.sign(login=True)
        link=self.open(self.ticket,self.admin)
        self.req("reviews/"+rid+"/withdraw",{})
        self.assertEqual(hidden(link),404)
        self.decide(status=409)
        self.assertEqual(self.req(self.path)["review"]["status"],"cancelled")

    def test_optional_portfolio_and_artwork_visibility(self):
        from PIL import Image
        own=self.req("auth/me")["user"]
        public=API.removesuffix("/games")+"/creators/"+own["portfolio_id"]
        self.assertEqual(hidden(public),404)
        peer=self.peer()
        for who in (peer,self.owner):
            self.call("/api/profile",200,{"author":"同名作者","avatar":4,"portfolio_enabled":True},who,"PUT")
        other=self.req("auth/me",who=peer)["user"]
        other_url=public.replace(own["portfolio_id"],other["portfolio_id"])
        self.open(self.path,self.owner)
        self.req(self.path+"/review",{**self.args,"artwork":{"frame":"win"}},409)
        self.req(self.path+"/review",{**self.args,"artwork":{"zoom":300}},422)
        self.req(self.path+"/review",{**self.args,"portfolio":True,"visibility":"link"},409)
        self.args.update(portfolio=True,artwork=dict(frame="live",x=20,y=60,zoom=145))
        self.submit()
        self.assertEqual(json.loads(get(public))["games"],[])
        self.open(self.ticket,self.admin)
        self.decide()
        self.assertEqual(json.loads(get(other_url))["games"],[])
        profile=json.loads(get(public))
        row=profile["games"][0]
        self.assertEqual((row["id"],row["author_avatar"],row["author"]),(self.game,4,"纸灯玩家"))
        self.assertNotIn(self.email,str(profile))
        self.assertNotIn(str(self.uid),str(profile))
        for field,fmt in [("cover","WEBP"),("share_cover","PNG")]:
            with Image.open(BytesIO(get(CONTENT+row[field]))) as im:
                self.assertEqual(im.format,fmt)
                if fmt=="PNG":
                    self.assertEqual(im.size,(1200,630))
        cmd=dict(game_id=self.game,version=self.version,revision=1,reason="核对发布资料")
        self.req("admin/actions",{**cmd,"action":"withdraw"},200,self.admin)
        self.assertEqual(json.loads(get(public))["games"],[])
        self.assertEqual(hidden(CONTENT+row["share_cover"]),404)
        self.req("admin/actions",{**cmd,"action":"restore","revision":2},200,self.admin)
        self.call("/api/profile",200,{"author":"新昵称","portfolio_enabled":False},self.owner,"PUT")
        self.assertEqual(hidden(public),404)
        row=json.loads(get(API+"/"+self.game))["game"]
        self.assertEqual((row["author"],row["portfolio"],row["author_avatar"]),("纸灯玩家",None,None))

    def test_archive_and_stop_sharing(self):
        self.submit()
        self.open(self.ticket,self.admin)
        self.decide()
        data=dict(action="archive",request_id=str(uuid4()),revision=1)
        path=self.path+"/manage"
        self.req(path,data,404,self.peer())
        self.req(path,data)
        self.assertTrue(self.req(self.path)["archived"])
        live=json.loads(get(API+"/"+self.game))["game"]
        self.assertIsNone(live["portfolio"])
        self.req(path,{**data,"action":"unarchive"})
        self.assertFalse(self.req(self.path)["archived"])
        self.req(path,{**data,"action":"unpublish","revision":0},409)
        self.args.update(revision=1,request_id=str(uuid4()),title="更新提案")
        self.submit()
        link=self.open(self.ticket,self.admin)
        self.req(path,{**data,"action":"unpublish"})
        self.assertEqual(hidden(link),404)
        self.assertEqual(hidden(API+"/"+self.game),404)
        for k in ("cover","manifest","share_cover"):
            self.assertEqual(hidden(CONTENT+live[k]),404)
        self.assertEqual(self.req(self.path)["review"]["status"],"cancelled")
        self.decide(status=409)
        self.open(self.path,self.owner)

    def test_stop_invalidates_link_and_live_visit(self):
        self.args.update(visibility="link")
        self.submit()
        self.open(self.ticket,self.admin)
        self.decide()
        link=self.req("shares/manage",dict(job_id=self.job,action="create",observed=None))
        token={"token":link["token"]}
        active=self.req("shares/resolve",token)
        path=CONTENT+urlsplit(active["manifest"]).path
        self.assertEqual(hidden(path),200)
        self.req(self.path+"/manage",dict(action="unpublish",request_id=str(uuid4()),revision=1))
        self.req("shares/resolve",token,404)
        self.assertEqual(hidden(path),404)

    def test_restored_copy_is_private_idempotent_and_isolated_with_source(self):
        self.submit()
        self.open(self.ticket,self.admin)
        self.decide()
        data=dict(action="restore",request_id=str(uuid4()),revision=1)
        path=self.path+"/manage"
        self.req(path,data,404,self.peer())
        old=self.req("quota")["account"]["remaining"]
        draft=self.req(path,data)["id"]
        self.assertEqual(self.req(path,data)["id"],draft)
        copy=self.req("jobs/"+draft)
        self.assertNotEqual(copy["version_id"],self.version)
        self.assertEqual((copy["publication"],copy["credit_state"],copy["version_number"]),("draft","exempt",2))
        self.assertEqual(old,self.req("quota")["account"]["remaining"])
        self.assertEqual(json.loads(get(API+"/"+self.game))["game"]["version"],self.version)
        self.assertEqual(hidden(CONTENT+"/games/"+self.game+"/"+copy["version_id"]+"/manifest.json"),404)
        self.args.update(version=copy["version_id"],revision=1,request_id=str(uuid4()))
        self.path="jobs/"+draft
        self.req(self.path+"/review",self.args,409)
        self.submit()
        self.open(self.ticket,self.admin)
        self.decide()
        self.assertEqual(json.loads(get(API+"/"+self.game))["game"]["version"],copy["version_id"])
        self.req("admin/actions",dict(game_id=self.game,version=self.version,action="quarantine",
                 revision=2,reason="隔离来源"),200,self.admin)
        self.assertEqual(hidden(API+"/"+self.game),404)
        self.req(self.path+"/preview",{},409)
        self.req(path,{**data,"revision":3,"request_id":str(uuid4())},409)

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
            conn=HTTPConnection("admin",8000,timeout=15)
            conn.request("POST","/api/"+self.ticket+"/decision",'{"action":"approve"}',
                         {"Cookie":self.admin,"Host":test_auth.ADMIN_HOST,"Origin":test_auth.ADMIN_ORIGIN,"X-Playground-Request":"1",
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
        self.req("admin/auth/logout",{},204,self.admin)
        self.assertEqual(hidden(link),404)

    def test_restricted_access_rotation_and_update(self):
        self.args.update(visibility="link")
        self.submit()
        create=dict(action="create",job_id=self.job,observed=None)
        self.req("shares/manage",create,404)
        self.open(self.ticket,self.admin)
        self.decide()
        self.req("shares/manage",create,404,self.peer())
        self.req("shares/manage",create,401,self.admin)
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
        self.req("admin/audience",{"game_id":self.game},who=self.admin)
        self.req("admin/audience",{"game_id":self.game},401,self.owner)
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
        self.req("admin/feature",rank,401)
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

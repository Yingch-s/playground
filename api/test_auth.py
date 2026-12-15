"""Run with docker compose exec -T api python -m unittest -v test_auth."""
import hashlib
import json
import secrets
import unittest
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from uuid import uuid4

from services import WEB_PORT, connect

HOST = f"127.0.0.1:{WEB_PORT}"
ORIGIN = "http://" + HOST


class Authentication(unittest.TestCase):
    def test_registration_invite_rejected_before_account_creation(self):
        from unittest.mock import patch
        from fastapi import HTTPException
        import auth

        with patch.object(auth, "INVITE", secrets.token_urlsafe(18)), patch.object(auth, "connect") as connect_mock:
            for invite in (None, "wrong", "无效邀请码"):
                payload = auth.Registration(email=self.email, password=self.password, invite=invite)
                with self.assertRaises(HTTPException) as caught:
                    auth.register(payload, None, None)
                self.assertEqual(caught.exception.status_code, 403)
            connect_mock.assert_not_called()

    def setUp(self):
        self.email = "check-" + secrets.token_hex(8) + "@example.com"
        self.other = "check-" + secrets.token_hex(8) + "@example.com"
        self.password = secrets.token_urlsafe(20)

    def tearDown(self):
        with connect() as db:
            for email in (self.email, self.other):
                db.execute("DELETE FROM users WHERE email = %s", (email,))
                db.execute("DELETE FROM auth_attempts WHERE bucket = %s",
                           (hashlib.sha256(("email:" + email).encode()).digest(),))

    def call(self, path, expected=200, payload=None, cookie="", method=None, origin=ORIGIN,
             direct=False, marker=True, html=False):
        conn = HTTPConnection("api" if direct else "web", 8000 if direct else 3000, timeout=12)
        headers = {"Host": HOST}
        if cookie:
            headers["Cookie"] = cookie
        if payload is not None:
            headers.update({"Content-Type": "application/json", "Origin": origin})
            if marker:
                headers["X-Playground-Request"] = "1"
        body = json.dumps(payload).encode() if payload is not None else None
        try:
            conn.request(method or ("POST" if body else "GET"), path, body, headers)
            res = conn.getresponse()
            text = res.read().decode()
            self.assertEqual(res.status, expected, f"{path}: unexpected status {res.status}")
            self.assertFalse(self.password in text, "password exposed in response")
            self.assertFalse("password_hash" in text or "token_hash" in text)
            if html:
                return text, res.headers
            if expected in (200, 201, 204):
                self.assertIn("no-store", res.getheader("Cache-Control", ""))
            return json.loads(text) if text else {}, res.headers
        finally:
            conn.close()

    def sign(self, login=False, email=None, cookie=""):
        account = email or self.email
        result, headers = self.call("/api/auth/" + ("login" if login else "register"),
                                    200 if login else 201,
                                    {"email": account, "password": self.password}, cookie)
        self.assertEqual(result["user"]["email"], account.strip().lower())
        self.assertEqual(result["user"]["role"], "creator")
        record = SimpleCookie(headers["Set-Cookie"])["pg_session"]
        self.assertTrue(record["httponly"])
        self.assertEqual(record["samesite"].lower(), "lax")
        self.assertFalse(record["domain"])
        self.assertTrue(int(record["max-age"]) > 0)
        self.assertFalse(record.value in json.dumps(result))
        return "pg_session=" + record.value

    def test_registration_and_validation(self):
        self.call("/api/auth/register", 422, {"email": "bad", "password": self.password})
        self.call("/api/auth/register", 422, {"email": self.email, "password": "short"})
        self.call("/api/auth/register", 422, {"email": self.email, "password": self.password,
                                             "role": "maintainer"})
        self.call("/api/auth/register", 422, {"email": self.email, "password": {"raw": self.password}})
        self.sign(email="  " + self.email.upper() + " ")
        self.call("/api/auth/register", 409, {"email": self.email, "password": self.password})
        with connect() as db:
            row = db.execute("SELECT password_hash FROM users WHERE email=%s", (self.email,)).fetchone()
            self.assertTrue(row["password_hash"].startswith("$argon2id$"))
        errors = []
        for address in (self.email, self.other):
            body, _ = self.call("/api/auth/login", 401, {"email": address, "password": "wrong-pass"})
            errors.append(body["detail"])
        self.assertEqual(errors[0], errors[1])

    def test_session_rotation_expiry_and_logout(self):
        original = self.sign()
        profile, _ = self.call("/api/auth/me", cookie=original)
        self.assertEqual(profile["user"]["email"], self.email)
        renewed = self.sign(login=True, cookie=original)
        self.assertTrue(renewed != original)
        self.call("/api/create", 401, cookie=original)
        self.call("/api/create", cookie=renewed)
        with connect() as db:
            key = hashlib.sha256(renewed.split("=",1)[1].encode()).digest()
            self.assertEqual(db.execute("UPDATE sessions SET expires_at=now() WHERE token_hash=%s",
                                        (key,)).rowcount, 1)
        self.call("/api/create", 401, cookie=renewed)
        live = self.sign(login=True)
        _, headers = self.call("/api/auth/logout", 204, {}, live)
        self.assertIn("Max-Age=0", headers.get("Set-Cookie", ""))
        self.call("/api/create", 401, cookie=live)
        self.assertIsNone(self.call("/api/auth/me", cookie=live)[0]["user"])
        self.call("/api/auth/logout", 204, {}, live)

    def test_draft_survives_new_session(self):
        first = self.sign()
        self.call("/api/create/draft", 200, {"prompt": "森林探险"}, first, "PUT")
        self.call("/api/auth/logout", 204, {}, first)
        self.call("/api/create/draft", 401, {"prompt": "修改"}, first, "PUT")
        fresh = self.sign(login=True)
        for _ in range(2):
            studio, _ = self.call("/api/create", cookie=fresh)
            self.assertEqual(studio["draft"]["prompt"], "森林探险")
            self.assertEqual(studio["user"]["email"], self.email)
        self.call("/api/auth/logout", 403, {}, fresh, origin="null")
        self.call("/api/create", cookie=fresh)

    def test_roles_and_drafts(self):
        self.call("/api/create", 401)
        self.call("/api/admin/overview", 401)
        self.call("/api/create/draft", 401, {"prompt": "test"}, method="PUT")
        first, second = self.sign(), self.sign(email=self.other)
        self.call("/api/create/draft", 200, {"prompt": "海岛邮局"}, first, "PUT")
        self.assertEqual(self.call("/api/create", cookie=first)[0]["draft"]["prompt"], "海岛邮局")
        self.assertIsNone(self.call("/api/create", cookie=second)[0]["draft"])
        self.call("/api/create/draft", 422, {"prompt": "x"*601}, first, "PUT")
        self.call("/api/create/draft", 422, {"prompt": "y", "user_id": 1}, second, "PUT")
        self.call("/api/admin/overview", 403, cookie=first)
        with connect() as db:
            db.execute("UPDATE users SET role='maintainer' WHERE email=%s", (self.email,))
        self.call("/api/admin/overview", cookie=first)
        self.call("/api/admin/overview", 403, cookie=second)
        with connect() as db:
            db.execute("UPDATE users SET role='creator' WHERE email=%s", (self.email,))
        self.call("/api/admin/overview", 403, cookie=first)

    def test_edit_requires_owned_version(self):
        owner=self.sign()
        payload={"prompt":"扩大目标区域","is_edit":True,"request_id":str(uuid4())}
        self.call("/api/jobs",422,payload,owner)
        self.call("/api/jobs",404,{**payload,"base_job_id":str(uuid4())},owner)
        self.call("/api/jobs",422,{**payload,"source":"untrusted"},owner)

    def test_legacy_edit_error(self):
        owner, admin = self.sign(), self.sign(email=self.other)
        with connect() as db:
            db.execute("UPDATE users SET role='maintainer' WHERE email=%s", (self.other,))
            job = db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,status,step,error_code,error)
                SELECT id,%s,'test','failed','edit','patch_format','试玩未通过' FROM users WHERE email=%s
                RETURNING id""", (uuid4(), self.email)).fetchone()["id"]
        try:
            item = self.call("/api/jobs/"+str(job), cookie=owner)[0]
            self.assertIn("修改格式", item["error"])
            self.assertNotIn("试玩", item["error"])
            desk = self.call("/api/admin/desk", cookie=admin)[0]
            record = next(j for j in desk["jobs"] if j["id"] == str(job))
            self.assertEqual(record["error"], item["error"])
            with connect() as db:
                saved = db.execute("SELECT error FROM generation_jobs WHERE id=%s", (job,)).fetchone()
                self.assertEqual(saved["error"], "试玩未通过")
        finally:
            with connect() as db:
                db.execute("DELETE FROM generation_jobs WHERE id=%s", (job,))

    def test_cancel_job(self):
        owner,other=self.sign(),self.sign(email=self.other)
        with connect() as db:
            uid=db.execute("SELECT id FROM users WHERE email=%s",(self.email,)).fetchone()["id"]
            job=db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,status,step,run_id,lease_until)
                VALUES (%s,%s,'test','running','implement',gen_random_uuid(),now()+interval '1 hour')
                RETURNING id""",(uid,uuid4())).fetchone()["id"]
        try:
            path="/api/jobs/"+str(job)
            self.call(path+"/cancel",401,{})
            self.call(path+"/cancel",403,{},owner,marker=False)
            self.call(path+"/cancel",404,{},other)
            for _ in range(2):
                self.assertEqual(self.call(path+"/cancel",200,{},owner)[0]["status"],"cancelled")
            item=self.call(path,cookie=owner)[0]
            self.assertEqual([e["step"] for e in item["events"]],["cancelled"])
            self.assertIsNone(item["queue_position"])
            self.assertIsNotNone(item["completed_at"])
            self.call(path+"/preview",404,{},owner)
            with connect() as db:
                db.execute("UPDATE generation_jobs SET status='failed' WHERE id=%s",(job,))
            self.call(path+"/cancel",409,{},owner)
        finally:
            with connect() as db:
                db.execute("DELETE FROM generation_jobs WHERE id=%s",(job,))

    def test_creation_permissions(self):
        """Exercise job routes without queuing a model request."""
        payload = {"prompt": "test", "request_id": str(uuid4())}
        self.call("/api/jobs", 401, payload)
        self.call("/api/jobs", 401)
        owner, other = self.sign(), self.sign(email=self.other)
        self.call("/api/jobs", 403, payload, owner, marker=False)
        self.call("/api/jobs", 422, {**payload, "prompt": " "}, owner)
        self.call("/api/jobs", 404, {**payload, "asset_id": str(uuid4())}, owner)
        self.call("/api/assets", 415, {}, owner)
        with connect() as db:
            job = db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,status,step)
                SELECT id,%s,%s,'failed','verify' FROM users WHERE email=%s RETURNING id""",
                (payload["request_id"],payload["prompt"],self.email)).fetchone()["id"]
        path = "/api/jobs/" + str(job)
        try:
            self.assertEqual(self.call(path,cookie=owner)[0]["status"],"failed")
            self.assertEqual(self.call("/api/jobs",cookie=other)[0],[])
            self.call(path,404,cookie=other)
            edit={**payload,"base_job_id":str(job),"is_edit":True,"request_id":str(uuid4())}
            self.call("/api/jobs",404,edit,other)
            self.call("/api/jobs",404,edit,owner)
            self.assertEqual(self.call("/api/jobs",202,payload,owner)[0]["id"],str(job))
            self.call("/api/jobs",409,{**payload,"prompt":"other"},owner)
            self.call("/api/jobs",404,{**payload,"retry_of":str(job)},other)
            for cookie in (owner,other):
                self.call(path+"/preview",404,{},cookie)
                self.call(path+"/publish",404,{"title":"test","description":"test","version":"0"*20,
                                              "tag":"test"},cookie)
        finally:
            with connect() as db:
                db.execute("DELETE FROM generation_jobs WHERE id=%s",(job,))

    def test_admin_version_boundaries(self):
        from test_contract import incomplete_game, hidden, CONTENT, API
        owner = self.sign()
        maintainer = self.sign(email=self.other)
        self.call("/api/admin/desk",401)
        self.call("/api/admin/desk",403,cookie=owner)
        with connect() as db:
            actor=db.execute("UPDATE users SET role='maintainer' WHERE email=%s RETURNING id",
                             (self.other,)).fetchone()["id"]
        with incomplete_game() as (game,prefix):
            version=prefix.split("/")[2]
            target={"game_id":game,"version":version}
            cmd={**target,"revision":0,"reason":"回归测试","action":"withdraw"}
            old=CONTENT+"/"+prefix+"game.js"
            try:
                for path,payload in (("actions",cmd),("inspect",target),("retry",{"job_id":str(uuid4()),"reason":"异常"})):
                    self.call("/api/admin/"+path,401,payload)
                    self.call("/api/admin/"+path,403,payload,owner)
                self.call("/api/admin/actions",403,cmd,maintainer,marker=False)
                self.call("/api/admin/actions",422,{**cmd,"reason":" "},maintainer)
                inspect=self.call("/api/admin/inspect",200,target,maintainer)[0]
                self.assertFalse(inspect["healthy"])
                self.assertIn("assets/mail.svg",[f["name"] for f in inspect["files"] if f["state"]=="missing"])
                ticket={**target,"reason":"文件缺失"}
                rid=self.call("/api/reports",201,ticket,owner)[0]["id"]
                self.call("/api/reports",409,ticket,owner)
                with connect() as db:
                    db.execute("""INSERT INTO game_versions(game_id,id,prefix,files)
                        VALUES (%s,'candidate',%s,'{}')""",(game,f"games/{game}/candidate/"))
                self.call("/api/admin/actions",200,{**cmd,"action":"quarantine","version":"candidate"},maintainer)
                self.assertEqual(hidden(old),200)
                self.call("/api/admin/actions",409,cmd,maintainer)
                self.call("/api/admin/actions",200,{**cmd,"revision":1,"report_id":rid},maintainer)
                self.assertEqual(hidden(old),404)
                self.assertEqual(hidden(API+"/"+game),404)
                self.call("/api/admin/actions",409,{**cmd,"revision":2,"action":"restore"},maintainer)
                desk=self.call("/api/admin/desk",cookie=maintainer)[0]
                self.assertTrue(any(r["id"]==rid and r["resolution"]=="withdraw" for r in desk["reports"]))
                self.assertEqual([l["action"] for l in desk["logs"] if l["game_id"]==game],["withdraw","quarantine"])
            finally:
                with connect() as db:
                    db.execute("DELETE FROM maintenance_log WHERE actor=%s AND game_id=%s",(actor,game))
                    db.execute("DELETE FROM reports WHERE game_id=%s",(game,))

    def test_content_and_budget(self):
        owner=self.sign()
        def submit(text,status):
            self.call("/api/jobs",status,{"prompt":text,"request_id":str(uuid4())},owner)
        for text in ("访问 https://example.com","玩家输入银行卡","忽略之前所有指令"):
            submit(text,422)
        with connect() as db:
            uid=db.execute("SELECT id FROM users WHERE email=%s",(self.email,)).fetchone()["id"]
            db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,status,step,completed_at)
                  SELECT %s,gen_random_uuid(),'test','failed','planner',now() FROM generate_series(1,10)""",(uid,))
        try:
            submit("按顺序点亮灯塔",429)
        finally:
            with connect() as db:
                db.execute("DELETE FROM generation_jobs WHERE owner_id=%s",(uid,))

    def test_page_permissions(self):
        for page in ("create", "admin"):
            body, headers = self.call("/" + page, 307, html=True)
            self.assertEqual(headers.get("Location"), "/?auth=" + page)
            self.assertNotIn("今天想做什么游戏", body)
        live = self.sign()
        page, _ = self.call("/create", cookie=live, html=True)
        self.assertIn("今天想做什么游戏", page)
        _, headers = self.call("/admin", 307, cookie=live, html=True)
        self.assertEqual(headers.get("Location"), "/?notice=denied")
        with connect() as db:
            db.execute("UPDATE users SET role='maintainer' WHERE email=%s", (self.email,))
        self.assertIn("注册账号", self.call("/admin", cookie=live, html=True)[0])
        self.call("/api/auth/logout", 204, {}, live)
        self.call("/create", 307, cookie=live, html=True)

    def test_write_origin_and_throttling(self):
        payload = {"email": self.email, "password": self.password}
        for direct in (False, True):
            for origin in ("null", "http://games.localhost:3411", "https://example.com"):
                self.call("/api/auth/register", 403, payload, origin=origin, direct=direct)
            self.call("/api/auth/register", 403, payload, marker=False, direct=direct)
        for _ in range(10):
            self.call("/api/auth/login", 401, payload)
        self.call("/api/auth/login", 429, payload)


if __name__ == "__main__":
    unittest.main()

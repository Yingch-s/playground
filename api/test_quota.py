"""Concurrent admission and accounting, using a fresh schema without running workers."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from psycopg.types.json import Jsonb
from psycopg import sql

import quota
from creation import Submission, enqueue
from roles import change_role
from services import cancel_active,connect


class Credits(TestCase):
    def setUp(self):
        self.schema=sql.Identifier("credits_"+uuid4().hex)
        with connect() as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(self.schema))
        self.addCleanup(self.drop)
        with self.db() as db:
            db.execute(Path("schema.sql").read_text())
            self.owner,self.admin=[row["id"] for row in db.execute("""INSERT INTO users
              (email,password_hash,display_name,role) VALUES('pilot@example.invalid','x','pilot','creator'),
              ('desk@example.invalid','x','desk','maintainer') RETURNING id""")]
            db.execute("UPDATE generation_policy SET default_daily=1,model_limit=8")
        mock=patch.object(quota,"connect",self.db)
        mock.start()
        self.addCleanup(mock.stop)

    @contextmanager
    def db(self):
        with connect() as db:
            db.execute(sql.SQL("SET LOCAL search_path TO {}").format(self.schema))
            yield db

    def drop(self):
        with connect() as db:
            db.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(self.schema))

    def start(self,request_id=None,**kw):
        with self.db() as db:
            return enqueue(db,self.owner,Submission(request_id=request_id or uuid4(),prompt="测试收集星星",**kw))["id"]

    def remaining(self,available,held=0,spent=0):
        record=quota.quota({"id":self.owner})
        a=record["account"]
        self.assertEqual((a["remaining"],a["held"],a["spent"]),(available,held,spent))
        return record

    def test_final_credit_has_one_winner_and_request_replays(self):
        def run(token):
            try:
                return token,self.start(token)
            except HTTPException as exc:
                return token,exc.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(run,[uuid4(),uuid4()]))
        [(token,job)]=[(t,j) for t,j in results if not isinstance(j,int)]
        self.assertEqual(self.start(token),job)
        self.remaining(0,1)
        with self.db() as db:
            self.assertTrue(cancel_active(db,job,self.owner))
            self.assertFalse(cancel_active(db,job,self.owner))
        self.assertEqual(self.start(token),job)
        self.assertEqual(self.remaining(1)["tasks"][0]["state"],"released")
        self.start(retry_of=job)
        self.remaining(0,1)

    def test_success_recovery_and_unbilled_history(self):
        job=self.start()
        with self.db() as db:
            db.execute("""INSERT INTO games(id,title,description,controls,tags,author)
                     VALUES('a','x','y','z',ARRAY['a'],'author')""")
            db.execute("""INSERT INTO game_versions(game_id,id,prefix,files) VALUES('a','v','games/a/v/','{}')""")
            db.execute("UPDATE generation_jobs SET status='running',run_id=gen_random_uuid() WHERE id=%s",(job,))
            db.execute("UPDATE generation_jobs SET run_id=gen_random_uuid() WHERE id=%s",(job,))
            db.execute("UPDATE generation_jobs SET status='succeeded',game_id='a',version_id='v' WHERE id=%s",(job,))
            self.assertFalse(cancel_active(db,job,self.owner))
            db.execute("UPDATE generation_jobs SET status='succeeded' WHERE id=%s",(job,))
            db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,status) VALUES(%s,gen_random_uuid(),'p','failed')""",(self.owner,))
        self.assertEqual(len(self.remaining(0,0,1)["tasks"]),1)
        with self.assertRaises(HTTPException) as err:
            self.start()
        self.assertEqual(err.exception.status_code,429)

    def test_failure_timeout_and_cross_day(self):
        job=self.start()
        with self.db() as db:
            db.execute("UPDATE task_credits SET day=quota_day()-1 WHERE job_id=%s",(job,))
            db.execute("UPDATE generation_jobs SET status='failed',error_code='job_timeout' WHERE id=%s",(job,))
        self.assertEqual(self.remaining(1)["tasks"][0]["state"],"released")
        retry=self.start(retry_of=job)
        with self.db() as db:
            db.execute("UPDATE generation_jobs SET status='failed',error_code='upload_failed',evidence=%s WHERE id=%s",
                       (Jsonb({"bundle":"a","cover":"c","revision":0,"manifest":"m"}),retry))
            db.execute("UPDATE generation_policy SET paused=true,default_daily=0")
        self.start(retry_of=retry)
        self.assertEqual(self.remaining(0)["tasks"][0]["state"],"exempt")

    def test_overrides_are_idempotent_and_scoped(self):
        admin={"id":self.admin}
        change=quota.Limits(target=self.owner,reason="测试奖励",delta=2,daily_limit=None,paused=False,
                            revision=0,request_id=uuid4())
        quota.set_limits(change,admin)
        quota.set_limits(change,admin)
        self.assertEqual(len(self.remaining(3)["changes"]),1)
        for bad in [dict(delta=1),dict(delta=-4,revision=1,request_id=uuid4()),dict(request_id=uuid4())]:
            with self.assertRaises(HTTPException):
                quota.set_limits(change.model_copy(update=bad),admin)
        quota.set_limits(change.model_copy(update=dict(paused=True,revision=1,delta=0,request_id=uuid4())),admin)
        with self.assertRaises(HTTPException) as e:
            self.start()
        self.assertEqual(e.exception.status_code,403)
        self.remaining(3)
        details=quota.budget(admin)
        self.assertNotIn("pilot@example.invalid",str(details))
        self.assertEqual(details["recent"][1]["updated"]["remaining"],3)

    def test_platform_pause_and_unknown_usage(self):
        admin={"id":self.admin}
        rule=quota.Policy(default_daily=5,model_limit=1,paused=False,reason="daily cap",request_id=uuid4(),
                          revision=0,azure_usd="71.40",azure_expiry="2027-10-31")
        quota.set_policy(rule,admin)
        quota.set_policy(rule,admin)
        job=self.start()
        with self.db() as db:
            db.execute("INSERT INTO model_usage(job_id,ordinal,ok,finished_at) VALUES (%s,1,false,now())",(job,))
            cancel_active(db,job,self.owner)
        result=quota.budget(admin)
        self.assertEqual(result["usage"]["unknown_tokens"],1)
        self.assertIsNone(result["usage"]["tokens"])
        self.assertTrue(self.remaining(5)["block"])
        with self.assertRaises(HTTPException):
            self.start()
        self.remaining(5)

    def test_role_guard_and_migration_are_repeatable(self):
        with self.db() as db:
            with self.assertRaises(HTTPException):
                change_role(db,self.admin,"creator","last")
            with self.assertRaises(HTTPException):
                change_role(db,self.admin,"creator","self",self.admin)
            db.execute(Path("schema.sql").read_text())
            self.assertNotEqual(quota.balance(db,self.owner)["display_name"],"pilot")
            change_role(db,self.owner,"maintainer","test",self.admin)
            change_role(db,self.admin,"creator","test",self.owner)
            self.assertEqual(quota.balance(db,self.admin)["role"],"creator")

    def test_first_admin_and_cutover_are_single_use(self):
        from auth import PASSWORDS
        from provision import first_admin,initial_credits
        from secrets import token_urlsafe

        address = "maintainer-" + uuid4().hex + "@example.com"
        password = token_urlsafe(36)
        with self.db() as db:
            db.execute("UPDATE users SET role='creator',email='existing@example.com' WHERE id=%s",(self.admin,))
            db.execute("UPDATE generation_policy SET default_daily=NULL,model_limit=NULL")
            with self.assertRaises(ValueError):
                first_admin(db,"existing@example.com",password)
            uid=first_admin(db,address,password)
            registered=db.execute("SELECT role,password_hash FROM users WHERE id=%s",(uid,)).fetchone()
            self.assertEqual(registered["role"],"maintainer")
            self.assertTrue(PASSWORDS.verify(registered["password_hash"],password))
            with self.assertRaises(ValueError):
                first_admin(db,"another@example.com",password)
            self.assertEqual(initial_credits(db,address,999,5,None),3)
            next_id=db.execute("""INSERT INTO users(email,password_hash,display_name)
                             VALUES('after@example.com','x','after') RETURNING id""").fetchone()["id"]
            with self.assertRaises(ValueError):
                initial_credits(db,address,999,5,None)
            self.assertEqual([quota.balance(db,row)["remaining"] for row in
                              (self.owner,self.admin,uid,next_id)],[999,999,999,5])
            self.assertIsNone(quota.policy(db)["model_limit"])
            self.assertEqual(db.execute("SELECT count(*) AS n FROM quota_changes").fetchone()["n"],4)
            db.execute(Path("schema.sql").read_text())
            self.assertEqual(quota.balance(db,next_id)["remaining"],5)

    def test_many_successes_do_not_reduce_high_daily_limit_to_ten_per_hour(self):
        with self.db() as db:
            db.execute("UPDATE users SET daily_limit=999 WHERE id=%s",(self.owner,))
            db.execute("""INSERT INTO games(id,title,description,controls,tags,author)
                        VALUES('g','game','desc','tap',ARRAY['test'],'test')""")
            db.execute("""INSERT INTO game_versions(game_id,id,prefix,files)
                        SELECT 'g',i::text,'games/g/'||i||'/','{}' FROM generate_series(1,10) i""")
            db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,status,step,game_id,version_id,completed_at)
                  SELECT %s,gen_random_uuid(),'test','succeeded','done','g',i::text,now() FROM generate_series(1,10) i""",
                  (self.owner,))
        self.start()
        self.remaining(998,1)

    def test_gateway_status_is_transient_and_contains_no_endpoint(self):
        with self.db() as db:
            db.execute("""INSERT INTO worker_status VALUES
                     (gen_random_uuid(),'https',now()),(gen_random_uuid(),'demo_http',now()),
                     (gen_random_uuid(),'blocked',now()-interval '80 seconds')""")
            info=quota.health(db)
            self.assertEqual(set(info),{"modes","workers","checked_at"})
            self.assertEqual(info["modes"],["demo_http","https"])
            self.assertEqual(info["workers"],2)
        self.assertTrue(quota.quota({"id":self.owner})["insecure_demo"])

    def test_old_games_do_not_retain_implicit_email_names(self):
        schema=Path("schema.sql").read_text()
        with self.db() as db:
            for game,byline in [("old","pilot"),("custom","手动署名")]:
                db.execute("""INSERT INTO games(id,title,description,controls,tags,author,owner_id)
                         VALUES(%s,'public','description','tap',ARRAY['puzzle'],%s,%s)""",(game,byline,self.owner))
            db.execute(schema)
            def byline(game):
                return db.execute("SELECT author FROM games WHERE id=%s",(game,)).fetchone()["author"]
            masked=byline("old")
            self.assertTrue(masked.startswith("玩家"))
            self.assertNotIn("pilot",masked)
            self.assertEqual(byline("custom"),"手动署名")
            db.execute("UPDATE users SET display_name='月亮',nickname_confirmed=true WHERE id=%s",(self.owner,))
            db.execute(schema)
            self.assertEqual(byline("old"),masked)

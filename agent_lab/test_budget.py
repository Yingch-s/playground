"""Each worker gets a real PostgreSQL connection to a disposable schema."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from psycopg import sql

import jobs
from gateway import LabError
from services import connect


class Budget(TestCase):
    def setUp(self):
        self.schema=sql.Identifier("requests_"+uuid4().hex)
        with connect() as db:
            db.execute(sql.SQL("CREATE SCHEMA {}").format(self.schema))
        self.addCleanup(self.drop)
        with self.db() as db:
            db.execute("CREATE FUNCTION quota_day() RETURNS date LANGUAGE SQL STABLE AS $$ SELECT public.quota_day() $$")
            db.execute("CREATE TABLE generation_policy AS SELECT false AS paused,1 AS model_limit")
            db.execute("CREATE TABLE generation_jobs (LIKE public.generation_jobs INCLUDING DEFAULTS)")
            db.execute("CREATE TABLE model_usage (LIKE public.model_usage INCLUDING DEFAULTS)")
            self.tasks=db.execute("""INSERT INTO generation_jobs(owner_id,request_id,prompt,status,lease_until,run_id)
                          SELECT gen_random_uuid(),gen_random_uuid(),'sample','running',now()+interval '60 seconds',
                          gen_random_uuid() FROM generate_series(1,3) RETURNING *""").fetchall()
        mock=patch.object(jobs,"connect",self.db)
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

    def test_last_call_is_exclusive_and_report_is_idempotent(self):
        barrier=Barrier(3)
        def attempt(task):
            barrier.wait(timeout=10)
            try:
                jobs.reserve(task)
                return task
            except LabError as exc:
                self.assertEqual(str(exc),"platform_budget")
        with ThreadPoolExecutor(max_workers=3) as pool:
            [winner]=filter(None,pool.map(attempt,self.tasks))
        with self.db() as db:
            self.assertEqual(db.execute("SELECT sum(model_calls) AS n FROM generation_jobs").fetchone()["n"],1)
            db.execute("UPDATE generation_jobs SET status='cancelled'")
        jobs.finish_call(winner,{"node":"edit","http":503,"ms":228})
        jobs.finish_call(winner,{"node":"edit","ok":True,"total_tokens":177})
        with self.db() as db:
            [usage]=db.execute("SELECT * FROM model_usage").fetchall()
        self.assertEqual((usage["http_status"],usage["ok"],usage["total_tokens"]),(503,False,None))

    def test_retries_are_metered_and_upload_cannot_regenerate(self):
        t=self.tasks[0]
        with self.db() as db:
            db.execute("UPDATE generation_policy SET model_limit=2")
            db.execute("UPDATE generation_jobs SET billing_mode='upload' WHERE id=%s",(self.tasks[1]["id"],))
        with self.assertRaisesRegex(LabError,"recovery_missing"):
            jobs.reserve(self.tasks[1])
        jobs.reserve(t)
        jobs.finish_call(t,{"node":"generate","http":503})
        jobs.reserve(t)
        jobs.finish_call(t,{"node":"generate","ok":True,"http":200,"total_tokens":1705})
        with self.assertRaisesRegex(LabError,"platform_budget"):
            jobs.reserve(t)
        with self.db() as db:
            self.assertEqual(db.execute("SELECT sum(total_tokens) AS n FROM model_usage").fetchone()["n"],1705)
            db.execute("UPDATE generation_policy SET paused=true,model_limit=NULL")
        with self.assertRaisesRegex(LabError,"platform_paused"):
            jobs.reserve(t)
        self.assertEqual(t["model_calls"],2)

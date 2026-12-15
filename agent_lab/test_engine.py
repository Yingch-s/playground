"""Regressions for the open-game protocol, edit branches and checkpoint boundaries."""
import json
from contextlib import nullcontext
import hashlib
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

import jobs
from agents import OpenSpec, apply_edits
from gateway import LabError
from rules import actions, checks, freeze, score_in_brief
from run import graph


def spec(**kw):
    values=dict(title="Test",goal="score 1",controls="hold to move",rules=["wait","release"],
                art="sea",checks=["success","failure"],win_path=[["click",12,24]],
                loss_path=[["click",14,25]],win_score=1,loss_score=0)
    return OpenSpec(**{**values,**kw}).model_dump()


class Rules(TestCase):
    def test_unsupported_actions(self):
        for path in ([["down",1,1]],[["move",1,1]],[["up"]],[["press","KeyR"]],
                     [["hold","Space"]],[["release","ArrowLeft"]],[["drag",0,0,10,10,121]],
                     [["click",False,1]],[["down",2,2],["click",4,6],["up"]],
                     [["swipe",5,3,960,100,4]],[["press","Tab"]],[["wait",True]]):
            with self.subTest(path=path), self.assertRaises(ValueError):
                actions(path)

    def test_separate_touch_paths(self):
        keys=[["hold","Space"],["wait",30],["release","Space"]]
        pointer=[["down",20,20],["wait",30],["up"]]
        for args in ({"win_path":keys},{"touch_win_path":keys}):
            with self.assertRaises(ValueError):
                spec(**args)
        desk,touch=checks(spec(win_path=keys,touch_win_path=pointer))
        self.assertIn(keys[0],desk)
        self.assertIn(pointer[0],touch)
        self.assertNotIn(keys[0],touch)

    def test_independent_boundaries(self):
        design=freeze(spec(charge_frames=[10,100]),"蓄力第45帧至第75帧成功，获胜得分改为 3 分")
        self.assertEqual(design["win_score"],3)
        self.assertEqual(design["charge_frames"],[45,75])
        desk,touch=checks(design)
        self.assertEqual([a[1] for a in desk if a[0]=="wait" and a[1]!=180],[44,76,45,75])
        self.assertEqual(touch[-1][2],{"phase":"won","score":3})
        self.assertIsNone(score_in_brief("成功后 1 分钟"))
        self.assertIsNone(score_in_brief("胜利得 1 分或胜利得 2 分"))
        self.assertEqual(score_in_brief("5 分通关"),5)

    def test_edit_only(self):
        original="const a=1, b=2;"
        with self.assertRaises(LabError):
            apply_edits(original,json.dumps({"edits":[{"before":original,"after":"all"}]}),partial=True)

    def test_source_edit_and_repair(self):
        design=spec()
        class Client:
            usage=[]
            roles=[]
            def ask(self,role,instructions,data):
                self.roles.append(role)
                if role=="plan":
                    assert data["existing_design"]==design
                    return json.dumps(design)
                assert "win_path" not in data["plan"]
                if role=="edit":
                    assert data["source"]=="old game"
                    return '{"edits":[{"before":"old","after":"new"}]}'
                assert data["observations"]==["score expected 3 observed 1"]
                return '{"edits":[{"before":"new","after":"fixed"}]}'
        model=Client()
        def verify(case,path,source,s):
            self.assertEqual(s["win_score"],3)
            return {"verdict":"pass" if source=="fixed game" else "fixable",
                    "source_hash":hashlib.sha256(source.encode()).hexdigest(),
                    "issues":["score expected 3 observed 1"]}
        with tempfile.TemporaryDirectory() as tmp,patch("verify.validate",side_effect=verify):
            result=graph(model,"custom","获胜得3分",Path(tmp),lambda x:None,
                         base={"source":"old game","design":design}).invoke({"attempt":0})
        self.assertEqual(model.roles,["plan","edit","repair"])
        self.assertEqual(result["source"],"fixed game")
        self.assertEqual(result["status"],"verified")


class Checkpoints(TestCase):
    def test_expired_lease_is_fenced(self):
        # All queue writes below resolve to this session's temporary table.
        with jobs.connect() as db:
            db.autocommit=True
            db.execute("CREATE TEMP TABLE generation_jobs (LIKE public.generation_jobs INCLUDING DEFAULTS)")
            db.execute("""INSERT INTO pg_temp.generation_jobs(owner_id,request_id,prompt)
                          VALUES(gen_random_uuid(),gen_random_uuid(),'test')""")
            with patch.object(jobs,"connect",return_value=nullcontext(db)):
                first=jobs.claim(db)
                jobs.reserve(first)
                jobs.event(first,"planner","completed",checkpoint={"next":"review"})
                self.assertIsNone(jobs.claim(db))
                db.execute("UPDATE pg_temp.generation_jobs SET lease_until=now()-interval '1 second'")
                with self.assertRaisesRegex(LabError,"lease_lost"):
                    jobs.reserve(first)
                second=jobs.claim(db)
                self.assertNotEqual(first["run_id"],second["run_id"])
                self.assertTrue(second["resumed"])
                self.assertEqual(second["model_calls"],1)
                self.assertEqual(second["checkpoint"],{"next":"review"})
                self.assertEqual(first["started_at"],second["started_at"])
                with self.assertRaisesRegex(LabError,"lease_lost"):
                    jobs.event(first,"verify","stale result")
                jobs.event(second,"resume","resumed")
                self.assertEqual(db.execute("SELECT jsonb_array_length(events) AS n FROM pg_temp.generation_jobs").fetchone()["n"],2)

    def test_resume_and_tamper(self):
        class Client:
            usage=[]
            def ask(self,*args):
                raise AssertionError("committed model call repeated")
        j={"id":uuid4(),"run_id":uuid4()}
        with tempfile.TemporaryDirectory() as tmp, patch.object(jobs,"DATA",Path(tmp)):
            origin=jobs.folder_for(j["id"],j["run_id"])
            origin.mkdir(parents=True)
            new=jobs.folder_for(j["id"],uuid4())
            new.mkdir()
            state={"attempt":1,"spec":spec(),"source":"fixed"}
            j["checkpoint"]=jobs.snapshot(j,origin,"hash","verify",state)
            target,s=jobs.restore(j,new,"hash")
            self.assertEqual((new/"1"/"game.js").read_text(),"fixed")
            steps=[]
            with patch("verify.validate",return_value={"verdict":"pass","issues":[],
                    "source_hash":hashlib.sha256(b"fixed").hexdigest()}):
                result=graph(Client(),"custom","brief",new,steps.append,entry=target).invoke(s)
            self.assertEqual((result["status"],result["attempt"]),("verified",1))
            self.assertEqual([e["step"] for e in steps],["verify","accept"])
            with self.assertRaisesRegex(LabError,"invalid_checkpoint"):
                jobs.restore(j,new,"different")
            (origin/"verify-1.json").write_bytes(b"{}")
            with self.assertRaisesRegex(LabError,"invalid_checkpoint"):
                jobs.restore(j,new,"hash")

    def test_resume_upload(self):
        job={"id":uuid4(),"run_id":uuid4()}
        with tempfile.TemporaryDirectory() as tmp, patch.object(jobs,"DATA",Path(tmp)):
            root=jobs.folder_for(job["id"],job["run_id"])
            (root/"0").mkdir(parents=True)
            image=root/"0"/"live.png"
            image.write_bytes(b"cover")
            state={"source":"js","spec":spec(),"attempt":0,
                   "report":{"source_hash":jobs.digest(b"js"),"frames":{"live":{"sha256":jobs.digest(b"cover")}}}}
            job["checkpoint"]=jobs.snapshot(job,root,"seed","accept",state)
            target=Path(tmp)/"new"
            target.mkdir()
            self.assertEqual(jobs.restore(job,target,"seed")[0],"accept")
            self.assertEqual((target/"0"/"live.png").read_bytes(),b"cover")
            image.write_bytes(b"changed")
            with self.assertRaises(LabError):
                jobs.restore(job,target,"seed")

    def test_resume_preserves_budget(self):
        job={"model_calls":5}
        with patch.object(jobs,"change") as change:
            jobs.reserve(job)
            with self.assertRaisesRegex(LabError,"model_request_budget"):
                jobs.reserve(job)
            change.assert_called_once()

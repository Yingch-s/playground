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
from agents import MAX_EDITS, MAX_SCRIPT_BYTES, OpenSpec, apply_edits, generate
from gateway import LabError, MAX_MODEL_CALLS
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


class PatchClient:
    def __init__(self, *replies):
        self.replies = iter(replies)
        self.requests, self.retries, self.usage = [], [], []

    def ask(self, role, instructions, data):
        self.requests.append((role, instructions, data))
        self.usage.append({"node": role})
        answer = next(self.replies)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def on_patch_retry(self, reason, fallback):
        self.retries.append((reason, fallback))


class EditRecovery(TestCase):
    base = "function createGame(){let score=1; return {state(){return {score}}}}"
    change = {"before":"score=1","after":"score=2"}
    good = json.dumps({"edits":[change]})

    def revise(self, client, editing=True):
        return generate(client, "change the score", spec(), self.base, editing=editing)

    def test_correct_invalid_patch_from_clean_base(self):
        invalid = [
            ("{broken", "json"),
            (json.dumps({"edits":[self.change], "untrusted":"sensitive"}), "schema"),
            (json.dumps({"edits":[]}), "count"),
            (json.dumps({"edits":[self.change]*(MAX_EDITS+1)}), "count"),
            (json.dumps({"edits":[self.change,self.change]}), "patch_context_not_unique"),
            (json.dumps({"edits":[{"before":"score","after":"points"}]}), "patch_context_not_unique"),
            (json.dumps({"edits":[{"before":"score=1","after":"score=1"}]}), "edit_unchanged"),
        ]
        for raw, reason in invalid:
            with self.subTest(reason=reason):
                client = PatchClient(raw, self.good)
                self.assertEqual(self.revise(client), self.base.replace("score=1","score=2"))
                self.assertEqual(client.retries, [(reason,False)])
                self.assertEqual([r[0] for r in client.requests], ["edit","edit"])
                for _, guide, data in client.requests:
                    self.assertIn(f"1 to {MAX_EDITS}", guide)
                    self.assertNotIn("Return ONLY ordinary modern JavaScript", guide)
                    self.assertNotIn("win_path", data["plan"])
                    self.assertEqual(data["source"], self.base)
                self.assertIn("correction", client.requests[1][2])
                self.assertNotIn("sensitive", str(client.requests[1]))

    def test_full_source_recovery(self):
        source = self.base.replace("score=1","score=2")
        client = PatchClient("{", "{}", "```JS\n"+source+"\n```")
        self.assertEqual(self.revise(client), source)
        self.assertEqual(client.retries, [("json",False),("schema",True)])
        role, _, payload = client.requests[-1]
        self.assertEqual(role, "edit_source")
        self.assertEqual(payload, client.requests[0][2])

    def test_invalid_full_source_never_accepted(self):
        for source, error in [
            (self.good,"edit_source_format"), (self.base,"edit_unchanged"),
            (self.base.replace(" ","  "),"edit_unchanged"),
            ("function createGame(){}","rewrite_not_allowed"),
            ("function createGame(){a+b+c+d+e+f+g+h+i+j+k}","rewrite_not_allowed"),
            (self.base+"x"*MAX_SCRIPT_BYTES,"source_size"),
        ]:
            with self.subTest(error=error), self.assertRaisesRegex(LabError, error):
                self.revise(PatchClient("{}", "{}", source))

    def test_no_full_script_for_repair_or_repeated_rewrite(self):
        too_wide = json.dumps({"edits":[{"before":self.base,"after":"other"}]})
        with self.assertRaisesRegex(LabError, "rewrite_not_allowed"):
            self.revise(PatchClient(too_wide,too_wide))
        with self.assertRaisesRegex(LabError, "patch_format"):
            self.revise(PatchClient("{}", "{}"), editing=False)
        client = PatchClient("{}", self.good)
        self.revise(client, editing=False)
        self.assertEqual([r[0] for r in client.requests], ["repair", "repair"])

    def test_no_extra_calls_on_error_or_exhaustion(self):
        for error in ("lease_lost", "model_http_401", "model_http_429", "job_timeout", "credential_in_output"):
            client = PatchClient(LabError(error))
            with self.assertRaisesRegex(LabError, error):
                self.revise(client)
            self.assertEqual(client.retries, [])
        for remaining in (1, 2):
            client = PatchClient("{}", "{}")
            client.usage = [{}]*(MAX_MODEL_CALLS-remaining)
            with self.assertRaisesRegex(LabError, "model_request_budget"):
                self.revise(client)
            self.assertEqual(len(client.usage), MAX_MODEL_CALLS)
            self.assertEqual(len(client.retries), remaining-1)


class Checkpoints(TestCase):
    def test_resume_detects_changed_branch_context(self):
        job = dict(id=1, owner_id=2, base_job_id=3, is_edit=True, prompt="keep")
        original = dict(source="script", design={"title": "A", "win_score": 5}, history={"turns": 5})
        key = jobs.fingerprint(job, None, original)
        other_order = {**original, "design": {"win_score": 5, "title": "A"}}
        self.assertEqual(key, jobs.fingerprint(job, None, other_order))
        for changed in ({"history": {"turns": 8}}, {"design": {"title": "B", "win_score": 5}}):
            self.assertNotEqual(key, jobs.fingerprint(job, None, {**original, **changed}))

    def test_expired_lease_is_fenced(self):
        # All queue writes below resolve to this session's temporary table.
        with jobs.connect() as db:
            db.autocommit=True
            db.execute("CREATE TEMP TABLE generation_jobs (LIKE public.generation_jobs INCLUDING DEFAULTS)")
            db.execute("CREATE TEMP TABLE generation_policy AS SELECT false AS paused, 5 AS model_limit")
            db.execute("CREATE TEMP TABLE model_usage (LIKE public.model_usage INCLUDING DEFAULTS)")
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
        with patch.object(jobs,"_reserve_call") as change:
            jobs.reserve(job)
            with self.assertRaisesRegex(LabError,"model_request_budget"):
                jobs.reserve(job)
            change.assert_called_once()

"""Offline checks for paired scoring. No model or browser required."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from bench_cases import CASES
from bench_stats import (ARMS, KINDS, distribution, entry, outcome, paced, rows,
                         summarize, summary_of_calls)
from rules import actions


class BenchmarkTests(unittest.TestCase):
    def test_paths(self):
        self.assertEqual(len({c.name for c in CASES}),20)
        self.assertEqual(Counter(c.kind for c in CASES),{k:4 for k in KINDS})
        for c in CASES:
            for mobile,path in enumerate([c.desktop,c.touch]):
                with self.subTest(name=c.name,mobile=mobile):
                    checks={a[1].removeprefix("touch_"):a[2] for a in path if a[0]=="check"}
                    self.assertEqual(checks["start"],{"phase":"ready","score":0})
                    self.assertEqual(checks["reset"],checks["start"])
                    self.assertEqual(checks["loss"]["phase"],"lost")
                    self.assertEqual(checks["win"]["phase"],"won")
                    if c.name=="reef":
                        self.assertEqual(checks["loss"]["score"],1)
                    trace=[]
                    for a in path[1:]:
                        if a[0]=="check":
                            if a[1] not in ("reset","touch_reset"):
                                actions(trace,touch=mobile)
                            trace=[]
                        elif a!=["press","KeyR"]:
                            trace.append(a)

    def test_pacing_keeps_explicit_waits_and_reset(self):
        hold=next(c for c in CASES if c.name=="kiln")
        self.assertEqual(paced(hold.desktop),hold.desktop)
        seq=[["press","Space"],["wait",20],["press","KeyR"],["check","reset",{}]]
        self.assertEqual(paced(seq),seq)
        clicks=[["click",1,2],["click",3,4],["check","win",{}]]
        self.assertEqual(paced(clicks),[clicks[0],["wait",1],clicks[1],["wait",1],clicks[2]])

    def test_metrics(self):
        self.assertEqual(distribution(range(1,21)),dict(n=20,mean=10.5,p50=10.5,p95=19))
        self.assertEqual(distribution([None,32])["mean"],32)
        self.assertIsNone(distribution([])["p95"])
        cost=summary_of_calls([{"total_tokens":3},{}])
        self.assertEqual(cost["missing_usage"],1)
        self.assertEqual(cost["reported_tokens"],3)
        self.assertIsNone(cost["tokens"])

    def test_untrusted_error_strings_are_not_exported(self):
        self.assertEqual(outcome({"verdict":"fixable","issues":["loss phase expected lost observed private"]}),("other",None))
        issue="touch_loss score expected 1 observed 0"
        reason,evidence=outcome({"verdict":"fixable","issues":[issue]})
        self.assertEqual(reason,"score")
        self.assertEqual(evidence["device"],"touch")

    def test_changed_suite_rejected(self):
        with tempfile.TemporaryDirectory() as root:
            root=Path(root)
            (root/"manifest.json").write_text('{"ids":["tea"],"cases":"obsolete"}')
            with self.assertRaisesRegex(ValueError,"fingerprint"):
                rows(root)

    def draft(self,folder,arm="graph",approved=True):
        def write(name,value):
            path=folder/name
            path.parent.mkdir(exist_ok=True,parents=True)
            path.write_text(json.dumps(value))
        call={"total_tokens":5}
        write("done.json",dict(name="tea",arm=arm,error=None,status="verified" if approved else "failed",
            revision=0,ms=36,calls=[call,call],steps=[dict(step="package",ms=10,calls=[call]),
                                                        dict(step="verify",ms=26,calls=[call])]))
        report={"source_hash":hashlib.sha256(b"draft").hexdigest(),"verdict":"pass"}
        write("0/checks.json",report)
        write("judge/0/result.json",report)
        (folder/"0/game.js").write_bytes(b"draft")

    def test_checked_revision_and_paired_cost(self):
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)/"tea"
            self.draft(folder/"direct","direct")
            self.draft(folder/"graph")
            pair={a:entry(folder/("direct" if a=="direct" else "graph"),a) for a in ARMS}
            self.assertEqual(pair["planned"]["ms"],10)
            self.assertEqual(pair["workflow"]["ms"],36)
            self.assertEqual(pair["planned"]["tokens"],5)
            self.assertEqual(summarize([pair])["actual"]["reported_tokens"],20)
            (folder/"graph/0/game.js").write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError,"Stale"):
                entry(folder/"graph","workflow")

    def test_rejected_candidate_does_not_count_as_success(self):
        with tempfile.TemporaryDirectory() as root:
            folder=Path(root)/"tea"/"graph"
            self.draft(folder,approved=False)
            self.assertTrue(entry(folder,"planned")["ok"])
            self.assertEqual(entry(folder,"workflow")["reason"],"internal")

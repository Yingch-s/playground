"""Consistency checks on the distributed, offline experiment. Run from the checkout."""
from pathlib import Path
import unittest
from hashlib import sha256

from bench_compare import digest, assess, FIXTURE, BASELINE
from bench_stats import ARMS, read, summarize


class PublishedEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline=read(BASELINE)
        cls.data=read(BASELINE.parents[1]/"validation"/"comparison.json")

    def test_immutable_candidates(self):
        replay=self.data["replay"]
        canonical=BASELINE.read_bytes().replace(b"\r\n",b"\n")
        self.assertEqual(replay["meta"]["baseline_lf_sha256"],sha256(canonical).hexdigest())
        self.assertEqual(replay["meta"]["archive"],digest(FIXTURE))
        inputs=read(FIXTURE)["candidates"]
        records=replay["records"]
        self.assertEqual(len(inputs),47)
        self.assertEqual(len(records),len(inputs))
        for item,record in zip(inputs,records):
            self.assertEqual(sha256(item["source"].encode()).hexdigest(),record["sha256"])
            for field in ("name","arm","revision","before","before_internal"):
                self.assertEqual(item[field],record[field])
        for a,b in zip(self.baseline["rows"],self.data["panels"][1]["rows"]):
            for key in ARMS:
                self.assertEqual(a[key]["source_sha256"],b[key]["source_sha256"])
                self.assertEqual(a[key]["revision"],b[key]["revision"])

    def test_distinct_scores(self):
        rec={"revision":0,"sha256":"sample","after":"fixable","internal":"pass","paced":"pass"}
        self.assertFalse(assess(rec,True)["ok"])
        reject={**rec,"after":"pass","internal":"runner_failure"}
        self.assertTrue(assess(reject)["ok"])
        self.assertFalse(assess(reject,True)["ok"])
        self.assertEqual(assess(reject,True)["reason"],"internal")

    def test_comment_probe_matches_recorded_rejection(self):
        item=next(r["direct"] for r in self.data["panels"][3]["rows"] if r["name"]=="kiln")
        self.assertEqual(item["reason"],"blocked")
        self.assertEqual(digest(FIXTURE.with_name("kiln-comment.js.txt")),item["source_sha256"])

    def test_repeated_rounds(self):
        a,b=self.data["panels"][2:]
        for panel in a,b:
            self.assertEqual([r["name"] for r in panel["rows"]],[r["name"] for r in self.baseline["rows"]])
            self.assertEqual(summarize(panel["rows"]),panel["usage"])
        self.assertNotEqual(a["rows"],b["rows"])
        self.assertEqual(summarize(a["rows"]+b["rows"]),self.data["pooled"])

    def test_published_examples_use_the_original_scripts(self):
        initial={r["name"]:r["planned"]["source_sha256"] for r in self.baseline["rows"]}
        examples=Path(__file__).resolve().parents[1]/"api"/"examples"
        for name in ("reef","river","grove","kite","lift"):
            self.assertEqual(digest(examples/name/"game.js"),initial[name])
            self.assertTrue(any(r["sha256"]==initial[name] and r["after"]==r.get("internal")=="pass"
                                for r in self.data["replay"]["records"]))

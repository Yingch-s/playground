"""Verify the frozen editing study with the standard library and the published games."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import unittest

from edit_cases import PROMPTS, base, oracle, steps

DATA = Path(__file__).resolve().parents[1] / "docs" / "editing"


def read(name):
    return json.loads((DATA / name).read_text("utf-8"))


def digest(code):
    return sha256(code.encode("utf-8")).hexdigest()


class EditingArchive(unittest.TestCase):
    def setUp(self):
        self.study = read("cases.json")
        self.rows = read("results.json")

    def test_both_rounds_match_the_prepared_tasks(self):
        tasks = self.study["tasks"]
        self.assertEqual(len(tasks), 12)
        self.assertEqual(self.study["rounds"], 2)
        self.assertEqual(self.study["request_limit"], 3)
        self.assertEqual({item["id"]: item["brief"] for item in tasks}, PROMPTS)
        self.assertCountEqual([(row["case"], row["round"]) for row in self.rows],
                              [(case, number) for case in PROMPTS for number in (1, 2)])
        for item in tasks:
            case = item["id"]
            source, _ = base(case.split("-")[0])
            self.assertEqual(digest(source), item["base_sha256"])
            self.assertEqual(digest(oracle(case, source)), item["positive_sha256"])
            self.assertEqual(list(steps(case)), [item["desktop"], item["touch"]])

    def test_reconstruct_every_accepted_script(self):
        changes = read("changes.json")
        self.assertEqual(set(changes), {r["grade"]["source_hash"] for r in self.rows})
        self.assertEqual(len(changes), 18)
        for row in self.rows:
            grade = row["grade"]
            self.assertTrue(grade["pass"])
            self.assertTrue({"loss", "win", "touch", "reset"} <= set(grade["signals"]))
            script, _ = base(row["case"].split("-")[0])
            lines = script.splitlines(keepends=True)
            stop = len(lines)
            for start, end, replacement in reversed(changes[grade["source_hash"]]):
                self.assertTrue(0 <= start <= end <= stop)
                lines[start:end] = [replacement]
                stop = start
            self.assertEqual(digest("".join(lines)), grade["source_hash"])
        self.assertEqual([r["case"] for r in self.rows if r["grade"]["visual"] == "review"],
                         ["reef-color", "reef-color"])

    def test_public_table_and_usage(self):
        with (DATA / "results.csv").open(encoding="utf-8", newline="") as table:
            actual = list(csv.DictReader(table))
        self.assertEqual(len(actual), len(self.rows))
        for row, summary in zip(self.rows, actual):
            for key in ("round", "case", "route", "requests", "ms", "tokens"):
                self.assertEqual(summary[key], str(row[key]))
            self.assertEqual(summary["category"], row["grade"]["category"])
            self.assertEqual(summary["sha256"], row["grade"]["source_hash"])
            self.assertLessEqual(row["requests"], self.study["request_limit"])
            self.assertEqual(row["requests"], len(row["attempts"]))
            self.assertEqual(sum(a["total_tokens"] for a in row["attempts"]), row["tokens"])
        self.assertEqual(sum(row["requests"] for row in self.rows), 24)
        self.assertEqual(sum(row["tokens"] for row in self.rows), 142406)

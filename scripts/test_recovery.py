"""Small local checks for backup integrity. These tests never access Docker or a running site."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

import recovery


def new_box():
    return AESGCM(AESGCM.generate_key(bit_length=256))


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.pgenc"
        self.box = new_box()
        self.meta = {"tables": {"users": [0, "digest"]}, "objects": {}, "jobs": {}}
        self.parts = [b"PGDMP\0test\n", b"", b"example binary bytes\x00\xfe"]
        recovery.store(self.path, self.box, self.meta, self.parts)

    def test_round_trip_and_exclusive_destination(self):
        self.assertEqual(recovery.unpack(self.path, self.box), (self.meta, self.parts))
        with self.assertRaises(FileExistsError):
            recovery.store(self.path, self.box, self.meta, self.parts)
        self.assertNotIn(self.parts[2], self.path.read_bytes())

    def test_wrong_key_tamper_and_truncation(self):
        with self.assertRaises(InvalidTag):
            recovery.unpack(self.path, new_box())
        original = self.path.read_bytes()
        changed = bytearray(original)
        changed[len(changed) // 2] ^= 1
        for damaged in (changed, original[:-1], original + b"\0"):
            self.path.write_bytes(damaged)
            with self.assertRaises(InvalidTag):
                recovery.unpack(self.path, self.box)

    def test_refuse_oversized_snapshot_before_writing(self):
        target = self.path.with_suffix(".other")
        with patch.object(recovery, "LIMIT", 16):
            with self.assertRaises(ValueError):
                recovery.store(target, self.box, self.meta, self.parts)
        self.assertFalse(target.exists())

    def test_restore_requires_an_empty_disposable_project(self):
        from argparse import Namespace
        with patch.object(recovery, "run", return_value=b"db\nminio\nweb\n") as run:
            args = Namespace(project="playground", remote=None, file=None)
            with self.assertRaisesRegex(ValueError, "separate"):
                recovery.restore(args, self.meta, self.parts)
            run.assert_not_called()
            args.project = "restore-test"
            with self.assertRaisesRegex(ValueError, "only empty"):
                recovery.restore(args, self.meta, self.parts)
            run.assert_called_once()

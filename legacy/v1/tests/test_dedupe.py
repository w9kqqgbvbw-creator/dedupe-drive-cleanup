# -*- coding: utf-8 -*-
"""End-to-end unit tests. Everything runs inside temporary directories.

Run with:
    python -m unittest discover -s tests -v
or:
    python tests/test_dedupe.py

No third-party packages, no real user files are ever touched. The "deletion"
tests operate on files created by this test itself under tempfile.mkdtemp().
"""
import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
PY = sys.executable

A = b"AAAA" * 1000
B = b"BBBB" * 1000
C = b"CCCC" * 1000


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run(script, *args, expect=0):
    r = subprocess.run([PY, os.path.join(SCRIPTS, script)] + [str(a) for a in args],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if expect is not None:
        assert r.returncode == expect, (
            "%s %s -> rc=%d\nstdout:\n%s\nstderr:\n%s"
            % (script, " ".join(str(a) for a in args), r.returncode,
               r.stdout, r.stderr))
    return r


def jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


class DedupeTest(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(prefix="dedupe_test_")
        self.addCleanup(self.t.cleanup)
        base = self.t.name
        self.rootA = os.path.join(base, "rootA")
        self.rootB = os.path.join(base, "rootB")
        self.work = os.path.join(base, "work")
        for d in (os.path.join(self.rootA, "a"),
                  os.path.join(self.rootB, "deep"), self.work):
            os.makedirs(d, exist_ok=True)
        self.dup1 = os.path.join(self.rootA, "a", "photo.jpg")
        self.dup2 = os.path.join(self.rootA, "a", "photo_copy.jpg")
        self.dup3 = os.path.join(self.rootB, "deep", "photo_again.jpg")
        self.uniq1 = os.path.join(self.rootA, "a", "unique.jpg")
        self.uniq2 = os.path.join(self.rootB, "onlyB.jpg")
        for p, data in ((self.dup1, A), (self.dup2, A), (self.dup3, A),
                        (self.uniq1, B), (self.uniq2, C),
                        (os.path.join(self.rootA, "empty.dat"), b"")):
            with open(p, "wb") as f:
                f.write(data)
        self.roots = self.rootA + ";" + self.rootB
        self.csv = os.path.join(self.work, "delete_list.csv")

    def build_manifest(self):
        run("scan_dupes.py", self.work, "all", "--roots", self.roots)
        run("build_delete_list.py",
            os.path.join(self.work, "duplicates_report.json"), self.work)
        return self.csv

    def test_01_scan_and_manifest_hashes(self):
        self.build_manifest()
        with open(os.path.join(self.work, "duplicates_report.json"), encoding="utf-8") as f:
            rep = json.load(f)
        groups = [g for g in rep["groups"] if len(g["paths"]) >= 2]
        self.assertTrue(groups, "should detect the 3-copy duplicate group")
        self.assertEqual(sorted(os.path.basename(p) for p in groups[0]["paths"]),
                         ["photo.jpg", "photo_again.jpg", "photo_copy.jpg"])

        with open(self.csv, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["keep"] for r in rows))

        recorded = {}
        with open(os.path.join(self.work, "manifest.sha256"), encoding="utf-8") as f:
            for line in f:
                parts = line.split()
                if len(parts) >= 2:
                    recorded[parts[-1]] = parts[0].lower()
        self.assertEqual(recorded["delete_list.csv"], sha256(self.csv))
        self.assertEqual(recorded["review_list.csv"],
                         sha256(os.path.join(self.work, "review_list.csv")))
        with open(os.path.join(self.work, "manifest.json"), encoding="utf-8") as f:
            meta = json.load(f)
        self.assertEqual(meta["delete_rows"], 2)
        self.assertEqual(meta["files"]["delete_list.csv"]["sha256"], sha256(self.csv))

    def test_02_verify_only_is_strictly_read_only(self):
        self.build_manifest()
        before = {p: os.path.getsize(p) for p in
                  (self.dup1, self.dup2, self.dup3, self.uniq1, self.uniq2)}
        r = run("cleanup_outside.py", self.csv, "--verify-only")
        self.assertIn("VERDICT               : PASS", r.stdout)
        self.assertIn("read-only, deleted nothing", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(self.work, "cleanup_progress.json")))
        for p, size in before.items():
            self.assertTrue(os.path.exists(p), p)
            self.assertEqual(os.path.getsize(p), size)
        log = jsonl(os.path.join(self.work, "delete_log.jsonl"))
        self.assertEqual(log[0]["type"], "run_start")
        self.assertEqual(log[0]["mode"], "verify-only")
        self.assertEqual(log[-1]["type"], "run_end")
        self.assertTrue(all(x["type"] != "row" or x["result"] == "verified_present"
                            for x in log if x["type"] == "row"))
        self.assertTrue(os.path.exists(os.path.join(self.work, "preflight_report.txt")))

    def test_03_dry_run_does_not_delete(self):
        self.build_manifest()
        r = run("cleanup_outside.py", self.csv, "--dry-run")
        self.assertIn("DRY-RUN", r.stdout)
        for p in (self.dup1, self.dup2, self.dup3, self.uniq1, self.uniq2):
            self.assertTrue(os.path.exists(p), p)
        rows = [x for x in jsonl(os.path.join(self.work, "delete_log.jsonl"))
                if x.get("type") == "row"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(x["result"] == "would_delete" for x in rows))
        self.assertTrue(all(x["del_head_sha256"] for x in rows))
        self.assertTrue(all(x["size"] for x in rows))

    def test_04_apply_then_two_way_verify(self):
        self.build_manifest()
        r = run("cleanup_outside.py", self.csv, "--apply", "--batch", "1")
        self.assertIn("deleted=2", r.stdout)
        kept = [x for x in (self.dup1, self.dup2, self.dup3) if os.path.exists(x)]
        self.assertEqual(len(kept), 1, "exactly one copy must survive")
        self.assertTrue(os.path.exists(self.uniq1) and os.path.exists(self.uniq2))
        rows = [x for x in jsonl(os.path.join(self.work, "delete_log.jsonl"))
                if x.get("type") == "row"]
        self.assertEqual(sum(1 for x in rows if x["result"] == "deleted"), 2)
        self.assertTrue(os.path.exists(os.path.join(self.work, "cleanup_progress.json")))

        r = run("verify_cleanup.py", self.csv,
                "--config", os.path.join(self.work, "scan_config.json"),
                "--baseline", os.path.join(self.work, "files.jsonl"))
        self.assertIn("VERDICT: PASS", r.stdout)

        r = run("cleanup_outside.py", self.csv, "--verify-only")
        self.assertIn("del already absent    : 2", r.stdout)

    def test_05_tampered_manifest_is_refused(self):
        self.build_manifest()
        with open(self.csv, "a", encoding="utf-8-sig") as f:
            f.write(self.uniq1 + "," + self.uniq1 + "\n")
        r = run("cleanup_outside.py", self.csv, "--dry-run", expect=2)
        self.assertIn("REFUSED", r.stdout)
        r = run("cleanup_outside.py", self.csv, "--dry-run",
                "--skip-manifest-check")
        self.assertIn("WARNING", r.stdout)
        for p in (self.dup1, self.dup2, self.dup3):
            self.assertTrue(os.path.exists(p))

    def test_06_missing_keep_is_skipped(self):
        """A row whose kept copy vanished must never be deleted."""
        csv_path = os.path.join(self.work, "delete_list.csv")
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["del", "keep"])
            w.writerow([self.dup2, os.path.join(self.work, "gone.jpg")])
        r = run("cleanup_outside.py", csv_path, "--verify-only", expect=1)
        self.assertIn("VERDICT               : FAIL", r.stdout)
        r = run("cleanup_outside.py", csv_path, "--apply", "--skip-manifest-check")
        self.assertIn("no_keep=1", r.stdout)
        self.assertTrue(os.path.exists(self.dup2), "must skip when keep is missing")
        rows = [x for x in jsonl(os.path.join(self.work, "delete_log.jsonl"))
                if x.get("type") == "row"]
        self.assertIn("skipped_no_keep", [x["result"] for x in rows])

    def test_07_restore_plan_from_log(self):
        self.build_manifest()
        run("cleanup_outside.py", self.csv, "--apply")
        out = os.path.join(self.work, "my_plan.csv")
        r = run("cleanup_outside.py", "--restore-plan",
                os.path.join(self.work, "delete_log.jsonl"), "--out", out)
        self.assertIn("restore plan: 2 deleted rows", r.stdout)
        with open(out, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(x["restore_hint"] for x in rows))
        self.assertTrue(all(x["del_head_sha256"] for x in rows))

    def test_08_rollback_record_on_failed_delete(self):
        """A batch with one success and one failure must produce recovery notes."""
        blocker = os.path.join(self.work, "blocker_dir")
        os.makedirs(blocker, exist_ok=True)
        csv_path = os.path.join(self.work, "delete_list.csv")
        with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["del", "keep"])
            w.writerow([self.dup2, self.dup1])
            w.writerow([blocker, self.uniq1])
        r = run("cleanup_outside.py", csv_path, "--apply", "--batch", "2",
                "--skip-manifest-check")
        self.assertIn("failed=1", r.stdout)
        self.assertIn("deleted=1", r.stdout)
        self.assertFalse(os.path.exists(self.dup2))
        self.assertTrue(os.path.isdir(blocker), "failed item must NOT be deleted")
        rb = jsonl(os.path.join(self.work, "rollback.jsonl"))
        types = [x["type"] for x in rb]
        self.assertIn("deleted_in_failed_batch", types)
        self.assertIn("failed_delete", types)
        self.assertTrue(any("restore" in x["restore_hint"].lower()
                            for x in rb if x["type"] == "deleted_in_failed_batch"))
        self.assertTrue(any(x.get("reason") for x in rb
                            if x["type"] == "failed_delete"))
        self.assertTrue(os.path.exists(os.path.join(self.work, "rollback_report.txt")))
        with open(os.path.join(self.work, "rollback_report.txt"), encoding="utf-8") as f:
            self.assertIn("NO automatic rollback", f.read())

    @unittest.skipUnless(os.name == "nt", "drive-letter policy is Windows-only")
    def test_09_cross_drive_prefer_root(self):
        rep = os.path.join(self.work, "report.json")
        with open(rep, "w", encoding="utf-8") as f:
            json.dump({"groups": [{
                "size": 100, "copies": 2, "wasted_bytes": 100,
                "paths": ["X:\\data\\a.jpg", "Y:\\backup\\a.jpg"],
                "mtimes": [1, 2]}]}, f)
        run("build_delete_list.py", rep, self.work, "--prefer-root", "X:\\")
        with open(self.csv, encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(rows[0]["keep"], "X:\\data\\a.jpg")
        self.assertEqual(rows[0]["del"], "Y:\\backup\\a.jpg")


if __name__ == "__main__":
    unittest.main(verbosity=2)

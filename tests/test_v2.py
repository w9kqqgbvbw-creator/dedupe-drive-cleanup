# -*- coding: utf-8 -*-
"""v2.0.0 unit + end-to-end tests on temporary directories (no real disks touched).

Run:
    python -m unittest discover -s tests -p "test_v2.py" -v
or (with PYTHONPATH=src):
    python -m dedupe_cleanup selftest   # not a command; use unittest as above
"""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))

from dedupe_cleanup import cli  # noqa: E402
from dedupe_cleanup.core import artifacts, schema  # noqa: E402
from dedupe_cleanup.core.config import EXIT  # noqa: E402


def call(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = cli.main([str(a) for a in argv])
    text = out.getvalue().strip()
    try:
        obj = json.loads(text)
    except ValueError:
        obj = {}
    return rc, obj, err.getvalue()


class Fixture(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="dedupe-v2-")
        self.src = os.path.join(self.t, "src")
        self.wd = os.path.join(self.t, "wd")
        self.q = os.path.join(self.t, "q")
        for d in (os.path.join(self.src, "a"), os.path.join(self.src, "b"),
                  self.wd, self.q):
            os.makedirs(d, exist_ok=True)
        self.write("a/one.jpg", b"SAME-CONTENT-1234567890")
        self.write("b/two.jpg", b"SAME-CONTENT-1234567890")
        self.write("a/uniq.jpg", b"UNIQUE-AAAA")

    def tearDown(self):
        shutil.rmtree(self.t, ignore_errors=True)

    def write(self, rel, data):
        p = os.path.join(self.src, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return p

    def pipeline(self, extra_build=()):
        self.assertEqual(call("scan", "--workdir", self.wd,
                              "--roots", self.src, "--json")[0], EXIT["OK"])
        self.assertEqual(call("analyze", "--workdir", self.wd, "--json")[0],
                         EXIT["OK"])
        self.assertEqual(call("build-list", "--workdir", self.wd, *extra_build,
                              "--json")[0], EXIT["OK"])


class TestV2(Fixture):
    def test_01_version_and_cli(self):
        rc, _, _ = call("scan", "--workdir", self.wd, "--json")
        # missing roots is a usage error, proving argparse wiring works
        self.assertEqual(rc, EXIT["USAGE_ERROR"])
        sys.path.insert(0, os.path.join(ROOT, "src"))
        from dedupe_cleanup import __version__
        self.assertEqual(__version__, "2.0.0")

    def test_02_full_pipeline(self):
        self.pipeline()
        rc, r, _ = call("dry-run", "--workdir", self.wd, "--json")
        self.assertEqual(rc, EXIT["OK"])
        self.assertEqual(r["counts"]["total"], 1)
        rc, r, _ = call("quarantine", "--workdir", self.wd,
                        "--quarantine-dir", self.q, "--json")
        self.assertEqual(r["status"], "dry-run")
        self.assertTrue(os.path.isfile(os.path.join(self.src, "b", "two.jpg")))
        rc, r, _ = call("quarantine", "--workdir", self.wd,
                        "--quarantine-dir", self.q, "--apply", "--json")
        self.assertEqual(rc, EXIT["OK"])
        self.assertEqual(r["counts"]["moved"], 1)
        self.assertFalse(os.path.isfile(os.path.join(self.src, "b", "two.jpg")))
        self.assertTrue(os.path.isfile(os.path.join(self.src, "a", "one.jpg")))
        rc, r, _ = call("verify", "--workdir", self.wd, "--json")
        self.assertEqual(rc, EXIT["OK"])
        self.assertEqual(r["counts"]["unexpected_moves"], 0)
        self.assertEqual(r["counts"]["still_present"], 0)
        self.assertEqual(r["counts"]["keeps_missing"], 0)
        self.assertEqual(call("report", "--workdir", self.wd, "--json")[0],
                         EXIT["OK"])
        self.assertTrue(os.path.isfile(os.path.join(self.wd, "report.md")))

    def test_03_manifest_tamper_refused(self):
        self.pipeline()
        p = os.path.join(self.wd, "delete_list.jsonl")
        with open(p, "a", encoding="utf-8") as f:
            f.write('{"path": "C:\\\\injected\\\\evil.jpg"}\n')
        rc, r, _ = call("dry-run", "--workdir", self.wd, "--json")
        self.assertEqual(rc, EXIT["ARTIFACT_INVALID"])
        self.assertIn("checksum mismatch", r["message"])
        rc, r, _ = call("dry-run", "--workdir", self.wd,
                        "--skip-manifest-check", "--json")
        self.assertIn(rc, (EXIT["OK"], EXIT["PARTIAL_FAILURE"]))

    def test_04_safety_defaults(self):
        self.pipeline()
        rc, r, _ = call("quarantine", "--workdir", self.wd,
                        "--quarantine-dir", os.path.join(self.src, "q2"),
                        "--apply", "--json")
        self.assertEqual(rc, EXIT["USAGE_ERROR"])
        self.assertIn("outside scan root", r["message"])
        rc, r, _ = call("quarantine", "--workdir", self.wd,
                        "--quarantine-dir", os.path.join(self.wd, "q2"),
                        "--apply", "--json")
        self.assertEqual(rc, EXIT["USAGE_ERROR"])
        self.assertEqual(call("purge", "--workdir", self.wd,
                              "--quarantine-dir", self.q, "--json")[0],
                         EXIT["CONFIRMATION_REQUIRED"])
        self.assertTrue(os.path.isfile(os.path.join(self.src, "b", "two.jpg")))

    def test_05_idempotent_rerun(self):
        self.pipeline()
        call("quarantine", "--workdir", self.wd, "--quarantine-dir", self.q,
             "--apply", "--json")
        rc, r, _ = call("quarantine", "--workdir", self.wd,
                        "--quarantine-dir", self.q, "--apply", "--json")
        self.assertEqual(rc, EXIT["OK"])
        self.assertEqual(r["counts"]["pending"], 0)
        self.assertEqual(r["counts"]["moved"], 0)
        rc, r, _ = call("scan", "--workdir", self.wd, "--roots", self.src,
                        "--json")
        self.assertEqual(rc, EXIT["NOTHING_TO_DO"])
        rc, r, _ = call("analyze", "--workdir", self.wd, "--json")
        self.assertEqual(rc, EXIT["NOTHING_TO_DO"])

    def test_06_restore_then_reapply(self):
        self.pipeline()
        call("quarantine", "--workdir", self.wd, "--quarantine-dir", self.q,
             "--apply", "--json")
        rc, r, _ = call("restore", "--workdir", self.wd, "--json")
        self.assertEqual(r["counts"]["restored"], 1)
        self.assertTrue(os.path.isfile(os.path.join(self.src, "b", "two.jpg")))
        rc, r, _ = call("quarantine", "--workdir", self.wd,
                        "--quarantine-dir", self.q, "--apply", "--json")
        self.assertEqual(r["counts"]["moved"], 1)
        rc, r, _ = call("restore", "--workdir", self.wd, "--only-failed",
                        "--json")
        self.assertEqual(rc, EXIT["OK"])

    def test_07_purge_gates(self):
        self.pipeline()
        call("quarantine", "--workdir", self.wd, "--quarantine-dir", self.q,
             "--apply", "--json")
        call("verify", "--workdir", self.wd, "--json")
        rc, r, _ = call("purge", "--workdir", self.wd,
                        "--quarantine-dir", self.q, "--print-token", "--json")
        self.assertEqual(rc, EXIT["OK"])
        token = r["confirm_token"]
        rc, r, _ = call("purge", "--workdir", self.wd,
                        "--quarantine-dir", self.q,
                        "--danger-permanent-delete",
                        "--i-understand-irreversible",
                        "--confirm", "WRONG", "--json")
        self.assertEqual(rc, EXIT["CONFIRMATION_REQUIRED"])
        rc, r, _ = call("purge", "--workdir", self.wd,
                        "--quarantine-dir", self.q,
                        "--danger-permanent-delete",
                        "--i-understand-irreversible",
                        "--confirm", token, "--json")
        self.assertEqual(rc, EXIT["OK"])
        self.assertEqual(r["counts"]["purged"], 1)
        st = artifacts.read_json(os.path.join(self.wd, "purge_result.json"))
        self.assertEqual(st["status"], "complete")
        records = list(artifacts.iter_jsonl(os.path.join(self.wd, "state.jsonl")))
        moved = [x for x in records if x.get("status") == "moved"]
        self.assertTrue(moved)
        self.assertFalse(os.path.isfile(moved[0]["dst"]))

    def test_08_resume_scan(self):
        rc, r, _ = call("scan", "--workdir", self.wd, "--roots", self.src,
                        "--json")
        self.assertEqual(rc, EXIT["OK"])
        os.remove(os.path.join(self.wd, "scan.json"))
        self.write("a/new.jpg", b"ANOTHER-NEW-FILE")
        rc, r, _ = call("scan", "--workdir", self.wd, "--roots", self.src,
                        "--resume", "--json")
        self.assertEqual(rc, EXIT["OK"])
        # resuming a completed root does not duplicate its records
        self.assertEqual(r["counts"]["files"], 3)
        rc, r, _ = call("scan", "--workdir", self.wd, "--roots", self.src,
                        "--force", "--json")
        self.assertEqual(r["counts"]["files"], 4)

    def test_09_artifact_schema(self):
        self.pipeline()
        call("dry-run", "--workdir", self.wd, "--json")
        for name in ("scan.json", "duplicates.json", "delete_list.json",
                     "dry_run.json"):
            obj = artifacts.read_json(os.path.join(self.wd, name))
            ok, problems = schema.validate(obj)
            self.assertTrue(ok, "%s: %s" % (name, problems))
            self.assertEqual(obj["schema_version"], "2.0")
            self.assertEqual(obj["tool_version"], "2.0.0")
        rc, r, _ = call("verify", "--workdir", self.wd, "--jsonl")
        self.assertEqual(rc, EXIT["OK"])

    def test_10_build_list_policies(self):
        self.write("a/three.jpg", b"SAME-CONTENT-1234567890")
        self.assertEqual(call("scan", "--workdir", self.wd,
                              "--roots", self.src, "--json")[0], EXIT["OK"])
        self.assertEqual(call("analyze", "--workdir", self.wd, "--json")[0],
                         EXIT["OK"])
        rc, r, _ = call("build-list", "--workdir", self.wd,
                        "--keep-policy", "prefer-root",
                        "--prefer-root", os.path.join(self.src, "b"), "--json")
        self.assertEqual(rc, EXIT["OK"])
        rows = list(artifacts.iter_jsonl(os.path.join(self.wd,
                                                      "delete_list.jsonl")))
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(os.path.normcase(x["keep"]).startswith(
            os.path.normcase(os.path.join(self.src, "b"))) for x in rows))
        rc, r, _ = call("build-list", "--workdir", self.wd,
                        "--extensions", ".png", "--json")
        self.assertEqual(r["counts"]["listed"], 0)
        rc, r, _ = call("build-list", "--workdir", self.wd,
                        "--min-size", 999999, "--json")
        self.assertEqual(r["counts"]["listed"], 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)

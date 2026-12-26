# -*- coding: utf-8 -*-
"""`quarantine` — MOVE (never delete) listed files into an explicit quarantine dir.

Safe default: without --apply this is another read-only preview.
Resumable: state.jsonl records every outcome; reruns skip completed entries.
"""
import os
import shutil
import time

from ..core import artifacts, config, hashing, output, paths, safety, schema, state
from ..core.config import EXIT
from ._common import CommandError, load_delete_list, load_scope


def _move(src, dst):
    """Same-volume rename, or copy+verify+remove across volumes. Never overwrites."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        raise RuntimeError("target already exists: %s" % dst)
    if paths.drive_letter(src) == paths.drive_letter(dst):
        os.rename(src, dst)
    else:
        shutil.copy2(src, dst)
        if os.path.getsize(dst) != os.path.getsize(src):
            os.remove(dst)
            raise RuntimeError("copy size mismatch")
        os.remove(src)
    return dst


def run(args):
    wd = artifacts.ensure_workdir(args.workdir)
    ok, msg = artifacts.verify_manifest(wd)
    if not args.skip_manifest_check and not ok:
        raise CommandError("refusing to continue: %s" % msg,
                           EXIT["ARTIFACT_INVALID"])
    rows = load_delete_list(wd)
    roots = load_scope(wd)
    qdir = safety.check_quarantine_dir(args.quarantine_dir, wd, roots)
    pending = state.pending_paths(wd, rows)
    if args.limit and args.limit > 0:
        pending = pending[:args.limit]

    counts = {"listed": len(rows), "pending": len(pending), "moved": 0,
              "skipped": 0, "failed": 0}
    if not args.apply:
        env = schema.envelope("quarantine_preview",
                              scope={"roots": roots, "quarantine_dir": qdir},
                              status="dry-run", counts=counts,
                              checksum=artifacts.checksum_block(wd))
        artifacts.write_json(os.path.join(wd, "quarantine_preview.json"), env)
        return output.result(
            "quarantine", wd, status="dry-run", counts=counts,
            message="preview only; pass --apply to move files (no deletion)",
            artifacts=["quarantine_preview.json"],
            next_step="quarantine --apply", exit_code=EXIT["OK"],
            quarantine_dir=qdir)

    os.makedirs(qdir, exist_ok=True)
    records, rollbacks = [], []
    for r in pending:
        src = r["path"]
        dst = paths.quarantine_target(qdir, src)
        rec = {"src": src, "dst": dst, "size": r.get("size"),
               "hash": r.get("hash"), "group_id": r.get("group_id"),
               "quarantine_dir": qdir, "ts": schema.now_iso()}
        err = safety.validate_source(
            src, roots=roots or None, expected_size=r.get("size"),
            expected_hash=r.get("hash") if args.rehash else None,
            hash_func=hashing.full_hash if args.rehash else None)
        if err:
            rec.update(status="skipped", reason=err)
            counts["skipped"] += 1
        else:
            try:
                _move(src, dst)
                rec.update(status="moved", reason="quarantined")
                counts["moved"] += 1
                if counts["moved"] % 500 == 0:
                    output.log("moved %d ..." % counts["moved"])
            except Exception as e:
                rec.update(status="failed", reason=str(e))
                counts["failed"] += 1
                rollbacks.append({"src": src, "dst": dst, "status": "failed",
                                  "reason": str(e), "action": "no-op-or-cleanup"})
                if os.path.isfile(dst) and not os.path.isfile(src):
                    # copy succeeded but verification/remove failed: undo safely
                    try:
                        _move(dst, src)
                        rollbacks[-1]["action"] = "restored-after-failure"
                    except Exception as e2:
                        rollbacks[-1]["action"] = "restore-failed: %s" % e2
        records.append(rec)
    if records:
        state.append(wd, records)
    if rollbacks:
        state.append_rollback(wd, rollbacks)

    status = "complete" if not counts["failed"] else "partial"
    env = schema.envelope("quarantine",
                          scope={"roots": roots, "quarantine_dir": qdir},
                          status=status, counts=counts,
                          checksum=artifacts.checksum_block(wd))
    artifacts.write_json(os.path.join(wd, "quarantine_result.json"), env)
    return output.result(
        "quarantine", wd, status=status, counts=counts,
        message="moved %d files to %s (no deletion)" % (counts["moved"], qdir),
        artifacts=[config.ART["state"], config.ART["delete_log"],
                   "quarantine_result.json"],
        next_step="verify", exit_code=(EXIT["PARTIAL_FAILURE"] if counts["failed"]
                                      else EXIT["OK"]),
        quarantine_dir=qdir)

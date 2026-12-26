# -*- coding: utf-8 -*-
"""`restore` — universal, platform-independent rollback from state.jsonl."""
import os

from ..core import artifacts, config, output, schema, state
from ..core.config import EXIT
from ._common import CommandError
from .quarantine import _move


def run(args):
    wd = artifacts.ensure_workdir(args.workdir)
    st = state.load(wd)
    if not st:
        raise CommandError("no state.jsonl found; nothing to restore",
                           EXIT["ARTIFACT_INVALID"])

    if args.only_failed:
        failed = [r for r in st.values() if r.get("status") == "failed"]
        rep = schema.envelope("restore_failed_report", status="ok",
                              counts={"failed": len(failed)},
                              checksum={"algo": "sha256", "target": None,
                                        "value": None},
                              records=failed)
        artifacts.write_json(os.path.join(wd, "restore_failed_report.json"), rep)
        return output.result(
            "restore", wd, status="ok", counts={"failed": len(failed)},
            message="failed entries listed in rollback.jsonl (no file was moved)",
            artifacts=[config.ART["rollback"], "restore_failed_report.json"],
            exit_code=EXIT["OK"])

    movable = [r for r in st.values() if r.get("status") == "moved"]
    if args.limit and args.limit > 0:
        movable = movable[:args.limit]
    counts = {"candidates": len(movable), "restored": 0, "skipped": 0,
              "failed": 0}
    records = []
    for r in movable:
        src, dst = r.get("src"), r.get("dst")
        rec = {"src": src, "dst": dst, "ts": schema.now_iso()}
        if not dst or not os.path.isfile(dst):
            rec.update(status="skipped", reason="quarantined file missing")
            counts["skipped"] += 1
        elif os.path.exists(src):
            rec.update(status="skipped", reason="source path occupied")
            counts["skipped"] += 1
        else:
            try:
                _move(dst, src)
                rec.update(status="restored", reason="restored-from-quarantine")
                counts["restored"] += 1
            except Exception as e:
                rec.update(status="failed", reason=str(e))
                counts["failed"] += 1
                state.append_rollback(wd, [{"src": src, "dst": dst,
                                            "status": "failed",
                                            "reason": str(e),
                                            "action": "restore-failed"}])
        records.append(rec)
    if records:
        state.append(wd, records)
    rep = schema.envelope("restore", status="complete" if not counts["failed"]
                          else "partial", counts=counts,
                          checksum={"algo": "sha256", "target": None,
                                    "value": None})
    artifacts.write_json(os.path.join(wd, "restore_result.json"), rep)
    return output.result(
        "restore", wd, status=rep["status"], counts=counts,
        message="restored %d files from quarantine" % counts["restored"],
        artifacts=[config.ART["state"], "restore_result.json"],
        next_step="verify",
        exit_code=(EXIT["PARTIAL_FAILURE"] if counts["failed"] else EXIT["OK"]))

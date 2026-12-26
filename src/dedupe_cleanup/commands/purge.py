# -*- coding: utf-8 -*-
"""`purge` — PERMANENT deletion of already-quarantined files.

Requires all of:
    --danger-permanent-delete
    --i-understand-irreversible
    --confirm <token>   (token from `purge --print-token`)
plus a clean `verify` by default. Never touches a source path directly.
"""
import os

from ..core import artifacts, config, output, safety, schema, state
from ..core.config import EXIT
from ._common import CommandError


def run(args):
    wd = artifacts.ensure_workdir(args.workdir)
    if args.print_token:
        token = safety.confirm_token(wd, args.quarantine_dir)
        return output.result(
            "purge", wd, status="ok", counts={"token": token},
            message="confirmation token for this workdir + quarantine dir",
            exit_code=EXIT["OK"], confirm_token=token,
            quarantine_dir=args.quarantine_dir)

    safety.require_purge(args, wd)
    if not args.skip_verify_check:
        p = artifacts.art(wd, "verify")
        if not os.path.isfile(p):
            raise CommandError("run `verify` before purge (or --skip-verify-check)",
                               EXIT["ARTIFACT_INVALID"])
        v = artifacts.read_json(p)
        c = v.get("counts", {})
        if v.get("status") != "ok" or c.get("unexpected_moves") or \
                c.get("still_present") or c.get("keeps_missing"):
            raise CommandError("verify is not clean; refusing to purge",
                               EXIT["STATE_DRIFT"])

    st = state.load(wd)
    victims = [r for r in st.values()
               if r.get("status") == "moved" and r.get("dst")
               and os.path.isfile(r["dst"])]
    if args.limit and args.limit > 0:
        victims = victims[:args.limit]
    counts = {"candidates": len(victims), "purged": 0, "failed": 0,
              "skipped": 0}
    records = []
    for r in victims:
        dst = r["dst"]
        rec = {"src": r.get("src"), "dst": dst, "ts": schema.now_iso()}
        try:
            os.remove(dst)
            rec.update(status="purged", reason="permanent-delete-confirmed")
            counts["purged"] += 1
        except Exception as e:
            rec.update(status="failed", reason=str(e))
            counts["failed"] += 1
        records.append(rec)
    if records:
        state.append(wd, records)
    env = schema.envelope("purge", status="complete" if not counts["failed"]
                          else "partial", counts=counts,
                          checksum=artifacts.checksum_block(wd),
                          confirm_token=safety.confirm_token(
                              wd, args.quarantine_dir))
    artifacts.write_json(os.path.join(wd, "purge_result.json"), env)
    return output.result(
        "purge", wd, status=env["status"], counts=counts,
        message="permanently deleted %d quarantined files" % counts["purged"],
        artifacts=[config.ART["state"], config.ART["delete_log"],
                   "purge_result.json"],
        next_step="report",
        exit_code=(EXIT["PARTIAL_FAILURE"] if counts["failed"] else EXIT["OK"]))

# -*- coding: utf-8 -*-
"""`dry-run` — verify the delete list is still valid, touching nothing."""
from ..core import artifacts, config, hashing, output, safety, schema
from ..core.config import EXIT
from ._common import CommandError, load_delete_list, load_scope


def run(args):
    wd = artifacts.ensure_workdir(args.workdir)
    ok, msg = artifacts.verify_manifest(wd)
    if not args.skip_manifest_check and not ok:
        raise CommandError("refusing to continue: %s" % msg,
                           EXIT["ARTIFACT_INVALID"])
    rows = load_delete_list(wd)
    roots = load_scope(wd)
    problems = []
    counts = {"total": len(rows), "ok": 0, "problems": 0}
    for r in rows:
        err = safety.validate_source(
            r["path"], roots=roots or None,
            expected_size=r.get("size"),
            expected_hash=r.get("hash") if args.rehash else None,
            hash_func=hashing.full_hash if args.rehash else None)
        if err:
            counts["problems"] += 1
            if len(problems) < 1000:
                problems.append({"path": r["path"], "error": err})
        else:
            counts["ok"] += 1
    env = schema.envelope(
        "dry_run", scope={"roots": roots},
        status="dry-run" if not problems else "partial", counts=counts,
        checksum=artifacts.checksum_block(wd),
        manifest_check=("skipped" if args.skip_manifest_check else msg),
        rehash=bool(args.rehash), problems=problems)
    artifacts.write_json(artifacts.art(wd, "dry_run"), env)
    return output.result(
        "dry-run", wd, status="dry-run", counts=counts,
        message="%s; %d/%d entries still valid, nothing was modified"
                % (msg, counts["ok"], counts["total"]),
        artifacts=[config.ART["dry_run"]],
        next_step="quarantine --apply",
        exit_code=EXIT["OK"] if not problems else EXIT["PARTIAL_FAILURE"],
        problems=problems[:20])

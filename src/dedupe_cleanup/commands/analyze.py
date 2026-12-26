# -*- coding: utf-8 -*-
"""`analyze` — three-stage duplicate detection over the scan artifact."""
import os

from ..core import artifacts, config, hashing, output, schema
from ..core.config import EXIT
from ._common import CommandError, checksum_field, load_envelope


def run(args):
    wd = artifacts.ensure_workdir(args.workdir)
    dup_path = artifacts.art(wd, "duplicates")
    if os.path.isfile(dup_path) and not args.force:
        prev = load_envelope(wd, "duplicates")
        if prev.get("status") == "complete":
            return output.result(
                "analyze", wd, status="ok", counts=prev.get("counts", {}),
                message="analysis already complete; use --force to rerun",
                artifacts=[config.ART["duplicates"], config.ART["groups"]],
                next_step="build-list", exit_code=EXIT["NOTHING_TO_DO"])

    scan = load_envelope(wd, "scan")
    records = [r for r in artifacts.iter_jsonl(require_files(wd))
               if isinstance(r.get("size"), int) and r.get("path")]
    groups, stats = hashing.find_duplicates(records, workers=args.workers)
    stats["hash_errors"] = stats.get("hash_errors", 0)

    artifacts.write_jsonl(artifacts.art(wd, "groups"),
                          [schema.record(**g) for g in groups])
    env = schema.envelope("analyze", scope=scan.get("scope", {}),
                          status="complete", counts=stats,
                          checksum=checksum_field(wd, config.ART["groups"]),
                          groups=groups)
    artifacts.write_json(dup_path, env)
    return output.result(
        "analyze", wd, status="complete", counts=stats,
        message="%d duplicate groups, %d redundant copies, %.3f GiB reclaimable"
                % (stats["duplicate_groups"], stats["redundant_copies"],
                   stats["wasted_bytes"] / 2**30),
        artifacts=[config.ART["duplicates"], config.ART["groups"]],
        next_step="build-list", exit_code=EXIT["OK"])


def require_files(wd):
    from ._common import require
    return require(wd, "files", "run `scan` first")

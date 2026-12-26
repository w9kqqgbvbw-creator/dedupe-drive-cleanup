# -*- coding: utf-8 -*-
"""`scan` — read-only metadata scan, resumable and idempotent."""
import json
import os
import stat
import time

from ..core import artifacts, config, output, paths, schema
from ..core.config import EXIT
from ._common import CommandError, checksum_field

PROGRESS = "scan_progress.jsonl"


def _walk(root, out, errs, skip_dirs):
    n = size_total = 0
    def on_error(e):
        errs.append(root + ": " + str(e))
    for dirpath, dirnames, filenames in os.walk(root, topdown=True,
                                                onerror=on_error):
        dirnames[:] = [d for d in dirnames
                       if d not in skip_dirs
                       and not paths.is_reparse(os.path.join(dirpath, d))]
        for name in filenames:
            p = os.path.join(dirpath, name)
            try:
                st = os.stat(p)
                if not stat.S_ISREG(st.st_mode) or paths.is_reparse(p):
                    continue
                out.write(json.dumps(schema.record(path=p, size=st.st_size,
                                                  mtime=st.st_mtime),
                                    ensure_ascii=False, sort_keys=True) + "\n")
                n += 1
                size_total += st.st_size
            except Exception as e:
                errs.append("%s: %s" % (p, e))
    return n, size_total


def run(args):
    wd = artifacts.ensure_workdir(args.workdir)
    scan_path = artifacts.art(wd, "scan")
    files_path = artifacts.art(wd, "files")
    progress_path = os.path.join(wd, PROGRESS)

    # Idempotency: a completed scan is never silently repeated.
    if os.path.isfile(scan_path) and not args.force and not args.resume:
        try:
            prev = artifacts.read_json(scan_path)
            if prev.get("status") == "complete":
                return output.result(
                    "scan", wd, status="ok",
                    counts=prev.get("counts", {}),
                    message="scan already complete; use --force to rescan",
                    artifacts=[config.ART["scan"], config.ART["files"]],
                    next_step="analyze", exit_code=EXIT["NOTHING_TO_DO"])
        except Exception:
            pass

    roots = paths.resolve_scope(args.all_drives, args.roots, args.exclude,
                                args.include_removable)
    if not roots:
        raise CommandError("no scan roots; pass --all-drives or --roots \"X:\\;Y:\\\"",
                           EXIT["USAGE_ERROR"])
    scope = {"roots": roots, "all_drives": bool(args.all_drives),
             "exclude": paths.split_roots(args.exclude),
             "include_removable": bool(args.include_removable)}

    done_roots = {}
    if args.resume and os.path.isfile(files_path) and os.path.isfile(progress_path):
        for r in artifacts.iter_jsonl(progress_path):
            if r.get("status") == "complete":
                done_roots[paths.key(r.get("root", ""))] = r
    else:
        for p in (files_path, progress_path, artifacts.art(wd, "scan_errors")):
            if os.path.isfile(p):
                os.remove(p)

    skip = set(config.DEFAULT_SKIP_DIRS) | set(args.exclude_dir or [])
    errs, t0 = [], time.time()
    n = size_total = 0
    with open(files_path, "a" if done_roots else "w", encoding="utf-8",
              newline="\n") as out:
        for root in roots:
            if paths.key(root) in done_roots:
                r = done_roots[paths.key(root)]
                n += r.get("files", 0)
                size_total += r.get("bytes", 0)
                output.log("resume skipped root %s (already complete)" % root)
                continue
            output.log("scanning root %s ..." % root)
            if not os.path.isdir(root):
                errs.append("root not accessible: %s" % root)
                continue
            a, b = _walk(root, out, errs, skip)
            n += a
            size_total += b
            artifacts.append_jsonl(progress_path, [schema.record(
                root=root, files=a, bytes=b, status="complete")])
            output.log("root %s: %d files, %.2f GiB" % (root, a, b / 2**30))

    artifacts.write_jsonl(artifacts.art(wd, "scan_errors"),
                          [schema.record(error=e) for e in errs[:1000]])
    counts = {"roots": len(roots), "files": n,
              "bytes": size_total, "gib": round(size_total / 2**30, 3),
              "errors": len(errs), "seconds": round(time.time() - t0, 1)}
    env = schema.envelope("scan", scope=scope, status="complete",
                          counts=counts,
                          checksum=checksum_field(wd, config.ART["files"]))
    artifacts.write_json(scan_path, env)
    return output.result(
        "scan", wd, status="complete", counts=counts,
        message="read-only metadata scan finished" if not errs else
                "scan finished with %d inaccessible entries" % len(errs),
        artifacts=[config.ART["scan"], config.ART["files"],
                   config.ART["scan_errors"]],
        next_step="analyze",
        exit_code=EXIT["OK"], scope=scope)

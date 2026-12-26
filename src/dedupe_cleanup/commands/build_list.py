# -*- coding: utf-8 -*-
"""`build-list` — turn duplicate groups into a reviewable, checksummed delete list."""
import os

from ..core import artifacts, config, output, paths, schema
from ..core.config import EXIT
from ._common import load_envelope


def _extensions(text):
    if not text:
        return None
    out = set()
    for e in text.replace(";", ",").split(","):
        e = e.strip().lower()
        if e:
            out.add(e if e.startswith(".") else "." + e)
    return out or None


def _choose_keep(group, args):
    ps = group["paths"]
    if args.keep_policy == "prefer-root" and args.prefer_root:
        pref = os.path.normcase(os.path.abspath(args.prefer_root))
        for p in ps:
            if paths.under(p, pref):
                return p
    if args.keep_policy == "newest":
        return max(ps, key=lambda p: (mtime_safe(p), p))
    if args.keep_policy == "oldest":
        return min(ps, key=lambda p: (mtime_safe(p), p))
    return ps[0]  # 'first': deterministic lexical order


def mtime_safe(p):
    try:
        return os.path.getmtime(p)
    except OSError:
        return 0


def run(args):
    wd = artifacts.ensure_workdir(args.workdir)
    env = load_envelope(wd, "duplicates")
    groups = env.get("groups", [])
    scope = env.get("scope", {})
    exts = _extensions(args.extensions)

    rows, skipped = [], {"cross_drive_only": 0, "extension": 0,
                         "min_size": 0, "single_copy": 0}
    for g in groups:
        ps = g.get("paths", [])
        if len(ps) < 2:
            skipped["single_copy"] += 1
            continue
        if g["size"] < args.min_size:
            skipped["min_size"] += 1
            continue
        if exts and os.path.splitext(ps[0])[1].lower() not in exts:
            skipped["extension"] += 1
            continue
        if args.cross_drive_only and len({paths.drive_letter(p) for p in ps}) < 2:
            skipped["cross_drive_only"] += 1
            continue
        keep = _choose_keep(g, args)
        for p in ps:
            if p == keep:
                continue
            rows.append({
                "path": p,
                "size": g["size"],
                "group_id": g.get("group_id"),
                "hash": g.get("hash"),
                "keep": keep,
                "reason": "duplicate-of-kept-copy",
                "drive": paths.drive_letter(p),
            })
    rows.sort(key=lambda r: r["path"].lower())

    artifacts.write_jsonl(artifacts.art(wd, "delete_list"),
                          [schema.record(**r) for r in rows])
    digest = artifacts.write_manifest(wd)
    counts = {
        "groups_total": len(groups),
        "groups_selected": len(groups) - sum(skipped.values()),
        "listed": len(rows),
        "bytes_reclaimable": sum(r["size"] for r in rows),
        "gib_reclaimable": round(sum(r["size"] for r in rows) / 2**30, 3),
        "skipped": skipped,
    }
    meta = schema.envelope(
        "delete_list", scope=scope, status="complete", counts=counts,
        checksum={"algo": "sha256", "target": config.ART["delete_list"],
                  "value": digest, "verified": True,
                  "message": "manifest.sha256"},
        policy={"keep_policy": args.keep_policy,
                "prefer_root": args.prefer_root,
                "cross_drive_only": bool(args.cross_drive_only),
                "extensions": sorted(exts) if exts else None,
                "min_size": args.min_size})
    artifacts.write_json(artifacts.art(wd, "delete_list_meta"), meta)
    return output.result(
        "build-list", wd, status="complete", counts=counts,
        message="%d paths listed; manifest %s" % (len(rows), digest[:12]),
        artifacts=[config.ART["delete_list"], config.ART["manifest"],
                   config.ART["delete_list_meta"]],
        next_step="dry-run", exit_code=EXIT["OK"])

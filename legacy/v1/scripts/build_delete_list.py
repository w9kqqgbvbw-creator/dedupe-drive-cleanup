# -*- coding: utf-8 -*-
"""Stage 3: turn a duplicate report into a human-reviewable delete manifest.

Usage:
    python build_delete_list.py <duplicates_report.json> <WORKDIR>
           [--policy shortest|oldest] [--prefer-root "X:\\"]
           [--cross-drive-only]

Outputs (both are plain CSV, UTF-8 with BOM for Excel):
    review_list.csv   seq, group, category, size_bytes, copies, del, keep
    delete_list.csv   del, keep        <- consumed by cleanup_outside.py
    manifest.sha256   sha256sum-format hashes of both CSVs
    manifest.json     generation time, options, row/byte totals, hashes

cleanup_outside.py refuses to run if delete_list.csv no longer matches
manifest.sha256, so an edited/partially-written manifest cannot be executed.

Whole-machine options:
    --prefer-root     when a group spans drives, prefer keeping a copy under
                      this root (e.g. the main data drive) before applying
                      the chosen policy; falls back to the full group if no
                      copy lives there.
    --cross-drive-only  only emit rows for groups that span more than one
                      drive (ignore duplicates confined to a single drive).

Safety: exactly one file per duplicate group is kept. A row is only emitted
when the kept file is part of the same hash-verified group.
This script is read-only with respect to the scanned files.
"""
import csv
import hashlib
import json
import os
import sys
from datetime import datetime, timezone


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _drive(p):
    return os.path.splitdrive(os.path.abspath(p))[0].rstrip(":").upper()


def choose_keep(paths, mtimes, policy, prefer_root=None):
    pool = list(range(len(paths)))
    if prefer_root:
        wanted = _drive(prefer_root)
        pref = [i for i in pool if _drive(paths[i]) == wanted]
        if pref:
            pool = pref
    if policy == "oldest":
        i = min(pool, key=lambda k: (mtimes[k], paths[k]))
    else:  # shortest: fewest path separators, then shortest string, then lexical
        i = min(pool,
                key=lambda k: (paths[k].count(os.sep) + paths[k].count("/"),
                               len(paths[k]), paths[k]))
    return i


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    report_path, workdir = sys.argv[1], sys.argv[2]
    def opt(name):
        return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None

    policy = opt("--policy") or "shortest"
    prefer_root = opt("--prefer-root")
    cross_only = "--cross-drive-only" in sys.argv
    if policy not in ("shortest", "oldest"):
        print("unknown policy: %s" % policy)
        return 2
    os.makedirs(workdir, exist_ok=True)

    with open(report_path, encoding="utf-8") as f:
        report = json.load(f)

    review_path = os.path.join(workdir, "review_list.csv")
    delete_path = os.path.join(workdir, "delete_list.csv")
    rows = []
    for gi, g in enumerate(report["groups"], 1):
        paths = g["paths"]
        mtimes = g.get("mtimes") or [0] * len(paths)
        if len(paths) < 2:
            continue
        drives = {_drive(p) for p in paths}
        if cross_only and len(drives) < 2:
            continue
        ki = choose_keep(paths, mtimes, policy, prefer_root)
        keep = paths[ki]
        for j, p in enumerate(paths):
            if j == ki:
                continue
            rows.append({
                "seq": len(rows) + 1,
                "group": gi,
                "category": "cross-drive duplicate" if len(drives) > 1
                            else "same-drive duplicate",
                "size_bytes": g["size"],
                "copies": len(paths),
                "del": p,
                "keep": keep,
            })

    with open(review_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["seq", "group", "category", "size_bytes",
                                          "copies", "del", "keep"])
        w.writeheader()
        w.writerows(rows)
    with open(delete_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["del", "keep"])
        for r in rows:
            w.writerow([r["del"], r["keep"]])

    total = sum(r["size_bytes"] for r in rows)
    hashes = {os.path.basename(p): sha256_file(p)
              for p in (review_path, delete_path)}
    sha_path = os.path.join(workdir, "manifest.sha256")
    with open(sha_path, "w", encoding="utf-8", newline="\n") as f:
        for name in ("delete_list.csv", "review_list.csv"):
            f.write("%s  %s\n" % (hashes[name], name))
    meta = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "report": os.path.abspath(report_path),
        "report_sha256": sha256_file(report_path),
        "policy": policy,
        "prefer_root": prefer_root,
        "cross_drive_only": cross_only,
        "groups": len(report["groups"]),
        "delete_rows": len(rows),
        "reclaimable_bytes": total,
        "files": {name: {"sha256": h,
                         "bytes": os.path.getsize(os.path.join(workdir, name))}
                  for name, h in hashes.items()},
    }
    meta_path = os.path.join(workdir, "manifest.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(meta, f, ensure_ascii=False, indent=1)
    print("policy=%s prefer_root=%s cross_drive_only=%s groups=%d delete_rows=%d reclaimable=%.3f GiB"
          % (policy, prefer_root or "-", cross_only, len(report["groups"]),
             len(rows), total / 2**30), flush=True)
    print("review   -> %s" % review_path, flush=True)
    print("execute  -> %s" % delete_path, flush=True)
    print("manifest -> %s" % sha_path, flush=True)
    print("metadata -> %s" % meta_path, flush=True)
    print("NEXT: review review_list.csv, get explicit confirmation, then run "
          "cleanup_outside.py OUTSIDE the AI session.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

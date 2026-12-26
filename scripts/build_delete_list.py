# -*- coding: utf-8 -*-
"""Stage 3: turn a duplicate report into a human-reviewable delete manifest.

Usage:
    python build_delete_list.py <duplicates_report.json> <WORKDIR> [--policy shortest|oldest]

Outputs (both are plain CSV, UTF-8 with BOM for Excel):
    review_list.csv   seq, category, size_bytes, del, keep, copies
    delete_list.csv   del, keep        <- consumed by cleanup_outside.py

Safety: exactly one file per duplicate group is kept. A row is only emitted
when the kept file is part of the same hash-verified group.
This script is read-only with respect to the scanned files.
"""
import csv
import json
import os
import sys


def choose_keep(paths, mtimes, policy):
    if policy == "oldest":
        i = min(range(len(paths)), key=lambda k: mtimes[k])
    else:  # shortest: fewest path separators, then shortest string, then lexical
        i = min(range(len(paths)),
                key=lambda k: (paths[k].count(os.sep) + paths[k].count("/"),
                               len(paths[k]), paths[k]))
    return i


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    report_path, workdir = sys.argv[1], sys.argv[2]
    policy = "shortest"
    if "--policy" in sys.argv:
        policy = sys.argv[sys.argv.index("--policy") + 1]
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
        ki = choose_keep(paths, mtimes, policy)
        keep = paths[ki]
        for j, p in enumerate(paths):
            if j == ki:
                continue
            rows.append({
                "seq": len(rows) + 1,
                "group": gi,
                "category": "same-size+same-hash duplicate",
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
    print("policy=%s groups=%d delete_rows=%d reclaimable=%.3f GiB"
          % (policy, len(report["groups"]), len(rows), total / 2**30), flush=True)
    print("review  -> %s" % review_path, flush=True)
    print("execute -> %s" % delete_path, flush=True)
    print("NEXT: review review_list.csv, get explicit confirmation, then run "
          "cleanup_outside.py OUTSIDE the AI session.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

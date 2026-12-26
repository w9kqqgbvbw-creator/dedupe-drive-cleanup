# -*- coding: utf-8 -*-
"""Stage 6: two-way verification after deletion. Read-only.

Usage:
    python verify_cleanup.py <ROOT> <delete_list.csv> [--baseline files.jsonl]
                             [--out verify_report.txt]

Checks (all must be zero, except the last which is informational):
  1. rows in the manifest whose "del" still exists        -> omissions
  2. rows whose "keep" no longer exists                   -> lost kept copies
  3. files present in the baseline but gone now AND not
     listed in the manifest                               -> mis-deletes
  4. new files not present in baseline                    -> informational

Paths are normalised before comparison (case, separators, \\?\\ prefix,
surrounding whitespace). System directories are excluded from the full walk.
"""
import argparse
import csv
import json
import os

SKIP_DIRS = {"$RECYCLE.BIN", "System Volume Information"}


def norm(p):
    if p is None:
        return ""
    p = str(p).strip().strip('"')
    if p.startswith("\\\\?\\"):
        p = p[4:]
    p = p.replace("/", os.sep)
    # Windows paths are case-insensitive; normalise consistently.
    p = os.path.normpath(p)
    if os.name == "nt":
        p = p.lower()
    return p


def walk_now(root):
    out = {}
    for dirpath, dirnames, filenames in os.walk(root, topdown=True):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            p = os.path.join(dirpath, name)
            try:
                out[norm(p)] = os.path.getsize(p)
            except Exception:
                pass
    return out


def load_baseline(path):
    out = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
                out[norm(r["p"])] = r["s"]
            except Exception:
                pass
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("csv_path")
    ap.add_argument("--baseline", default=None,
                    help="files.jsonl produced by scan_dupes.py BEFORE deletion")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    with open(args.csv_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    dels = {norm(r["del"]) for r in rows if r.get("del")}
    keeps = {norm(r["keep"]) for r in rows if r.get("keep")}
    now = walk_now(args.root)
    baseline = load_baseline(args.baseline) if args.baseline else None

    still = sorted(dels & set(now))
    missing_keep = sorted(keeps - set(now))
    mis_deleted = []
    new_files = []
    if baseline is not None:
        gone = set(baseline) - set(now)
        mis_deleted = sorted(gone - dels)
        new_files = sorted(set(now) - set(baseline))

    lines = [
        "=== Two-way verification ===",
        "manifest rows             : %d" % len(rows),
        "files currently on disk   : %d" % len(now),
        "1) manifest del still there (omissions) : %d" % len(still),
        "2) keep copy missing (danger)           : %d" % len(missing_keep),
    ]
    if baseline is not None:
        lines += [
            "3) gone but NOT in manifest (mis-delete): %d" % len(mis_deleted),
            "4) newly appeared files (informational) : %d" % len(new_files),
        ]
    else:
        lines.append("3/4) skipped (no --baseline supplied)")
    lines.append("VERDICT: %s" % ("PASS" if not still and not missing_keep
                                  and not mis_deleted else "FAIL - investigate"))
    for label, items in (("OMISSION", still), ("LOST_KEEP", missing_keep),
                         ("MIS_DELETE", mis_deleted)):
        for p in items[:50]:
            lines.append("%s %s" % (label, p))
    text = "\n".join(lines) + "\n"
    print(text, flush=True)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print("report -> %s" % args.out, flush=True)
    return 0 if (not still and not missing_keep and not mis_deleted) else 1


if __name__ == "__main__":
    raise SystemExit(main())

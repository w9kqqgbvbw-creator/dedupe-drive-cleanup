# -*- coding: utf-8 -*-
"""Stage 6: two-way verification after deletion. Read-only.

Usage:
    python verify_cleanup.py <delete_list.csv> [--roots "X:\\;Y:\\"]
                             [--config scan_config.json]
                             [--baseline files.jsonl] [--out verify_report.txt]

Scope can come from --roots (explicit, ";" or "," separated) or --config
(scan_config.json written by scan_dupes.py). If neither is given, only the
manifest-based checks (1 and 2) run.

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


def walk_now(roots):
    out = {}
    for root in roots:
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
    ap.add_argument("csv_path")
    ap.add_argument("--roots", default=None, help='roots to walk, ";" or "," separated')
    ap.add_argument("--config", default=None,
                    help="scan_config.json written by scan_dupes.py (provides roots)")
    ap.add_argument("--baseline", default=None,
                    help="files.jsonl produced by scan_dupes.py BEFORE deletion")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    roots = []
    if args.config and os.path.exists(args.config):
        with open(args.config, encoding="utf-8") as f:
            roots += json.load(f).get("roots", [])
    if args.roots:
        roots += [p.strip().strip('"') for p in
                  args.roots.replace(",", ";").split(";") if p.strip()]
    if not roots and args.baseline:
        # Fall back to the drives present in the baseline listing.
        with open(args.baseline, encoding="utf-8") as f:
            seen = set()
            for line in f:
                try:
                    d = os.path.splitdrive(os.path.abspath(json.loads(line)["p"]))[0]
                    root = d + os.sep
                    if root.lower() not in seen:
                        seen.add(root.lower())
                        roots.append(root)
                except Exception:
                    pass
        print("scope inferred from baseline: %s" % " | ".join(roots), flush=True)
    roots = [r if r.endswith(os.sep) else r + os.sep for r in roots]

    with open(args.csv_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    dels = {norm(r["del"]) for r in rows if r.get("del")}
    keeps = {norm(r["keep"]) for r in rows if r.get("keep")}
    if roots:
        now = walk_now(roots)
    else:
        print("no scope given -> manifest-level checks only", flush=True)
        now = {p: 0 for p in (dels | keeps) if os.path.exists(p)}
    baseline = load_baseline(args.baseline) if (args.baseline and roots) else None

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
        "scope roots               : %d" % len(roots),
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

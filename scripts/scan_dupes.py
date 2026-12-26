# -*- coding: utf-8 -*-
"""Stage 1+2: read-only metadata scan and 3-stage duplicate detection.

Works on any number of drives / roots (whole-machine dedupe), not just one disk.

Usage:
    python scan_dupes.py <WORKDIR> [scan|analyze|all] [options]

Options:
    --all-drives            enumerate every local fixed drive automatically
    --roots "X:\\;Y:\\"     explicit list of roots, separated by ; or ,
    --exclude "C:\\;Z:\\"   roots to skip (e.g. the system drive)
    --include-removable     also include removable drives with --all-drives

At least one of --all-drives / --roots is required. Scope is recorded in
scan_config.json and reused by verify_cleanup.py via --config.

Nothing in this script modifies, moves or deletes any file under any root.

Low-resource defaults (override via environment variables):
    DEDUPE_WORKERS   concurrent hash readers (default 6)
    DEDUPE_CHUNK     full-hash chunk size in bytes (default 4 MiB)
    DEDUPE_QUICK     head-screening size in bytes (default 256 KiB)
"""
import argparse
import ctypes
import hashlib
import json
import os
import stat
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

WORKERS = int(os.environ.get("DEDUPE_WORKERS", "6"))
CHUNK = int(os.environ.get("DEDUPE_CHUNK", str(4 * 1024 * 1024)))
QUICK = int(os.environ.get("DEDUPE_QUICK", str(256 * 1024)))
HASH_BYTES = 16  # BLAKE2b-128

SKIP_DIRS = {"$RECYCLE.BIN", "System Volume Information"}
FILE_ATTRIBUTE_REPARSE_POINT = 0x400
DRIVE_REMOVABLE, DRIVE_FIXED = 2, 3

if os.name == "nt":
    _k32 = ctypes.windll.kernel32
    _GetFileAttributesW = _k32.GetFileAttributesW
    _GetFileAttributesW.argtypes = [ctypes.c_wchar_p]
    _GetFileAttributesW.restype = ctypes.c_uint32
    _GetDriveTypeW = _k32.GetDriveTypeW
    _GetDriveTypeW.argtypes = [ctypes.c_wchar_p]
    _GetDriveTypeW.restype = ctypes.c_uint
    _GetLogicalDrives = _k32.GetLogicalDrives
    _GetLogicalDrives.restype = ctypes.c_uint32


def is_reparse(path):
    """Skip symlinks / junctions / cloud-placeholder dirs to avoid cycles."""
    if os.name != "nt":
        return os.path.islink(path)
    try:
        a = _GetFileAttributesW(path)
        return a != 0xFFFFFFFF and bool(a & FILE_ATTRIBUTE_REPARSE_POINT)
    except Exception:
        return False


def path_of(workdir, name):
    return os.path.join(workdir, name)


def split_roots(text):
    if not text:
        return []
    return [p.strip().strip('"') for p in text.replace(",", ";").split(";") if p.strip()]


def norm_root(p):
    p = os.path.abspath(p.strip().strip('"'))
    # Drive roots must end with a separator so os.walk starts at the root itself.
    if os.path.splitdrive(p)[1] in ("", os.sep):
        p = p.rstrip("\\/") + os.sep
    return p


def drive_letter(p):
    return os.path.splitdrive(os.path.abspath(p))[0].rstrip(":").upper()


def all_fixed_drives(include_removable=False):
    """Enumerate local drives via Win32 (works on Win7/10/11)."""
    if os.name != "nt":
        raise RuntimeError("--all-drives requires Windows")
    mask = _GetLogicalDrives()
    wanted = {DRIVE_FIXED} | ({DRIVE_REMOVABLE} if include_removable else set())
    out = []
    for i in range(26):
        if not (mask >> i) & 1:
            continue
        root = "%c:\\" % chr(ord("A") + i)
        if _GetDriveTypeW(root) in wanted:
            out.append(root)
    return out


def resolve_scope(args):
    roots = []
    if args.all_drives:
        roots += all_fixed_drives(args.include_removable)
    roots += [norm_root(p) for p in split_roots(args.roots)]
    excluded = {drive_letter(p) for p in split_roots(args.exclude)}
    roots = [r for r in roots if drive_letter(r) not in excluded]
    # De-duplicate while preserving order.
    seen, uniq = set(), []
    for r in roots:
        k = r.lower()
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq


def scan_metadata(workdir, roots):
    listing = path_of(workdir, "files.jsonl")
    errors_path = path_of(workdir, "scan_errors.json")
    n = 0
    total = 0
    errors = []
    t0 = time.time()
    with open(listing, "w", encoding="utf-8") as out:
        def on_error(e):
            errors.append(str(e))

        for root in roots:
            print("scanning root %s ..." % root, flush=True)
            if not os.path.isdir(root):
                errors.append("root not accessible: %s" % root)
                continue
            for dirpath, dirnames, filenames in os.walk(root, topdown=True, onerror=on_error):
                dirnames[:] = [
                    d for d in dirnames
                    if d not in SKIP_DIRS and not is_reparse(os.path.join(dirpath, d))
                ]
                for name in filenames:
                    p = os.path.join(dirpath, name)
                    try:
                        st = os.stat(p)
                        if not stat.S_ISREG(st.st_mode):
                            continue
                        out.write(json.dumps({"p": p, "s": st.st_size,
                                             "m": st.st_mtime}, ensure_ascii=False) + "\n")
                        n += 1
                        total += st.st_size
                    except Exception as e:
                        errors.append("%s: %s" % (p, e))
                    if n % 20000 == 0:
                        print("scan %d files, %.1f GiB, %.0fs"
                              % (n, total / 2**30, time.time() - t0), flush=True)
    print("SCAN DONE roots=%d files=%d size=%.2f GiB errors=%d sec=%.0f"
          % (len(roots), n, total / 2**30, len(errors), time.time() - t0), flush=True)
    with open(errors_path, "w", encoding="utf-8") as f:
        json.dump(errors[:500], f, ensure_ascii=False, indent=1)
    return listing


def _digest(path, limit=None):
    h = hashlib.blake2b(digest_size=HASH_BYTES)
    with open(path, "rb") as f:
        if limit is None:
            while True:
                b = f.read(CHUNK)
                if not b:
                    break
                h.update(b)
        else:
            h.update(f.read(limit))
    return h.hexdigest()


def full_hash(path):
    return _digest(path)


def quick_hash(path):
    return _digest(path, QUICK)


def _parallel_hash(groups, func, label, step, workers):
    items = [r for g in groups for r in g]
    result = {}
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(func, r["p"]): r for r in items}
        for fut in as_completed(futures):
            r = futures[fut]
            try:
                result[id(r)] = fut.result()
            except Exception as e:
                r["err"] = str(e)
            done += 1
            if done % step == 0:
                print("%s %d/%d" % (label, done, len(items)), flush=True)
    return result


def analyze(workdir, roots=None, workers=WORKERS):
    listing = path_of(workdir, "files.jsonl")
    report_path = path_of(workdir, "duplicates_report.json")
    records = []
    with open(listing, encoding="utf-8") as f:
        for line in f:
            try:
                records.append(json.loads(line))
            except Exception:
                pass
    print("loaded %d records" % len(records), flush=True)

    # Stage 1: group by exact size. Zero-byte files are skipped.
    by_size = defaultdict(list)
    for r in records:
        if r["s"] > 0:
            by_size[r["s"]].append(r)
    candidates = [v for v in by_size.values() if len(v) > 1]
    print("candidate groups=%d files=%d bytes=%.2f GiB"
          % (len(candidates), sum(len(v) for v in candidates),
             sum(v[0]["s"] * len(v) for v in candidates) / 2**30), flush=True)

    # Stage 2: head screening avoids reading whole files on slow disks.
    qv = _parallel_hash(candidates, quick_hash, "quick hash", 5000, workers)
    quick_groups = defaultdict(list)
    for group in candidates:
        for r in group:
            v = qv.get(id(r))
            if v is not None:
                quick_groups[(r["s"], v)].append(r)
    qgroups = [v for v in quick_groups.values() if len(v) > 1]
    print("quick groups=%d files=%d" % (len(qgroups), sum(len(v) for v in qgroups)), flush=True)

    # Stage 3: full-file hash is the final verdict.
    fv = _parallel_hash(qgroups, full_hash, "full hash", 2000, workers)
    full_groups = defaultdict(list)
    for group in qgroups:
        for r in group:
            v = fv.get(id(r))
            if v is not None:
                full_groups[(r["s"], v)].append(r)

    dupes = [v for v in full_groups.values() if len(v) > 1]
    dupes.sort(key=lambda g: (g[0]["s"] * (len(g) - 1)), reverse=True)
    groups = []
    for g in dupes:
        groups.append({
            "size": g[0]["s"],
            "copies": len(g),
            "wasted_bytes": g[0]["s"] * (len(g) - 1),
            "paths": [r["p"] for r in g],
            "mtimes": [r["m"] for r in g],
        })
    wasted = sum(d["wasted_bytes"] for d in groups)
    summary = {
        "roots": roots or [],
        "total_files": len(records),
        "duplicate_groups": len(groups),
        "duplicate_files": sum(d["copies"] for d in groups),
        "redundant_copies": sum(d["copies"] - 1 for d in groups),
        "wasted_bytes": wasted,
        "wasted_gib": round(wasted / 2**30, 3),
        "hash": "blake2b-128 (head 256KiB screening + full file)",
        "groups": groups,
    }
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    print(json.dumps({k: v for k, v in summary.items() if k != "groups"},
                     ensure_ascii=False), flush=True)
    print("REPORT -> %s" % report_path, flush=True)
    return report_path


def main():
    ap = argparse.ArgumentParser(description="Read-only whole-machine duplicate scan")
    ap.add_argument("workdir")
    ap.add_argument("mode", nargs="?", default="all",
                    choices=["scan", "analyze", "all"])
    ap.add_argument("--all-drives", action="store_true",
                    help="enumerate every local fixed drive (--exclude to skip some)")
    ap.add_argument("--roots", default=None, help='explicit roots, ";" or "," separated')
    ap.add_argument("--exclude", default=None, help='roots to skip, ";" or "," separated')
    ap.add_argument("--include-removable", action="store_true")
    args = ap.parse_args()

    os.makedirs(args.workdir, exist_ok=True)
    cfg_path = path_of(args.workdir, "scan_config.json")
    if args.mode in ("scan", "all"):
        roots = resolve_scope(args)
        if not roots:
            print("No roots to scan. Use --all-drives or --roots \"X:\\;Y:\\\".")
            return 2
        for r in roots:
            if not os.path.isdir(r):
                print("WARN root not accessible: %s" % r, flush=True)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump({"roots": roots, "all_drives": args.all_drives,
                       "exclude": split_roots(args.exclude),
                       "created_at": time.strftime("%Y-%m-%d %H:%M:%S")},
                      f, ensure_ascii=False, indent=1)
        print("scope: %s" % " | ".join(roots), flush=True)
        scan_metadata(args.workdir, roots)
    else:
        roots = []
    if args.mode in ("analyze", "all"):
        if not roots and os.path.exists(cfg_path):
            try:
                with open(cfg_path, encoding="utf-8") as f:
                    roots = json.load(f).get("roots", [])
            except Exception:
                pass
        analyze(args.workdir, roots)
    return 0


if __name__ == "__main__":
    sys.exit(main())

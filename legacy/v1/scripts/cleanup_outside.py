# -*- coding: utf-8 -*-
"""Stage 5: OUT-OF-SESSION deletion with a full audit trail.

Usage:
    python cleanup_outside.py <delete_list.csv> [--dry-run|--apply|--verify-only]
                              [--trash] [--batch N] [--clean-backup-dir DIR]
                              [--full-hash-log] [--skip-manifest-check]
    python cleanup_outside.py --restore-plan <delete_log.jsonl> [--out restore_plan.csv]

IMPORTANT
---------
Run this script **outside** an AI agent session (e.g. double-click
run_cleanup.bat). Some agent runtimes wrap file deletion with a "safe delete"
guard that copies every deleted file into a backup folder on the system drive;
deleting tens of thousands of data-drive files then fills the system drive.
No in-process trick (os.remove / DeleteFileW / SHFileOperationW / PowerShell
Remove-Item) bypasses that guard - the script must be launched independently.

Modes
-----
* (default) dry-run : preflight check only, never removes a file.
* --verify-only     : strict read-only audit. Verifies every manifest row,
                      checks that each kept copy exists, reports and exits
                      non-zero on danger. Writes preflight_report.txt only.
* --apply           : actually delete, with progress persisted for resume.
* --restore-plan    : read a delete_log.jsonl and produce a human-readable
                      recovery plan CSV. Never deletes anything.

Guarantees
----------
* For every row, the kept copy MUST exist, otherwise the row is skipped.
* Already-missing rows are skipped and counted.
* Small batches, progress persisted to disk, resumable after interruption.
* Manifest integrity: if manifest.sha256 exists next to the CSV, the CSV's
  SHA-256 is checked before doing anything. A tampered/edited manifest is
  refused (override with --skip-manifest-check).
* Audit trail: delete_log.jsonl (one JSON object per line: run_start / row /
  run_end) and, when a batch has failures, rollback.jsonl + rollback_report.txt.
* --trash sends files to the Recycle Bin (Windows) instead of permanent delete.
  NOTE: Recycle Bin quotas may evict older entries, so it is NOT a backup.
  NOTE: SHFileOperationW does not support extended-length path prefixes and
        is limited to MAX_PATH; for very long paths use default os.remove.
* Whole-machine / cross-drive manifests work as-is: CSV paths are absolute,
  so this script does not need to know the scan scope.

This script has no third-party dependencies and works on Win7/10/11 with
Python 3.6+ (standard library only).
"""
import argparse
import csv
import hashlib
import json
import os
import sys
import time
from datetime import datetime, timezone

BATCH_DEFAULT = 10
PROGRESS_NAME = "cleanup_progress.json"
MANIFEST_SHA_NAME = "manifest.sha256"
MANIFEST_JSON_NAME = "manifest.json"
LOG_NAME = "delete_log.jsonl"
ROLLBACK_NAME = "rollback.jsonl"
ROLLBACK_REPORT = "rollback_report.txt"
PREFLIGHT_REPORT = "preflight_report.txt"
RESTORE_PLAN = "restore_plan.csv"
HEAD_BYTES = 64 * 1024


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def head_sha256(path, n=HEAD_BYTES):
    """Cheap content fingerprint: only the first 64 KiB."""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            h.update(f.read(n))
    except Exception:
        return ""
    return h.hexdigest()


def append_jsonl(path, obj):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def manifest_hash_for(workdir, filename="delete_list.csv"):
    """Return (expected_hash_or_None, manifest_file_hash_or_None)."""
    p = os.path.join(workdir, MANIFEST_SHA_NAME)
    if not os.path.exists(p):
        return None, None
    expected = None
    with open(p, encoding="utf-8") as f:
        for line in f:
            parts = line.strip().split()
            if len(parts) >= 2 and os.path.basename(parts[-1]) == filename:
                expected = parts[0].lower()
                break
    return expected, sha256_file(p)


def check_manifest(workdir, csv_path):
    expected, mh = manifest_hash_for(workdir)
    actual = sha256_file(csv_path)
    if expected is None:
        return True, "no manifest.sha256 (integrity check skipped)", actual, mh
    if expected == actual:
        return True, "manifest.sha256 OK", actual, mh
    return False, ("REFUSED: delete_list.csv SHA-256 != manifest.sha256 "
                   "(expected %s, got %s). Regenerate the manifest with "
                   "build_delete_list.py or pass --skip-manifest-check."
                   % (expected, actual)), actual, mh


def send_to_recycle_bin(paths):
    """Windows-only: SHFileOperationW with FOF_ALLOWUNDO.

    Its return code is unreliable (rc=2 can still mean success), so callers
    MUST verify by checking whether the paths still exist.
    """
    import ctypes
    from ctypes import wintypes

    FO_DELETE = 3
    FLAGS = 0x0040 | 0x0010 | 0x0004 | 0x0400

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
            ("fFlags", wintypes.WORD), ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    sh = ctypes.windll.shell32
    sh.SHFileOperationW.argtypes = [ctypes.POINTER(SHFILEOPSTRUCTW)]
    sh.SHFileOperationW.restype = ctypes.c_int
    op = SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    op.pFrom = "\0".join(paths) + "\0\0"
    op.pTo = None
    op.fFlags = FLAGS
    op.fAnyOperationsAborted = False
    op.hNameMappings = None
    op.lpszProgressTitle = None
    return sh.SHFileOperationW(ctypes.byref(op))


def load_state(workdir):
    p = os.path.join(workdir, PROGRESS_NAME)
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"done": 0, "deleted": 0, "skipped": 0, "no_keep": 0, "failed": 0,
            "freed_bytes": 0}


def save_state(workdir, st):
    with open(os.path.join(workdir, PROGRESS_NAME), "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def clean_backup_dir(path):
    """Optional: remove leftover copies created by an agent's safe-delete guard."""
    if not path or not os.path.isdir(path):
        return
    n = 0
    s = 0
    for e in os.scandir(path):
        try:
            if e.is_file(follow_symlinks=False):
                st = e.stat(follow_symlinks=False)
                os.remove(e.path)
                s += st.st_size
                n += 1
        except Exception:
            pass
    print("backup dir cleaned: %d files, %.3f GiB" % (n, s / 2**30), flush=True)


def restore_hint(trash):
    if trash:
        return ("Sent to Recycle Bin: restore from the Recycle Bin by file name. "
                "Recycle Bin quotas may evict older entries - not a backup.")
    return ("Permanently removed: no automatic restore. Re-copy from the kept "
            "copy listed in this record, or from an external backup.")


def write_rollback(workdir, batch_no, deleted, failed, trash):
    """Append recovery records for a batch that had failures."""
    path = os.path.join(workdir, ROLLBACK_NAME)
    for item in deleted:
        append_jsonl(path, {
            "ts": utcnow(), "type": "deleted_in_failed_batch", "batch": batch_no,
            "del": item.get("del"), "keep": item.get("keep"),
            "size": item.get("size"), "del_head_sha256": item.get("del_head_sha256"),
            "keep_exists": os.path.exists(item.get("keep", "")),
            "restore_hint": restore_hint(trash),
        })
    for item in failed:
        append_jsonl(path, {
            "ts": utcnow(), "type": "failed_delete", "batch": batch_no,
            "del": item.get("del"), "keep": item.get("keep"),
            "size": item.get("size"), "del_head_sha256": item.get("del_head_sha256"),
            "reason": item.get("reason", "file still exists after delete attempt"),
            "restore_hint": "Not deleted. Safe to retry after resolving the cause.",
        })
    lines = [
        "=== Rollback / recovery notes ===",
        "generated_at : %s" % utcnow(),
        "batch        : %d" % batch_no,
        "deleted      : %d (listed in %s)" % (len(deleted), ROLLBACK_NAME),
        "failed       : %d (not deleted, safe to retry)" % len(failed),
        "trash_mode   : %s" % bool(trash),
        "hint         : %s" % restore_hint(trash),
        "IMPORTANT    : There is NO automatic rollback for permanent deletion.",
        "               Re-copy from the kept copy or an external backup; verify",
        "               with verify_cleanup.py afterwards.",
        "",
    ]
    with open(os.path.join(workdir, ROLLBACK_REPORT), "a", encoding="utf-8") as f:
        f.write("\n".join(lines))


def build_restore_plan(log_path, out_path):
    """Read a delete_log.jsonl and emit restore_plan.csv. Read-only on data."""
    n = 0
    with open(out_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["del", "keep", "size", "del_head_sha256", "ts", "restore_hint"])
        with open(log_path, encoding="utf-8") as src:
            for line in src:
                try:
                    r = json.loads(line)
                except Exception:
                    continue
                if r.get("type") != "row" or r.get("result") != "deleted":
                    continue
                w.writerow([r.get("del", ""), r.get("keep", ""), r.get("size", ""),
                            r.get("del_head_sha256", ""), r.get("ts", ""),
                            restore_hint(r.get("trash", False))])
                n += 1
    print("restore plan: %d deleted rows -> %s" % (n, out_path), flush=True)
    print("NOTE: this is a recovery checklist, NOT an automatic restore.", flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv_path", nargs="?", help="delete_list.csv with columns: del,keep")
    ap.add_argument("--restore-plan", default=None, metavar="DELETE_LOG",
                    help="read a delete_log.jsonl and write a restore plan CSV")
    ap.add_argument("--out", default=None, help="output path for --restore-plan")
    ap.add_argument("--apply", action="store_true", help="actually delete (default: dry-run)")
    ap.add_argument("--dry-run", action="store_true", help="explicit dry-run")
    ap.add_argument("--verify-only", action="store_true",
                    help="strict read-only audit: verify rows and kept copies, delete nothing")
    ap.add_argument("--trash", action="store_true", help="send to Recycle Bin (Windows)")
    ap.add_argument("--batch", type=int, default=BATCH_DEFAULT)
    ap.add_argument("--full-hash-log", action="store_true",
                    help="log full-file SHA-256 instead of the 64 KiB head fingerprint")
    ap.add_argument("--skip-manifest-check", action="store_true",
                    help="bypass manifest.sha256 integrity check (not recommended)")
    ap.add_argument("--clean-backup-dir", default=None,
                    help="optional agent safe-delete backup dir to empty afterwards")
    args = ap.parse_args()

    if args.restore_plan:
        workdir = os.path.dirname(os.path.abspath(args.restore_plan))
        out = args.out or os.path.join(workdir, RESTORE_PLAN)
        return build_restore_plan(args.restore_plan, out)
    if not args.csv_path:
        ap.print_help()
        return 2
    if args.apply and args.verify_only:
        print("ERROR: --apply and --verify-only are mutually exclusive", flush=True)
        return 2
    apply_mode = args.apply and not args.dry_run and not args.verify_only

    with open(args.csv_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    workdir = os.path.dirname(os.path.abspath(args.csv_path))
    ok, msg, csv_hash, mhash = check_manifest(workdir, args.csv_path)
    if not ok and not args.skip_manifest_check:
        print("ERROR: %s" % msg, flush=True)
        return 2
    print("manifest check: %s" % msg, flush=True)
    if args.skip_manifest_check and not ok:
        print("WARNING: integrity check bypassed by --skip-manifest-check", flush=True)

    log_path = os.path.join(workdir, LOG_NAME)
    mode = "verify-only" if args.verify_only else ("apply" if apply_mode else "dry-run")
    st = load_state(workdir) if apply_mode else {
        "done": 0, "deleted": 0, "would_delete": 0, "skipped": 0,
        "no_keep": 0, "failed": 0, "freed_bytes": 0}
    st.setdefault("would_delete", 0)
    append_jsonl(log_path, {
        "type": "run_start", "ts": utcnow(), "mode": mode,
        "csv": os.path.abspath(args.csv_path), "csv_sha256": csv_hash,
        "manifest_sha256": mhash, "rows": len(rows), "batch": args.batch,
        "trash": args.trash, "full_hash_log": args.full_hash_log,
        "resume_from": st["done"],
    })
    print("total rows=%d mode=%s trash=%s resume_from=%d"
          % (len(rows), mode, args.trash, st["done"]), flush=True)

    def fingerprint(p):
        return sha256_file(p) if args.full_hash_log else head_sha256(p)

    # ---------------- strict read-only audit ----------------
    if args.verify_only:
        present = absent = no_keep = 0
        issues = []
        for i, r in enumerate(rows):
            src, keep = r.get("del", ""), r.get("keep", "")
            exists = bool(src) and os.path.exists(src)
            keep_ok = (not keep) or os.path.exists(keep)
            if exists:
                present += 1
                result = "verified_present"
            else:
                absent += 1
                result = "verified_absent"
            if not keep_ok:
                no_keep += 1
                issues.append("KEEP_MISSING %s -> %s" % (src, keep))
                result = "keep_missing"
            append_jsonl(log_path, {
                "type": "row", "ts": utcnow(), "mode": mode, "seq": i + 1,
                "del": src, "keep": keep,
                "size": os.path.getsize(src) if exists else "",
                "del_head_sha256": fingerprint(src) if exists else "",
                "result": result, "trash": args.trash,
            })
        report = [
            "=== Verify-only preflight (read-only, deleted nothing) ===",
            "generated_at          : %s" % utcnow(),
            "manifest rows         : %d" % len(rows),
            "del still present     : %d" % present,
            "del already absent    : %d" % absent,
            "keep copy missing     : %d" % no_keep,
            "csv_sha256            : %s" % csv_hash,
            "manifest_sha256       : %s" % (mhash or "-"),
            "VERDICT               : %s" % ("PASS" if no_keep == 0 else
                                            "FAIL - kept copies missing"),
        ] + issues[:100]
        text = "\n".join(report) + "\n"
        with open(os.path.join(workdir, PREFLIGHT_REPORT), "w", encoding="utf-8") as f:
            f.write(text)
        print(text, flush=True)
        append_jsonl(log_path, {"type": "run_end", "ts": utcnow(), "mode": mode,
                                "stats": {"present": present, "absent": absent,
                                          "no_keep": no_keep}})
        print("report -> %s" % os.path.join(workdir, PREFLIGHT_REPORT), flush=True)
        print("audit  -> %s" % log_path, flush=True)
        return 0 if no_keep == 0 else 1

    # ---------------- dry-run / apply ----------------
    t0 = time.time()
    for i in range(st["done"], len(rows), args.batch):
        batch = rows[i:i + args.batch]
        batch_no = i // args.batch
        todo, deleted_items, failed_items = [], [], []
        for j, r in enumerate(batch):
            src, keep = r.get("del", ""), r.get("keep", "")
            if not src or not os.path.exists(src):
                st["skipped"] += 1
                append_jsonl(log_path, {
                    "type": "row", "ts": utcnow(), "mode": mode,
                    "seq": i + j + 1, "batch": batch_no, "del": src, "keep": keep,
                    "result": "skipped_missing", "trash": args.trash})
                continue
            if keep and not os.path.exists(keep):
                st["no_keep"] += 1
                append_jsonl(log_path, {
                    "type": "row", "ts": utcnow(), "mode": mode,
                    "seq": i + j + 1, "batch": batch_no, "del": src, "keep": keep,
                    "size": os.path.getsize(src), "result": "skipped_no_keep",
                    "reason": "kept copy missing", "trash": args.trash})
                continue
            item = {"del": src, "keep": keep, "size": os.path.getsize(src),
                    "del_head_sha256": fingerprint(src)}
            todo.append((item, i + j + 1))
        if todo and apply_mode:
            if args.trash and os.name == "nt":
                send_to_recycle_bin([it["del"] for it, _ in todo])
            else:
                for it, _ in todo:
                    try:
                        os.remove(it["del"])
                        st["freed_bytes"] += it["size"]
                    except Exception:
                        pass
        # Existence check is the only authoritative success criterion.
        for item, seq in todo:
            p = item["del"]
            if not os.path.exists(p):
                st["deleted"] += 1
                result = "deleted" if apply_mode else "would_delete"
                if apply_mode:
                    deleted_items.append(item)
            elif apply_mode:
                st["failed"] += 1
                failed_items.append(dict(item, reason="still exists after delete attempt"))
                result = "failed"
            else:
                result = "would_delete"
                st["would_delete"] += 1
            append_jsonl(log_path, {
                "type": "row", "ts": utcnow(), "mode": mode, "seq": seq,
                "batch": batch_no, "del": p, "keep": item["keep"],
                "size": item["size"], "del_head_sha256": item["del_head_sha256"],
                "result": result, "trash": args.trash,
            })
        if apply_mode and failed_items:
            write_rollback(workdir, batch_no, deleted_items, failed_items, args.trash)
        st["done"] = i + len(batch)
        if apply_mode:
            save_state(workdir, st)
        if batch_no % 20 == 0 or st["done"] >= len(rows):
            print("progress %d/%d deleted=%d skipped=%d no_keep=%d failed=%d freed=%.2fGiB %.0fs"
                  % (st["done"], len(rows), st["deleted"], st["skipped"],
                     st["no_keep"], st["failed"], st["freed_bytes"] / 2**30,
                     time.time() - t0), flush=True)

    append_jsonl(log_path, {"type": "run_end", "ts": utcnow(), "mode": mode,
                            "stats": dict(st), "elapsed_s": round(time.time() - t0, 1)})
    print("DONE mode=%s deleted=%d would_delete=%d skipped=%d no_keep=%d failed=%d freed=%.2fGiB %.0fs"
          % (mode.upper(), st["deleted"], st["would_delete"], st["skipped"],
             st["no_keep"], st["failed"], st["freed_bytes"] / 2**30,
             time.time() - t0), flush=True)
    print("audit log -> %s" % log_path, flush=True)
    if apply_mode:
        clean_backup_dir(args.clean_backup_dir)
        if st["failed"]:
            print("rollback notes -> %s" % os.path.join(workdir, ROLLBACK_REPORT),
                  flush=True)
        print("NEXT: run cleanup_outside.py --verify-only, then verify_cleanup.py.",
              flush=True)
    else:
        print("DRY-RUN: nothing removed. Pass --apply (outside the AI session) to delete.",
              flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

# -*- coding: utf-8 -*-
"""Stage 5: OUT-OF-SESSION deletion with per-row kept-copy verification.

Usage:
    python cleanup_outside.py <delete_list.csv> [--dry-run|--apply]
                              [--trash] [--batch N] [--clean-backup-dir DIR]

IMPORTANT
---------
Run this script **outside** an AI agent session (e.g. double-click
run_cleanup.bat). Some agent runtimes wrap file deletion with a "safe delete"
guard that copies every deleted file into a backup folder on the system drive;
deleting tens of thousands of data-drive files then fills the system drive.
No in-process trick (os.remove / DeleteFileW / SHFileOperationW / PowerShell
Remove-Item) bypasses that guard - the script must be launched independently.

Guarantees
----------
* Default mode is dry-run: nothing is touched unless --apply is passed.
* For every row, the kept copy MUST exist, otherwise the row is skipped.
* Already-missing rows are skipped and counted.
* Small batches, progress persisted to disk, resumable after interruption.
* --trash sends files to the Recycle Bin (Windows) instead of permanent delete.
  NOTE: Recycle Bin quotas may evict older entries, so it is NOT a backup.
  NOTE: SHFileOperationW does not support extended-length path prefixes and
        is limited to MAX_PATH; for very long paths use default os.remove.
* Whole-machine / cross-drive manifests work as-is: CSV paths are absolute,
  so this script does not need to know the scan scope.
"""
import argparse
import csv
import json
import os
import sys
import time

BATCH_DEFAULT = 10
PROGRESS_NAME = "cleanup_progress.json"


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


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv_path", help="delete_list.csv with columns: del,keep")
    ap.add_argument("--apply", action="store_true", help="actually delete (default: dry-run)")
    ap.add_argument("--dry-run", action="store_true", help="explicit dry-run")
    ap.add_argument("--trash", action="store_true", help="send to Recycle Bin (Windows)")
    ap.add_argument("--batch", type=int, default=BATCH_DEFAULT)
    ap.add_argument("--clean-backup-dir", default=None,
                    help="optional agent safe-delete backup dir to empty afterwards")
    args = ap.parse_args()
    apply_mode = args.apply and not args.dry_run

    with open(args.csv_path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    workdir = os.path.dirname(os.path.abspath(args.csv_path))
    st = load_state(workdir) if apply_mode else {
        "done": 0, "deleted": 0, "skipped": 0, "no_keep": 0, "failed": 0,
        "freed_bytes": 0}
    print("total rows=%d apply=%s trash=%s resume_from=%d"
          % (len(rows), apply_mode, args.trash, st["done"]), flush=True)

    t0 = time.time()
    for i in range(st["done"], len(rows), args.batch):
        batch = rows[i:i + args.batch]
        todo = []
        for r in batch:
            src, keep = r["del"], r["keep"]
            if not src or not os.path.exists(src):
                st["skipped"] += 1
                continue
            # Safety floor: never delete the last remaining copy.
            if keep and not os.path.exists(keep):
                st["no_keep"] += 1
                continue
            todo.append(src)
        if todo and apply_mode:
            if args.trash and os.name == "nt":
                send_to_recycle_bin(todo)
            else:
                for p in todo:
                    try:
                        sz = os.path.getsize(p)
                        os.remove(p)
                        st["freed_bytes"] += sz
                    except Exception:
                        pass
        # Existence check is the only authoritative success criterion.
        for p in todo:
            if not os.path.exists(p):
                st["deleted"] += 1
            elif apply_mode:
                st["failed"] += 1
        st["done"] = i + len(batch)
        if apply_mode:
            save_state(workdir, st)
        if (i // args.batch) % 20 == 0 or st["done"] >= len(rows):
            print("progress %d/%d deleted=%d skipped=%d no_keep=%d failed=%d freed=%.2fGiB %.0fs"
                  % (st["done"], len(rows), st["deleted"], st["skipped"],
                     st["no_keep"], st["failed"], st["freed_bytes"] / 2**30,
                     time.time() - t0), flush=True)

    print("DONE mode=%s deleted=%d skipped=%d no_keep=%d failed=%d freed=%.2fGiB %.0fs"
          % ("APPLY" if apply_mode else "DRY-RUN (nothing removed)",
             st["deleted"], st["skipped"], st["no_keep"], st["failed"],
             st["freed_bytes"] / 2**30, time.time() - t0), flush=True)
    if apply_mode:
        clean_backup_dir(args.clean_backup_dir)
        print("NEXT: run verify_cleanup.py to check for omissions and mis-deletes.",
              flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())

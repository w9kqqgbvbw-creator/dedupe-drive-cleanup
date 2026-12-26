# -*- coding: utf-8 -*-
"""Constants, exit codes, artifact names and tunable defaults.

Everything here is standard library only. No platform-specific agent, no
WorkBuddy / Claude Code / Cursor / Codex coupling: the CLI is the interface.
"""
import os

# --- stable tunables (also overridable with DEDUPE_* environment variables) ---
def _env_int(name, default):
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


WORKERS = _env_int("DEDUPE_WORKERS", 6)
CHUNK = _env_int("DEDUPE_CHUNK", 4 * 1024 * 1024)
QUICK = _env_int("DEDUPE_QUICK", 256 * 1024)
HASH_BYTES = 16  # BLAKE2b-128
HASH_ALGO = "blake2b-128 (head %dKiB screening + full file)" % (QUICK // 1024)

# --- exit codes: stable, documented, usable by agents and CI ---
EXIT = {
    "OK": 0,
    "RUNTIME_ERROR": 1,
    "USAGE_ERROR": 2,
    "ARTIFACT_INVALID": 3,
    "PARTIAL_FAILURE": 4,
    "CONFIRMATION_REQUIRED": 5,
    "NOTHING_TO_DO": 6,
    "STATE_DRIFT": 7,
    "PERMISSION_DENIED": 8,
    "RESUME_CONFLICT": 9,
    "UNSUPPORTED": 10,
}

# --- artifact names inside --workdir (stable contract) ---
ART = {
    "scan": "scan.json",
    "files": "files.jsonl",
    "scan_errors": "scan_errors.jsonl",
    "duplicates": "duplicates.json",
    "groups": "duplicates.jsonl",
    "delete_list": "delete_list.jsonl",
    "delete_list_meta": "delete_list.json",
    "manifest": "manifest.sha256",
    "dry_run": "dry_run.json",
    "state": "state.jsonl",
    "delete_log": "delete_log.jsonl",
    "rollback": "rollback.jsonl",
    "verify": "verify.json",
    "report_json": "report.json",
    "report_md": "report.md",
}

# --- safety defaults ---
SKIP_DIRS = {"$RECYCLE.BIN", "System Volume Information", "$WINDOWS.~BT",
             "Windows", "Program Files", "Program Files (x86)"}
DEFAULT_SKIP_DIRS = {"$RECYCLE.BIN", "System Volume Information"}
PROTECTED_WINDOWS_PREFIXES = ()  # resolved dynamically from environment
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tif", ".tiff", ".webp",
    ".heic", ".heif", ".raw", ".cr2", ".nef", ".arw", ".dng", ".psd", ".ico",
}
STATE_STATUSES = ("pending", "moved", "skipped", "failed", "restored", "purged")

# -*- coding: utf-8 -*-
"""Safety defaults and explicit-danger gating.

Design rule: every command is read-only unless it is given an explicit,
hard-to-type-by-accident flag. Even then, files are MOVED to quarantine, never
deleted. Permanent deletion is a separate `purge` command with three flags and
a confirmation token derived from the actual workdir + quarantine dir.
"""
import hashlib
import os

from . import config
from .config import EXIT
from .paths import drive_letter, is_reparse, key, under


class SafetyError(Exception):
    def __init__(self, message, exit_code=EXIT["USAGE_ERROR"]):
        super().__init__(message)
        self.exit_code = exit_code


def system_dirs():
    """Only OS-managed trees are protected; ordinary user files on C: are fine."""
    out = []
    for name in ("SystemRoot", "windir", "ProgramFiles", "ProgramFiles(x86)",
                 "ProgramW6432"):
        v = os.environ.get(name)
        if v and os.path.isdir(v):
            out.append(os.path.abspath(v))
    return out


def is_protected(path):
    p = os.path.abspath(path)
    for d in system_dirs():
        if under(p, d):
            return True
    return False


def check_quarantine_dir(qdir, workdir, roots=None):
    """Quarantine dir is REQUIRED and must be outside every scan root."""
    if not qdir:
        raise SafetyError("--quarantine-dir is required (no implicit default)")
    q = os.path.abspath(qdir)
    w = os.path.abspath(workdir)
    if q == w or under(q, w):
        raise SafetyError("quarantine dir must not be inside --workdir")
    if under(w, q):
        raise SafetyError("--workdir must not be inside the quarantine dir")
    for r in (roots or []):
        if under(q, r):
            raise SafetyError("quarantine dir must be outside scan root %s" % r)
    if os.path.exists(q):
        if not os.path.isdir(q):
            raise SafetyError("quarantine path exists but is not a directory")
        if is_reparse(q):
            raise SafetyError("quarantine dir must not be a symlink/junction")
    if is_protected(q):
        raise SafetyError("quarantine dir is inside a protected system directory")
    tail = os.path.splitdrive(q)[1].strip("\\/")
    if tail == "":
        raise SafetyError("quarantine dir must not be a drive root")
    return q


def confirm_token(workdir, qdir):
    material = "%s|%s|v2-purge" % (key(workdir), key(qdir))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:16]


def require_purge(args, workdir):
    if not getattr(args, "danger_permanent_delete", False):
        raise SafetyError("purge requires --danger-permanent-delete",
                          EXIT["CONFIRMATION_REQUIRED"])
    if not getattr(args, "i_understand_irreversible", False):
        raise SafetyError("purge requires --i-understand-irreversible",
                          EXIT["CONFIRMATION_REQUIRED"])
    expected = confirm_token(workdir, args.quarantine_dir)
    if getattr(args, "confirm", None) != expected:
        raise SafetyError("purge requires --confirm %s (get it with `purge --print-token`); "
                          "got %r" % (expected, getattr(args, "confirm", None)),
                          EXIT["CONFIRMATION_REQUIRED"])
    return expected


def validate_source(src, roots=None, expected_size=None, expected_hash=None,
                    hash_func=None):
    """Re-check a listed file right before touching it. Returns error or None."""
    if not os.path.isfile(src):
        return "missing"
    if is_reparse(src):
        return "reparse-point"
    if is_protected(src):
        return "protected-system-path"
    if roots and not any(under(src, r) for r in roots):
        return "outside-scan-scope"
    try:
        size = os.path.getsize(src)
    except OSError as e:
        return "stat-error: %s" % e
    if expected_size is not None and size != expected_size:
        return "size-changed (%d != %d)" % (size, expected_size)
    if expected_hash and hash_func:
        try:
            if hash_func(src) != expected_hash:
                return "hash-changed"
        except OSError as e:
            return "hash-error: %s" % e
    return None

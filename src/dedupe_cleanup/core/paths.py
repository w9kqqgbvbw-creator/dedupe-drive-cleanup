# -*- coding: utf-8 -*-
"""Path and drive handling shared by scan / quarantine / restore.

Windows specifics (GetLogicalDrives, GetDriveTypeW, reparse points) are isolated
here and degrade gracefully on POSIX, so the same CLI works on Linux/macOS too.
"""
import ctypes
import os
import stat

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
    """Skip symlinks / junctions / cloud-placeholder dirs (cycle + data risk)."""
    if os.name != "nt":
        return os.path.islink(path)
    try:
        a = _GetFileAttributesW(path)
        return a != 0xFFFFFFFF and bool(a & FILE_ATTRIBUTE_REPARSE_POINT)
    except Exception:
        return False


def is_regular(path):
    try:
        st = os.stat(path)
        return stat.S_ISREG(st.st_mode) and not is_reparse(path)
    except OSError:
        return False


def split_roots(text):
    if not text:
        return []
    return [p.strip().strip('"') for p in text.replace(",", ";").split(";") if p.strip()]


def norm_root(p):
    p = os.path.abspath(p.strip().strip('"'))
    if os.path.splitdrive(p)[1] in ("", os.sep):
        p = p.rstrip("\\/") + os.sep
    return p


def drive_letter(p):
    d = os.path.splitdrive(os.path.abspath(p))[0].rstrip(":")
    return d.upper() if d else "ROOT"


def all_fixed_drives(include_removable=False):
    if os.name != "nt":
        raise RuntimeError("--all-drives requires Windows; use --roots instead")
    mask = _GetLogicalDrives()
    wanted = {DRIVE_FIXED} | ({DRIVE_REMOVABLE} if include_removable else set())
    out = []
    for i in range(26):
        if (mask >> i) & 1:
            root = "%c:\\" % chr(ord("A") + i)
            if _GetDriveTypeW(root) in wanted:
                out.append(root)
    return out


def resolve_scope(all_drives=False, roots_text=None, exclude_text=None,
                  include_removable=False):
    roots = []
    if all_drives:
        roots += all_fixed_drives(include_removable)
    roots += [norm_root(p) for p in split_roots(roots_text)]
    excluded = {drive_letter(p) for p in split_roots(exclude_text)}
    roots = [r for r in roots if drive_letter(r) not in excluded]
    seen, uniq = set(), []
    for r in roots:
        k = os.path.normcase(r)
        if k not in seen:
            seen.add(k)
            uniq.append(r)
    return uniq


def under(child, parent):
    """True if child is parent or lives below parent (case-insensitive on Win)."""
    c = os.path.normcase(os.path.abspath(child))
    p = os.path.normcase(os.path.abspath(parent))
    return c == p or c.startswith(p.rstrip("\\/") + os.sep)


def quarantine_target(qdir, src):
    """Mirror the source path under <qdir>/<DRIVE>/... so it stays human-readable."""
    drive, tail = os.path.splitdrive(os.path.abspath(src))
    label = drive.rstrip(":\\/").upper() or "ROOT"
    rel = tail.lstrip("\\/")
    return os.path.join(qdir, label, rel)


def key(path):
    return os.path.normcase(os.path.abspath(path))

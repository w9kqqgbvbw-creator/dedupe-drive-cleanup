# -*- coding: utf-8 -*-
"""Atomic, deterministic reads/writes for workdir artifacts + manifest hashes."""
import hashlib
import json
import os
import tempfile

from . import config


def ensure_workdir(workdir):
    os.makedirs(workdir, exist_ok=True)
    return os.path.abspath(workdir)


def art(workdir, key):
    return os.path.join(workdir, config.ART[key])


def _atomic_write(path, text):
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".dedupe-", dir=d)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def write_json(path, obj):
    _atomic_write(path, json.dumps(obj, ensure_ascii=False, indent=2,
                                  sort_keys=True) + "\n")


def write_jsonl(path, records):
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n"
                   for r in records)
    _atomic_write(path, text)


def append_jsonl(path, records):
    d = os.path.dirname(os.path.abspath(path)) or "."
    os.makedirs(d, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def iter_jsonl(path):
    """Tolerant streaming reader: bad lines are skipped, never crash a run."""
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                continue
            if isinstance(obj, dict):
                yield obj


def sha256_file(path, chunk=1024 * 1024):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def write_manifest(workdir, target_key="delete_list"):
    """sha256sum-compatible: '<hex>  <filename>'."""
    name = config.ART[target_key]
    digest = sha256_file(os.path.join(workdir, name))
    _atomic_write(os.path.join(workdir, config.ART["manifest"]),
                  "%s  %s\n" % (digest, name))
    return digest


def verify_manifest(workdir, target_key="delete_list"):
    """Return (ok, message). Refuse to act on a tampered/stale delete list."""
    mpath = os.path.join(workdir, config.ART["manifest"])
    tpath = os.path.join(workdir, config.ART[target_key])
    if not os.path.isfile(mpath):
        return False, "manifest.sha256 missing"
    if not os.path.isfile(tpath):
        return False, "%s missing" % config.ART[target_key]
    with open(mpath, encoding="utf-8") as f:
        line = f.readline().strip()
    parts = line.split()
    if len(parts) < 2 or len(parts[0]) != 64:
        return False, "malformed manifest.sha256"
    expected, name = parts[0], parts[-1]
    if name != config.ART[target_key]:
        return False, "manifest targets unexpected file: %s" % name
    actual = sha256_file(tpath)
    if actual != expected:
        return False, "checksum mismatch: expected %s, got %s" % (expected, actual)
    return True, "checksum ok (%s)" % actual


def checksum_block(workdir, target_key="delete_list"):
    ok, msg = verify_manifest(workdir, target_key)
    value = None
    if ok:
        value = sha256_file(os.path.join(workdir, config.ART[target_key]))
    return {"algo": "sha256", "target": config.ART[target_key],
            "value": value, "verified": ok, "message": msg}

# -*- coding: utf-8 -*-
"""Three-stage duplicate detection: size -> head screening -> full BLAKE2b-128."""
import hashlib
import os
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed

from . import config
from .output import log


def digest(path, limit=None):
    h = hashlib.blake2b(digest_size=config.HASH_BYTES)
    with open(path, "rb") as f:
        if limit is None:
            while True:
                b = f.read(config.CHUNK)
                if not b:
                    break
                h.update(b)
        else:
            h.update(f.read(limit))
    return h.hexdigest()


def quick_hash(path):
    return digest(path, config.QUICK)


def full_hash(path):
    return digest(path)


def parallel_hash(records, func, label, workers=None, step=5000):
    """Return ({id(record): hexdigest}, [error strings])."""
    workers = workers or config.WORKERS
    result, errors = {}, []
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futures = {ex.submit(func, r["path"]): r for r in records}
        for fut in as_completed(futures):
            r = futures[fut]
            try:
                result[id(r)] = fut.result()
            except Exception as e:
                errors.append("%s: %s" % (r["path"], e))
            done += 1
            if done % step == 0:
                log("%s %d/%d" % (label, done, len(records)))
    return result, errors


def find_duplicates(records, workers=None, progress=True):
    """Pure function over scan records; returns (groups, stats)."""
    workers = workers or config.WORKERS

    by_size = defaultdict(list)
    for r in records:
        if r["size"] > 0:
            by_size[r["size"]].append(r)
    candidates = [v for v in by_size.values() if len(v) > 1]
    if progress:
        log("stage1 size groups=%d files=%d" %
            (len(candidates), sum(len(v) for v in candidates)))

    flat = [r for g in candidates for r in g]
    qv, errs = parallel_hash(flat, quick_hash, "stage2 head hash", workers)
    quick_groups = defaultdict(list)
    for r in flat:
        v = qv.get(id(r))
        if v is not None:
            quick_groups[(r["size"], v)].append(r)
    qgroups = [v for v in quick_groups.values() if len(v) > 1]
    if progress:
        log("stage2 quick groups=%d files=%d" %
            (len(qgroups), sum(len(v) for v in qgroups)))

    flat2 = [r for g in qgroups for r in g]
    fv, errs2 = parallel_hash(flat2, full_hash, "stage3 full hash", workers,
                              step=2000)
    full_groups = defaultdict(list)
    for r in flat2:
        v = fv.get(id(r))
        if v is not None:
            full_groups[(r["size"], v)].append(r)

    groups = []
    for (size, h), members in full_groups.items():
        if len(members) < 2:
            continue
        paths = sorted((r["path"] for r in members), key=lambda p: p.lower())
        groups.append({
            "group_id": h,
            "hash": h,
            "size": size,
            "copies": len(members),
            "wasted_bytes": size * (len(members) - 1),
            "paths": paths,
        })
    groups.sort(key=lambda g: g["wasted_bytes"], reverse=True)
    stats = {
        "total_files": len(records),
        "candidate_files": len(flat),
        "quick_candidate_files": len(flat2),
        "duplicate_groups": len(groups),
        "duplicate_files": sum(g["copies"] for g in groups),
        "redundant_copies": sum(g["copies"] - 1 for g in groups),
        "wasted_bytes": sum(g["wasted_bytes"] for g in groups),
        "hash_errors": len(errs) + len(errs2),
    }
    return groups, stats

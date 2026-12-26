# -*- coding: utf-8 -*-
"""Append-only state machine: the single source of truth for resume & restore.

Statuses: pending | moved | skipped | failed | restored | purged
All state lives in --workdir/state.jsonl. No hidden agent session, no registry,
no platform-specific database: any tool can read and replay it.
"""
import os

from . import artifacts, config, schema
from .paths import key

# 'restored' is deliberately NOT done: after a rollback, rerunning
# `quarantine --apply` should be able to move the file again.
DONE_STATUSES = ("moved", "skipped", "purged")


def load(workdir):
    """Return {normalized_src: last_record}."""
    path = artifacts.art(workdir, "state")
    out = {}
    if not os.path.isfile(path):
        return out
    for r in artifacts.iter_jsonl(path):
        src = r.get("src")
        if src:
            out[key(src)] = r
    return out


def is_done(state, src):
    r = state.get(key(src))
    return bool(r and r.get("status") in DONE_STATUSES)


def append(workdir, records):
    stamped = []
    for r in records:
        obj = schema.record(**r)
        stamped.append(obj)
        artifacts.append_jsonl(artifacts.art(workdir, "delete_log"), [obj])
    artifacts.append_jsonl(artifacts.art(workdir, "state"), stamped)
    return stamped


def append_rollback(workdir, records):
    artifacts.append_jsonl(artifacts.art(workdir, "rollback"),
                           [schema.record(**r) for r in records])


def summarize(state):
    counts = {s: 0 for s in config.STATE_STATUSES}
    for r in state.values():
        s = r.get("status")
        if s in counts:
            counts[s] += 1
    counts["total"] = len(state)
    return counts


def pending_paths(workdir, delete_list):
    state = load(workdir)
    return [r for r in delete_list if not is_done(state, r["path"])]

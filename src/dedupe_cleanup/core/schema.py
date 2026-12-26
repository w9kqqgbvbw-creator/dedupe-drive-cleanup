# -*- coding: utf-8 -*-
"""The stable, versioned artifact contract (docs/artifact-schema.md).

Every JSON artifact produced by the tool carries the same top-level keys so an
agent can consume any of them without knowing which command wrote it:

    schema_version, generated_at, tool_version, kind, scope, hash_algo,
    counts, checksum, status

JSONL artifacts are one record per line; each record carries `schema_version`
and `tool_version` too, so they are self-describing when streamed.
"""
import time

from ..version import SCHEMA_VERSION, TOOL_NAME, __version__
from .config import HASH_ALGO

REQUIRED_FIELDS = (
    "schema_version", "generated_at", "tool_version", "kind", "scope",
    "hash_algo", "counts", "checksum", "status",
)

VALID_STATUS = ("ok", "complete", "partial", "failed", "dry-run", "unverified")


def now_iso():
    """UTC, second precision, no locale dependency."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def envelope(kind, scope=None, status="ok", counts=None, checksum=None, **extra):
    obj = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now_iso(),
        "tool_version": __version__,
        "tool": TOOL_NAME,
        "kind": kind,
        "scope": scope if scope is not None else {},
        "hash_algo": HASH_ALGO,
        "counts": counts or {},
        "checksum": checksum or {"algo": "sha256", "target": None, "value": None},
        "status": status,
    }
    obj.update(extra)
    return obj


def record(**fields):
    """One self-describing JSONL record."""
    out = {"schema_version": SCHEMA_VERSION, "tool_version": __version__}
    out.update(fields)
    return out


def validate(obj):
    """Return (ok, list_of_problems). Never raises on malformed input."""
    problems = []
    if not isinstance(obj, dict):
        return False, ["artifact is not a JSON object"]
    for key in REQUIRED_FIELDS:
        if key not in obj:
            problems.append("missing field: %s" % key)
    if "schema_version" in obj and obj["schema_version"] != SCHEMA_VERSION:
        problems.append("schema_version mismatch: got %r, expected %r"
                        % (obj["schema_version"], SCHEMA_VERSION))
    if "status" in obj and obj["status"] not in VALID_STATUS:
        problems.append("unknown status: %r" % obj["status"])
    if "counts" in obj and not isinstance(obj["counts"], dict):
        problems.append("counts must be an object")
    if "checksum" in obj and not isinstance(obj["checksum"], dict):
        problems.append("checksum must be an object")
    return (not problems), problems

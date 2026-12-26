# -*- coding: utf-8 -*-
"""Shared helpers for commands."""
import os

from ..core import artifacts, config, schema
from ..core.config import EXIT


class CommandError(Exception):
    def __init__(self, message, exit_code=EXIT["RUNTIME_ERROR"]):
        super().__init__(message)
        self.exit_code = exit_code


def require(workdir, key, hint=""):
    path = artifacts.art(workdir, key)
    if not os.path.isfile(path):
        raise CommandError("missing artifact %s%s" %
                           (config.ART[key],
                            ("; " + hint) if hint else ""),
                           EXIT["ARTIFACT_INVALID"])
    return path


def load_envelope(workdir, key):
    path = require(workdir, key)
    obj = artifacts.read_json(path)
    ok, problems = schema.validate(obj)
    if not ok:
        raise CommandError("invalid artifact %s: %s" %
                           (config.ART[key], "; ".join(problems)),
                           EXIT["ARTIFACT_INVALID"])
    return obj


def load_scope(workdir):
    try:
        return load_envelope(workdir, "scan").get("scope", {}).get("roots", [])
    except CommandError:
        return []


def load_delete_list(workdir):
    return list(artifacts.iter_jsonl(require(workdir, "delete_list")))


def checksum_of(workdir, filename):
    path = os.path.join(workdir, filename)
    return artifacts.sha256_file(path) if os.path.isfile(path) else None


def checksum_field(workdir, filename):
    return {"algo": "sha256", "target": filename,
            "value": checksum_of(workdir, filename), "verified": True,
            "message": "computed at write time"}

# -*- coding: utf-8 -*-
"""stdout is the machine interface; stderr is the human/progress channel."""
import json
import sys

from ..version import SCHEMA_VERSION, TOOL_NAME, __version__


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def emit(obj, json_mode=False, jsonl_mode=False):
    if jsonl_mode:
        if isinstance(obj, dict) and "records" in obj:
            for r in obj["records"]:
                print(json.dumps(r, ensure_ascii=False, sort_keys=True), flush=True)
        else:
            print(json.dumps(obj, ensure_ascii=False, sort_keys=True), flush=True)
    elif json_mode:
        print(json.dumps(obj, ensure_ascii=False, sort_keys=True), flush=True)
    else:
        _human(obj)


def _human(obj):
    """Short, deterministic, grep-friendly summary."""
    status = obj.get("status", "?")
    cmd = obj.get("command", "")
    print("[%s] %s status=%s" % (TOOL_NAME, cmd, status))
    for k, v in sorted((obj.get("counts") or {}).items()):
        print("  %-24s %s" % (k + ":", v))
    if obj.get("message"):
        print("  message: %s" % obj["message"])
    for k in ("artifacts", "next"):
        if obj.get(k):
            print("  %s: %s" % (k, obj[k]))


def result(command, workdir, status="ok", counts=None, message="",
           artifacts=None, next_step="", exit_code=0, **extra):
    obj = {
        "schema_version": SCHEMA_VERSION,
        "tool_version": __version__,
        "tool": TOOL_NAME,
        "command": command,
        "workdir": workdir,
        "status": status,
        "counts": counts or {},
        "message": message,
        "artifacts": artifacts or [],
        "next": next_step,
        "exit_code": exit_code,
    }
    obj.update(extra)
    return obj

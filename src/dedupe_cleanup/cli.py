# -*- coding: utf-8 -*-
"""Unified CLI entry point: `dedupe-cleanup <command> [options]`.

Exit codes are documented in docs/cli-reference.md and are stable.
stdout = machine-readable summary (with --json / --jsonl); stderr = progress.
"""
import argparse
import os
import sys

from . import __version__, version
from .commands import (analyze, build_list, dry_run, purge, quarantine,
                       report, restore, scan, verify)
from .core import output, safety
from .core.config import EXIT
from .commands._common import CommandError

COMMANDS = {
    "scan": scan.run,
    "analyze": analyze.run,
    "build-list": build_list.run,
    "dry-run": dry_run.run,
    "quarantine": quarantine.run,
    "restore": restore.run,
    "verify": verify.run,
    "report": report.run,
    "purge": purge.run,
}


def build_parser():
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", default=argparse.SUPPRESS,
                        help="emit one JSON result object on stdout")
    common.add_argument("--jsonl", action="store_true", default=argparse.SUPPRESS,
                        help="emit JSONL records on stdout (agent streaming)")
    common.add_argument("--quiet", action="store_true", default=argparse.SUPPRESS,
                        help="suppress progress lines on stderr")

    ap = argparse.ArgumentParser(
        prog="dedupe-cleanup",
        description="Platform-agnostic safe duplicate-file deduplication CLI",
        epilog="Full docs: docs/cli-reference.md | Agent guide: docs/agent-integration.md")
    ap.add_argument("--version", action="version",
                    version="%(prog)s " + __version__ +
                            " (schema " + version.SCHEMA_VERSION + ")")
    ap.add_argument("--json", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--jsonl", action="store_true", help=argparse.SUPPRESS)
    sub = ap.add_subparsers(dest="command", required=True)

    def add(name, help_text, fn):
        p = sub.add_parser(name, help=help_text, parents=[common])
        p.add_argument("--workdir", required=True,
                       help="directory holding all artifacts (must be outside quarantine)")
        p.set_defaults(func=fn)
        return p

    p = add("scan", "read-only metadata scan (resumable, idempotent)", scan.run)
    p.add_argument("--all-drives", action="store_true",
                   help="enumerate all local fixed drives (Windows)")
    p.add_argument("--roots", help='explicit roots separated by ; or ,')
    p.add_argument("--exclude", help='drive letters/roots to skip')
    p.add_argument("--include-removable", action="store_true")
    p.add_argument("--exclude-dir", action="append", default=[],
                   help="extra directory name to skip (repeatable)")
    p.add_argument("--force", action="store_true", help="rescan even if complete")
    p.add_argument("--resume", action="store_true",
                   help="continue an interrupted scan from scan_progress.jsonl")

    p = add("analyze", "three-stage duplicate detection", analyze.run)
    p.add_argument("--workers", type=int, default=None)
    p.add_argument("--force", action="store_true")

    p = add("build-list", "build checksummed delete list", build_list.run)
    p.add_argument("--keep-policy", default="first",
                   choices=["first", "newest", "oldest", "prefer-root"])
    p.add_argument("--prefer-root", help="root whose copies are kept first")
    p.add_argument("--cross-drive-only", action="store_true")
    p.add_argument("--extensions", help='e.g. ".jpg,.png"; default = all files')
    p.add_argument("--min-size", type=int, default=0)

    p = add("dry-run", "validate delete list without changing anything", dry_run.run)
    p.add_argument("--rehash", action="store_true", help="re-verify full hash")
    p.add_argument("--skip-manifest-check", action="store_true")

    p = add("quarantine", "move listed files to quarantine (never delete)",
            quarantine.run)
    p.add_argument("--quarantine-dir", required=True)
    p.add_argument("--apply", action="store_true",
                   help="actually move; without it this is a preview")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--resume", action="store_true",
                   help="resume is the default; this flag is declarative")
    p.add_argument("--rehash", action="store_true")
    p.add_argument("--skip-manifest-check", action="store_true")

    p = add("restore", "restore quarantined files from state.jsonl", restore.run)
    p.add_argument("--only-failed", action="store_true",
                   help="report failed/rollback records only")
    p.add_argument("--limit", type=int, default=0)

    add("verify", "two-way reconciliation (0 wrong / 0 missed)", verify.run)

    p = add("report", "write report.json / report.md", report.run)
    p.add_argument("--format", default="both", choices=["json", "md", "both"])

    p = add("purge", "PERMANENT delete of quarantined files (gated)", purge.run)
    p.add_argument("--quarantine-dir", required=True)
    p.add_argument("--print-token", action="store_true",
                   help="print the confirmation token and exit")
    p.add_argument("--danger-permanent-delete", action="store_true")
    p.add_argument("--i-understand-irreversible", action="store_true")
    p.add_argument("--confirm")
    p.add_argument("--skip-verify-check", action="store_true")
    p.add_argument("--limit", type=int, default=0)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    json_mode = getattr(args, "json", False)
    jsonl_mode = getattr(args, "jsonl", False)
    if getattr(args, "quiet", False):
        output.log = lambda msg: None
    try:
        res = args.func(args)
    except (CommandError, safety.SafetyError) as e:
        res = output.result(args.command, getattr(args, "workdir", ""),
                            status="failed", message=str(e),
                            exit_code=e.exit_code)
    except PermissionError as e:
        res = output.result(args.command, getattr(args, "workdir", ""),
                            status="failed", message=str(e),
                            exit_code=EXIT["PERMISSION_DENIED"])
    except KeyboardInterrupt:
        res = output.result(args.command, getattr(args, "workdir", ""),
                            status="partial", message="interrupted; rerun to resume",
                            exit_code=EXIT["PARTIAL_FAILURE"])
    except Exception as e:  # never leak a raw traceback to an agent
        res = output.result(args.command, getattr(args, "workdir", ""),
                            status="failed",
                            message="%s: %s" % (type(e).__name__, e),
                            exit_code=EXIT["RUNTIME_ERROR"])
    output.emit(res, json_mode, jsonl_mode)
    return res.get("exit_code", EXIT["OK"])


if __name__ == "__main__":
    sys.exit(main())

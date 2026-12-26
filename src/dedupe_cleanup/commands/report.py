# -*- coding: utf-8 -*-
"""`report` — human/agent readable summary of all artifacts."""
import os

from ..core import artifacts, config, output, schema, state
from ..core.config import EXIT


def _read(wd, key):
    p = artifacts.art(wd, key)
    return artifacts.read_json(p) if os.path.isfile(p) else None


def run(args):
    wd = artifacts.ensure_workdir(args.workdir)
    scan = _read(wd, "scan")
    dup = _read(wd, "duplicates")
    meta = _read(wd, "delete_list_meta")
    verify = _read(wd, "verify")
    st = state.load(wd)
    sections = {
        "scan": scan.get("counts") if scan else None,
        "scan_scope": scan.get("scope") if scan else None,
        "duplicates": dup.get("counts") if dup else None,
        "delete_list": meta.get("counts") if meta else None,
        "policy": meta.get("policy") if meta else None,
        "state": state.summarize(st),
        "verify": verify.get("counts") if verify else None,
    }
    env = schema.envelope("report", scope=(scan or {}).get("scope", {}),
                          status="ok", counts={k: (v or {}) for k, v in
                                              sections.items()},
                          checksum=artifacts.checksum_block(wd),
                          sections=sections)
    artifacts.write_json(artifacts.art(wd, "report_json"), env)

    lines = ["# dedupe-cleanup report", "",
             "schema_version: %s | tool_version: %s" %
             (schema.SCHEMA_VERSION, schema.__version__), ""]
    for name, data in sections.items():
        lines.append("## %s" % name)
        if isinstance(data, dict):
            for k, v in sorted(data.items()):
                lines.append("- %s: %s" % (k, v))
        else:
            lines.append("- (no artifact)")
        lines.append("")
    if verify:
        lines += ["## conclusion", "",
                  "status: %s" % verify.get("status"),
                  "unexpected moves: %s" %
                  verify.get("counts", {}).get("unexpected_moves"),
                  "still present: %s" %
                  verify.get("counts", {}).get("still_present"),
                  "kept copies missing: %s" %
                  verify.get("counts", {}).get("keeps_missing"), ""]
    with open(artifacts.art(wd, "report_md"), "w", encoding="utf-8",
              newline="\n") as f:
        f.write("\n".join(lines))
    return output.result(
        "report", wd, status="ok",
        counts={"sections": len(sections), "state_records": len(st)},
        message="report.json / report.md written",
        artifacts=[config.ART["report_json"], config.ART["report_md"]],
        exit_code=EXIT["OK"])

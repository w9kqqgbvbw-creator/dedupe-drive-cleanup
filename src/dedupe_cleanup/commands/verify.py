# -*- coding: utf-8 -*-
"""`verify` — two-way reconciliation: 0 wrong moves / 0 missed moves."""
import os

from ..core import artifacts, config, output, schema, state
from ..core.config import EXIT
from ._common import load_delete_list, load_envelope, load_scope
from ..core.paths import key


def run(args):
    wd = artifacts.ensure_workdir(args.workdir)
    rows = load_delete_list(wd)
    st = state.load(wd)
    roots = load_scope(wd)
    listed = {key(r["path"]): r for r in rows}
    keeps = {key(r.get("keep", "")) for r in rows if r.get("keep")}

    out = {k: [] for k in ("moved_ok", "still_present", "missing_from_state",
                           "pending", "unexpected_moves", "failed",
                           "restored", "purged", "keeps_missing")}
    for k, rec in st.items():
        s = rec.get("status", "pending")
        if k not in listed:
            if s in ("moved", "purged", "restored"):
                out["unexpected_moves"].append(rec)
            continue
        if s == "moved":
            (out["still_present"] if os.path.exists(rec.get("src", ""))
             else out["moved_ok"]).append(rec)
        elif s == "failed":
            out["failed"].append(rec)
        elif s == "restored":
            out["restored"].append(rec)
        elif s == "purged":
            out["purged"].append(rec)
    for k, r in listed.items():
        if k in st:
            continue
        if os.path.exists(r["path"]):
            out["pending"].append(r)
        else:
            out["missing_from_state"].append(r)
    for k in keeps:
        if k and not os.path.exists(k):
            out["keeps_missing"].append({"keep": k})

    counts = {k: len(v) for k, v in out.items()}
    counts["listed"] = len(rows)
    counts["state_records"] = len(st)
    drift = bool(out["unexpected_moves"] or out["still_present"]
                 or out["keeps_missing"])
    status = "failed" if drift else ("partial" if out["failed"] or
                                     out["missing_from_state"] else "ok")
    env = schema.envelope("verify", scope={"roots": roots}, status=status,
                          counts=counts,
                          checksum=artifacts.checksum_block(wd),
                          details={k: v[:1000] for k, v in out.items()})
    artifacts.write_json(artifacts.art(wd, "verify"), env)
    code = (EXIT["STATE_DRIFT"] if drift else
            EXIT["PARTIAL_FAILURE"] if out["failed"] or
            out["missing_from_state"] else EXIT["OK"])
    return output.result(
        "verify", wd, status=status, counts=counts,
        message=("state drift detected: %d unexpected moves, %d still present, "
                 "%d kept copies missing" % (len(out["unexpected_moves"]),
                                            len(out["still_present"]),
                                            len(out["keeps_missing"]))
                 if drift else "two-way reconciliation clean"),
        artifacts=[config.ART["verify"]],
        next_step="report" if not drift else "restore",
        exit_code=code)

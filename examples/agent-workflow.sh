#!/usr/bin/env bash
# 参考编排脚本：只读链路 + 显式确认闸门。
# 任何 Agent 平台都可调用本脚本；它不导入任何 Python 内部模块。
set -euo pipefail

W="${WORKDIR:-/tmp/dedupe-work}"
Q="${QUARANTINE_DIR:-/tmp/dedupe-quarantine}"
ROOTS="${ROOTS:-/data}"
APPLY="${APPLY:-0}"

step() {
  local out rc
  # --json 输出到 stdout，stderr 保留进度；退出码 6 = 幂等跳过，属正常
  set +e
  out=$(dedupe-cleanup "$@" --json)
  rc=$?
  set -e
  if [ "$rc" -ne 0 ] && [ "$rc" -ne 6 ]; then
    printf 'FAILED (rc=%s): %s\n%s\n' "$rc" "$*" "$out" >&2
    exit "$rc"
  fi
  printf '%s\n' "$out"
}

step scan        --workdir "$W" --roots "$ROOTS"
step analyze     --workdir "$W"
step build-list  --workdir "$W"
step dry-run     --workdir "$W"
step quarantine  --workdir "$W" --quarantine-dir "$Q"   # preview only

if [ "$APPLY" != "1" ]; then
  echo "Preview done. Re-run with APPLY=1 only after a human reviews the counts." >&2
  exit 0
fi

step quarantine  --workdir "$W" --quarantine-dir "$Q" --apply
step verify      --workdir "$W"
step report      --workdir "$W"

---
name: dedupe-drive-cleanup
display_name: 全盘/多盘重复文件安全去重（CLI 适配层）
display_name_en: Whole-Machine Safe Deduplication (CLI adapter)
description: "可选 WorkBuddy 适配层：把平台无关的 dedupe-cleanup v2 CLI 接入 WorkBuddy 会话。运行本身不依赖 WorkBuddy 或任何 AI Agent 平台；CLI 是唯一入口。适用于「扫描重复文件」「照片去重」「全盘去重」「释放磁盘空间」「核对有没有误删」等请求。"
description_zh: "WorkBuddy 可选适配层，驱动平台无关的 dedupe-cleanup v2 CLI 完成只读扫描、隔离移动、通用恢复与双向核对。"
description_en: "Optional WorkBuddy adapter driving the platform-agnostic dedupe-cleanup v2 CLI."
category: 系统与文件管理
version: 2.0.0
author: dedupe-drive-cleanup contributors
license: MIT
---

# dedupe-drive-cleanup（WorkBuddy 可选适配层，v2.0.0）

> **本文件不是运行依赖。** v2.0.0 起项目是标准 Python CLI，Claude Code / Codex / Cursor / OpenClaw / 纯终端用户都用同一套命令。这里只说明在 WorkBuddy 会话里如何调用它。

## 前置

```bash
pip install .        # 或 PYTHONPATH=src python -m dedupe_cleanup
dedupe-cleanup --version
```

## 硬性规则

先读仓库根目录的 **`AGENTS.md`**，它对所有 Agent 平台生效，优先级高于本文件：

- 每步加 `--json`，只解析 stdout 的 JSON，检查 `exit_code`（0 / 6 视为成功）。
- 顺序：`scan → analyze → build-list → dry-run → quarantine(预览) → [人工确认] → quarantine --apply → verify → report`。
- 禁止直接删源盘文件；禁止代填 `purge` 的三重确认；禁止用 `--skip-manifest-check` 绕过校验失败。
- `verify` 返回 7 时立即建议 `restore`。

## 会话内推荐做法

1. 用 `--workdir` 指向一个**会话工作目录之外、扫描范围之外**的目录；`--quarantine-dir` 同理，且显式给出。
2. 只读链路可直接在会话中跑，产物落在 workdir，不触发任何会话级备份。
3. `--apply` 前把 `counts` 与 `delete_list.jsonl` 摘要给用户看，取得明确确认。
4. 大批量用 `--limit` 分批，每批后 `verify`。
5. 中断后重跑同一命令即可续跑（`state.jsonl` 幂等）。

## 命令速查

```bash
dedupe-cleanup scan       --workdir W --all-drives --exclude "C:\" --json
dedupe-cleanup analyze    --workdir W --json
dedupe-cleanup build-list --workdir W --extensions ".jpg,.png" --json
dedupe-cleanup dry-run    --workdir W --json
dedupe-cleanup quarantine --workdir W --quarantine-dir Q --apply --json
dedupe-cleanup verify     --workdir W --json
dedupe-cleanup restore    --workdir W --json
dedupe-cleanup report     --workdir W --json
```

完整参数：`docs/cli-reference.md`；退出码与产物契约：`docs/artifact-schema.md`；风险与不支持场景：`docs/risks.md`。

## 与 v1.x 的区别

v1.x 的 `scripts/`、`references/` 与旧技能主文件已归档到 `legacy/v1/`，**不再维护**。v1.x 依赖「会话外 bat 执行」来规避 Safe-Delete 备份放大；v2.0.0 改为**隔离移动 + 显式隔离目录 + state.jsonl 通用恢复**，从架构上不再需要该规避手段。

## 实测与兼容性

Win11 + Python 3.13.14 已实测 10 项临时目录端到端用例；Win7/Win10/Linux/macOS 为代码级兼容推断，未在对应环境实跑。详见 `docs/compatibility.md`。

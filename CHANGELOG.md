# Changelog

版本号遵循语义化版本；产物契约版本 `SCHEMA_VERSION` 见 `src/dedupe_cleanup/version.py`。

## [2.0.0] - 2026-12-26

**平台无关重构（breaking）。** 不再依赖 WorkBuddy 或任何 AI Agent 平台；CLI 成为唯一接口。

### 新增
- `pyproject.toml` + 统一入口 `dedupe-cleanup`，支持 `pip install .` 与 `python -m dedupe_cleanup`；Python `>=3.8`，仅标准库。
- 9 个标准子命令：`scan | analyze | build-list | dry-run | quarantine | restore | verify | report | purge`。
- 稳定产物契约：所有 JSON 产物带 `schema_version / generated_at / tool_version / kind / scope / hash_algo / counts / checksum / status`；JSONL 每行自描述。见 `docs/artifact-schema.md`。
- `--json` / `--jsonl` 机器输出（stdout），进度走 stderr；固定退出码 0–10。
- 安全默认值：除 `purge` 外默认只读；`quarantine` 需 `--apply`；执行动作为**隔离移动**而非删除；`--quarantine-dir` 必须显式指定且位于扫描范围之外。
- 通用恢复：`restore` 只依赖 `state.jsonl`，跨平台可用；`rollback.jsonl` 记录失败回滚动作。
- 断点续跑与幂等：`scan --resume` 按根续跑；`quarantine` 重跑自动跳过 `moved/skipped/purged`；已完成的 `scan`/`analyze` 不重复执行（除非 `--force`）。
- 清单哈希与删除日志：`manifest.sha256`（sha256sum 兼容）、`delete_log.jsonl`、逐条状态 `pending|moved|skipped|failed|restored|purged`。
- `purge` 三重门槛：`--danger-permanent-delete` + `--i-understand-irreversible` + `--confirm <token>`，且默认要求 `verify` 干净。
- `AGENTS.md`、`docs/agent-integration.md`、`docs/cli-reference.md`、`docs/compatibility.md`、`docs/risks.md`、`examples/`。
- `tests/test_v2.py`：10 项临时目录端到端测试（模拟删除、恢复、幂等、续跑、清单篡改、危险开关、schema 校验），全部实跑通过。

### 变更
- v1.x 的 `scripts/`、`references/`、`SKILL.md` 归档到 `legacy/v1/`，不再维护；WorkBuddy 适配层降级为 `optional/workbuddy/SKILL.md`（可选，非运行依赖）。
- 吸收 v1.2.0 未完成特性（`--verify-only` 语义并入 `dry-run/verify`、`delete_log`/`rollback`、`manifest.sha256`、单元测试），在新架构中重做。
- 最低 Python 从 3.6 提升到 3.8；Win7 请用 3.8.x。

### 决策记录
- 版本号取 **v2.0.0**（架构级不兼容重构），而非 v1.2.0。
- 保留 `legacy/` 便于老用户对照，但明确标注不再维护。
- 永久删除独立为 `purge`，`quarantine` 只负责隔离移动。
- 隔离目录**必须显式指定**，避免默认写入系统盘导致「一删数据盘、系统盘变红」。

## [1.1.1] - 2026-12-26

- 定位改为「Windows 全盘 / 多盘图片文件去重」。

## [1.1.0] - 2026-12-26

- `--all-drives` / `--roots` / `--exclude`，`scan_config.json` 记录范围；`--prefer-root` / `--cross-drive-only`；Win7/10/11 兼容说明。

## [1.0.0] - 2026-12-26

- 初始版本：三级判重、可审阅清单、会话外执行入口、双向核对，同时作为 WorkBuddy Skill 发布。

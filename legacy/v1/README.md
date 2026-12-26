# legacy/v1 — 归档，不再维护

这里保存 v1.0.0 ~ v1.1.1（含本地未发布的 v1.2.0 改动）的原始脚本、文档与单元测试，仅供老用户对照和追溯方法论。

**新用户请不要使用本目录。** 请回到仓库根目录按 `README.md` 安装 v2.0.0 的 `dedupe-cleanup` CLI。

| 归档内容 | 说明 |
|---|---|
| `scripts/scan_dupes.py` | v1.x 只读扫描 + 三级判重（`--all-drives` / `--roots`） |
| `scripts/build_delete_list.py` | 生成 CSV 清单与 `manifest.sha256` |
| `scripts/cleanup_outside.py` | 会话外删除脚本（含 `--verify-only`、`delete_log.jsonl`、`rollback.jsonl`） |
| `scripts/verify_cleanup.py` | 双向核对 |
| `scripts/run_cleanup.bat` | Windows 双击入口（`verify-only` / `apply` 模式） |
| `references/methodology.md` | 方法论、Win32 API 对照、踩坑详解（**仍有参考价值**） |
| `references/safety-checklist.md` | 分阶段安全检查单 |
| `tests/test_dedupe.py` | v1.2.0 临时目录模拟删除单测（9 项） |

## v1 → v2 主要差异

| v1.x | v2.0.0 |
|---|---|
| 依赖 WorkBuddy Skill + 会话外 bat | 标准 CLI，不依赖任何 Agent 平台 |
| 分散脚本 + CSV | 9 个子命令 + 稳定 JSON/JSONL 契约 |
| 直接删除（含回收站选项） | 隔离移动 + 通用恢复；永久删除独立为 `purge` 且三重门槛 |
| `scan_config.json` 记录范围 | `scan.json` 的 `scope` 字段 |
| 断点靠 `delete_progress.json` | `state.jsonl` 状态机，天然幂等/续跑 |
| Python 3.6+ | Python >= 3.8 |

v1.2.0 的 7 项增强需求（`--verify-only`、单测、清单哈希、删除日志、回滚记录、带版本号 Release、实测报告、明确不支持场景）已在 v2.0.0 架构中重做并吸收，未作为 v1.2.0 单独发布。

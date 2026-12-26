# AGENTS.md

本文件是给**所有 AI Agent / 自动化工具**的硬性规则，与具体平台无关。任何 Agent（Claude Code、Codex、Cursor、OpenClaw、WorkBuddy、CI bot 等）操作本仓库或调用本 CLI 时必须遵守。

## 1. 工具边界

- 唯一运行入口是 `dedupe-cleanup`（或 `PYTHONPATH=src python -m dedupe_cleanup`）。**不要**直接调用 `src/dedupe_cleanup/core/*` 的内部函数来完成业务动作，它们不是稳定 API。
- 稳定接口只有三样：**CLI 子命令 + 参数**、**stdout 的 JSON/JSONL**、**`--workdir` 下的产物文件**。见 `docs/cli-reference.md` 与 `docs/artifact-schema.md`。
- 不要假设存在某个 Agent 平台的会话、备份目录、回收站或安全删除机制。恢复能力完全由 `state.jsonl` 提供。

## 2. 必须遵守的操作顺序

```
scan → analyze → build-list → dry-run → quarantine(预览) → quarantine --apply
     → verify → report
```

- 每一步都要加 `--json`，解析 `status`、`counts`、`exit_code`；`exit_code != 0` 时**停止**，不要盲目继续下一步。
- 所有诊断/进度信息在 **stderr**，stdout 只有一个 JSON 对象（或 `--jsonl` 多行）。不要把两者混在一起解析。
- 不要跳过 `dry-run` 与 `verify`。`verify` 报 `state drift`（退出码 7）时，应立即建议 `restore`，禁止继续。

## 3. 绝对禁止

1. **禁止**用 `rm` / `del` / `os.remove` / `shutil.rmtree` 直接删除任何源盘文件，包括"看起来是副本"的文件。
2. **禁止**在未向用户展示清单摘要并取得明确确认前执行 `quarantine --apply`。
3. **禁止**替用户调用 `purge`，或代填 `--danger-permanent-delete` / `--i-understand-irreversible` / `--confirm`。只有用户本人明确要求永久删除时才可引导其自行执行；`--print-token` 只能由用户提供或用户授权获取。
4. **禁止**猜测、硬编码或伪造 confirmation token；token 由 workdir + quarantine dir 推导。
5. **禁止**修改 `manifest.sha256` 或使用 `--skip-manifest-check` 来绕过校验失败；校验失败应报告给用户并重新 `build-list`。
6. **禁止**把 `--quarantine-dir` 设在扫描根、workdir、系统目录或盘根之内。
7. **禁止**在 `--workdir` 之外写入产物；不要清理、归档、重命名 workdir 内文件。

## 4. 推荐行为

- 先用 `scan --roots <临时目录>` + `tests/test_v2.py` 验证流程，再对真实盘操作。
- 大批量时用 `--limit` 分批，每批后跑 `verify`；中断后直接重跑同名命令即可续跑。
- 报告给用户时给出：`counts`、`exit_code`、产物路径、`next` 字段，以及"0 误动 / 0 漏动"的核对结论。
- 遇到 `exit_code` 5（需确认）、7（状态漂移）、3（产物无效）、10（不支持）时，用文字解释原因，不要自动重试。

## 5. 仓库维护约定

- 版本号单一来源：`src/dedupe_cleanup/version.py`，同步 `pyproject.toml` 与 `CHANGELOG.md`。
- 产物 schema 变更必须递增 `SCHEMA_VERSION` 并更新 `docs/artifact-schema.md`。
- 新增命令必须：更新 `cli.py`、`docs/cli-reference.md`，并在 `tests/test_v2.py` 加临时目录用例。
- 提交前跑：`python -m unittest discover -s tests -p "test_v2.py" -v`。

# 产物契约（schema 2.0）

设计目标：任何 Agent / 脚本只读产物就能理解全局状态，不需要调用内部 API，也不依赖任何平台会话。

## 1. 通用 JSON envelope

`--workdir` 下所有 JSON 产物（除少量命令专属结果文件）都带以下顶层字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| `schema_version` | string | 固定 `"2.0"`；不兼容变更时递增 |
| `generated_at` | string | UTC `YYYY-MM-DDTHH:MM:SSZ` |
| `tool_version` | string | 如 `"2.0.0"` |
| `tool` | string | `"dedupe-cleanup"` |
| `kind` | string | 产物类型，如 `scan` / `analyze` / `delete_list` / `verify` |
| `scope` | object | 至少含 `roots`；部分产物含 `quarantine_dir` |
| `hash_algo` | string | `blake2b-128 (head 256KiB screening + full file)` |
| `counts` | object | 该命令的统计数字 |
| `checksum` | object | `algo / target / value / verified / message` |
| `status` | string | `ok / complete / partial / failed / dry-run / unverified` |

`schema.validate()` 会检查必填字段、版本一致性和 `status` 合法性；不符时退出码 3。

## 2. stdout 结果对象

`--json` 时 stdout 为单个对象；`--jsonl` 时每行一条记录。两者都含：

```
schema_version, tool_version, tool, command, workdir, status, counts,
message, artifacts[], next, exit_code
```
另可附加 `scope / quarantine_dir / confirm_token / problems` 等命令专属字段。`stderr` 只承载进度文本。

## 3. JSONL 记录

每行一个对象，自带 `schema_version` 与 `tool_version`，可独立流式消费。容忍坏行（跳过而非崩溃）。

| 文件 | 每行字段 |
|---|---|
| `files.jsonl` | `path, size, mtime` |
| `scan_errors.jsonl` | `error` |
| `scan_progress.jsonl` | `root, files, bytes, status` |
| `duplicates.jsonl` | `group_id, hash, size, copies, wasted_bytes, paths[]` |
| `delete_list.jsonl` | `path, size, group_id, hash, keep, reason, drive` |
| `state.jsonl` | `src, dst, size, hash, group_id, quarantine_dir, ts, status, reason` |
| `delete_log.jsonl` | 与 `state.jsonl` 同步写入的全量动作日志 |
| `rollback.jsonl` | `src, dst, status, reason, action` |

## 4. 产物清单

| 文件 | 产出命令 | 说明 |
|---|---|---|
| `scan.json` / `files.jsonl` / `scan_errors.jsonl` / `scan_progress.jsonl` | scan | 只读元数据 |
| `duplicates.json` / `duplicates.jsonl` | analyze | `duplicates.json` 额外内嵌 `groups[]` |
| `delete_list.json` / `delete_list.jsonl` / `manifest.sha256` | build-list | `delete_list.json` 额外带 `policy` |
| `dry_run.json` | dry-run | 含 `problems[]`、`manifest_check`、`rehash` |
| `quarantine_preview.json` / `quarantine_result.json` | quarantine | 预览/执行结果 |
| `state.jsonl` / `delete_log.jsonl` / `rollback.jsonl` | quarantine / restore / purge | 状态机唯一真相 |
| `restore_result.json` / `restore_failed_report.json` | restore | 恢复报告 |
| `verify.json` | verify | 含 `details{}` 各分类明细（每类最多 1000 条） |
| `report.json` / `report.md` | report | 机器/人类可读汇总 |
| `purge_result.json` | purge | 含 `confirm_token` |

`manifest.sha256` 为 sha256sum 兼容格式：`<64位hex>  delete_list.jsonl`。任何会动文件的命令（quarantine / dry-run / verify / purge）都会先校验它；篡改、过期或缺失 → 退出码 3。

## 5. 状态机

```
pending ──> moved ──> restored ──> moved ...
   │           │
   │           └──> purged（终态，不可逆）
   └──> skipped / failed
```

- `pending`：清单中但尚未处理（只在清单里体现，不预先写入 state）。
- `moved`：已移入隔离目录，可 `restore`。
- `skipped`：执行前校验未通过（missing / size-changed / protected / reparse-point / outside-scan-scope / target-already-exists）。
- `failed`：移动或恢复抛异常，同时写 `rollback.jsonl`。
- `restored`：已恢复原位；不算"已完成"，允许再次 `quarantine --apply`。
- `purged`：永久删除完成，终态。

幂等判据：`moved / skipped / purged` 视为已完成，重跑自动跳过。恢复能力只取决于 `state.jsonl` 中的 `src`/`dst`，与平台无关。

## 6. 校验算法

- 判重：`BLAKE2b-128`，先按精确大小分组（跳过 0 字节），再对头部 `DEDUPE_QUICK`（默认 256 KiB）哈希初筛，最后全文件哈希定案。
- 清单完整性：`SHA-256`（`manifest.sha256`）。
- 确认 token：`SHA-256(normcase(workdir)|normcase(quarantine_dir)|"v2-purge")[:16]`。

`blake2b-128` 的 128 位摘要在几十万文件规模下碰撞概率可忽略；如需更高保证，可在 `dry-run --rehash` 之外对 `duplicates.jsonl` 的组做独立 MD5/CRC 抽检交叉验证（方法论见 `legacy/v1/references/methodology.md`）。

# CLI 参考（v2.0.0）

全局：`dedupe-cleanup [--version] [--json] [--jsonl] <command> [options]`
免安装等价形式：`PYTHONPATH=src python -m dedupe_cleanup ...`

`--json` / `--jsonl` / `--quiet` 可放在子命令前或后。`--json` 让 stdout 输出单个 JSON 结果对象；`--jsonl` 输出可流式消费的 JSONL；默认输出人类可读摘要。**所有进度与诊断信息写入 stderr**，不污染 stdout。

所有命令都需要 `--workdir`：产物目录，必须在扫描范围与隔离目录之外。

---

## 退出码（稳定契约）

| 码 | 名称 | 含义 | Agent 应做什么 |
|---|---|---|---|
| 0 | OK | 成功 | 按 `next` 继续 |
| 1 | RUNTIME_ERROR | 通用运行错误 | 停止并报告 `message` |
| 2 | USAGE_ERROR | 参数错误 / 安全规则拒绝 | 修正参数，不要重试相同参数 |
| 3 | ARTIFACT_INVALID | 产物缺失、schema 不符、清单校验失败 | 重新执行上游命令，勿用 `--skip-manifest-check` 绕过 |
| 4 | PARTIAL_FAILURE | 部分条目失败 | 查看 `state.jsonl` 的 `failed` 与 `rollback.jsonl` |
| 5 | CONFIRMATION_REQUIRED | 危险操作缺确认 | 向用户解释，不要自动补标志 |
| 6 | NOTHING_TO_DO | 幂等跳过（已完成 / 无待处理项） | 视为成功，继续下一步 |
| 7 | STATE_DRIFT | 双向核对发现状态漂移 | 立即建议 `restore`，禁止继续 |
| 8 | PERMISSION_DENIED | 权限不足 | 提示管理员/ACL，不要重试 |
| 9 | RESUME_CONFLICT | 续跑状态冲突（保留码） | 检查 `scan_progress.jsonl` |
| 10 | UNSUPPORTED | 不支持的平台/场景 | 见 `docs/risks.md` |

---

## scan

只读元数据扫描，产出 `files.jsonl`、`scan.json`、`scan_errors.jsonl`、`scan_progress.jsonl`。

```
--roots "D:\;E:\;F:\"   显式根，; 或 , 分隔
--all-drives             Windows 下自动枚举所有本地固定盘
--exclude "C:\"          排除盘符/根（可多个，; 分隔）
--include-removable      连同可移动盘一起枚举
--exclude-dir NAME       额外跳过的目录名（可重复）
--force                  忽略"已完成"状态重新扫描
--resume                 从 scan_progress.jsonl 续跑，跳过已完成的根
```

`--all-drives` 与 `--roots` 至少给一个，否则退出码 2。默认跳过 `$RECYCLE.BIN`、`System Volume Information` 及所有 reparse point（符号链接/ junction / 云占位目录）。

幂等：已完成的扫描再次调用返回 6；`--force` 重扫；`--resume` 只补未完成的根（**不会发现已完成根里的新增文件**，要发现新文件用 `--force`）。

## analyze

三级判重（大小分组 → 头部 256 KiB → 全文件 BLAKE2b-128），产出 `duplicates.json` 与 `duplicates.jsonl`。

```
--workers N     并发哈希线程数（默认取 DEDUPE_WORKERS，缺省 6）
--force         忽略"已完成"状态重新分析
```

环境变量：`DEDUPE_WORKERS`、`DEDUPE_CHUNK`（全哈希块大小，默认 4 MiB）、`DEDUPE_QUICK`（头部初筛大小，默认 256 KiB）。

## build-list

从重复组生成 `delete_list.jsonl` + `delete_list.json` + `manifest.sha256`。只读，不改动源盘。

```
--keep-policy first|newest|oldest|prefer-root   保留策略（默认 first，路径字典序）
--prefer-root "F:\"                            prefer-root 时优先保留该根下副本
--cross-drive-only                             仅处理跨盘重复组
--extensions ".jpg,.png"                       只处理指定扩展名（默认全部文件）
--min-size N                                   忽略小于 N 字节的组
```

每组恰好保留一个 `keep`，其余列入清单；每行含 `path / size / group_id / hash / keep / reason / drive`。

## dry-run

校验清单是否仍有效，**不改动任何文件**，产出 `dry_run.json`。

```
--rehash                 额外重算全文件哈希（更慢但更严格）
--skip-manifest-check    跳过 sha256 校验（不推荐，仅诊断用）
```

逐条检查：文件存在、非 reparse point、非系统保护路径、在扫描范围内、大小一致、（可选）哈希一致。问题条目写入 `dry_run.json` 的 `problems`。

## quarantine

把清单中的文件**移动**到隔离目录，保留原目录结构于 `<隔离目录>/<盘符>/<相对路径>`。

```
--quarantine-dir DIR    必填，必须在所有扫描根、workdir、系统目录、盘根之外
--apply                 真正执行；不带则只产出 quarantine_preview.json（只读预览）
--limit N               每批最多处理 N 条（分批执行）
--resume                声明式参数；续跑本就是默认行为
--rehash                移动前重算全哈希
--skip-manifest-check   跳过清单校验（不推荐）
```

执行前强制 `manifest.sha256` 校验；逐条记录到 `state.jsonl` 与 `delete_log.jsonl`，失败写入 `rollback.jsonl`。同盘用 rename，跨盘用 copy2 + 大小校验 + 删除源，**绝不覆盖已存在的目标**。

幂等：状态为 `moved / skipped / purged` 的条目自动跳过；`restored` 的条目允许再次移动。

## restore

从 `state.jsonl` 恢复，跨平台通用，不依赖任何 Agent 会话或回收站。

```
--only-failed    只生成失败/回滚报告（restore_failed_report.json），不移动文件
--limit N        最多恢复 N 条
```

仅处理 `status=moved` 且隔离文件仍在、源路径为空的条目；成功后追加 `restored`，冲突记录 `skipped`，异常写 `rollback.jsonl`。

## verify

双向核对，产出 `verify.json`。分类：`moved_ok / still_present / missing_from_state / pending / unexpected_moves / failed / restored / purged / keeps_missing`，并检查每组 `keep` 是否仍存在。

出现 `unexpected_moves`、`still_present`、`keeps_missing` → 退出码 7；有 `failed` / `missing_from_state` → 4；否则 0。

## report

汇总 `scan / duplicates / delete_list / state / verify` 生成 `report.json` 与 `report.md`。`--format json|md|both`（默认 both）。

## purge

**唯一会永久删除文件的命令，默认不可达。** 只删除 `status=moved` 且隔离目录中确实存在的文件。

```
--quarantine-dir DIR          必填
--print-token                 打印确认 token 并退出（不删任何东西）
--danger-permanent-delete     门槛 1
--i-understand-irreversible   门槛 2
--confirm TOKEN               门槛 3，token = sha256(workdir|quarantine_dir|"v2-purge")[:16]
--skip-verify-check           跳过"verify 必须干净"检查（强烈不推荐）
--limit N
```

默认要求 `verify.json` 状态为 `ok` 且 `unexpected_moves / still_present / keeps_missing` 全为 0，否则退出码 7。

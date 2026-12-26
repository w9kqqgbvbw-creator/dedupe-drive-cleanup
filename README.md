# dedupe-drive-cleanup

**平台无关、Agent 友好的全盘 / 多盘重复文件安全去重 CLI。**

v2.0.0 起，本项目是一个标准 Python 命令行工具，**不依赖 WorkBuddy 或任何 AI Agent 平台**。Claude Code、Codex、Cursor、OpenClaw、CI 脚本、以及直接在终端里操作的普通用户，用的是同一套命令、同一套产物、同一套安全规则。

> 从一次真实整盘整理中提炼：约 16.6 万文件、3.8 万重复组、4.2 万条待删清单，最终核对「0 误删 / 0 漏删 / 0 主副本丢失」。示例全部脱敏，不含真实路径、姓名或账号。

---

## 特性

| | |
|---|---|
| **三级判重漏斗** | 按大小分组 → 头部 256 KiB BLAKE2b-128 初筛 → 全文件 BLAKE2b-128 定案；机械盘上避免整盘读两遍 |
| **可审阅、可校验** | `delete_list.jsonl` + `manifest.sha256`，篡改或过期清单会被拒绝执行 |
| **安全默认值** | 除 `purge` 外所有命令默认只读；`quarantine` 不带 `--apply` 只是预览；执行动作是**移动**而非删除 |
| **通用恢复** | 恢复只依赖 `state.jsonl`，不依赖任何平台会话、回收站或注册表 |
| **断点续跑 / 幂等** | 中断后重跑自动跳过已完成项；重复执行不产生重复动作 |
| **稳定机器接口** | `--json` / `--jsonl`、统一产物 schema、固定退出码、stdout 机器可读 / stderr 进度 |
| **零第三方依赖** | 仅 Python 标准库，`>=3.8`；Windows 7 SP1 / 8.1 / 10 / 11、Linux、macOS |

---

## 安装

```bash
pip install .                 # 安装后得到 dedupe-cleanup 命令
# 或免安装直接用：
PYTHONPATH=src python -m dedupe_cleanup --help
# 或开发模式：
pip install -e .
```

验证：`dedupe-cleanup --version` → `dedupe-cleanup 2.0.0 (schema 2.0)`。

---

## 快速开始（完整安全流程）

`WORK` 是产物目录，`Q` 是隔离目录，**两者必须在扫描范围之外**。

```bash
# 1) 只读元数据扫描：自动枚举全部本地固定盘，或显式给多个根
dedupe-cleanup scan --workdir D:\dedupe\work --all-drives --exclude "C:\"
#    等价：dedupe-cleanup scan --workdir D:\dedupe\work --roots "D:\;E:\;F:\"

# 2) 三级判重
dedupe-cleanup analyze --workdir D:\dedupe\work

# 3) 生成清单（可加 --extensions ".jpg,.png" 只处理图片）
dedupe-cleanup build-list --workdir D:\dedupe\work --keep-policy prefer-root --prefer-root "F:\"
#    只清跨盘备份、不动盘内整理：追加 --cross-drive-only

# 4) 执行前核对（不改任何文件）
dedupe-cleanup dry-run --workdir D:\dedupe\work --rehash

# 5) 预览 → 真正移动（不是删除）
dedupe-cleanup quarantine --workdir D:\dedupe\work --quarantine-dir "E:\quarantine"
dedupe-cleanup quarantine --workdir D:\dedupe\work --quarantine-dir "E:\quarantine" --apply

# 6) 双向核对 + 出报告
dedupe-cleanup verify  --workdir D:\dedupe\work
dedupe-cleanup report  --workdir D:\dedupe\work

# 后悔了：一键恢复（只依赖 state.jsonl）
dedupe-cleanup restore --workdir D:\dedupe\work
```

Agent 接入时给每个命令加 `--json`，解析 stdout 的 `status` / `counts` / `exit_code`；或用 `--jsonl` 做流式消费。

**永久删除是独立的、默认不可达的命令**（仅在隔离文件已通过 `verify` 后可用）：

```bash
TOKEN=$(dedupe-cleanup purge --workdir D:\dedupe\work --quarantine-dir "E:\quarantine" --print-token --json)
dedupe-cleanup purge --workdir D:\dedupe\work --quarantine-dir "E:\quarantine" \
  --danger-permanent-delete --i-understand-irreversible --confirm "$TOKEN"
```

---

## 命令一览

| 命令 | 作用 | 改动文件？ |
|---|---|---|
| `scan` | 只读元数据扫描，可 `--resume` / `--force` | 否 |
| `analyze` | 三级判重，产出重复组 | 否 |
| `build-list` | 生成带 sha256 校验的删除清单 | 否 |
| `dry-run` | 校验清单是否仍有效 | 否 |
| `quarantine` | 移动文件到隔离目录（`--apply` 才生效） | 是（移动） |
| `restore` | 从隔离目录恢复 | 是（移动） |
| `verify` | 双向核对 0 误动 / 0 漏动 / 主副本丢失 | 否 |
| `report` | 生成 report.json / report.md | 否 |
| `purge` | 永久删除已隔离文件（三重门槛） | **是（不可逆）** |

完整参数见 [docs/cli-reference.md](docs/cli-reference.md)，退出码与产物契约见 [docs/artifact-schema.md](docs/artifact-schema.md)。

---

## 目录结构

```
dedupe-drive-cleanup/
├── AGENTS.md                     # 给 AI Agent 的硬性操作规则
├── CHANGELOG.md
├── README.md
├── LICENSE                       # MIT
├── pyproject.toml                # 统一入口 dedupe-cleanup
├── src/dedupe_cleanup/
│   ├── cli.py                    # argparse 子命令 + 退出码
│   ├── commands/                 # 9 个子命令实现
│   └── core/                     # schema/config/hashing/paths/artifacts/state/safety/output
├── docs/
│   ├── agent-integration.md      # 各 Agent 接入规范
│   ├── cli-reference.md
│   ├── artifact-schema.md
│   ├── compatibility.md
│   └── risks.md                  # 风险清单 + 明确不支持场景
├── examples/                     # Claude Code / Codex / Cursor / OpenClaw / 纯 CLI
├── optional/workbuddy/SKILL.md   # 可选 WorkBuddy 薄适配层（非运行依赖）
├── legacy/v1/                    # v1.x 原始脚本与文档（归档，不再维护）
└── tests/test_v2.py              # 临时目录端到端测试
```

---

## 兼容性、实测与不支持场景

- 运行矩阵、机械盘 / 云盘占位文件的实测结论见 [docs/compatibility.md](docs/compatibility.md)。
- 明确不支持的场景（加密容器、去重卷、正在写入的文件、符号链接目标等）见 [docs/risks.md](docs/risks.md)。
- v1.x 脚本仍保留在 `legacy/v1/`，**不再维护**，新用户不要使用。

## 许可证

MIT — 见 [LICENSE](LICENSE)。

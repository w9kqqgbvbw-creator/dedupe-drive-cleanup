# dedupe-drive-cleanup

**Windows 大批量重复文件安全去重与空间回收** —— 一套可复核、可断点续跑、可审计的流程，同时是一个 WorkBuddy Skill。

A safe, reviewable, resumable workflow for cleaning duplicate photos, videos and backup copies on Windows. Ships as both a reusable skill (`SKILL.md`) and a set of dependency-free Python scripts.

> 从一次真实的整盘整理中提炼：约 16.6 万文件、3.8 万重复组、4.2 万条待删清单，最终核对「0 误删 / 0 漏删 / 0 主副本丢失」。所有示例均已脱敏，不含任何真实路径、姓名或账号。

---

## 为什么需要它

普通的「重复文件查找器」在几十万文件、几百 GiB 的备份盘上会遇到三类问题：

1. **慢**：全文件哈希等于把整块盘读一遍，机械盘上耗时以小时计、磁盘 100% 占用。
2. **险**：只按文件名/大小判重会误删；删完没有双向核对，误删了也不知道。
3. **坑**：在 AI Agent 会话内删除，可能被「安全删除」机制逐文件复制副本到系统盘，出现「一删数据盘、系统盘就变红变满」。

本项目分别用**三级判重漏斗**、**可审阅清单 + 保留副本校验 + 双向核对**、**会话外执行入口**来解决。

---

## 快速开始

环境：Windows + Python 3.9+（仅标准库，无第三方依赖）。

```bash
# 1) 只读元数据扫描（输出 files.jsonl，可作核对基线）
python scripts/scan_dupes.py "X:\\" "D:\\work\\dedupe" scan

# 2) 三级判重（大小分组 -> 头部 256KiB -> 全文件 BLAKE2b-128）
python scripts/scan_dupes.py "X:\\" "D:\\work\\dedupe" analyze

# 3) 生成清单：review_list.csv 供人审阅，delete_list.csv 供执行
python scripts/build_delete_list.py "D:\\work\\dedupe\\duplicates_report.json" "D:\\work\\dedupe"

# 4) 人工审阅并确认口径后，在【AI 会话之外】双击 scripts/run_cleanup.bat
#    默认 dry-run；命令行传 apply 才真正删除
#    run_cleanup.bat "D:\\work\\dedupe\\delete_list.csv" apply

# 5) 删除后双向核对
python scripts/verify_cleanup.py "X:\\" "D:\\work\\dedupe\\delete_list.csv" --baseline "D:\\work\\dedupe\\files.jsonl"
```

也可以直接调用删除脚本：

```bash
python scripts/cleanup_outside.py "D:\\work\\dedupe\\delete_list.csv" --dry-run
python scripts/cleanup_outside.py "D:\\work\\dedupe\\delete_list.csv" --apply --trash
```

`X:\` 与 `D:\work\dedupe` 均为占位符，按实际情况替换。

---

## 目录结构

```
dedupe-drive-cleanup/
├── SKILL.md                       # WorkBuddy 技能主文件（触发条件 + 工作流）
├── README.md                      # 本文件
├── LICENSE                        # MIT
├── .gitignore
├── references/
│   ├── methodology.md             # 方法论、原理、API 对照、踩坑详解
│   └── safety-checklist.md        # 分阶段安全检查单
└── scripts/
    ├── scan_dupes.py              # 只读扫描 + 三级判重
    ├── build_delete_list.py       # 生成审阅清单与待删清单
    ├── cleanup_outside.py         # 会话外删除（默认 dry-run）
    ├── verify_cleanup.py          # 双向核对
    └── run_cleanup.bat            # Windows 双击入口
```

安装为 WorkBuddy 技能：把整个目录复制到 `~/.workbuddy/skills/dedupe-drive-cleanup/`。

---

## 安全设计（请务必阅读）

| 设计 | 作用 |
|---|---|
| 扫描阶段 100% 只读 | 只写 `files.jsonl` 与报告，绝不动源文件 |
| 三级哈希判重 | 同大小 + 前 256 KiB + 全文件 BLAKE2b-128；另用 MD5 抽检交叉验证 |
| 每组保留一份 | 默认保留路径最短的一份，可切 `--policy oldest` |
| 删除前逐条校验 `keep` 存在 | 保留副本缺失就跳过，绝不删掉唯一一份 |
| 默认 dry-run | 不带 `--apply` 只预演；bat 双击默认也是预演 |
| 会话外执行 | 规避 Agent Safe-Delete 备份放大与批量删除保护锁 |
| 小批量 + 进度落盘 | 默认每批 10 个，中断可续跑 |
| 双向核对 | 漏删、主副本丢失、误删、意外新增，四项一起验 |
| 路径 `norm()` 规范化 | 消除大小写/分隔符差异造成的假「误删」 |

**回收站不是备份**：配额会自动清除较早记录，大批量删除时不要依赖它做可还原保障。需要可还原请先另做独立备份。

**估算占盘用 `GetCompressedFileSizeW`**：云盘按需同步/稀疏占位文件的 `st_size` 是逻辑大小，可能是真实占盘的几十倍。

详细原理见 [`references/methodology.md`](references/methodology.md)，逐项检查单见 [`references/safety-checklist.md`](references/safety-checklist.md)。

---

## 已知坑点速查

| 现象 | 根因 | 处理 |
|---|---|---|
| 删数据盘文件，系统盘变红/变满 | 会话 Safe-Delete 逐文件复制副本到会话备份目录 | 会话外脚本执行 |
| 大批量删除中途卡死 | 批量删除保护锁 | 分批 + 每批校验 + 断点续跑 |
| `SHFileOperationW` rc=2 但文件没了 | 返回码不严谨 | 以文件存在性为判据 |
| 送回收站后找不回 | 回收站配额清除旧记录 | 不把回收站当唯一备份 |
| 哈希扫描机械盘极慢 | 全文件哈希 I/O 放大 | 大小分组 + 头部初筛 + 适度并发 |
| 断点续跑从 0 重来 | 进度加载逻辑错 | 进度每批写盘，启动打印 `resume_from` |
| 全盘核对出现大量假「误删」 | 路径大小写/分隔符不一致 | `norm()` 并排除系统目录 |
| 云盘迁移后空间没变 | 按逻辑大小估算占位文件 | `GetCompressedFileSizeW` |
| `Clear-RecycleBin` 卡住 | 大回收站枚举慢 | `SHEmptyRecycleBinW` |
| bat 报 Python was not found | 命中 WindowsApps 占位符 | 指定解释器绝对路径 |

---

## 低功耗运行

- 并发默认 6（`DEDUPE_WORKERS`），全文件哈希分块 4 MiB（`DEDUPE_CHUNK`），头部初筛 256 KiB（`DEDUPE_QUICK`）。
- 元数据 JSONL 流式写入，不把十几万条记录攒在内存里。
- 每 20000 条 / 每批打印一次进度，避免长时间无输出。
- 机械盘不要盲目提高并发，寻道抖动会让吞吐反而下降。

---

## 许可与免责

MIT License，见 [LICENSE](LICENSE)。

本项目的删除脚本具有破坏性，**作者与贡献者不对数据丢失负责**。使用前请务必：审阅清单、先跑 dry-run、确认保留副本、保留独立备份、执行双向核对。技能与脚本以「原样」提供，不附带任何明示或暗示担保。

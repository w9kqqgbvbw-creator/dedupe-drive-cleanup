---
name: dedupe-drive-cleanup
display_name: 全盘/多盘图片文件去重与安全清理
display_name_en: Whole-Machine Image Deduplication & Safe Cleanup
description: "在 Windows 上做全盘/多盘的图片文件去重（照片、截图、视频缩略图、备份副本），支持自动枚举所有本地固定盘与跨盘重复。适用于用户要求「扫描重复图片」「照片去重」「删除重复图片」「全盘去重」「释放磁盘空间」「核对有没有误删」时使用。按文件内容而非文件名判重：三级哈希（大小分组→头部初筛→全文件哈希）、只读扫描、人类确认清单、保留副本存在校验、会话外执行删除、双向核对，并规避 AI 会话 Safe-Delete 备份放大、回收站配额、按需同步文件占盘估算等已知坑点。兼容 Win7/Win10/Win11。"
description_zh: "Windows 全盘/多盘图片文件去重：三级哈希判重、可审阅清单、保留副本校验、会话外删除、双向核对，兼容 Win7/10/11。"
description_en: "Safe whole-machine image deduplication on Windows: 3-stage content hashing, reviewable manifests, kept-copy verification, out-of-session deletion, two-way verification, Win7/10/11 compatible."
category: 系统与文件管理
version: 1.1.1
author: WorkBuddy
license: MIT
---

# 全盘/多盘图片文件去重与安全清理（dedupe-drive-cleanup）

面向**图片/照片类文件**的去重：按文件内容（而非文件名、拍摄时间或肉眼相似度）判定是否为同一份副本。

把「扫描 → 判重 → 出清单 → 确认 → 删除 → 核对」固化成一套**可复核、可断点续跑、可审计**的流程。
**扫描范围是全盘/多盘通用**：可自动枚举本机所有本地固定盘，也可指定任意多个根目录，跨盘重复同样能被识别。
核心信条：**只读扫描优先，删除必须可解释；任何一个消失的文件，都要能在待删清单里找到它。**

## 何时使用

- 用户要求扫描整台电脑/多个磁盘/某个大目录里的重复文件、统计数量与可释放空间
- 用户要求删除重复照片/视频/备份副本、释放磁盘空间
- 用户要求核对「删干净没有」「有没有误删」
- 用户要求低功耗运行（机械盘、笔记本、不希望占满 CPU/内存）

## 硬性安全红线（任何情况下不得跳过）

1. **扫描阶段 100% 只读**。只写元数据 JSONL 和报告，绝不改、绝不删源文件。
2. **删除前必须产出人类可审阅的清单**（CSV，含 `del` 与 `keep` 两列），并由用户明确确认口径。
3. **每组至少保留一份**。删除前逐条校验「对应保留文件确实存在」，否则跳过该文件。
4. **默认 dry-run**。`cleanup_outside.py` 不带 `--apply` 时只预演并打印统计。
5. **小批量 + 断点续跑**。分批 10～200 个，每批校验、记录进度，中断后可续。
6. **优先回收站**；只有用户明确要求且已核对回收站内容后，才清空回收站。
7. **删除后必须双向核对**：清单内仍存在数、保留副本缺失数、清单外消失数。

完整检查单见 `references/safety-checklist.md`。

## 标准流程

### 阶段 1｜元数据扫描（只读、可续跑、全盘/多盘）

```bash
# A) 自动枚举本机所有本地固定盘（推荐「全盘」口径）
python scripts/scan_dupes.py "D:\\work\\dedupe" scan --all-drives

# B) 显式指定多个根，用 ; 或 , 分隔
python scripts/scan_dupes.py "D:\\work\\dedupe" scan --roots "X:\\;Y:\\;Z:\\Photos"

# C) 全盘但排除系统盘 / 某些盘
python scripts/scan_dupes.py "D:\\work\\dedupe" scan --all-drives --exclude "C:\\;G:\\"
```

- 盘符枚举用 Win32 `GetLogicalDrives` + `GetDriveTypeW`（仅 `DRIVE_FIXED`，`--include-removable` 可纳入可移动盘），Win7/10/11 一致。
- 扫描范围写入 `scan_config.json`（`roots` / `exclude` / 时间），核对阶段用 `--config` 直接复用，避免范围不一致。
- `os.walk` + `onerror` 收集 `path / size / mtime`，写 JSONL（一行一条），多根合并为同一份清单。
- 跳过 **reparse point**（符号链接、联接点、云同步占位目录），避免循环与重复计数。
- 跳过 `$RECYCLE.BIN`、`System Volume Information` 等系统目录。
- 低功耗：并发默认 6、4 MiB 分块、每 20000 条打印一次进度；机械盘不要盲目加大并发。
- **必须显式给出 `--all-drives` 或 `--roots`**，不指定范围时脚本直接拒绝运行，避免误扫。

### 阶段 2｜三级判重（关键性能设计）

```bash
python scripts/scan_dupes.py "D:\\work\\dedupe" analyze
```

| 级别 | 判据 | 目的 |
|---|---|---|
| ① 大小分组 | `st_size` 相同 | 把候选集从十几万缩到几万 |
| ② 头部初筛 | 前 256 KiB 的 BLAKE2b-128 | 排除「同大小不同内容」，避免全文件读 |
| ③ 全文件哈希 | 整文件 BLAKE2b-128（digest_size=16） | 最终判定，冲突概率可忽略 |

**交叉验证**：随机抽若干组，用另一种算法（如 MD5）独立复算，全部一致才算判据可信。
不要用「文件名相似」「修改时间接近」「缩略图看起来一样」当判重依据。

输出 `duplicates_report.json`：总文件数、重复组数、重复文件数、可释放字节、按浪费空间降序的分组明细。

### 阶段 3｜生成待删清单与保留策略

```bash
python scripts/build_delete_list.py "D:\\work\\dedupe\\duplicates_report.json" "D:\\work\\dedupe" --policy shortest --prefer-root "X:\\"
```

- 默认策略 `shortest`：**每组保留路径最短的一份**（通常是最规整、最靠近根目录的那份）。
- 可选 `oldest`：保留 mtime 最早的一份。
- **跨盘场景用 `--prefer-root`**：当一组副本分布在多个盘时，优先在指定盘（通常是主数据盘）里挑保留文件，再套用 `shortest`/`oldest`；避免把主盘原件删掉、只留备份盘副本。
- **`--cross-drive-only`**：只处理跨盘重复组，忽略同一盘内部的重复（全盘扫描后想「只清跨盘备份、不动盘内整理」时用）。
- 输出 `review_list.csv`（供人审阅，含大小、类别、保留文件）与 `delete_list.csv`（两列 `del,keep`，供删除脚本）；类别会标注 `cross-drive duplicate` / `same-drive duplicate`。
- 清单必须可解释：每条待删都能回答「它和谁重复、为什么删它不删另一个」。

### 阶段 4｜人类确认

向用户报告：重复组数、冗余副本数、可释放空间、判重方法、保留策略、抽检结果。
**在用户明确确认前，不得进入删除阶段。** 口径有分歧时，重新生成清单而不是边删边改。

### 阶段 5｜会话外删除（本项目最重要的坑）

> **坑：在 AI 会话内删除，可能触发会话级 Safe-Delete 保护——每删 1 个数据盘文件，就把完整副本复制到系统盘的会话备份目录。结果「一删数据盘、系统盘就变红变满」。**
> 换 `os.remove` / `DeleteFileW` / `SHFileOperationW` / PowerShell `Remove-Item` 都绕不过；短时间大量删除还会触发批量删除保护锁。

**正确做法**：把删除做成一个**由用户双击、在 AI 会话之外运行**的独立脚本 + `.bat` 入口。

```bash
# 会话外、先预演
python scripts/cleanup_outside.py "D:\\work\\dedupe\\delete_list.csv" --dry-run
# 用户确认后真正执行
python scripts/cleanup_outside.py "D:\\work\\dedupe\\delete_list.csv" --apply
```

Windows 双击入口：`scripts/run_cleanup.bat`（默认 dry-run，需手动改为 apply）。

其它 Windows 删除要点：
- `SHFileOperationW` 返回 `rc=2` 也可能**实际已删除** → 以「文件是否消失」为唯一成功判据。
- 回收站配额会自动清除较早记录，大批量删除时「可还原」承诺**不成立**，不要依赖它做备份。
- 清空回收站用 `ctypes.windll.shell32.SHEmptyRecycleBinW(None, "X:\\", 0x1|0x2|0x4)`；PowerShell `Clear-RecycleBin` 在大回收站会卡住。
- `.bat` 里不要直接写 `python`：可能命中 WindowsApps 占位符报 "Python was not found"。用环境变量 `PYTHON_EXE` 指定解释器绝对路径，或先探测再回退。

### 阶段 6｜双向核对

```bash
python scripts/verify_cleanup.py "D:\\work\\dedupe\\delete_list.csv" --config "D:\\work\\dedupe\\scan_config.json" --baseline "D:\\work\\dedupe\\files.jsonl"
# 也可 --roots "X:\\;Y:\\" 显式指定；不指定范围时只做清单级检查
```

必须同时验证四项，任一非零都要停下来查：
1. 清单内**仍存在**的待删文件数 = 0
2. 清单内**对应保留文件缺失**数 = 0
3. 删除前后全盘比对，**清单之外消失**的文件数 = 0（误删判据）
4. 无意外新增文件

路径比对前统一 `norm()`：大小写、分隔符、`\\?\` 前缀、首尾空白；并排除 `$RECYCLE.BIN`、`System Volume Information`。

### 阶段 7｜收尾与占盘估算

- 清空回收站**前**先盘点 `$R` 实体文件来源，确认全部是本次冗余副本；旧 `$I` 记录无实体时清空不丢数据。
- **估算占盘必须用 `GetCompressedFileSizeW`**，不要用 `os.stat().st_size`：云盘按需同步/稀疏/占位文件的标称逻辑大小可能是真实占盘的几十倍，照逻辑大小估算「迁移能腾出多少空间」会严重高估。
- 系统盘缓存清理只做纯缓存类（Temp 旧文件、浏览器 Cache、缩略图缓存、崩溃转储），不碰个人数据；关闭休眠需 UAC 提权（`powercfg -h off`，可 `powercfg -h on` 恢复）。

## 已知坑点速查

| 现象 | 根因 | 处理 |
|---|---|---|
| 删数据盘文件，系统盘变红/变满 | 会话 Safe-Delete 逐文件复制副本到会话备份目录 | 会话外脚本执行；并清理残留备份目录 |
| 大批量删除中途卡死 | 批量删除保护锁 | 分批 + 每批校验 + 断点续跑 |
| `SHFileOperationW` rc=2 但文件没了 | 返回码不严谨 | 以文件存在性为判据 |
| 送回收站后找不回 | 回收站配额自动清除旧记录 | 不把回收站当唯一备份，先做核对 |
| 哈希扫描机械盘极慢 | 全文件哈希 I/O 放大 | 大小分组 + 头部初筛 + 适度并发 |
| 断点续跑从 0 重来 | 进度未落盘/加载逻辑错 | 进度 JSON 每批写盘，启动时读取 |
| 全盘核对出现大量「误删」 | 路径分隔符/大小写不一致 | `norm()` 规范化并排除系统目录 |
| 云盘迁移后空间没变 | 占位文件按逻辑大小估算 | `GetCompressedFileSizeW` 测真实占盘 |
| `Clear-RecycleBin` 卡住 | 大回收站枚举慢 | `SHEmptyRecycleBinW` |
| bat 报 Python was not found | 命中 WindowsApps 占位符 | 指定解释器绝对路径 |

更完整的原理说明见 `references/methodology.md`。

## Windows 版本兼容性

| 系统 | 结论 | 说明 |
|---|---|---|
| **Windows 11 / 10** | ✅ 完全可用（推荐） | 全部 API 与长路径行为均为当前主线；Python 3.8～3.13 均可 |
| **Windows 8.1 / 8** | ✅ 可用 | 与 Win10 相同 API 集合 |
| **Windows 7 (SP1)** | ✅ 可用，但需 Python 3.6～3.8 | 官方支持 Win7 的最后一个 Python 是 **3.8.x**（3.9+ 已放弃 Win7）；建议 3.8.10，并先装 KB2533623 |

**依赖清单（都是 Win7 起就有的老 API，无 .NET / PowerShell 版本要求）**：
`GetLogicalDrives`、`GetDriveTypeW`、`GetFileAttributesW` + `FILE_ATTRIBUTE_REPARSE_POINT`、`SHFileOperationW`、`SHEmptyRecycleBinW`、`GetCompressedFileSizeW`、`powercfg -h off`；Python 侧只用标准库（`ctypes`、`hashlib.blake2b` 需 3.6+、`os.walk`、`csv`、`json`、`concurrent.futures`）。

差异与注意：
- **云盘按需同步占位文件**（`IO_REPARSE_TAG_CLOUD`）是 Win10 1709+ 才有的，Win7 上不存在；跳过 reparse point 的逻辑在 Win7 上无害，只是不会遇到。「标称大小 ≠ 真实占盘」的坑主要出现在 Win10/11。
- **长路径**：`SHFileOperationW`（`--trash`）不支持 `\\?\` 前缀、受 MAX_PATH 260 限制；超长路径建议不用 `--trash`，直接用默认 `os.remove`（Python 3.6+ 在 Windows 会自动处理长路径）。
- **中文路径**：Python 3.6+ 在 Windows 用宽字符 API，中文路径正常；bat 全 ASCII 且用 `chcp 65001`，Win7 的 cmd UTF-8 显示怪癖不影响功能。
- `--trash` 在 Win7 上可用，但回收站配额行为与新版略有差异；仍不要把回收站当备份。
- 全盘扫描含系统盘时文件数量巨大且权限错误多，建议 `--exclude` 系统盘，或只做只读盘点、不删系统盘文件。

## 脚本一览

| 文件 | 作用 | 破坏性 |
|---|---|---|
| `scripts/scan_dupes.py` | 全盘/多盘只读扫描 + 三级判重（`--all-drives` / `--roots` / `--exclude`） | 无（只读） |
| `scripts/build_delete_list.py` | 生成审阅清单与待删清单（`--policy` / `--prefer-root` / `--cross-drive-only`） | 无 |
| `scripts/cleanup_outside.py` | 会话外删除（默认 dry-run，CSV 内为绝对路径，天然跨盘） | **有**（需 `--apply`） |
| `scripts/verify_cleanup.py` | 多根双向核对（`--config` / `--roots` / `--baseline`） | 无 |
| `scripts/run_cleanup.bat` | Windows 双击入口 | 默认无 |

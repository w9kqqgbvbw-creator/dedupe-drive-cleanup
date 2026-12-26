# Cursor 接入示例

1. 把 `AGENTS.md` 内容并入 `.cursorrules`（或项目规则文件），保证 Agent 遵守红线。
2. 在 Cursor 的 Agent 终端里安装并运行：

```bash
pip install -e .
dedupe-cleanup --version
dedupe-cleanup scan --workdir /tmp/w --roots /data --json
```

3. 对 Agent 的典型指令：

> 读取 `docs/cli-reference.md`，用 `dedupe-cleanup` 完成只读检查链路（scan → analyze → build-list → dry-run → verify → report），每步解析 `--json` 的 `exit_code`，把 `report.md` 的内容摘要给我。不要执行任何带 `--apply` 或 `purge` 的命令。

Cursor 场景下特别适合：
- 让 Agent 打开 `delete_list.jsonl` 与 `duplicates.jsonl` 做人眼抽查；
- 用 `--jsonl` 把结果喂给脚本画重复分布图；
- 修改 `tests/test_v2.py` 后让 Agent 跑 `python -m unittest discover -s tests -p "test_v2.py" -v` 验证。

规则红线同 `AGENTS.md`，不因 IDE 不同而放宽。

# Codex 接入示例

Codex 通过命令行执行工具驱动，无需任何插件。把 `AGENTS.md` 放到工作目录根即可作为规则来源。

```bash
pip install .
# 一条只读链路（可直接作为 Codex 的任务提示词）
dedupe-cleanup scan       --workdir /tmp/w --roots /data --json
dedupe-cleanup analyze    --workdir /tmp/w --json
dedupe-cleanup build-list --workdir /tmp/w --json
dedupe-cleanup dry-run    --workdir /tmp/w --json
```

**推荐的任务提示词（自包含）**：

> 使用 dedupe-cleanup 对 `/data` 做重复文件检查。所有命令追加 `--json`，只解析 stdout 的 JSON，检查 `exit_code`；非 0/6 立即停止并报告 `message`。依次执行 scan → analyze → build-list → dry-run，最后用中文汇总 `counts`。不要执行 quarantine、restore、purge，不要修改任何源文件。

结构化输出解析（Codex 生成脚本时可用）：

```python
import json, subprocess
p = subprocess.run(["dedupe-cleanup", "analyze", "--workdir", "/tmp/w", "--json"],
                   capture_output=True, text=True)
r = json.loads(p.stdout)
assert r["exit_code"] in (0, 6), r["message"]
print(r["counts"]["duplicate_groups"], r["counts"]["wasted_bytes"])
```

`--jsonl` 适合把 `state.jsonl` 类结果直接流式传给下游处理。

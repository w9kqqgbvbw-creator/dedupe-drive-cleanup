# OpenClaw / 通用工具型 Agent 接入示例

OpenClaw 一类以「工具调用 + shell 执行」为核心的 Agent，可直接把每个子命令注册为一个工具动作，或用单个 `exec` 工具调用 CLI。

**工具契约（建议）**：

```
name: dedupe_cleanup
input: { "args": ["scan", "--workdir", "/tmp/w", "--roots", "/data", "--json"] }
output: stdout 为单个 JSON 对象；stderr 为进度文本
```

执行封装（伪代码）：

```python
def dedupe_step(args):
    out = exec(["dedupe-cleanup", *args, "--json"])
    obj = json.loads(out.stdout)
    if obj["exit_code"] not in (0, 6):
        return {"ok": False, "error": obj["message"], "code": obj["exit_code"]}
    return {"ok": True, "counts": obj["counts"], "next": obj["next"]}
```

**状态机式编排**（适合有 workflow 能力的 Agent）：

```
scan(0/6) → analyze(0/6) → build-list(0) → dry-run(0)
   → [人工确认闸门] → quarantine 预览 → quarantine --apply
   → verify(0) → report(0)
   → 若 verify=7 → restore
```

闸门必须是**人在回路**：Agent 不得自动跨越到 `--apply`。`purge` 不注册为自动工具，只在用户明确要求时由用户自己执行。

所有平台共用 `AGENTS.md` 的红线；`--json` 结果里的 `next` 字段可直接驱动状态转移。

# Agent 接入指南

v2.0.0 的设计前提：**CLI 就是集成层**。Agent 不需要导入 Python 包、不需要插件、不需要某个平台的会话上下文。只要能执行命令行并解析 JSON，就能安全驱动全流程。

## 统一接入范式

```
1. 执行: dedupe-cleanup <command> ... --json
2. 单独捕获 stdout（JSON）与 stderr（进度文本）
3. 解析 stdout: exit_code / status / counts / artifacts / next / message
4. exit_code != 0 → 停止，把 message 原样报告给用户
5. exit_code == 0 或 6 → 按 next 进入下一步
```

要点：
- **不要**把 stderr 拼进 JSON 解析器。
- `next` 字段给出推荐的下一个命令名。
- `--jsonl` 适合需要流式消费的场景（stdout 每行一条记录）。
- `--quiet` 可关掉 stderr 进度（CI 中用）。

## 标准流程（可直接复制给任何 Agent）

```bash
W=/tmp/dedupe-work
Q=/tmp/dedupe-quarantine
dedupe-cleanup scan        --workdir "$W" --roots "/data/photos" --json
dedupe-cleanup analyze     --workdir "$W" --json
dedupe-cleanup build-list  --workdir "$W" --extensions ".jpg,.png" --json
dedupe-cleanup dry-run     --workdir "$W" --json
dedupe-cleanup quarantine  --workdir "$W" --quarantine-dir "$Q" --json
# ↑ 到这一步必须停下来，把 counts 展示给用户并等待明确确认
dedupe-cleanup quarantine  --workdir "$W" --quarantine-dir "$Q" --apply --json
dedupe-cleanup verify      --workdir "$W" --json
dedupe-cleanup report      --workdir "$W" --json
```

大批量时给 `quarantine --apply --limit 500` 分批，每批后跑一次 `verify`；中断后直接重跑同一命令即可续跑（幂等）。

## 退出码决策表

| exit_code | Agent 行为 |
|---|---|
| 0 / 6 | 继续下一步（6 = 幂等跳过，属正常） |
| 3 | 上游产物缺失或被篡改：重新执行上游命令，**不要**加 `--skip-manifest-check` |
| 4 | 有失败项：展示 `state.jsonl` 的 `failed` 与 `rollback.jsonl` |
| 5 | 缺确认：解释原因，**不要**自动补危险标志 |
| 7 | 状态漂移：立即建议 `restore`，禁止继续 `purge` |
| 8 | 权限问题：报告给用户，不重试 |
| 其他 | 停止并展示 `message` |

## 各平台怎么接

| 平台 | 接入方式 | 示例文件 |
|---|---|---|
| Claude Code | shell 工具 + `AGENTS.md`/`CLAUDE.md` 规则 | `examples/claude-code.md` |
| Codex | 命令行执行 + 结构化输出解析 | `examples/codex.md` |
| Cursor | Agent 终端 + 规则文件 | `examples/cursor.md` |
| OpenClaw | 工具调用 / shell 执行 | `examples/openclaw.md` |
| 普通用户 / CI | 直接终端 / GitHub Actions | `examples/plain-cli.md`、`examples/agent-workflow.sh` |
| WorkBuddy（可选） | 薄适配层 `optional/workbuddy/SKILL.md` | 非运行依赖 |

各平台**共用同一份规则**：`AGENTS.md`。建议把它复制/软链为 `CLAUDE.md`、`.cursorrules` 或对应平台的规则文件；内容不需要针对平台改写。

## Agent 必须遵守的红线（摘要）

1. 不用 `rm`/`del`/`os.remove` 直接删源盘文件。
2. `quarantine --apply` 前必须展示清单摘要并取得用户明确确认。
3. 不代替用户调用 `purge`、不代填三重确认标志、不猜测 token。
4. 清单校验失败时报告，而不是绕过。
5. `verify` 返回 7 时立即转向 `restore`。

完整规则见仓库根目录 `AGENTS.md`。

## 最小解析示例（Python，供 Agent 生成脚本时参考）

```python
import json, subprocess, sys

def step(*args):
    p = subprocess.run(["dedupe-cleanup", *args, "--json"],
                       capture_output=True, text=True)
    obj = json.loads(p.stdout)
    print(p.stderr, file=sys.stderr, end="")
    if obj["exit_code"] not in (0, 6):
        raise SystemExit("%s failed: %s" % (obj["command"], obj["message"]))
    return obj

step("scan", "--workdir", "/tmp/w", "--roots", "/data")
step("analyze", "--workdir", "/tmp/w")
r = step("build-list", "--workdir", "/tmp/w")
print(r["counts"])
```

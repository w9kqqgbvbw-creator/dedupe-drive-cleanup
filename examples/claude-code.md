# Claude Code 接入示例

1. 把仓库根目录 `AGENTS.md` 复制为 `CLAUDE.md`（或在其顶部加一行 `@AGENTS.md` 引用）。
2. 安装 CLI：`pip install .`
3. 在对话中直接描述意图，Claude Code 会用 shell 工具执行：

```
请用 dedupe-cleanup 检查 /data/photos 下的重复图片，只做只读流程，
把汇总用中文告诉我。workdir 用 /tmp/dedupe-work。
```

Claude Code 应执行的命令序列（每步加 `--json`）：

```bash
dedupe-cleanup scan       --workdir /tmp/dedupe-work --roots /data/photos --json
dedupe-cleanup analyze    --workdir /tmp/dedupe-work --json
dedupe-cleanup build-list --workdir /tmp/dedupe-work --extensions ".jpg,.png" --json
dedupe-cleanup dry-run    --workdir /tmp/dedupe-work --json
```

若要继续清理，必须先停下来把 `counts` 展示给你并等待确认，然后才允许：

```bash
dedupe-cleanup quarantine --workdir /tmp/dedupe-work --quarantine-dir /tmp/dedupe-q --json
dedupe-cleanup quarantine --workdir /tmp/dedupe-work --quarantine-dir /tmp/dedupe-q --apply --json
dedupe-cleanup verify     --workdir /tmp/dedupe-work --json
```

规则要点见 `AGENTS.md`：不代填 `purge` 的三重确认、不绕过 manifest 校验、`verify` 返回 7 立即建议 `restore`。

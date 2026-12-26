# 纯命令行 / CI 示例

不依赖任何 Agent 平台，直接在终端或 CI 里跑。

## Windows（PowerShell / CMD）

```bat
pip install .
dedupe-cleanup scan --workdir D:\dedupe\work --all-drives --exclude "C:\"
dedupe-cleanup analyze --workdir D:\dedupe\work
dedupe-cleanup build-list --workdir D:\dedupe\work --extensions ".jpg,.png"
dedupe-cleanup dry-run --workdir D:\dedupe\work
type D:\dedupe\work\report.md
```

## Linux / macOS

```bash
pip install .
dedupe-cleanup scan --workdir /tmp/w --roots "/data;/mnt/backup"
dedupe-cleanup analyze --workdir /tmp/w
dedupe-cleanup verify --workdir /tmp/w
```

注意：非 Windows 不支持 `--all-drives`，必须显式 `--roots`。

## GitHub Actions（只读检查，永不改动源文件）

```yaml
name: dedupe-audit
on: [workflow_dispatch]
jobs:
  audit:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.11' }
      - run: pip install .
      - name: unittest
        run: python -m unittest discover -s tests -p "test_v2.py" -v
      - name: readonly audit
        run: |
          dedupe-cleanup scan --workdir /tmp/w --roots ./fixtures --json
          dedupe-cleanup analyze --workdir /tmp/w --json
          dedupe-cleanup build-list --workdir /tmp/w --json
          dedupe-cleanup dry-run --workdir /tmp/w --json
          dedupe-cleanup report --workdir /tmp/w --json
```

`--quiet` 可关掉进度输出；`exit_code` 非零时 CI 步骤会失败（CLI 会把退出码透传给 shell）。

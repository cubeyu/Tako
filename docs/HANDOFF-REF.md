# HANDOFF-REF：命令速查

> 从 `docs/HANDOFF.md` 拆出来的一份：主文件已经逼近单文件推送上限（connector 对单文件约 23 KB），命令这类只增不减的内容放这里，主文件只留结论与判据。
>
> 路径与端口一律以主文件 §1（两台机器）为准；坐标、判据看主文件 §5–§7。
>
> **镜像现状（2026-12-17 实测）**：下面命令里的 `ghfast.top` **已死**（NXDOMAIN，VIBEBOOK 默认 DNS 与 223.5.5.5 都「名称不存在」，`vm` 侧无 A 记录、代理 CONNECT 502）。现在能用的是 `gh-proxy.com`（全量 15 MB / 109 s ≈ 139 KB/s，sha256 与 release 一致），备 `ghproxy.net`（≈100 KB/s）。换法是 `ghfast.top` → `gh-proxy.com`，路径原样保留；主文件 §10 第 10 条记着这件事，等用户点头再改 §4。

```bash
# 最新代码
curl -sSL -o /tmp/tk.tar.gz https://codeload.github.com/cubeyu/Tako-Win/tar.gz/refs/heads/main

# 最新包（看有没有新构建）
curl -sSIL -A "Mozilla/5.0" https://ghfast.top/https://github.com/cubeyu/Tako-Win/releases/download/tako-win-preview/Tako-win-x64.zip

# CI 状态
curl -sSL -A "Mozilla/5.0" https://github.com/cubeyu/Tako-Win/actions/workflows/shell.yml | grep -o '"workflowRuns":.*'  | head -c 4000

# ci.json 版（限速时改走代理：https://gh-proxy.com/https://api.github.com/...）
curl -sSL -A "Mozilla/5.0" "https://gh-proxy.com/https://api.github.com/repos/cubeyu/Tako-Win/actions/runs?per_page=5" \
  | grep -o '"id": *[0-9]*\|"conclusion": *"[a-z]*"\|"head_sha": *"[0-9a-f]\{7\}"' | head -30

# 某次运行的日志（拿编译错误原文，别猜）
curl -sSL "https://ghfast.top/https://api.github.com/repos/cubeyu/Tako-Win/actions/runs/<run_id>/logs" -o /tmp/r.zip \
  && unzip -o -q /tmp/r.zip -d /tmp/r && sed -n '/E0[0-9]*/,+18p' '/tmp/r/0_Compile the shell.txt' | sed 's/\x1b\[[0-9;]*m//g'

# 单文件比对（判断「远端到底有没有落地」，比 raw 可靠：raw 有 CDN 缓存）
curl -sSL -H 'Accept: application/vnd.github.raw' \
  "https://gh-proxy.com/https://api.github.com/repos/cubeyu/Tako-Win/contents/docs/HANDOFF.md?ref=main" -o /tmp/HANDOFF.remote.md

# freefall 素材（集成本身）
python scripts/fetch-freefall.py --help

# 离线渲染形态
python3 /tmp/goocheck.py
```

日志里带 ANSI 色码，不 `sed` 掉会看不清；错误是分层的，语法错修完才会露出类型错，一轮可能只前进一层，别因为「又报错」就以为改错了。

## 推送通道备忘

- 单文件 ≤23 KB → connector `create_or_update_file`（改已有文件先 `get_file_contents` 拿 blob sha）。
- 多文件/大文件 → 改 `.github/sync-goo.trigger` 首行的 CDN URL，让 `sync assets` 去拉，**必然多一次构建**。
- 只改 `docs/**` 不触发 `Windows shell`（`shell.yml` 的 `paths` 只有 `shell/**`、`windows/**`、`Sources/brain/**`、`.github/workflows/shell.yml`）。

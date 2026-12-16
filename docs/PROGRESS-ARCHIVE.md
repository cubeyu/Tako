# Tako-win 进度归档

> `docs/PROGRESS.md` 只留最近几段（推送通道对单文件约 23 KB 上限）；更早的按时间顺序沉到这里，新→旧。接手时先读 `HANDOFF.md` 与 `PROGRESS.md` 顶部，需要考古再来这里。

## 2026-12-16 23:45 CST

- **构建状态刷新**：上一基线 run 77（`49829544130`，head `70a9128b`，15,134,412 B / 15:16:33 GMT）不变。本轮我推的 `b7e933c9`（office.py 的 runtime 开关）→ `sync assets` run 17 **success** → head `9d34ebc0` → `Windows shell` **run 78（`49833534102`）success**，`15:30:31 → 15:33:43 GMT`；新包 `Tako-win-x64.zip` **15,147,824 B / Wed, 16 Dec 2026 15:33:38 GMT**，包内 `tako-shell.exe` 9,213,952 B。
- **issue / PR**：open issue **0**、open PR **0**，空跑，不开 PR、不 merge。
- **goo clamp 真机读数（VIBEBOOK，我自己跑的，被测包 = run 77 产物，下载 15,134,412 B 与 release 一致）**：脚本 `verify-edge.ps1` / `verify-edge2.ps1` 先 `SetProcessDpiAwareness(2)` + `SetProcessDPIAware()` 再取数，所以下面全是物理像素。屏幕报 **2560×1440**（未声明 DPI 时为 1707×960，一律不算数）。
  - goo 窗口实测 **270×270 物理** —— 即 180 点 × 150%，坐实了 `GOO_SIZE=180` 被当成物理宽度用是错的（差 90 px）。
  - `park_in_workarea`：`2272,1035 270×270`，右缘 **2542 = 2560 − 18**（`EDGE 12 × 1.5`）。旧代码会是 2368..2638，出屏 78 px。
  - 吸附 clamp：Ctrl 拖到右侧窗口（帧 right=**2571**，已经探出屏幕 11 px）的右半边松手，`follow_loop` 读数 `2290,549 270×270`，**x+width = 2560，右侧余量 0 px**。旧代码会算成 x=min(2571, 2560−180)=2380 → 右缘 2650，出屏 **90 px**。左右两侧都对得上公式 `clamp(wl, wr − w)`。
  - 同帧面板为 `630×1368`（= 420×1.5 / 912×1.5），DPI 换算也与实测一致。
  - 截图：`pkg-r77\S-verify.png`（2560×1440 全屏）、`pkg-r77\T-goo-crop.png`（320×320 特写，压扁的身体紧贴屏幕右缘，右侧没有被切）。
- **office.py 接到开关位**：`brain_runtime` 读 `CONFIG.get("runtime")`，只有值为 `claude` 时才 `from claude_runtime import ClaudeRuntime, find_claude`；缺省 / `codex` 走原来那行不变，默认路径零行为变化（新 import、新进程、新失败面都不引入）。ACP 那条（`current()` → `AcpRuntime`）优先级不变。
  - 干净 venv（Python 3.13.16，无 site-packages 外部包）实测：无 `runtime` 键 → `import office` 通过，`brain_runtime(None)` 返回 `CodexRuntime`，`claude_runtime` 始终不在 `sys.modules`；`runtime=claude` → 返回 `ClaudeRuntime`，可执行文件解析到沙箱里的 `claude.exe`，模块此时才被 import，`process` 仍为 None（没起进程）；`runtime=codex` → `CodexRuntime`，`claude_runtime` 未 import。
  - `claude_runtime.py` 里没有 `ANTHROPIC_API_KEY`、没有 `.credentials`、没有 urllib/socket/http 导入，`os.environ` 只在起子进程处整体透传（1 处），导入期无网络、无 key 读取。
- **它真的进了包（不是“文件在仓库里”）**：run 77 的 `brain\Tako.exe` = 3,282,588 B，二进制里搜不到 `claude_runtime`；run 78 的 `brain\Tako.exe` = 3,295,024 B（+12,436），能搜到 `claude_runtime`，`codex_runtime` / `office` / `settings` / `first_run` 同样能搜到作对照。结论：PyInstaller 的静态分析会跟进函数体里的 import，不需要 `--hidden-import`；包体积 15,134,412 → 15,147,824 的 +13,412 B 就是它。
- **遗留风险**：① Anthropic 出网未解决（`no_credential` / HTTP 403 unsupported region），`runtime=claude` 真跑会在 `start()` 处报 `agent_missing` 或 403，属预期，真机验收不做；② `work_area()` 仍只读主显示器（`SPI_GETWORKAREA`），副屏吸附会按主屏边界夹；③ puddle 的 `STATES` 数值与 `attachMix` 混合系数属另一路，本轮未动，`goo.rs` 只动了 clamp 与 `panel_height` 的下限换算；④ VERSION 仍 **0.3.20**。

## 2026-12-16 23:20 CST

- **构建状态**：`Windows shell` run 76（`49824146891`，head `aa80d349`，sync 提交；其父为 `fe2b1ced`「goo: the press into the frame mirrors with the side the window is on」）**success**，`14:48:03 → 14:51:31 GMT`；run 75（`49822633163`，`298226ba`，父 `19104f4f`）同样 success；本轮唯一的红是 run 73（`49818945256`，`4486b85`）：`goo.rs:322` E0308，`PhysicalSize::new(panel_w as u32, want_h)` 两侧类型不一致，补 `want_h as u32` 成 `f4e5aae` 后 run 74（`49819571121`）转绿。
- **本轮新构建**：sync 触发 `b076a6d`（goo 单位换算 + `claude_runtime.py` + 本文件）→ `sync assets` run 16 **success** → head `70a9128b` → `Windows shell` run 77（`49829544130`）**success**，`15:12:36 → 15:16:37 GMT`，`Build` / `Freeze the brain` / `Upload the shell` / `Put it where people download it` 全绿。
- **包基线**：`Tako-win-x64.zip` **15,134,412 B / Wed, 16 Dec 2026 15:16:33 GMT**（run 77）；上一包 15,131,847 B / 14:51:31 GMT（run 76）。release API 的 `size` 与 HEAD `content-length` 一致。包内 `Tako-win\tako-shell.exe` 是壳，`Tako-win\brain\Tako.exe` 是启动器，两者不要混。
- **issue / PR**：open issue **0**、open PR **0**，没有可分诊到 `shell/src-tauri` 的缺陷，本轮不开 PR、不 merge，也不顺手改 main 上的既有实现。
- **goo 坐标单位核实：结论是先前有一半的“出屏”来自真实的单位错误，不能只归因于截图坐标系**。坐标空间本身是对的——`work_area()` 走 `SystemParametersInfoW(SPI_GETWORKAREA)`、`outer_position` / `outer_size` / `frame_rect` 返回物理像素，`set_position(PhysicalPosition)` 也是物理像素。错的是**夹取时用的尺寸**：`GOO_SIZE = 180` 是页面点数，而 goo 窗口在 `tauri.conf.json` 里就是 180 **逻辑**点，150% 缩放下实际 270 物理像素；`follow_loop` 与 `park_in_workarea` 却拿 180 当物理宽度 clamp，`wr - 180` 只能保证右边 180 像素在屏内，剩下 90 像素依旧出屏，`side < 0` 时 `rect.left - 180` 也会让身体多压进窗口 90 像素。已加 `goo_box()`（优先读 `outer_size()` 真值，读不到才回退 `GOO_SIZE × ui_scale`）供两处 clamp 复用，`EDGE` 与 30 的边距一并按 scale 换算；同类问题还有 `panel_height` 的 360 下限（物理值少乘了 scale），改成点数换算。
- **Claude Code runtime**：新增 `Sources/brain/claude_runtime.py`（376 行，只用标准库），接口与 `codex_runtime.py` 逐项对齐。**未接线**（本轮尚未接）：`office.py` 的开关位未动，真实对话仍卡 Anthropic 区域封锁。
- VERSION 未动，仍 **0.3.20**。

## 2026-12-16 22:05 CST

- 面板右侧被裁（用户截图 `b30qskubVZ`：卡片里“DeepSeek、通义千问、Kimi、智谱等，粘贴就…”在窗口右缘断掉）。两层根因都已修：
  1. `shell/src-tauri/src/goo.rs::place_panel` 把 420 当成**物理像素**设窗口（`PhysicalSize::new(420, …)`）。在 125% 缩放下这个窗口只有 336 CSS px，而 `side.html` 的卡片是 360 CSS px → 右缘被切掉 24 px，句子的尾巴就没了。改成按 `GetDpiForWindow` 换算的 420 **点**（`bridge::ui_scale`）。
  2. `shell/src-tauri/src/main.rs` 的 `PANEL_SHIM` 把 `{open:next, wanted:width}` 这条消息丢掉了，窗口永远停在出生尺寸，用 grip 拖宽也不会变。现在 `wanted` 转给新命令 `bridge::panel_width`：按 DPI 换算、夹在页面的 280..712、按工作区右缘收；改完尺寸再调 `goo::refit_panel` 把面板贴回被吸附窗口的边。
- `goo.rs` 里 `landed` 走的 state：`notify_landed(app, true)` → `window.tako.landed(true)`（`goo.rs:417-421`）→ `goo-5-main.js:179` 的 `landed(stuck)` 只置 `attached = true`，**没有调用 `setState`**。三条触手不是状态，是 `attachMix` 驱动的 `drawGrip()`（`goo-5-main.js:35` 缓动、`:90` 绘制）。

## 2026-12-16 21:33 CST

- CI 转绿：run 69（`49807724525`，head `864b001c`，来自 sync 提交 `e6c062f`）**success**，13:27:47 → 13:31:01，`Build` / `Upload the shell` / `Put it where people download it` 全绿。上一轮的红（run 68 `49799223318`、run 65 `49795451247`）根因都已落地：`hands::serve(handle.clone(), …)` 解 E0382，`PANEL_SHIM` 改 `r##"…"##` 解 raw string 截断。
- 新包：`Tako-win-x64.zip` **15,128,358 B**，`Last-Modified Wed, 16 Dec 2026 13:30:56 GMT`（上一包 15,141,188 B / 12:17:04 GMT）。
- Claude Code runtime 探测完成（VIBEBOOK，claude **2.1.348**）：`-p` / `--output-format stream-json` / `--input-format stream-json` / `--resume <id>` / `--session-id <uuid>` 全部支持；stream-json 实测 schema：
  - `{"type":"system","subtype":"init"}`：`session_id`、`cwd`、`tools[]`、`mcp_servers`、`model`、`permissionMode`、`apiKeySource`、`claude_code_version`
  - `{"type":"assistant"}`：`message.{id,model,role,content[],stop_reason,usage}`、`session_id`、`uuid`、`parent_tool_use_id`、`is_api_error_message`
  - `{"type":"result"}`：`subtype`、`is_error`、`result`（正文）、`session_id`、`num_turns`、`total_cost_usd`、`usage`、`api_error`、`terminal_reason`
- 但 Claude 上游在本机不可用，详见「进行中」。

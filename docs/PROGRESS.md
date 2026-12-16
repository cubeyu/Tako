# Tako-win 开发进度

> 每次构建心跳自动更新本文件。最后的更新时间和证据都写在最上面。
>
> **接手先读 [`HANDOFF.md`](./HANDOFF.md)**：两台机器怎么切、一轮心跳的七步命令、推送通道、坐标与缩放约定、形态代码地图、每条验收怎么判、PowerShell 五个坑、不许碰的清单，都在那里。本文件只记「这一轮变了什么」，不重复命令。

## 2026-12-17 04:42 CST

- **构建（连推五次，全绿）**：`Windows shell` run 81（`49884042992`，head `8652cf2f`，父 `402fbb18`「panel: let the page size its own window」）success `19:24:53 → 19:28:08 GMT`；run 82（`49887184749`，`6f9012d5`，父 `40611a93`「panel: be born at the page's own width (365)」）success `19:40:02 → 19:43:14`；run 83（`49887438109`，`53402706`，父 `e97ce21f`）success `19:41:13 → 19:45:39`；run 84（`49894960942`，`62006588`，父 `bbd67080`）success `20:17:13 → 20:19:56`；**run 85（`49897708651`，`911bf58a`，父 `45976760`）success `20:30:36 → 20:33:20 GMT`**。对应 `sync assets` run 20–24 全 success。
- **包**：`Tako-win-x64.zip` **15,146,346 B / Wed, 16 Dec 2026 20:33:15 GMT**（run 85）。release API 的 `size`（15,146,346）与 HEAD `content-length` 一致。
- **本轮改了什么（同一件事的三次迭代，都是「拖不动」打出来的）**：
  1. run 83（`e97ce21f`）：光标进体内时 `set_ignore_cursor_events(false)` 让窗口接管鼠标 → **拖不动**。
  2. run 84（`bbd67080`）：改成方窗内任意位置按下即起拖，并每 5 s 写 `%TEMP%\tako-drag.log` → **能拖，但松手不吸附**。
  3. run 85（`45976760`）：删掉接管鼠标那套，方窗**全程**穿透；起拖条件去掉 `control` → `down && !was_down && inside`。**拖动与吸附同时成立，不用按 Ctrl。**
- **两条反面证据（真机验过，已写进 HANDOFF §6「拖动的硬纪律」）**：① 窗口一旦接管鼠标，松手时 `WindowFromPoint` 打到章鱼自己，`eligible` 判自己 → 永远不吸附；② `set_ignore_cursor_events(false/true)` 会重写 exstyle 并丢掉 `WS_EX_NOACTIVATE`（实测 `0x080C0138 → 0x000C0138`）。
- **main 上核对（本轮按 `contents` + `Accept: application/vnd.github.raw` 直读 `shell/src-tauri/src/goo.rs`，22,643 B）**：`set_ignore_cursor_events(true)` 只剩起窗那一处（:70），没有切换；`:200` 为 `if down && !was_down && inside {`（无 `control`）；`drag_log()`(:157) 落 `std::env::temp_dir()/tako-drag.log`，行格式 `tick inside=… control=… down=… dragging=… rect=…`，与文档一致。
- **真机读数（VIBEBOOK，run 85 产物）**：拖动前 goo `2272,1035`；**不按 Ctrl** 拖到 `(1200,400)` 松手 → goo `302,205`（吸附成立，side=-1）、panel `1988,198 548x540 vis=True exstyle=0x00040118`；goo exstyle 全程 `0x080C0138`（NOACTIVATE 保住）。截图 `pkg-r85\D85-full.png`、`pkg-r85\D85-panel.png`；脚本 `drag83.ps1 -Tag X -Out <dir> -TX 1200 -TY 400`（不按 Ctrl）；`stuck77.ps1` 降级为旧版（需 Ctrl）。
- **issue / PR**：open issue **0**、open PR **0**，空跑。
- **结论**：验收表里「能拖」「能吸附」两条在 run 85 上第一次同时成立，且不需要修饰键。本轮只改文档（`docs/HANDOFF.md`：§4 脚本表、§6 第 1 步、新增「拖动的硬纪律」；`docs/PROGRESS.md`：本节），**没动代码、没走 sync、不产生新构建**。
- **遗留**：① 面板「点击不通」——panel 出现在 `1988,198` 但能否点、点 `#fold` 能否缩回，仍未验（HANDOFF §10 第 3/4 条）；② 下轮遇到「拖不动」先看 `%TEMP%\tako-drag.log` 的 `rect` / `inside` / `down` 三列，别再猜；③ 「吸附形态是一滩泥」仍不合格；④ 其余同 HANDOFF §10。

## 2026-12-17 00:10 CST

- **构建**：run 79（`49840356484`，head `e62c0fda`）success，`16:01:18 → 16:03:35 GMT`（`sync assets` run 18，输入 `2e7aa82e`）。包 `Tako-win-x64.zip` **15,145,887 B / Wed, 16 Dec 2026 16:03:30 GMT**（上一包 15,147,824 B / 15:33:38 GMT）。release API 的 `size` 与 HEAD `content-length` 一致。**注意：本段本身就是一次 sync 推送（`docs/PROGRESS.md` + `docs/HANDOFF.md`），它必然再触发一次 shell 构建；代码未动，新包应与 run 79 等价（判据看 exe 字节数，不看 zip 大小），下一轮顺手核掉即可。**
- **本轮改了什么**：无代码改动，只有用户推的文档（`docs/HANDOFF.md` 新增、`docs/PROGRESS.md` 改）；sync 自身会显式起一次构建，所以多了 run 79。commit `2e7aa82e` → sync 提交 `e62c0fda`。
- **包体积不能当代码变化判据（本轮新证据）**：解包 run 79 后 `Tako-win\tako-shell.exe` = **9,213,952 B**、`Tako-win\brain\Tako.exe` = **3,295,024 B**，与 run 78 的两个 exe 字节数完全一致；zip 却从 15,147,824 掉到 15,145,887（−1,937 B）。所以那 1,937 B 只来自 zip 元数据/压缩抖动。**判代码有没有变，看 exe 大小或二进制串（`Select-String`/`Contains`），不要看 zip 大小。**
- **包健康**：`brain\Tako.exe` 里 `claude_runtime`、`codex_runtime`、`office`、`first_run` 四个串仍全部命中，run 78 的 `office.py` runtime 开关没有被这次重建丢掉。
- **真机读数**：未变（本轮无代码改动，未在 VIBEBOOK 重跑；沿用 run 77 的 clamp 读数：`park` 右缘 2542、吸附 `2290,549 270×270` 余量 0 px）。
- **下载通道实测（VIBEBOOK，`curl.exe`）**：**`ghfast.top` 已经不解析**——`Resolve-DnsName ghfast.top` 与 `-Server 223.5.5.5` 都回「DNS 名称不存在」，`curl` 报 `(6) Could not resolve host`；在 `vm` 上同样取不到 A 记录，出网代理 `CONNECT` 直接 502。**域名级失效，不是本机 DNS 抖动，也不是临时慢。**
  - 可用：**`gh-proxy.com` 全量拉完 15,145,887 B / 109 s（约 139 KB/s），sha256 `AAD9C076A68B7D8B5FE849195D8AA04AA95B2C4CCF3EDB4BC662DE1D0777CB5B`**，与 release `size` 一致；range 0–2 MB 测速 188 KB/s。上一轮记的「1.5 KB/s」当时成立，现在不再成立。
  - 其它：`ghproxy.net` 可用但慢（100 KB/s）；`gh.llkk.cc` 连接超时（21 s 无应答）；`github.moeyy.xyz` 域名不解析；`gh-proxy.net` 只回 302 空体；**裸 `github.com` 直连 538 B/s**（15 MB 等于拉不动）。
- **issue / PR**：open issue **0**、open PR **0**，空跑，不开 PR、不 merge。
- **结论**：run 79 绿；包内容与 run 78 等价（仅文档变更触发的重建），`office.py` 的 runtime 开关仍在包里；`docs/HANDOFF.md` 已落地 18,911 B。HANDOFF §4 里写死的默认下载命令（`ghfast.top`）已失效，本轮按「§4 属稳定内容不动」的规矩没有改它，只在 §10 追加了一条缺口，等用户决定换法。
- **遗留**：① 换下载镜像（建议 `gh-proxy.com`，备 `ghproxy.net`），改 HANDOFF §4 的步骤 1/6 与 §11 速查；② 其余九条见 HANDOFF §10，本轮逐条核对均未完成、无状态变化。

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

## 已完成

- 平台层移植：`settings.py` 加 `WINDOWS`/`%LOCALAPPDATA%\Tako`，`command()` 让 `.cmd/.bat` 走 `COMSPEC`，`hands.py` 支持 `TAKO_NO_HANDS`。
- Tauri v2 壳 + Python sidecar，`shell.yml` 可出 `Tako-win-x64.zip`。
- 章鱼窗口加 `WS_EX_LAYERED` + `SetLayeredWindowAttributes`。
- 面板 `visible: false`（启动时不再扣一个 420×700 透明窗口吃点击）。
- 章鱼窗口透明像素穿透：`set_ignore_cursor_events(true)` + 30ms 轮询光标是否落在章鱼矩形内。
- `provider.py`：Responses 不通时回退探测 `/v1/chat/completions`，通了记 `wire="chat"`；`curl` 改成 `shutil.which`。
- 八种形态：踩着 / 偷偷伸手 / 被抓包 / 贴屏幕边偷看 / 摆烂滩 / 甩到屏幕边 / 晕菜了 / 连戳墨晕逃跑。
- 侧向吸附 + 面板贴窗口对侧（`open_beside` / `place_panel`），拖窗口时章鱼和面板一起跟。
- 面板手动拖拽改成 16ms 手动跟随（`cursor()` + `left_button_down()`）。

## 进行中

- **Claude Code 当第二条 runtime：代码已就位，卡在出网。** `Sources/brain/claude_runtime.py` 已接进 `office.py` 的 `CONFIG["runtime"]` 开关，且已确认被 PyInstaller 收进 `brain\Tako.exe`；三种走法仍全在同一处失败：
  1. 裸 `claude -p "reply with OK" --output-format stream-json --verbose` → `result.api_error="no_credential"`，`result.result="Not logged in · Please run /login"`（本机 `~/.claude` 有配置，但没有 `.credentials.json`）。
  2. 加 `ANTHROPIC_API_KEY`（`LOOM_CLAUDE_API_KEY`，64 字符）→ `API Error: Request blocked before it reached Anthropic's API (HTTP 403)`，`api.anthropic.com` 直连也是 403（区域不支持）。
  3. 经 `bili claude`（billion-context 代理，`127.0.0.1:18787` MITM）→ 同一条 403。
  - 解题只有两条：区域内可用的 HTTPS 代理，或 Anthropic Messages 兼容的中转站（`ANTHROPIC_BASE_URL` + key）。
- **Claude 两条通路需定路线**：`office.py` 的 `AcpRuntime` + `@agentclientprotocol/claude-agent-acp@0.115.0`（本机 `claude` 登录）与新接的 `claude -p` stream-json 重叠，两条受同一个上游限制；目前 ACP 优先（`current()` 命中即用），未命中才看 `CONFIG["runtime"]`。
- 吸附形态：触手方案已被否，改 puddle（压扁摊在窗口边缘、接触边只剩一排压扁脚趾），`attachMix` 直接混合形状，侧别由 `window.tako.attach(±1)` 下发。
- 面板缩回章鱼体内（`fold_panel` 已接，`#fold` 的点击绑定刚加上，待真机验证）。
- 章鱼真机可见性：`WS_EX_LAYERED` 已在（实测 `exstyle=0x080C0138`，含 LAYERED + TRANSPARENT），拖动 / 吸附 / 穿透 / 透明四项已由用户真机实测通过；吸附残留（左侧黑色竖线、底部短腿）待查。

## 待办（按用户定的优先级）

1. **本地网关接入**：`http://127.0.0.1:3425/v1` 只讲 Chat Completions。代码侧已回退探测，待新包验证是否还报红字。
2. **模式/形态收尾**：`splat` 腿收不干净；`peek` 是 180px 窗口近似，真还原要全屏透明 overlay。
3. **Agent 提供方扩展**：Codex app-server、ACP 适配器、`claude -p` stream-json（已接开关，等出网）三条并存。Trae 与豆包工作没有对外 runtime 接口，不做。
4. 时间线 recorder 五个后端文件只在本地，未推远端，产物里仍是桩；`runner.rs::tick()` 还是 `TODO(wire)`。
5. `first_run.py` / `outputs.py` / `codex_tools.py` 里还有 macOS 写死路径（`/usr/bin/curl`、`qlmanage`、`sips`、`mdfind`、`/bin/zsh`）。

## 已知风险

- `VERSION` 固定在 `0.3.20`，刻意不 bump（绕开 macOS 签名发布钩子）。
- `wire_api = "chat"` 是否被当前 Codex 版本接受，未在真机验证。
- `api.github.com` 在构建机上被限速，CI 日志只能经 VIBEBOOK 取（`gh-proxy.com` 前缀）。镜像现状（2026-12-17 实测，见顶部最新一段）：`ghfast.top` 已 NXDOMAIN 作废；`gh-proxy.com` 全量 139 KB/s（15 MB / 109 s、sha256 对得上）可用，备 `ghproxy.net`（100 KB/s）；裸 `github.com` 直连 538 B/s，不可用。
- `claude` CLI 当前装在 Doubao 沙箱自带的 node 前缀下，不在 `%APPDATA%\npm`；要当长期 runtime 必须装到稳定位置，或由 `find_claude()` 的候选路径覆盖。
- goo 与 panel 的所有坐标都按物理像素夹取；`work_area()` 只读主显示器，真要多屏得换 `MonitorFromWindow` + `GetMonitorInfo`。

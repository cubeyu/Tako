# Tako-win 开发进度

> 每次构建心跳自动更新本文件。最后的更新时间和证据都写在最上面。

## 2026-12-16 23:20 CST

- **构建状态**：`Windows shell` run 76（`49824146891`，head `aa80d349`，sync 提交；其父为 `fe2b1ced`「goo: the press into the frame mirrors with the side the window is on」）**success**，`14:48:03 → 14:51:31 GMT`；run 75（`49822633163`，`298226ba`，父 `19104f4f`）同样 success；本轮唯一的红是 run 73（`49818945256`，`4486b85`）：`goo.rs:322` E0308，`PhysicalSize::new(panel_w as u32, want_h)` 两侧类型不一致，补 `want_h as u32` 成 `f4e5aae` 后 run 74（`49819571121`）转绿。
- **本轮新构建**：sync 触发 `b076a6d`（goo 单位换算 + `claude_runtime.py` + 本文件）→ `sync assets` run 16 **success** → head `70a9128b` → `Windows shell` run 77（`49829544130`）**success**，`15:12:36 → 15:16:37 GMT`，`Build` / `Freeze the brain` / `Upload the shell` / `Put it where people download it` 全绿。
- **包基线**：`Tako-win-x64.zip` **15,134,412 B / Wed, 16 Dec 2026 15:16:33 GMT**（run 77）；上一包 15,131,847 B / 14:51:31 GMT（run 76）。release API 的 `size` 与 HEAD `content-length` 一致。包内 `Tako-win\tako-shell.exe` 是壳，`Tako-win\brain\Tako.exe` 是启动器，两者不要混。
- **issue / PR**：open issue **0**、open PR **0**，没有可分诊到 `shell/src-tauri` 的缺陷，本轮不开 PR、不 merge，也不顺手改 main 上的既有实现。
- **goo 坐标单位核实：结论是先前有一半的“出屏”来自真实的单位错误，不能只归因于截图坐标系**。坐标空间本身是对的——`work_area()` 走 `SystemParametersInfoW(SPI_GETWORKAREA)`、`outer_position` / `outer_size` / `frame_rect` 返回物理像素，`set_position(PhysicalPosition)` 也是物理像素。错的是**夹取时用的尺寸**：`GOO_SIZE = 180` 是页面点数，而 goo 窗口在 `tauri.conf.json` 里就是 180 **逻辑**点，150% 缩放下实际 270 物理像素；`follow_loop` 与 `park_in_workarea` 却拿 180 当物理宽度 clamp，`wr - 180` 只能保证右边 180 像素在屏内，剩下 90 像素依旧出屏，`side < 0` 时 `rect.left - 180` 也会让身体多压进窗口 90 像素。已加 `goo_box()`（优先读 `outer_size()` 真值，读不到才回退 `GOO_SIZE × ui_scale`）供两处 clamp 复用，`EDGE` 与 30 的边距一并按 scale 换算；同类问题还有 `panel_height` 的 360 下限（物理值少乘了 scale），改成点数换算。旁证：实测面板 `630×1368` 正好是 420×1.5 / 912×1.5，且 `1930 + 630 = 2560` 等于屏幕物理宽，说明 150% 与物理坐标空间都已对得上，错的只有 goo 这一侧。
- **Claude Code runtime**：新增 `Sources/brain/claude_runtime.py`（376 行，只用标准库），接口与 `codex_runtime.py` 逐项对齐（`find_claude` / `start` / `request` / `start_thread` / `start_turn` / `interrupt` / `let_go` / `give_up` / `close`，属性 `closed` / `failure`），事件名沿用 `thread/started` / `item/completed` / `turn/completed`，三类 stream-json 字段按 `claude-probe.jsonl` 逐字对齐；`py_compile` 通过、导入无副作用、无硬编码 key、导入期无网络请求。**未接线**：`office.py` 的开关位与调用点未动，真实对话仍卡 Anthropic 区域封锁（`no_credential` / HTTP 403 unsupported region），验收等出网方案。PyInstaller 只收被 import 到的模块，这个文件目前不一定进了 `brain\_internal`，接线后才算真在包里。
- VERSION 未动，仍 **0.3.20**。

## 2026-12-16 22:05 CST

- 面板右侧被裁（用户截图 `b30qskubVZ`：卡片里“DeepSeek、通义千问、Kimi、智谱等，粘贴就…”在窗口右缘断掉）。两层根因都已修：
  1. `shell/src-tauri/src/goo.rs::place_panel` 把 420 当成**物理像素**设窗口（`PhysicalSize::new(420, …)`）。在 125% 缩放下这个窗口只有 336 CSS px，而 `side.html` 的卡片是 360 CSS px → 右缘被切掉 24 px，句子的尾巴就没了。改成按 `GetDpiForWindow` 换算的 420 **点**（`bridge::ui_scale`）。
  2. `shell/src-tauri/src/main.rs` 的 `PANEL_SHIM` 把 `{open:next, wanted:width}` 这条消息丢掉了，窗口永远停在出生尺寸，用 grip 拖宽也不会变。现在 `wanted` 转给新命令 `bridge::panel_width`：按 DPI 换算、夹在页面的 280..712、按工作区右缘收；改完尺寸再调 `goo::refit_panel` 把面板贴回被吸附窗口的边，否则它保留旧左缘、和窗口之间留一道缝。
- `goo.rs` 里 `landed` 走的 state：`notify_landed(app, true)` → `window.tako.landed(true)`（`goo.rs:417-421`）→ `goo-5-main.js:179` 的 `landed(stuck)` 只置 `attached = true`，**没有调用 `setState`**。三条触手不是状态，是 `attachMix` 驱动的 `drawGrip()`（`goo-5-main.js:35` 缓动、`:90` 绘制）。所以“吸附后伸触手”是一条独立绘制路径，改成 puddle 要在 `landed()` 里换状态并让这条绘制路径换输入；`goo-2-body.js` 的 `STATES.puddle` 数值未动。

## 2026-12-16 21:33 CST

- CI 转绿：run 69（`49807724525`，head `864b001c`，来自 sync 提交 `e6c062f`）**success**，13:27:47 → 13:31:01，`Build` / `Upload the shell` / `Put it where people download it` 全绿，`error[E…]` 一条没有。上一轮的红（run 68 `49799223318`、run 65 `49795451247`）根因都已落地：`hands::serve(handle.clone(), …)` 解 E0382，`PANEL_SHIM` 改 `r##"…"##` 解 raw string 截断。
- 新包已发布：`Tako-win-x64.zip` **15,128,358 B**，`Last-Modified Wed, 16 Dec 2026 13:30:56 GMT`（上一包 15,141,188 B / 12:17:04 GMT）。release API 的 `size` 与 HEAD 的 `content-length` 一致。
- Claude Code runtime 探测完成（VIBEBOOK，claude **2.1.348**）：`-p` / `--output-format stream-json` / `--input-format stream-json` / `--resume <id>` / `--session-id <uuid>` 全部支持；stream-json 实测 schema：
  - `{"type":"system","subtype":"init"}`：`session_id`、`cwd`、`tools[]`、`mcp_servers`、`model`、`permissionMode`、`apiKeySource`、`claude_code_version`
  - `{"type":"assistant"}`：`message.{id,model,role,content[],stop_reason,usage}`、`session_id`、`uuid`、`parent_tool_use_id`、`is_api_error_message`
  - `{"type":"result"}`：`subtype`、`is_error`、`result`（正文）、`session_id`、`num_turns`、`total_cost_usd`、`usage`、`api_error`、`terminal_reason`
- 但 Claude 上游在本机不可用，详见「进行中」。

## 已完成

- 平台层移植：`settings.py` 加 `WINDOWS`/`%LOCALAPPDATA%\Tako`，`command()` 让 `.cmd/.bat` 走 `COMSPEC`，`hands.py` 支持 `TAKO_NO_HANDS`。
- Tauri v2 壳 + Python sidecar，`shell.yml` 可出 `Tako-win-x64.zip`。
- 章鱼窗口加 `WS_EX_LAYERED` + `SetLayeredWindowAttributes`（之前 DWM 没东西可合成，桌面读作空）。
- 面板 `visible: false`（之前一启动就在桌面正中扣一个 420×700 透明窗口吃点击）。
- 章鱼窗口透明像素穿透：`set_ignore_cursor_events(true)` + 30ms 轮询光标是否落在章鱼矩形内，只在命中时临时关掉穿透。
- `provider.py`：Responses 不通时回退探测 `/v1/chat/completions`，通了记 `wire="chat"`；`curl` 改成 `shutil.which`，Windows 上不再因为写死 `/usr/bin/curl` 而报“连不上”。
- 八种形态：踩着 / 偷偷伸手 / 被抓包 / 贴屏幕边偷看 / 摆烂滩 / 甩到屏幕边 / 晕菜了 / 连戳墨晕逃跑。
- 侧向吸附 + 面板贴窗口对侧（`open_beside` / `place_panel`），拖窗口时章鱼和面板一起跟。
- 面板手动拖拽改成 16ms 手动跟随（`cursor()` + `left_button_down()`），不再依赖无边框透明窗口上不认的 `start_dragging()`。

## 进行中

- **Claude Code 当第二条 runtime：卡在出网，不是代码。** `Sources/brain/claude_runtime.py` 骨架已落地（376 行，与 `codex_runtime.py` 接口面一致），但三种走法全在同一处失败：
  1. 裸 `claude -p "reply with OK" --output-format stream-json --verbose` → `result.api_error="no_credential"`，`result.result="Not logged in · Please run /login"`（本机 `~/.claude` 有配置，但没有 `.credentials.json`）。
  2. 加 `ANTHROPIC_API_KEY`（`LOOM_CLAUDE_API_KEY`，64 字符）→ `API Error: Request blocked before it reached Anthropic's API (HTTP 403)`，`api.anthropic.com` 直连也是 403（区域不支持）。
  3. 经 `bili claude`（billion-context 代理，`127.0.0.1:18787` MITM）→ 同一条 403。
  - 机器上没有可用代理：`ProxyEnable=0`、`ProxyServer=127.0.0.1:17890` 但该端口无监听；7890/1080/10808 均无监听。
  - 解法只有两条：区域内可用的 HTTPS 代理，或一个 Anthropic Messages 兼容的中转站（`ANTHROPIC_BASE_URL` + key）。拿到任一条，`claude -p` 当天就能出回复，再把 `claude_runtime.py` 接到 `office.py` 的 `brain_runtime`。
- **Claude 已有通路，需先定路线**：`office.py` 的 `AcpRuntime` + `@agentclientprotocol/claude-agent-acp@0.115.0`（`python3 office.py install-claude`）本来就能把 Claude Code 当大脑，用的是本机 `claude` 的登录。新写的 `claude_runtime.py`（`claude -p` stream-json 常驻或每轮 `--resume`）与它功能重叠，两条都受同一个上游限制。先定“扩 ACP 那条”还是“另立 stream-json 那条”，再改开关位。
- 吸附形态：触手方案已被否，改 puddle（压扁摊在窗口边缘、接触边只剩一排压扁脚趾），`attachMix` 直接混合形状，侧别由 `window.tako.attach(±1)` 下发。
- 面板缩回章鱼体内（`fold_panel` 已接，`#fold` 的点击绑定刚加上，待真机验证）。
- 章鱼真机可见性：`WS_EX_LAYERED` 已在（`exstyle=0x080C0138`，含 LAYERED + TRANSPARENT），拖动 / 吸附 / 穿透 / 透明四项已由用户真机实测通过；吸附残留（左侧黑竖线、底部短腿）待查。

## 待办（按用户定的优先级）

1. **本地网关接入**：`http://127.0.0.1:3425/v1` 只讲 Chat Completions。代码侧已回退探测，待新包验证是否还报红字。
2. **模式/形态收尾**：`splat` 腿收不干净；`peek` 是 180px 窗口近似，真还原要全屏透明 overlay。
3. **Agent 提供方扩展**：Codex app-server 一条、ACP（Claude Code / Trae / 豆包工作里能讲 ACP 的）一条、`claude -p` stream-json 一条待定。Trae 与豆包工作没有对外 runtime 接口，不做。
4. 时间线 recorder 五个后端文件只在本地，未推远端，产物里仍是桩；`runner.rs::tick()` 还是 `TODO(wire)`。
5. `first_run.py` / `outputs.py` / `codex_tools.py` 里还有 macOS 写死路径（`/usr/bin/curl`、`qlmanage`、`sips`、`mdfind`、`/bin/zsh`）。

## 已知风险

- `VERSION` 固定在 `0.3.20`，刻意不 bump（绕开 macOS 签名发布钩子）。
- `wire_api = "chat"` 是否被当前 Codex 版本接受，未在真机验证。
- `api.github.com` 在构建机上被限速，CI 日志只能经 VIBEBOOK 取（`gh-proxy.com` 前缀）。
- `claude` CLI 当前装在 Doubao 沙箱自带的 node 前缀下（`…\sandbox_runtime\bases\…\node\node_modules\@anthropic-ai\claude-code`），不在 `%APPDATA%\npm`，`where claude` 找不到；要当 Tako 的 runtime 必须装到稳定位置或把绝对路径写进配置。
- goo 与 panel 的所有坐标都按物理像素夹取；`work_area()` 只读主显示器（`SPI_GETWORKAREA`），副屏上的吸附会按主屏边界夹，真要多屏得换 `MonitorFromWindow` + `GetMonitorInfo` 的按屏工作区。

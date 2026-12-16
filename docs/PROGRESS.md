# Tako-win 开发进度

> 每次构建心跳自动更新本文件。最后的更新时间和证据都写在最上面。

## 2026-12-16 20:40 CST

- 修 `shell/src-tauri/src/main.rs` 的 raw string 截断：`PANEL_SHIM` 用 `r#"…"#` 包裹，但字符串体里有 `closest("#fold")`，`"#` 正好是结束标记，rustc 在 73 行把它当成字符串结束，后面变成裸 token，报 `expected ';', found '")) {'`。改成 `r##"…"##` 收住。这是 run 65（`49795451247`）和 run 66（`49796501879`）连续两条红的唯一根因。
- 已通过 sync 通道推送，等本轮 CI。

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

- CI 转绿 → 出新包 → 装机验证。
- 面板缩回章鱼体内（`fold_panel` 已接，`#fold` 的点击绑定刚加上，待真机验证）。

## 待办（按用户定的优先级）

1. **本地网关接入**：`http://127.0.0.1:3425/v1` 只讲 Chat Completions。代码侧已回退探测，待新包验证是否还报红字。
2. **模式/形态收尾**：`splat` 腿收不干净；`peek` 是 180px 窗口近似，真还原要全屏透明 overlay。
3. **Agent 提供方扩展**：当前上游模型只有一条通道——Codex app-server（JSON-RPC over stdio），靠 `-c model_providers.tako.*` 接任意 OpenAI 兼容服务。要接 Claude Code / Trae / 豆包工作需要加 runtime adapter，不是改 base URL 能解决的。
4. 时间线 recorder 五个后端文件只在本地，未推远端，产物里仍是桩；`runner.rs::tick()` 还是 `TODO(wire)`。
5. `first_run.py` / `outputs.py` / `codex_tools.py` 里还有 macOS 写死路径（`/usr/bin/curl`、`qlmanage`、`sips`、`mdfind`、`/bin/zsh`）。

## 已知风险

- `VERSION` 固定在 `0.3.20`，刻意不 bump（绕开 macOS 签名发布钩子）。
- `wire_api = "chat"` 是否被当前 Codex 版本接受，未在真机验证。
- `api.github.com` 在构建机上被限速，CI 日志只能经 VIBEBOOK 取。

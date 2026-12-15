# 这一层的事实（已验证，别再重新发现）

## 手是 HTTP 长轮询，Python 一行都不用改

`Sources/brain/hands.py` 的 `native()` 把命令塞进 `companion.outbox`，等一个 future。
`Sources/brain/routes.py` 里是它的另一端：

- `GET /native/next?t=<token>`：长轮询 20 秒；拿回 `{"id", "command", "expires", ...args}`，没有就是 `{}`。
  过期（`expires < now`）的命令会被丢弃，见 routes.py:110。
- `POST /native/result?t=<token>`，body `{"id": "...", "result": {...}}` → `companion.native_done(id, result)`
- `POST /native/arrival?t=<token>`：主人回到那个窗口了（`needsFront` 的挂起靠它接着做）
- `POST /stuck?t=<token>`，body `{"app","bundle","title","id"}`：贴住哪个窗口
- 面板用的还有 `/desktop`、`/ask`、`/state`、`/fill`——不是手的事

`hands.py:134` 有短路：`if os.environ.get("TAKO_NO_HANDS")` 立刻返回 `noHands`。
`windows/tako_entry.py` 用的是 `os.environ.setdefault("TAKO_NO_HANDS", "1")`，所以壳 spawn 时
传 `TAKO_NO_HANDS=""`（空串，falsy）就能让手活过来，不改任何 Python。

## 大脑怎么起

`brain\Tako.exe --port 0 --no-browser`，stdout 打印 `http://127.0.0.1:<port>/?t=<token>`。
壳现在的 `src/main.rs` 就是干这个的：起子进程、读那行、navigate。基址是 `http://127.0.0.1:<port>`，token 是 `?t=` 后面那段。

**契约：`--no-browser` 由 `windows/tako_entry.py` 消费并剥离**——入口在 import 大脑之前把它从 `sys.argv` 摘掉，
它是「不开浏览器」的 cue，不能透传给 `tako_server.py` 的 argparse。大脑侧 argparse 也认得这个 flag 作兜底，
但新代码别再往大脑命令行里加别的未声明参数。

## 命令的语义在哪

- `Sources/native/Operate.swift`：macOS 的原版（窗口枚举 `openWindows()`、`resolve()`、AX、CGEvent）。
  **返回的键名照它抄**，面板和大脑都按那些键读。
- `Sources/brain/hands.py` 里的调用处：`windows` / `resolve` / `titles` / `look` / `point` /
  `bringForward` / `isBack` / `followTo` / `followDone` / `script` / `openDocument` /
  `closeDocument` / `closeFileChooser` / `entrustedSync` / `filePermission` / `endSteps`。
- `Sources/brain/guards.py`：发送、提交、删除这些拒绝规则，在 Python 一侧，Windows 不用管。

## 本地怎么验证（不要 push，不要碰远端）

Rust 在 `~/.cargo`，已经装了 `x86_64-pc-windows-msvc` target：

```sh
PATH=$HOME/.cargo/bin:/tmp/fakebin:$PATH \
CARGO_TARGET_DIR=/tmp/target-<你的名字> \
cargo check --target x86_64-pc-windows-msvc --manifest-path shell/src-tauri/Cargo.toml
```

`/tmp/fakebin/llvm-rc` 是本地假的资源编译器，只为让 `tauri-build` 过关；真正的编译在 CI 的
windows-latest 上做（`shell.yml`，最近一次 3 分 20 秒，绿）。`CARGO_TARGET_DIR` 各自分开，
几个 agent 不要抢同一个 `target/`。

## 已经定好的契约

```rust
// src/hands.rs
pub fn serve(app: tauri::AppHandle, base: String, token: String)

// src/goo.rs
pub fn start(app: tauri::AppHandle)            // setup 里调一次，goo 窗已由 tauri.conf.json 建好
pub fn connected(base: String, token: String)  // 拿到大脑地址后调一次，章鱼靠它贴窗口
```

`base` = `http://127.0.0.1:<port>`，`token` = URL 里 `?t=` 的值。壳在拿到 URL 之后调它一次，
它自己起线程，之后一直活着。

`src/bridge.rs` 是两个页面能敲的唯一一扇门（app 命令，不需要 capability 文件）：
`drag_start`（按住就把窗口交给系统跟着指针走）、`open_panel`（双击章鱼把面板叫出来）。
页面里这样调：`window.__TAURI_INTERNALS__.invoke("drag_start")`。`main.rs` 已经
`mod bridge;` 并 `invoke_handler(generate_handler![bridge::drag_start, bridge::open_panel])`。

## Windows 这一侧的几条事实（2026-12-15 定下）

- `ureq` 必须 `default-features = false`。默认带 TLS 会拉进 `ring`，它的 build script 要在 Linux
  上编 C，找不到 `lib.exe`，`cargo check` 直接失败。手只连 `127.0.0.1`，别把 TLS 加回去。
- `windows` crate 的 feature 已经按需要列在 `Cargo.toml` 里（含 UIA、COM、DWM、GDI、Shell）。
  缺 feature 才加，加也只动那一份列表，别动别的依赖。
- `tauri.conf.json` 里有两个窗：`panel`（面板，指向 `index.html`，也就是大脑自己那个页面）和
  `goo`（章鱼，180×180、透明、无边框、置顶、不进任务栏、初始隐藏，指向 `assets/goo.html`）。
- `Sources/brain/side.html` 的页面是给 macOS 那个壳写的：`body` 透明、卡片 `#card` 贴在左边、
  没开时 `display: none`；`header` 上按住发 `{moveStart:true}` 给 `window.webkit.messageHandlers.goo`
  （Windows 上没有这个 handler，`?.` 让它变成空操作）。所以面板要自己补两件事：注入一个
  `window.webkit.messageHandlers.goo` 的壳（把 `moveStart` 交给 `drag_start`），以及在想让它出现时
  `evaluateJavaScript("setFloating(true); setOpen(true)")`，否则页面一直是空白的透明窗。
- 窗口没有 bundle id：`bundle` 用可执行文件全路径（小写）代替，`app` 用进程名的可执行文件名。
  大脑那边跟 `com.tencent.xinWeChat` 这类常量比不出来，落在“认不出”的分支上，这是对的。
- 这里没有 OCR，也没有 WX 的窗口内截取：`titles`（微信/钉钉标题）和 `look` 的截图与文字坐标在
  Windows 上换成了 UI Automation（元素树给文字和位置）。`look` 不返回 `image`。

## 不抢主人的前台和键鼠（这一层的底线）

macOS 那一侧的原则是"在主人背后干活"：用辅助功能读、用发给那个应用的事件写，不动主人的焦点、
指针和剪贴板；只有真指针才能做的事，也要等主人在那个窗口上并且闲下来。Windows 上对应成这样：

- `bringForward` 不是"抢到最前"：`SetWindowPos` + `SWP_NOACTIVATE | SWP_SHOWWINDOW`（最小化的先
  `SW_RESTORE`），**不用 `SetForegroundWindow`**，不激活、不碰真实光标。
- 点击和输入先走 `PostMessage`（`WM_LBUTTONDOWN/UP` 带客户区坐标、`WM_CHAR`、`WM_KEYDOWN/UP`）：
  目标窗口不必在前台，真实光标和键盘都不动，主人正在别处打字不受影响。
- `PostMessage` 不行时才退到 `SendInput`，而退之前要让面板说清"这一步要占用鼠标"——按 macOS 那套
  `needsFront` 的形状回：`{"ok": false, "needsFront": true, "why": "hand_moving", "id", "app", "bundle", "error"}`，
  `hands.py` 的 `_unless_needs_front` 认这个键。
- **章鱼窗**加 `WS_EX_NOACTIVATE`：点它不激活、不把主人正在用的窗口压下去。
  **面板窗不加**：一个窗口不能既不激活又拿键盘焦点，加上以后面板的输入框一个字都进不去。
  面板是主人打字的地方，它像普通窗口一样被激活；不抢焦点只对章鱼成立。

**边界（别指望 PostMessage 万能）**：Win32 经典控件——记事本、资源管理器、大部分 WinForms/WPF
（按钮、编辑框、菜单）——后台 `PostMessage` 有效。微信、Electron、Chromium 自绘的界面、游戏，这些
自己画自己收输入，`PostMessage` 基本无效，只能截图看 + 真实输入；这也是为什么 `look` 在 Windows
上先用 UI Automation（自绘的界面它同样取不到，会回 `ok:false` 说清，而不是假装看到）。

## 窗口这一侧的事实（2026-12-15，写完 main.rs / goo.rs 之后）

- **面板窗形态全在 `tauri.conf.json` 的 panel 段**：无边框、透明、无阴影、置顶、420×700（最小 320×460）、
  可缩放。Rust 侧不自己按鼠标坐标挪窗。
- **系统级拖动**走 `bridge::drag_start`（`start_dragging()`），页面那侧靠 shim 把 `{moveStart:true}`
  转成 `invoke("drag_start")`。其它 side.html 的消息（`wanted`/`dragging`/`region`/`open`/`pop`/`act`/
  `goo`/`service`）现在都被 shim 忽略——要接吸附、拖宽再在 `bridge.rs` 加命令。
- **shim 的时点只能是 `on_page_load` 的 `Started`**（WebView2 的 `ContentLoading`）：DOM 有了、页面脚本还没跑，
  这时把 `window.webkit.messageHandlers.goo` 放好，才赶得上 `side.html` 里 `const native = window.webkit?.messageHandlers?.goo`
  这句读值。等到 `Finished` 再补，`native` 早已绑定成 `undefined`，事后再塞 handler 也接不上。
  `Finished` 那个时点只做一件事：`eval("setFloating(true); setOpen(true)")` 让卡片浮出来。
- **托盘**用 `app.default_window_icon()`（没有单独的托盘图标资源）。左键叫面板、右键出菜单（`show_menu_on_left_click(false)`），
  菜单两项：显示面板 / 退出。
- **关面板只是藏起来**（`CloseRequested` → `prevent_close` + `hide`），唯一退出路径是托盘「退出」：先 `stop_brain()`
  再 `exit(0)`，`RunEvent::Exit` 再兜一次（幂等）。章鱼窗不挂 `CloseRequested`，行为归 goo 模块。
- **壳没有单实例**：双击两次就是两份壳、两个托盘图标、两个大脑。要一份得自己做单实例（命名互斥量 + 把第二份的
  面板叫到前面），现在没有。
- **跨版本 HWND 只能走裸指针**：Tauri 2.13 链的是 windows 0.62，本壳直依赖 0.58，`window.hwnd()` 回的是 0.62 的
  `HWND`。两个 newtype 都是 `*mut c_void` 的透明包装，所以取 `.0` 桥成 0.58 的 `HWND` 再调 FFI，别想着直接互转。
- **章鱼贴边按物理像素算**：`SPI_GETWORKAREA` 在 Tauri 的 DPI 感知下给的是物理像素，`set_position` 用
  `PhysicalPosition` 才对得上。代价是 150% 缩放下落点可能偏——按逻辑像素放会整体缩进/溢出，按物理像素放在
  混合 DPI 的多屏上会有偏差，这一版接受。
- **透明窗**（panel 与 goo 都是 `transparent + decorations:false + shadow:false`）：页面 `html,body` 必须透明、
  卡片没开时 `#card` 要 `display:none`，否则会看到一块白底；出现黑底或锯齿先查 `shadow` 与 DWM 合成，别先改页面。
- **`WindowFromPoint` 的坑**（goo 落点判定用的）：它给的是最深的子控件，要先 `GetAncestor(GA_ROOT)` 升到顶层窗；
  可能命中自己（goo 窗或面板子控件），要按 PID 排除并另存自身 HWND；必须跳过不可见、`IsIconic` 最小化、
  `DWMWA_CLOAKED`（14）、零尺寸的窗；矩形优先 `DWMWA_EXTENDED_FRAME_BOUNDS`（9），失败退 `GetWindowRect`。

- **落点要沿 Z 序往下走**（2026-12-15 真机抓到的缺陷）：章鱼窗是置顶且贴着指针，松手那一刻 `WindowFromPoint`
  答的永远是它自己；只问一次再"排除自己"，等于把主人瞄准的那个窗口一起扔了，于是每次都 `peel()`。
  `window_under()` 从答案开始按 `GetWindow(GW_HWNDNEXT)` 往下走，跳过自己、跳过 `Progman`/`WorkerW`/`Shell_TrayWnd`，
  要求边框矩形真包含落点。抱住时 `seat()` 立刻摆位并夹进工作区。
- **摆位用物理像素，但尺寸要问窗口**：`frame_rect` 给的是物理像素，`set_position(PhysicalPosition)` 也按物理像素；
  可章鱼窗的 180 是**逻辑**尺寸，150% 的屏上它有 270 物理像素高。按 180 算居中会低 45 物理像素，所以 `seat()`/`park`
  都用 `size_of()` 现问 `outer_size()`，`GOO_SIZE` 只在问不到时兜底。
- **落空要收回屏幕内**：拖动是让窗口跟着指针走（抓取偏移不变），松手点贴边时章鱼会有一半留在屏幕外；`peel()`
  之后调 `keep_on_screen()`，只把越界的窗口夹回工作区，落在里面的不动。
- **进程可执行文件**：`OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION)` + `QueryFullProcessImageNameW(PROCESS_NAME_WIN32)`；
  `bundle` = 全路径小写，`app` = 文件名去 `.exe`，`id` = HWND 十进制字符串；句柄用完 `CloseHandle`。
- 大脑的环境变量 `TAKO_NO_HANDS` 要给**空串**（`""`）。给 `"1"` 会在 `hands.py` 里短路成 `noHands`，等于手没了。

## 手这一侧的事实（`hands.rs`，2026-12-15）

- 这条长轮询和 macOS 是同一份协议：`GET /native/next` 拿命令、`POST /native/result` 回结果，`hands.py` 一行都不用改。
  只有 `windows` / `resolve` / `titles` / `look` / `point` / `bringForward` / `isBack` 七条有实现，
  其余（`fill`、`step`、`script`、`openDocument`、`openChat`、`chatMessages`、`followTo`、`listenStart` 这些）
  一律回 `{"ok": false, "error": "Windows 上还没有这条命令"}`。**不会假装做了。**
- `titles` 恒回空列表：Windows 上认窗口靠 `windows`/`resolve` 的标题与进程名，没有微信/钉钉那种专用标题取法。
  `look` 用 UI Automation 走元素树，**不返回 `image`**；自绘界面（微信、Electron、Chromium、游戏）取不到，回 `ok:false` 说清。
- **`point` 会真的画圈**：`ShowWindow(SW_SHOWNOACTIVATE)` 一个
  `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW` + `WS_POPUP` 的覆盖窗，
  只包住目标矩形外扩 6 px，逐像素按圆角矩形距离场合成抗锯齿描边（墨色 `#0E0E0F`、2.5 px），
  `UpdateLayeredWindow` + `AC_SRC_ALPHA`，900 ms 后 `DestroyWindow`。画不出来（建窗/建 DIB/更新任一步失败）
  就回 `{"ok": false, "error": "找到了位置，但画不出来"}`，**不回 `ok:true` 谎报"标好了"**。
  返回的 `at` 仍是窗口坐标（`hands.py` 认这个口径），另带一个 `marked: true`。
- `bringForward`：`SetWindowPos` + `SWP_NOACTIVATE | SWP_SHOWWINDOW`，最小化的先 `SW_RESTORE`。
  `SW_RESTORE` 在经典 Win32 上可能带轻微激活副作用，这是已知取舍（备选 `SW_SHOWNOACTIVATE`）。
- `needs_front(win, why)` 按 macOS `waitForFront` 的形状写好（`ok:false` / `needsFront:true` / `why` / `id` / `app` / `bundle` / `error`），
  目前**没有调用点**：Windows 这一版还没有点击和输入，`fill`/`step` 移植时它才是退到 `SendInput` 前那一句话。
  所以 `#[allow(dead_code)]` 挂着，别当成死代码删掉。



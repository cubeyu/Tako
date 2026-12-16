# Tako-win 接手手册

> 这份不是进度，是「怎么在这里干活」。每小时的构建心跳、隔几天回来接手、换个人接手，都先读这份，再读 `PROGRESS.md` 顶部最近三段。
>
> 分工：**本文件写不变的**（环境、命令、通道、坐标约定、验收判据、坑）。**`PROGRESS.md` 写变的**（每轮的 run id、包大小、读数、结论）。别把 run id 写进本文件，别把命令抄进 `PROGRESS.md`。

---

## 0. 三分钟看懂

- **两个仓库**：`JoeSangAI/Tako` 是 Mac 原版，只读参考，不改；`cubeyu/Tako-Win` 是我们的 Windows 版，所有提交进这里。
- **产物**：release tag `tako-win-preview` 下的 `Tako-win-x64.zip`。包里两个 exe 不要混：`Tako-win\tako-shell.exe` 是 Tauri 壳，`Tako-win\brain\Tako.exe` 是 Python 大脑的启动器。
- **两条线**：A 壳能编、能出包、章鱼能贴窗口；B 大脑多一条 runtime（Codex / ACP / Claude Code）。
- **三条验收**（用户只认这三条）：① 章鱼在桌面上看得见、**不挡鼠标点击**、透明底干净；② 拖到应用窗口上能**吸附**，吸附后**化成一滩泥摊在窗口边**——不是伸触手；③ 悬浮窗（panel）不被裁、内容展示完整。
- **一句话原则**：用户不信「改好了」，只信截图和读数。任何结论必须能指到一个 PNG 路径或一行 `hwnd/rect/exstyle`。

---

## 1. 两台机器（文件系统不共享）

| 名字 | 是什么 | 系统 | 用途 |
| --- | --- | --- | --- |
| `vm` | 云端 Linux 沙箱（默认所在） | Ubuntu 22.04，Bash | 改代码、打包、推 GitHub、拉 CI 日志、离线渲染验证 |
| `VIBEBOOK` | 用户本人的 Windows 云电脑 | Windows，PowerShell | **唯一能跑真机的地方**：装包、拖章鱼、截图 |

**红线**：两台机器的文件互不可见。在 `vm` 上用 `Write` 写 `C:\...` 路径，会落到 `/home/user/Doubao/chats/.../C:\...` 这种垃圾目录（已经发生过一次）。要在 Windows 上写文件、跑脚本，先 `manage_environment(action="switch", env_id=...)` 切过去，再动手。

VIBEBOOK 上的固定目录：`C:\Users\cubeyu\DoubaoWork\tako-win-verify\`。每版包解到 `pkg-<run号>\`，脚本和截图都放这里。

**这台机器的屏幕参数是所有坐标讨论的前提，背下来**：物理 **2560×1440**，缩放 **150%**，逻辑视口 **1707×960**。任何没声明 DPI 感知的截图和 `Screen.Bounds` 读数都是 1707×960，**那组数字一律作废**。

---

## 2. 一轮心跳的标准流程

七步，照着做。每步都给了命令，直接粘。

### 步骤 1：刷新基线（30 秒）

```bash
curl -sSIL -A "Mozilla/5.0" https://ghfast.top/https://github.com/cubeyu/Tako-Win/releases/download/tako-win-preview/Tako-win-x64.zip | grep -iE 'content-length|last-modified'
```

读 `content-length` 和 `last-modified`，和 `PROGRESS.md` 顶部最近一段记的比。**变了才叫「新包已出」**，没变就是没有新构建，别编。

CI 状态（不直连 `api.github.com`，会被限速）：

```bash
curl -sSL -A "Mozilla/5.0" https://github.com/cubeyu/Tako-Win/actions/workflows/shell.yml \
  | grep -o '"workflowRuns":(\[.*?\]),"aliveChannel"' -E | head -c 4000
```

取 `state.status`（`WORKFLOW_RUN_STATUS_*`）与 `state.conclusion`（`..._SUCCESS` / `..._FAILURE`）。**运行中的条目没有 `conclusion` 字段，判空，不要当失败。**

### 步骤 2：改代码（基线必须从 codeload 拉，不能用本地旧副本）

```bash
cd /tmp && curl -sSL -o tk.tar.gz https://codeload.github.com/cubeyu/Tako-Win/tar.gz/refs/heads/main \
  && rm -rf /tmp/tk && mkdir -p /tmp/tk && tar xzf tk.tar.gz -C /tmp/tk --strip-components=1
```

改 `/tmp/tk` 里的文件。改完先本地验证能编/能跑（见步骤 6 的离线渲染），再推。

**不要**用 `/home/user/Doubao/chats/.../Tako` 那份本地 git 副本推：它的历史停在 `f8d61ef`，不含 sync workflow，推上去会把远端回退。

### 步骤 3：推送（看文件大小选通道）

见第 3 节。单文件 ≤23KB 直接写；超了或者改多个文件，走 CDN + trigger。

### 步骤 4：等构建

sync 触发后 `sync assets` 约 20–40 秒完成，然后它自己 `gh workflow run shell.yml`，编译到出包约 **3–5 分钟**。别急着判失败，用步骤 1 的命令轮询 `content-length` 变化。**超过 8 分钟没变化才当失败。**

### 步骤 5：核对代码真的落地了

```bash
cd /tmp && curl -sSL -o v.tar.gz https://codeload.github.com/cubeyu/Tako-Win/tar.gz/refs/heads/main \
  && rm -rf /tmp/vchk && mkdir -p /tmp/vchk && tar xzf v.tar.gz -C /tmp/vchk --strip-components=1 \
  && sed -n '/你的关键行关键词/p' /tmp/vchk/shell/src-tauri/src/goo.rs
```

**必须用 codeload**。`raw.githubusercontent.com` 有 CDN 缓存，加 `?v=timestamp` 也绕不过，会给你看几小时前的旧代码。

### 步骤 6：真机测（切到 VIBEBOOK）

```powershell
# 下载 + 解包（ghfast.top 拿全，gh-proxy.com 只有 ~1.5KB/s，15MB 会卡死）
$d = 'C:\Users\cubeyu\DoubaoWork\tako-win-verify\pkg-78'
curl.exe -L --retry 3 -o "$d.zip" 'https://ghfast.top/https://github.com/cubeyu/Tako-Win/releases/download/tako-win-preview/Tako-win-x64.zip'
[System.IO.Compression.ZipFile]::ExtractToDirectory("$d.zip", $d)
```

- 必须先 `New-Item -ItemType Directory -Force $d`（上面为省行数省略了，脚本 `fetch-and-verify.ps1` 里是齐的）。
- **解包只能用 `[System.IO.Compression.ZipFile]::ExtractToDirectory`**。`Expand-Archive` 会因为 curl 句柄没释放报 "being used by another process"。
- 真机测完，截图和读数记进 `pkg-<run>\`，路径写进 `PROGRESS.md`。

### 步骤 7：写文档

`PROGRESS.md` 顶部插新一段（下面第 8 节有模板）。**只写这一轮变了的**：run id、conclusion、包大小、真机读数、结论、遗留。别复述本文件已有的内容。

---

## 3. 推送通道（没有 `git push`，别试）

`GITHUB_TOKEN` 是空的，`git push` 会要求认证。只能走 connector 或 sync workflow。

| 情况 | 通道 | 注意 |
| --- | --- | --- |
| 单个文件 ≤ 约 23KB | `create_or_update_file` | **改已有文件前必须先 `get_file_contents` 拿 blob SHA**；新文件不用 SHA |
| 单个文件 > 23KB | CDN + trigger | 见下 |
| 多个文件一起改 | CDN + trigger | 打成一个 zip 推 |

CDN + trigger 的完整流程（一次约 5–6 分钟）：

1. 把要改的文件按仓库相对路径打进 zip：

```bash
cd /tmp/tk && zip -r /tmp/bundle.zip shell/src-tauri/src/goo.rs shell/src-tauri/assets/goo-5-main.js
```

2. `FileBatchUpload` 上传 `/tmp/bundle.zip`，拿到 `https://aka.doubaocdn.com/s/<id>`。
3. `get_file_contents` 读 `.github/sync-goo.trigger`，拿它的 `sha`。
4. `create_or_update_file` 把**这个 URL 写成 trigger 的整个内容**（单行），带上第 3 步的 `sha`。
5. workflow `sync-goo.yml` 被 `paths: ['.github/sync-goo.trigger']` 触发：下载、`unzip -o` 解到仓库根、`git add -A`、`git pull --rebase --autostash`、push，最后一步 `gh workflow run shell.yml --ref main`。
6. 用步骤 5 的 codeload 命令核对落地。

两个坑：**trigger 只有首行会被读**；`unzip -o` 是覆盖，路径写错会静默解到奇怪的地方，所以 zip 里的相对路径必须和仓库一致。

---

## 4. VIBEBOOK 上的脚本

都在 `C:\Users\cubeyu\DoubaoWork\tako-win-verify\`。用之前先看一眼文件头注释，别凭记忆调参数。

| 脚本 | 干什么 | 怎么用 |
| --- | --- | --- |
| `fetch-and-verify.ps1` | 下载 + 解包 + 列窗口 | `-Tag 78` |
| `drag83.ps1` | **当前的真机拖动/吸附测试**：找 120–400 的方形窗口、取 88/180 处的体心、**不按任何修饰键**直接按下左键、20 步插值移动、松手、读 AFTER、整屏截图 + 面板裁剪 | `-Tag X -Out <dir> -TX 1200 -TY 400` |
| `stuck77.ps1` | 旧版吸附脚本，按住 Ctrl 才拖得动；它筛 200–360 的方窗，对 270 的窗口能过，对 180 的会漏 | `-Tag X` |
| `shot-dpi.ps1` | 声明 DPI 感知后截物理全屏（2560×1440） | `-Tag X` |
| `probe-win.ps1` | 列某 pid 的全部窗口（hwnd / rect / class / visible / exstyle） | `-Pid 1234` |
| `verify-edge.ps1` / `verify-edge2.ps1` | 验屏幕边缘 clamp：`park_in_workarea` 与吸附后 x+width 是否 ≤ 2560 | `-Tag X` |

**这台机器上 PowerShell 有五个必踩的坑**，写新脚本前先看这段：

1. **必须先声明 DPI 感知再取任何坐标**：`SetProcessDpiAwareness(2)` + `SetProcessDPIAware()`，且要在 `Add-Type` 之前。否则 `Screen.Bounds` 返回 1707×960，`CopyFromScreen` 只截左上那块——之前一整轮「章鱼出屏」的判断就是被这个假象坑的。
2. `Add-Type -TypeDefinition` 的 here-string 里别用 `$V`、`$src` 当变量名，会撞。
3. `$shellId` 是 PowerShell 内置只读变量，改名（比如 `$shellPid`），否则报 "Cannot overwrite variable ShellId"。
4. `EnumWindows` 的委托里往外层 `ArrayList` 里 `Add` 经常拿不到结果（回来是空表）。改用 C# 静态方法返回 `List<string>`。
5. `Bitmap.Clone(rect, PixelFormat)` 会抛 "object could not be created"，改用 `Graphics.DrawImage` 裁到目标 Rectangle。

截图存 PNG 后，交付给用户只能走 `<RichMediaCard>`（本地绝对路径可以直接放），不要用 Markdown 图片语法。

---

## 5. 坐标与缩放：所有坐标都是物理像素

| 量 | 逻辑（点/CSS） | 物理（150% 下） |
| --- | --- | --- |
| 屏幕 | 1707×960 | **2560×1440** |
| goo 窗口 | 180×180（`tauri.conf.json` 写的就是点） | **270×270** |
| panel 窗口宽 | 420（`PANEL_W`，页面 CSS 宽度） | **630** |
| panel 高 | 取决于被吸附窗口高度 | 630×1368 是实测的一例 |

规则：

- `set_position` / `outer_position` / `outer_size` / `frame_rect` / `work_area()` 全是**物理像素**，可以直接互算。
- 页面里的一切（CSS 宽、`goo-1-core.js` 的 `W=H=180`、`C={x:90,y:88}`、`R=44`）是**点**，要在壳里用必须先乘 `crate::bridge::ui_scale(window)`。
- **`GOO_SIZE = 180` 曾经被当成物理宽度去 clamp，导致右缘固定出屏 90px**。现在有 `goo_box()`：优先读窗口 `outer_size()` 真值，读不到才回退 `GOO_SIZE × ui_scale`。新写任何 clamp 都用它，不要直接写 `GOO_SIZE`。
- `EDGE = 12` 也是点，边距要 `EDGE × scale`。
- `work_area()` 目前只读主显示器（`SPI_GETWORKAREA`）。多屏要换 `MonitorFromWindow` + `GetMonitorInfo`，**未做**。

---

## 6. 形态代码地图（改样子只看这几个文件）

前端在 `shell/src-tauri/assets/`，纯 canvas 2D，无框架，六个 `<script>` 按顺序加载：

| 文件 | 管什么 | 改它会影响 |
| --- | --- | --- |
| `goo-1-core.js` | 画布尺寸 `W=H=180`、身体中心 `C={x:90,y:88}`、半径 `R=44`、墨色 `INK`、`dpr=min(devicePixelRatio,3)` | 一切几何 |
| `goo-2-body.js` | `STATES` 八形态数值表、身体轮廓、`attachDir` 变量 | 所有形态 |
| `goo-3-physics.js` | 弹簧/抖动/`drawGrip()`（吸住时接触边那一排短脚） | 吸附形态 |
| `goo-4-face.js` | 眼睛、眼神、`drawHighlight(ox,oy,r,rx,ry)` | 表情 |
| `goo-5-main.js` | 主循环 `frame()`、`attachMix` 缓动、`window.tako` 对外接口 | 状态切换 |
| `goo.html` | 180×180 透明底、按序引脚本 | 加载 |

**拖动的硬纪律（2026-12-17 定，别再试错）**：

- 章鱼方窗**全程** `set_ignore_cursor_events(true)`，一次都不切换。它是"空气"，点下去直接落到底下的应用，也不会丢 `WS_EX_NOACTIVATE`。
- 拖动**不靠窗口消息**，靠 `mouse_loop` 每 30 ms 读 `GetCursorPos` + `GetAsyncKeyState(VK_LBUTTON)`；`down && !was_down && cursor_in_self()` 就起拖，`set_position` 跟手。
- 反面证据（都真机验过，别再走）：
  - 沿用"只在光标进体内时才 `set_ignore_cursor_events(false)`"：会临时给窗口鼠标，`resolve_landing` 的 `WindowFromPoint` 就打到章鱼自己，`eligible` 判自己 → 永远不吸附；而且这次调用会重写 exstyle 并**丢掉 `WS_EX_NOACTIVATE`**（实测 `0x080C0138 → 0x000C0138`）。
  - 沿用"必须按 Ctrl 才拖"：用户不知道要按，观感就是"拖不动"。
- 现读数：`%TEMP%\tako-drag.log` 每 5 秒一行 `tick inside=… control=… down=… dragging=… rect=…`，`rect` 是 `outer_position + outer_size` 的真实物理值（270×270 @150%）。拖不动时先看这个文件，再看 `inside` 是不是一直 false。

**吸附链路（完整，别记错）**：

1. 鼠标在章鱼方窗里按下就起拖，**不用按 Ctrl**（壳侧 `mouse_loop()`：`down && !was_down && inside`）；松手时 `resolve_landing()` 用 `WindowFromPoint` 取下层窗口，命中就 `stick`，否则 `peel`。
2. 松手：`GetAncestor(WindowFromPoint(point), GA_ROOT)` 拿到真窗口，`eligible` 则按落点在窗口左半还是右半定 `side`，调 `stick(app, hwnd, side)`。
3. `stick()` 把章鱼贴到窗口边；末尾调 `attach_dir(app, side)` → `window.eval("window.tako.attach(±1)")`。
4. 页面侧 `attach(dir)` 只做两件事：置 `attached = true`、写 `attachDir = ±1`。**它不调 `setState`**。
5. `frame()`（`goo-5-main.js`）用 `attachMix` 把当前形状混合到 puddle：

```
eSx = cur.sx + (1.34 - cur.sx) * attachMix
eSy = cur.sy + (0.54 - cur.sy) * attachMix
eCy = cur.cy + (0.16 - cur.cy) * attachMix
eFl = cur.flatten + (1.6 - cur.flatten) * attachMix
ox  = C.x + bounce.x + 34 * attachMix * attachDir + stagger + peekDir * peek * R * 1.85
```

6. `drawGrip()` 画接触边那排压扁的「脚趾」：`reach = min(|edge - rootX|, R * 0.10)`，`w0 = R*0.115`、`w1 = R*0.085`，`GRIP_OFF = [-0.42, 0, 0.42]`，`edge = dir > 0 ? W-1.5 : 1.5`。

**已知问题（改形态时按这个判）**：

- **触手方案已被用户明确否掉**（原话「放个触手好诡异」）。`attachMix` 只能往「摊开的一滩」混，不能往「伸出去的丝」混。
- 真机（WebView2）渲染比离线（Chromium）更扁更窄，二者不一致，**根因未查**。怀疑是 `devicePixelRatio`：VIBEBOOK 是 1.5，离线脚本强制 2，导致 `dpr` 分支的线宽/半径缩放不同。改完必须两边都看一眼。
- 现在真机形态是「黑饼 + 两只眼 + 底边一个尖」，**缺摊开的裙边**，仍然不合格。
- 贴左侧窗口时（`left = 0` 的窗口，比如 magpie）章鱼被 clamp 到 `x = 0`，整只压在侧栏文字上，视觉不可接受。

离线渲染验证（在 `vm` 上，改完 JS 先跑这个，几秒钟）：

```bash
python3 /tmp/goocheck.py   # 输出 /tmp/goocheck/free.png、/tmp/goocheck/right.png，并打印 console/pageerror
```

它用 playwright + `/usr/local/bin/chromium`，`--force-device-scale-factor=2`，viewport 180×180，`omit_background=True`，加载 `file:///tmp/tk/shell/src-tauri/assets/goo.html`，分别渲染静止态和 `attach(1) + landed(true)`。**没有 console 报错才算过**。注意它跑的是 `/tmp/tk` 这份副本，改完代码要重新 codeload。

---

## 7. 验收怎么判

每条都必须有可核对的读数或 PNG，口头结论不算。

| 项 | 判据 | 读数从哪来 |
| --- | --- | --- |
| 章鱼可见 | 全屏截图里能找到，`visible=True` | `shot-dpi.ps1` + `probe-win.ps1` |
| 不吃点击（穿透） | 光标落在章鱼中心，`WindowFromPoint` 返回**别的** hwnd | `stuck77.ps1` 打的 `hitpid != self` |
| 透明底干净 | 章鱼周围没有黑框/白框 | 截图特写 |
| 能拖 | 在章鱼身上按住左键直接拖，位置真的变 | 前后 `outer_position` 都打出来；`%TEMP%\tako-drag.log` 每 5 秒一行 `inside/control/down/dragging/rect` |
| 能吸附 | 松手后章鱼贴到目标窗口那条边 | `AFTER goo <x>,<y> 270x270` |
| 吸附形态是「一滩泥」 | 宽扁、有裙边、**没有触手** | 特写 PNG |
| 不出屏 | 吸附后 `x + width ≤ 2560` 且 `x ≥ 0` | `verify-edge*.ps1` |
| 面板不被裁 | 620 宽截图里卡片整句连续，右缘有余量 | panel 特写 PNG |
| 面板能缩回 | 点 `#fold` 后窗口消失/缩回 | 前后 `visible` |
| 面板能拖 | 拖顶栏窗口跟着走 | 前后 `outer_position` |

---

## 8. `PROGRESS.md` 顶部段模板

每轮照抄这个骨架，**空的项就写「未变」**，不要留空白让人猜：

```markdown
## YYYY-MM-DD HH:MM CST

- **构建**：run <id>（`<run_id>`，head `<sha7>`）<conclusion>，`<开始> → <结束> GMT`；包 `Tako-win-x64.zip` **<字节> B / <last-modified>**（上一包 <字节> B / <时间>）。
- **本轮改了什么**：<文件>：<一句话根因→改法>。commit `<sha7>`。
- **真机读数**（VIBEBOOK，run <N> 产物）：<键读数，物理像素>。截图 `pkg-<N>\<名字>.png`。
- **issue / PR**：open issue <n>、open PR <n>，<这一轮怎么处理>。
- **结论**：<哪条验收过了，哪条还不过，为什么>。
- **遗留**：<下一轮要接的，一条一行>。
```

---

## 9. 不许碰

- `VERSION` 固定 `0.3.20`，刻意不 bump（绕开 Mac 签名发布钩子）。发版前要改，得用户点头。
- `Sources/brain/first_run.py` 里 curl 的跨平台修复，另一路在改，**不要碰**。
- `tako_acp.py` / `tako_mcp.py` / `tako_cli.py` 加 runtime 时不要动。
- `goo-2-body.js` 的 `STATES` 数值与 `goo-5-main.js` 的 `attachMix` 系数，形态那一路在改，**先问再动**，否则两边互相覆盖（已经撞过两次）。
- 用户不动的东西：`Sources/native/*.swift`（Mac 原生，只读参考）。`Sources/brain/*.py` 是可复用大脑，改可以，但零第三方依赖这条底线不能破。
- 密钥类文件（`.env`、`credentials.*`、任何 key）不读、不提交、不写进文档，需要引用只写变量名。

---

## 10. 当前没做完的（按用户优先级）

1. **吸附形态**：要「化成一滩泥」，现在是黑饼+一个尖。真机与离线渲染不一致，根因未查。
2. **贴左缘压侧栏**：`left = 0` 的窗口会把章鱼压到 `x = 0`，压在侧栏文字上。
3. **面板缩回**（`fold_panel`）：代码在，`#fold` 的点击也绑了，**没有任何一版包在真机上点过**。
4. **面板拖动**：改成了 16ms 手动跟随，**未真机验证**。
5. **本地网关**：`provider.py` 已改成「两边都发最小合法请求、只有 200 才算通」，用户手上截图还是旧包的拒绝文案，新包未验。
6. **Claude Code runtime**：`claude_runtime.py` 已接进 `office.py` 的 `CONFIG["runtime"]` 开关、已确认进包，但**出网全堵**（裸跑 `no_credential`、带 key 403 unsupported region、走 `bili claude` 同 403）。要么给代理（`HTTPS_PROXY`），要么给 Anthropic 兼容中转（`ANTHROPIC_BASE_URL` + key）。没通路之前不做真机验收。
7. **recorder**：远端只有 9 个模块，五个后端（bitblt / dxgi / wgc / encode / sqlite）4,037 行只在本地；`runner.rs::tick()` 还是 `TODO(wire)`。时间线四组验收全未跑。
8. **macOS 写死路径**：`first_run.py` 的 `/usr/bin/curl`、`outputs.py` 的 `qlmanage/sips/mdfind`、`codex_tools.py` 的 `/bin/zsh`，均未修。
9. **`side.html` 的 `{open, wanted}`**：壳侧已接（`bridge::panel_width`），页面侧还有 `cardWidth()` 的 MIN/MAX/room 夹取，可能把它压回 420 以下，未验。
10. **下载镜像**：`ghfast.top` 已 NXDOMAIN（2026-12-17 实测，VIBEBOOK 的默认 DNS 与 223.5.5.5 都「名称不存在」，`vm` 侧也无 A 记录、代理 CONNECT 502），§4 与 §11 里写死的 `ghfast.top` 命令作废；当前可用 `gh-proxy.com`（139 KB/s，全量 109 s，sha256 与 release 一致），备 `ghproxy.net`（100 KB/s）。换法等用户确认，本轮没动 §4。

---

## 11. 常用命令速查

```bash
# 最新代码
curl -sSL -o /tmp/tk.tar.gz https://codeload.github.com/cubeyu/Tako-Win/tar.gz/refs/heads/main

# 最新包（看有没有新构建）
curl -sSIL -A "Mozilla/5.0" https://ghfast.top/https://github.com/cubeyu/Tako-Win/releases/download/tako-win-preview/Tako-win-x64.zip

# CI 状态
curl -sSL -A "Mozilla/5.0" https://github.com/cubeyu/Tako-Win/actions/workflows/shell.yml | grep -o '"workflowRuns":.*'  | head -c 4000

# 某次运行的日志（拿编译错误原文，别猜）
curl -sSL "https://ghfast.top/https://api.github.com/repos/cubeyu/Tako-Win/actions/runs/<run_id>/logs" -o /tmp/r.zip \
  && unzip -o -q /tmp/r.zip -d /tmp/r && sed -n '/E0[0-9]*/,+18p' '/tmp/r/0_Compile the shell.txt' | sed 's/\x1b\[[0-9;]*m//g'

# 离线渲染形态
python3 /tmp/goocheck.py
```

日志里带 ANSI 色码，不 `sed` 掉会看不清；错误是分层的，语法错修完才会露出类型错，一轮可能只前进一层，别因为「又报错」就以为改错了。

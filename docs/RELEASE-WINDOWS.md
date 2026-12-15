# Tako-win 预览：一扇自己的窗，一只吸得住的章鱼

这是 Windows 版 Tako 的第一个能双击就开的包。先说清楚到哪一步，再给你装。

## 这一版给你什么

**面板有了自己的窗。** 以前 Windows 上它是一个浏览器页面，现在是无边框、透明、置顶的一扇小窗，按住顶栏能拖。关掉它只是收起来，托盘的「显示面板」再叫回来。

**托盘上有一个图标。** 左键叫面板，右键「显示面板」「退出」。点「退出」才连大脑一起收工；平时大脑一直活着，章鱼也在。

**小章鱼来了，但是骨架。** 一块 180×180 的透明窗，一头六臂两眼，会呼吸、会随机眨眼；拖它的时候触手拖尾，松手下沉回弹一下。把它拖到任何一个窗口上松手，它就吸在那个窗口的右边缘，跟着窗口走；窗口关掉、最小化，它自己回桌面。双击它，面板出来。

**七条命令里，六条能用。** 大脑要它做的事，这一版答得上来的六件（第七条 `titles` 还是空壳，问了会说没有）：列出开着的窗口、把一句话认成某个具体窗口、读那个窗口里的控件名和值、按文字在窗口里找位置、把窗口提到最上层（但不抢你的前台、不动你的鼠标）、判断你这会儿在不在电脑前。按文字定位那一条还会在屏幕上画个墨圈（900 毫秒自己消失），画不出来就如实说，不谎报。剩下的事——点一下、往输入框里填字、读微信、听声音——都还没有，问了会直说没有，不会假装做过。

**大脑一行没改。** 对话、接你已有的模型、读写文件、跑命令、记下做过的每一件事、把成品放好，这些在 Mac 上成立，在这一版上照样成立；`tako mcp` 也照样能把 Tako 挂到 Claude Desktop、Cursor、Trae 这类客户端上。

## 装

到本页下面下 `Tako-win-x64.zip`，解压，双击里面的 `tako-shell.exe`。

- 不需要装 Python，包里的 `brain\` 就是大脑，要跟 `tako-shell.exe` 待在一起。
- 需要 WebView2 运行时：Win11 自带，Win10 一般随 Edge 已经有了，没有的话窗打不开。
- 模型：装 Codex CLI 并 `codex login` 一次（`npm install -g @openai/codex`，Node 18+），或者在面板「来源」里填自己的 key。

## 第一次打开会看到

面板窗在中间，章鱼停在屏幕角落。面板里第一件事是接模型，接上之后就能说话。说的话、要它做的事、做出来的文件，都记在你自己的 Tako 文件夹里。

## 这一版还没有的（先说，省得白等）

- 能点、能填的那半只手：`step`、`fill` 没有；`point` 画得出圈，但画完不会替你点。
- 快捷键（`⌃⌥T` 那种）、划词丢进对话、听窗口声音记笔记。
- 到点弹出来的提醒（待办记着，面板里看得见）。
- Word / Excel / PowerPoint / WPS 里的办公助手。
- 自动更新：新版本自己来 Releases 下。
- 章鱼的表情和装扮：打瞌睡、偷伸触手、喷墨、节日装扮、头顶气泡待办。
- **命令没有沙箱**：Mac 上命令跑在 `sandbox-exec` 里只读你点名的文件夹，Windows 没有对应物，命令直接在 Tako 的进程里跑。别把整个磁盘交给它，也别让它跑你没看过的脚本。

## 数据在哪

`%LOCALAPPDATA%\Tako`（或你设的 `TAKO_HOME`）：配置、`对话记录\`、`产出文件\`、待办都在里面。整个文件夹复制走就是备份，关掉 Tako 删掉就干净了。

## 已知问题与修复

### `--no-browser` 把大脑挡在门外（已修，需重新打包）

**缺陷**：上一版包里，壳起大脑时传 `--port 0 --no-browser`。入口 `windows/tako_entry.py` 只在「命令行里既没有
`--open-browser` 也没有 `--no-browser`」时补 `--open-browser`，但从不把这个 `--no-browser` 从命令行摘掉；它一路
传到 `tako_server.py` 的 argparse，而 argparse 原来只认 `--chat / --port / --with-app / --open-browser`，于是直接报
`unrecognized arguments: --no-browser`，以 exit code 2 退出。面板永远停在「正在启动 Tako…」，壳这边完全无感，
用户没法自助排查。

**真机复现**（用户 Windows 真机，tako-win-preview 包）：

- `brain\Tako.exe --port 0 --no-browser` → exited=True, code=2，stderr：
  `Tako.exe: error: unrecognized arguments: --no-browser`
- `brain\Tako.exe --port 0` → 打印 `http://127.0.0.1:61294/?t=...`，面板页 HTTP 200、103527 字节。
  大脑本体没问题，纯粹是参数。

**修复点**：

1. `windows/tako_entry.py`：在 import 大脑之前把 `--no-browser` 从 `sys.argv` 剥掉；同时保留「给了 `--no-browser`
   就不补 `--open-browser`」的语义，`--no-browser` 是入口自己消化的 cue，不透传给大脑。
2. `Sources/brain/tako_server.py`：argparse 增加 `--no-browser`（`store_true`，不开浏览器；默认本来就不自动开，
   不需要额外分支），任何路径传它都不会炸；Mac 侧既有语义不变。
3. `shell/src-tauri/src/main.rs`：大脑 stderr 从 `Stdio::null()` 改成 piped，逐行打到壳的 stderr；stdout 读到
   EOF 还没拿到 URL 时，打出大脑的退出状态（`try_wait`），不再无声卡死在启动页。

**生效条件**：入口脚本和大脑代码都被 PyInstaller 收进 `brain\Tako.exe`，所以**必须重新打包 `Tako-win-x64.zip`
（和 arm64 包）才能生效**；旧包里的 `brain\Tako.exe` 仍是坏的，只换壳不行。

**等价验证**：在 Linux VM 上用同一份入口脚本跑 `--port 0 --no-browser` 与 `--port 0`，都在 6 秒内打印
`http://127.0.0.1:<port>/?t=...`，curl 取面板页 HTTP 200、约 10 万字节，进程保持存活；绕过入口直传大脑
`--no-browser` 也被 argparse 接受。壳侧 `cargo check --target x86_64-pc-windows-msvc` 通过（EXIT=0）。

### 手动验证清单（干净 Windows 电脑）

1. 解压新包，双击 `tako-shell.exe`。
2. 期望 5 秒内面板窗加载出界面（不再停在「正在启动 Tako…」），小章鱼出现在角落。
3. 看 `%LOCALAPPDATA%\Tako`（或自设的 `TAKO_HOME`）里出现运行痕迹（`working.json`、记录目录等；走源码路径时
   会写 `panel.url`）。
4. 右键托盘「退出」：大脑一起停掉；任务管理器里没有残留的 `Tako.exe`。
5. 反例排查：面板一直转圈 → 先看大脑 stderr 有没有 argparse 报错或启动 traceback；再确认 `brain\Tako.exe`
   挨着 `tako-shell.exe`，解压完整。

## 装完不合适，去哪说

缺口逐条列在 [ACCEPTANCE.md](ACCEPTANCE.md) 里，包括托盘行为、墨圈观感、多屏落点这些必须在真机上确认的。发现它和清单不一致，那就是 bug，提 Issue 时把清单里那一行的名字一起写上。

下一版排在最前面的四件：`step` 和 `fill`（能点能填）、`titles`（一次读回所有窗口）、单实例、高 DPI 下的贴边精度。再往后是快捷键与划词、以及自绘界面（微信、Electron）的截图识别。

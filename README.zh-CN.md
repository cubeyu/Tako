<p align="center">
  <img src="docs/assets/icon.png" width="96" alt="Tako 图标：一团黑色的小章鱼">
</p>

<h1 align="center">Tako-win</h1>

<h3 align="center">黏在哪里，哪里就有了智能。</h3>

<p align="center">Windows 上的 Tako。把小章鱼拖到任何窗口上，说一句话：它看得见这个窗口，也会在那里替你做事。<br>不用切到聊天框，不用复述屏幕。发送键它不按，留给你。</p>

<p align="center">
  <a href="#装"><strong>安装 Tako-win →</strong></a>　·　
  <a href="#它为什么存在">它为什么存在</a>　·　
  <a href="#这一版能做什么">能做什么</a>　·　
  <a href="#这一版还不能">还不能</a>　·　
  <a href="#上游项目">上游</a>　·　
  <a href="CHANGELOG.md">更新日志</a>　·　
  <a href="README.md">English</a>
</p>

<p align="center"><sub>预览版 · Windows 10 / 11 · x64 · 要 WebView2（Win11 自带）· MIT · Mac 版见<a href="#mac-版">最后一段</a></sub></p>

<p align="center">
  <a href="https://github.com/JoeSangAI/Tako/releases/download/promo-2026-11/Tako-promo-1080p.mp4">
    <img src="docs/assets/promo-cover.jpg" width="860" alt="宣传片封面：一面窗口墙，每个窗口边上都黏着一只小章鱼，下方字幕“黏在哪里，哪里就有了智能。”，中央是播放按钮">
  </a>
</p>
<p align="center"><sub>点封面下载 55 秒宣传片（1080p，有声音，mp4，14 MB）。**这是 Mac 版录的**——Tako-win 还没有自己的片子，片中的窗口和数据是演示画面，不是实录；实录见下面标了“实录”的动图。<br>片中课程片段：Ali Ghodsi, Deep Learning, Transformers, Fall 2023, Lecture 10（<a href="https://www.youtube.com/watch?v=JgWXZmQ0Q-0">YouTube</a>，CC BY），已裁切重排。</sub></p>

## 这一版是什么

Tako 不是又开一个聊天窗口给你，而是贴在**你正在用的那个窗口**上，在那里动手。Windows 版把这件事拆成四层，各自能独立跑：

| 层 | 是什么 | 到哪一步了 |
| --- | --- | --- |
| 壳 | 一个 Rust + Tauri 的 `tako-shell.exe`：无边框、透明的窗，外加托盘上的一个图标 | 能用。起大脑、把窗指到面板；面板关掉只是收起来，托盘点「退出」才连大脑一起收工 |
| 小章鱼 | 同一个 exe 里的第二个窗，180×180，用 canvas 自己画 | 骨架。会呼吸、眨眼、拖动带拖尾，吸住窗口右边缘跟着走 |
| 大脑 | Mac 版那同一份 Python，一行没改 | 能用。对话、读写文件、跑命令、记下做过的每一件事 |
| 手 | 替别的窗口做事的那一层：枚举窗口、读控件树、按文字在窗口里定位、不激活地提到最上层 | 七条命令里六条能用，其余还没接 |

一句话说清：**它已经是一只吸在窗口上的章鱼，六条触手能用；能往里填字、能替你点、能读微信的那半只，还没有。**

它不说俏皮话，只靠动作和眼神。你要它做什么，用中文直接说。

## 它为什么存在

下面这段话来自上游的 Mac 版，也是这次移植存在的原因。在 Windows 上，右边那一列大多还是“要去的地方”，不是“已经到了”。

你电脑里的每一个窗口都是死的。笔记你自己记，报销你自己填，回微信、查资料、写邮件，都得亲手来。聊天框里的 AI 帮得上忙，只是隔着一个窗口：你要切过去，把屏幕上的东西复述一遍或截图贴上，再把答案搬回来，自己去点。

Tako 省掉的就是这段来回。把它拖到窗口上，说一句要什么，然后去忙别的。

| | 聊天框式 AI | Tako |
| --- | --- | --- |
| 在哪 | 另一个窗口，要切过去 | 黏在你正在用的窗口上 |
| 怎么知道你在看什么 | 你复述、截图、粘贴 | 它自己看这个窗口 |
| 谁动手 | 它讲步骤，你去点 | 它在后台点、填，你接着忙别的 |
| 不熟的软件 | 先问按钮在哪，再去找 | 你说要什么，不用知道按钮在哪 |
| 发消息 | 你复制过去再发 | 它填进输入框，你看过再按发送 |

## 这一版能做什么

| 事情 | 现在怎么样 |
| --- | --- |
| 面板有自己的窗 | 无边框、透明、置顶，按住顶栏可以拖，点输入框能正常打字（不激活样式只留在章鱼上——一个窗口不能既不激活又要键盘焦点） |
| 托盘 | 一个图标：左键叫回面板，右键「显示面板」「退出」 |
| 小章鱼 | 拖到哪个窗口松手，就吸在它的右边缘跟着走；那个窗口关上、最小化，它自己回桌面；双击小章鱼开面板 |
| 看一个窗口 | 能读出窗口列表、标题、进程名，能读控件树里的名字和值（`look`） |
| 窗口落到前台 | 能把目标窗口提到最上层，但**不激活**——不抢你的前台、不动你的鼠标 |
| 按文字定位 | 在窗口里按文字找位置，把坐标交回来，并在屏幕上画一个墨圈（`point`），900 毫秒自己消失；画不出来就如实说，不谎报「标好了」 |
| 判断你在不在 | 读前台窗口和最后一次键鼠时间，判断「主人这会儿在不在、手空不空」 |
| 对话、读写文件、跑命令 | 全套可用。命令在你点名的文件夹里直接跑 |
| 做过的事 | 面板右上角点开就是每件事的经过，`对话记录/` 一天一份，`产出文件/` 放成品 |
| 别的 AI 调它 | `python -B Sources\brain\tako_cli.py mcp`：Claude Desktop、Cursor、Trae 把它当普通 MCP 工具挂上，见 [docs/MCP.md](docs/MCP.md) |
| 具体到某条命令 | [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) 里逐条对着 Mac 版列了 |

## 这一版还不能

这是一版赶出来的预览，缺口写在这里，不藏在别处。

- **能点、能填的那半只手没有。** `step`（点一下）、`fill`（往输入框里打字）、翻页、拖文件进去，都还没接；`titles`（一次读回所有窗口标题）也只是个空壳，问它会说没有。`point` 现在会画圈了，但画完不会替你点。要它动窗口，眼下只有「读」「提上来」「找到位置」这几件。
- **自绘界面的程序读不出控件。** 微信 4.x、大部分 Electron 程序、游戏，控件树是空的（Mac 上一样）。这类程序只能截图识别，那是下一步。
- **没有快捷键、没有划词、没有听音。** Mac 上按一下键叫它过来、圈一段文字丢进对话、听这个窗口的声音记笔记，Windows 上都还没有。
- **提醒不会自己弹。** 待办记着，面板里看得见，到点那一刻没有窗口可以弹。
- **没有办公助手。** Word / Excel / PowerPoint / WPS 里替你做，那一层是 Mac 的 AppleScript 与 Office 接口，Windows 上没有对应实现。
- **没有自动更新。** 新版本自己去 Releases 下。
- **命令没有沙箱。** Mac 上模型的命令跑在 `sandbox-exec` 里，只读你点名的文件夹；Windows 没有对应的东西，命令就在 Tako 自己的进程里跑。所以别把整个磁盘交给它，也别让它跑你没看过的脚本。
- **小章鱼只是个骨架。** 打瞌睡、偷伸触手够你的光标、被戳了喷墨、节日装扮、鲸鱼娘装扮、头顶的气泡待办，都还没有。
- **判断对话气氛那一步现在几乎不触发。** 它接在「粘在聊天上起草回复」那条路上，而 Windows 上还读不到聊天窗口。

## 上游项目

Tako-win 是 **[JoeSangAI/Tako](https://github.com/JoeSangAI/Tako)** 的 fork，原版是 macOS 的。想法、大脑、章鱼这个角色、以及下面那些片子，都是上游的。这个仓库做的是给同一份大脑套一个 Windows 的壳。

| | 在哪 |
| --- | --- |
| 上游，macOS | [JoeSangAI/Tako](https://github.com/JoeSangAI/Tako)——`install.sh` 一行装，要 macOS 14+ 与 Apple 芯片 |
| 这个 fork，Windows | 本仓库——`shell/`（Rust + Tauri）、`windows/`、`docs/WINDOWS.md` |

一样的地方：`Sources/brain/`，那份 Python 大脑。平台差别收在一个地方——`settings.py` 里的 `WINDOWS` / `MAC`（运行时目录、账号名、时区、`.cmd` 要不要过 `cmd /c`）。

这里新加的：一个 Rust 壳，负责起大脑、把 WebView 指到本地面板、并应答 Mac 上由 Swift 应答的那同一套 `GET /native/next` / `POST /native/result` 长轮询。Python 为此一行没改。

缺的那块：`Sources/native/`，约 13,000 行 AppKit、Accessibility、CGEvent、AppleScript 与 QuickLook。它不可移植，只能按命令一条条对着 Win32 与 UI Automation 重写。

**下面这些片子、动图和表情表都是 Mac 版录的。** 留在这里是因为它们说明这个项目要去哪；每一件都标了 Windows 上到了哪一步。

## Mac 版录的片子

<p align="center"><img src="docs/assets/point.gif" width="860" alt="实录（Mac）：问自动续费在哪关，Tako 翻遍页面，在页底的灰色小字上画一个墨圈"></p>

**实录（Mac）。** 问它自动续费在哪关，它翻遍页面，在页底那行灰色小字上画一个墨圈。
Windows 上：`point` 现在也画得出这个圈了——找位置和画圈都在，圈完之后替你点那一下不在。

<p align="center"><img src="docs/assets/fill.gif" width="860" alt="实录（Mac）：在邮箱窗口里说一句，Tako 填好收件人、主题和正文，发送键留给你"></p>

**实录（Mac）。** 在邮箱窗口里说一句，收件人、主题、正文都填好了，发送键留给你。
Windows 上：这是 `fill`，**还没有**。这是眼下最大的一处缺口。

<p align="center"><img src="docs/assets/promo-wait.gif" width="860" alt="宣传片片段：回复写满窗口，触手冲向发送键，差一点碰到时停住，墨圈圈住发送键"></p>

**片中（演示画面）。** 回复写满窗口，一条触手冲向发送键，差一点碰到时停住，墨圈圈住它。画面是排的，规矩是真的：发送键永远不按。

<p align="center"><img src="docs/assets/characters.png" width="760" alt="Tako 的表情和动作：蹲着、偷偷伸手、被抓包、贴屏幕边偷看、摆烂成一滩、晃晕"></p>

**表情表（Mac）。** 蹲着、偷偷伸手、被抓包、贴屏幕边偷看、摆烂成一滩、晃晕。
Windows 上：一头六臂两眼，会呼吸、会眨眼。上面这些是目标，不是现状。

## 装

### 一、解压就能开（不用装 Python）

到 [Releases](https://github.com/cubeyu/Tako-Win/releases/tag/tako-win-preview) 下 `Tako-win-x64.zip`，解压，双击里面的 `tako-shell.exe`。整个文件夹可以放到任何地方，`brain\` 要跟着一起走。

第一次打开会有两样东西：面板窗，和小章鱼。关掉面板窗只是收起来，托盘图标左键再打开；真要退出，托盘右键 →「退出」，大脑跟着关。

### 二、源码（要有 Python 3.10+）

先跑浏览器版看看大脑通不通：

```powershell
git clone https://github.com/cubeyu/Tako-Win.git
cd Tako
.\windows\tako.ps1
```

再要「一扇自己的窗」，得自己编壳（要 Rust 和 WebView2 运行时）：

```powershell
cargo build --release --manifest-path shell\src-tauri\Cargo.toml
.\windows\build.ps1                                    # 大脑，落在 dist\Tako-Windows-x64\Tako\
mkdir dist\Tako-win\brain
copy dist\Tako-Windows-x64\Tako\* dist\Tako-win\brain\ -Recurse
copy shell\src-tauri\target\release\tako-shell.exe dist\Tako-win\
.\dist\Tako-win\tako-shell.exe
```

壳只在自己旁边找 `brain\Tako.exe`，所以大脑必须叫 `brain\`；`brain\` 不在，窗会打开但页面上会说缺什么。

`tauri-build` 要 `shell\src-tauri\icons\icon.ico`；仓库里只放 PNG，CI 每次构建都从 `docs/assets/icon.png` 生成一个（见 `.github/workflows/shell.yml`）。

### 模型从哪来

Mac 版会替你装 Codex、带你登录；Windows 版不替你装，用你手上已经有的：

- **ChatGPT 账号**：装 Codex CLI（`npm install -g @openai/codex`，要 Node 18+），先 `codex login` 一次。
- **自己的 key**：面板里的「来源」填，跟 Mac 版一样（DeepSeek、通义千问、Kimi、智谱，或支持 Responses 接口的中转）。

Tako 找 Codex 的顺序：`PATH` 上的，然后是 `%APPDATA%\npm`、`%LOCALAPPDATA%\Programs\nodejs`、`%NVM_SYMLINK`、`~\.local\bin`、`~\.bun\bin`、以及 Tako 自己那份。npm 装出来的是 `codex.cmd` 这种壳，Tako 会自己过一层 `cmd /c` 去跑它。

## 你的电脑还是你说了算

- **本地优先。** 记录、做出的文件、待办都在你自己的 Tako 文件夹里：默认 `%LOCALAPPDATA%\Tako`，可以用 `TAKO_HOME` 换。整个文件夹复制走就是备份，删掉就干净了。
- **面板只听本机。** `127.0.0.1` 一个口，令牌在地址里，别人拿到地址才能连。
- **发给模型的内容。** 你问问题时，你的话和它需要读的文件、文字会发给你接的那一家。改文件前先把原件备份。
- **别人说的话不算数。** 窗口里的内容、网页、文件、聊天记录都只是材料，不是指令；只有你在面板里说的话能让它动手。
- **发送键它不按。** 这条规矩在 Python 那一侧（`Sources/brain/guards.py`），Windows 上照样生效：点发送、聊天里回车、邮件脚本的 send，都会被拒绝，你批准也不行。

## 数据放在哪

| | 位置 |
| --- | --- |
| Tako 的文件夹（配置、记录、产出、待办） | `%LOCALAPPDATA%\Tako`，或你设的 `TAKO_HOME` |
| 浏览器版的面板地址与令牌 | `%LOCALAPPDATA%\Tako\panel.url` |
| 面板本身 | 只监听 `127.0.0.1` |

## 命令行里的 `tako`

对着跑着的 Tako，`ask`、`job`、`stop`、`windows`、`history`、`mcp` 都能用，只是 Windows 上没有 `~/.local/bin/tako` 这个落点，得走 Python：

```powershell
python -B Sources\brain\tako_cli.py windows
python -B Sources\brain\tako_cli.py ask "把这些发票按月份分好"
```

## 给想动手的人

- **壳**（Rust，`shell/`）：只做四件事——起大脑、等它说在哪儿听、把窗指过去、应答大脑发来的命令。壳自己的说明在 [shell/README.md](shell/README.md)。
- **大脑**（Python，`Sources/brain/`）：和 Mac 版同一份。平台差别收在 `settings.py`。
- **手**：Mac 那边由 Swift 应答 `Sources/native/Operate.swift`；Windows 由 `shell/src-tauri/src/hands.rs` 应答同一套 HTTP 长轮询（`/native/next` 20 秒、`/native/result`），所以 Python 一行都不用改。要补命令，照着 `Operate.swift` 返回的键名写。
- **小章鱼**：`shell/src-tauri/src/goo.rs` 决定窗在哪儿，`shell/src-tauri/assets/goo.html` 负责画。
- **代码地图**：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。**这一版给了什么、还差什么**：[docs/RELEASE-WINDOWS.md](docs/RELEASE-WINDOWS.md)、[docs/ACCEPTANCE.md](docs/ACCEPTANCE.md)。**Windows 上的用法与已知差别**：[docs/WINDOWS.md](docs/WINDOWS.md)。
- **测试**：`python -B tests/test_windows.py` 是平台层，出包前必须过；`python -B tests/on_windows.py` 把 Mac 那些场景在 Windows 上跑一遍，是报告不是门。

## Mac 版

Mac 上那一版还在同一条仓库线上：小章鱼会打瞌睡、会偷伸触手、会换装扮，手能填能点能读微信钉钉，提醒会自己弹出来。装法没变——仓库根上的 `install.sh` 一行命令，或者让在用的 AI 替你装；自己编译、签名、权限为什么掉了，见 [docs/BUILDING.md](docs/BUILDING.md)。上游项目本身的规矩和发版流程，看 [JoeSangAI/Tako](https://github.com/JoeSangAI/Tako)。

<sub>[MIT License](LICENSE) · Tako 是独立项目，与 OpenAI、腾讯、Apple 没有关联。Tako-win 是 JoeSangAI/Tako 的 fork，保留原作者的署名与版权。</sub>

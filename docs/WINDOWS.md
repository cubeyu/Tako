# Tako 的 Windows 版本（预览）

Mac 上的 Tako 是一只黏在窗口上的小章鱼：它看得见你正开着的窗口，也替你操作。Windows 上现在还没有那半只。
这个版本有的是同一个大脑：一样听懂你说话、接你已有的模型、看和改文件、跑命令、把做好的东西交给你，
面板（那块聊天卡片）是浏览器里的一个页面。

**一句话：Windows 预览版能想、能读写、能交活，不能碰窗口。**

## 能做什么，不能做什么

| | Windows 预览版 | Mac 版 |
| --- | --- | --- |
| 对话、接你已有的 AI（ChatGPT 登录或自己的 key） | 能 | 能 |
| 读你给的文件、文件夹，改出副本交给你 | 能 | 能 |
| 在对话里点名的文件夹里跑命令 | 能（不受沙箱限制，见下） | 能（沙箱内） |
| 作品记录、历次对话、待办列表 | 能看 | 能 |
| 操作别的窗口：填写、点击、读取界面 | 不能 | 能 |
| 黏在窗口边上的小章鱼、⌃⌥T 跳过来 | 不能 | 能 |
| 划词、截图、圈住某一块再说 | 不能 | 能 |
| 到点提醒弹出来 | 不能（面板里能看到待办，不会自己跳出来） | 能 |
| 办公助手（Word/Excel/PowerPoint/WPS 里替你做） | 不能 | 能 |

只有大脑意味着两件事，要在用之前知道：

- **没有沙箱。** Mac 上模型的命令跑在 `sandbox-exec` 里，只读你点名的文件夹。Windows 没有对应的东西，
  命令在 Tako 自己的进程里直接跑。所以别把整个磁盘交给它，也别让它跑你没看过的脚本。
- **没有手。** 要动窗口的请求会马上回一句「这个版本没有手」，而不是等三十秒。

## 装

两种用法，都是同一份大脑。

### 一、源码（要有 Python 3.10+）

```powershell
git clone https://github.com/cubeyu/Tako.git
cd Tako
.\windows\tako.ps1
```

双击 `windows\Tako.cmd` 也一样。第一次运行会在 `%LOCALAPPDATA%\Tako` 建自己的文件夹，
然后在默认浏览器里打开面板。要停，关掉那个窗口（或 Ctrl+C）。

### 二、安装包（不用装 Python）

到 [Releases](https://github.com/cubeyu/Tako/releases/tag/windows-preview) 下 `Tako-Windows-x64.zip`
（普通 64 位电脑）或 `Tako-Windows-arm64.zip`（骁龙那类 ARM 电脑），解压，双击 `Tako.exe`。

## 模型从哪来

Mac 版会替你装 Codex、带你登录。Windows 预览版不替你装，用你已有的：

- **ChatGPT 账号**：装 Codex CLI（`npm install -g @openai/codex`，要 Node 18+），先 `codex login` 一次。
- **自己的 key**：面板的「来源」里填，跟 Mac 版一样。

Tako 找 Codex 的顺序：`PATH` 上的，然后是 `%APPDATA%\npm`、`%LOCALAPPDATA%\Programs\nodejs`、
`%NVM_SYMLINK`、`~\.local\bin`、`~\.bun\bin`、以及 Tako 自己那份（如果有）。npm 装的是 `codex.cmd`
这种壳，Tako 会自己过一层 `cmd /c` 去跑它。

## 数据放在哪

| | 位置 |
| --- | --- |
| Tako 的文件夹（配置、作品、记录、待办） | `%LOCALAPPDATA%\Tako`，或你自己设的 `TAKO_HOME` |
| 面板地址与令牌 | `%LOCALAPPDATA%\Tako\panel.url` |
| 面板本身 | 只监听 `127.0.0.1`，令牌在地址里，别人拿到地址才能连 |

想搬走或备份：整个文件夹复制走就行。想清干净：先关掉 Tako，再删掉这个文件夹，
以及 `%APPDATA%\npm` 里你不想留的 Codex。

## 命令行的 `tako`

`tako --status`、`tako ask "..."` 这些在 Windows 上也用，只是没有 `~/.local/bin/tako` 这个落点：

```powershell
python -B Sources\brain\tako_cli.py --status
python -B Sources\brain\tako_cli.py ask "把这些发票按月份分好"
```

## 已知的差别

- **时区**：Windows 自己没有时区数据库。装了 `tzdata`（安装包已带；源码方式 `pip install -r windows\requirements.txt`）
  时，你在配置里写的时区照用；没装就退回系统时区。
- **提醒**：到点的那一刻没有窗口可以弹，待办留在面板里。
- **时区**：Windows 没有 `TZ` 这种东西，模型跑的命令看到的是这台电脑自己的时区，不是你在配置里写的那个。
- **被强行结束时**：任务管理器、崩溃、断电这种不给招呼的结束，最后 1 秒说的话可能还在面板上、还没写进当天的记录。
  `Ctrl+C` 关掉控制台窗口是干净的，会把它写完再走。
- **测试**：Windows 自己那一层（文件夹、`.cmd` 要不要过 shell、没有手、哪些路径能被指）在 `tests/test_windows.py`，
  这是出包前必须过的那一道。
  `tests/test_turns.py` 是写给 Mac 的：指窗口、填网页、Office 助手、`sh` 脚本、`TZ` 这些场景在 Windows 上没有对应的东西，
  能在这台电脑上成立的 32 组由 `python -B tests/on_windows.py` 一组一个进程地跑（各带时限，卡住的一组算失败，不会拖死 CI）。
  它是**报告，不是门**：这些场景是按 Mac 上的节奏写的，在共用的 runner 上有一两组会因为「这一轮留下的空文件夹什么时候被收走」这种
  时序问题偶发变红，那跟 Windows 没关系，也不该决定要不要出这个预览包。红了会在 run 页面留一条 annotation，
  日志里是这一组的完整输出。所以：平台层不过 → 不出包；场景红了 → 照出包，但留痕。

## 给写代码的人

- 平台判断只有一处：`Sources/brain/settings.py` 的 `WINDOWS` / `MAC`，以及 `command()`（`.cmd` 壳要过 `cmd /c`）。
- 没有 app 这件事由环境变量说出来：`TAKO_NO_HANDS=1`。启动器会设它；测试不设，所以测试里仍然可以扮演 app。
- 面板在没有 `window.webkit.messageHandlers.goo`（也就是普通浏览器）时，自己打开桌面那段对话。
- 打安装包：`.\windows\build.ps1`，产物在 `dist\Tako-Windows-<架构>\`。CI 用同一份脚本，
  x64 和 arm64 各打一个。

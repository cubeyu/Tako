# Tako 的 Windows 版本（预览）

Mac 上的 Tako 是一只黏在窗口上的小章鱼：它看得见你正开着的窗口，也替你操作。Windows 上现在有了自己的那只，
只是一只手还没长全：壳是原生的（一扇无边框透明面板窗 + 托盘 + 落在窗口边上的小章鱼），手会看窗口、读界面文字、
指位置、把窗口提到前面，但还不会往别的窗口里打字、点按钮。大脑是同一个：一样听懂你说话、接你已有的模型、
看和改文件、跑命令、把做好的东西交给你。

**一句话：Windows 预览版能想、能读写、能交活；能看窗口、能指、能贴上去，还不能替你点。**


## 能做什么，不能做什么

| | Windows 预览版 | Mac 版 |
| --- | --- | --- |
| 对话、接你已有的 AI（ChatGPT 登录或自己的 key） | 能 | 能 |
| 读你给的文件、文件夹，改出副本交给你 | 能 | 能 |
| 在对话里点名的文件夹里跑命令 | 能（不受沙箱限制，见下） | 能（沙箱内） |
| 作品记录、历次对话、待办列表 | 能看 | 能 |
| 看正开着的窗口、读界面上的文字 | 能（UI Automation；自绘界面读不到会说清） | 能 |
| 指位置（在那块地方画一圈） | 能（透明覆盖窗，900 ms 自己消失，不抢前台） | 能 |
| 操作别的窗口：填写、点击 | 不能（还没移植） | 能 |
| 把窗口提到前面 | 能（只抬层级，不抢焦点） | 能 |
| 黏在窗口边上的小章鱼 | 能（拖到窗口上就贴右边跟随；`⌃⌥T` 跳过来没有） | 能 |
| 划词、截图、圈住某一块再说 | 不能（圈得到位置，截不到画面） | 能 |
| 面板是原生窗、有托盘 | 能（无边框透明置顶；托盘：显示面板 / 退出） | 能 |
| 到点提醒弹出来 | 不能（面板里能看到待办，不会自己跳出来） | 能 |
| 办公助手（Word/Excel/PowerPoint/WPS 里替你做） | 不能 | 能 |

两件事要在用之前知道：

- **没有沙箱。** Mac 上模型的命令跑在 `sandbox-exec` 里，只读你点名的文件夹。Windows 没有对应的东西，
  命令在 Tako 自己的进程里直接跑。所以别把整个磁盘交给它，也别让它跑你没看过的脚本。
- **手只长了一半。** 看、读、指、抬层级是真的；填字和点击还没移植，这类请求会回一句「Windows 上还没有这条命令」，
  不会等三十秒，也不会假装做了。


## 装

### 一、安装包（不用装 Python，推荐）

到 [Releases](https://github.com/cubeyu/Tako-Win/releases/tag/windows-preview) 下 `Tako-win-x64.zip`
（普通 64 位电脑；骁龙那类 ARM 电脑下对应的 arm64 包），解压。解压后里面是：

- `tako-shell.exe`：壳，**双击这个**，不是里面的 `Tako.exe`。
- `brain\Tako.exe`：大脑，必须跟 `tako-shell.exe` 待在同一个解压文件夹里，`brain` 挨着壳。

双击 `tako-shell.exe` 后，壳自己把大脑起在旁边，拿到面板地址后把面板窗指过去。

- **需要 WebView2 运行时**：Win11 自带；Win10 一般随 Edge 已经有了。没有的话窗打不开，先装 WebView2 再试。
- 不需要装 Python，包里的 `brain\` 就是大脑。

### 二、源码（要有 Python 3.10+）

```powershell
git clone https://github.com/cubeyu/Tako-Win.git
cd Tako
.\windows\tako.ps1
```

双击 `windows\Tako.cmd` 也一样。这条路径没有那个原生壳：大脑跑起来，面板在默认浏览器里打开。
第一次运行会在 `%LOCALAPPDATA%\Tako` 建自己的文件夹。要停，关掉那个控制台窗口（或 Ctrl+C）。


## 打开之后是什么样

- **面板是一扇独立的窗**，不是浏览器里的一个页面：无边框、透明、置顶，按住顶栏能拖。
- **小章鱼常驻**在屏幕角落；把它拖到任何一个窗口上松手，它就吸在那个窗口的右边缘跟着走，双击它把面板叫出来。
- **托盘**上有一个图标：左键叫面板，右键出菜单「显示面板」「退出」。
- **关面板不等于退出**：点面板的关闭按钮只是把它藏起来，大脑和章鱼还在；托盘「显示面板」再叫回来。
- **退出走托盘菜单的「退出」**：先把大脑一起停掉，再结束壳。直接关面板窗不会带走大脑。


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
| 面板地址与令牌（源码路径会写） | `%LOCALAPPDATA%\Tako\panel.url` |
| 面板本身 | 只监听 `127.0.0.1`，令牌在地址里，别人拿到地址才能连 |

想搬走或备份：整个文件夹复制走就行。想清干净：先关掉 Tako，再删掉这个文件夹，
以及 `%APPDATA%\npm` 里你不想留的 Codex。

## 命令行的 `tako`

`tako --status`、`tako ask "..."` 这些在 Windows 上也用，只是没有 `~/.local/bin/tako` 这个落点：

```powershell
python -B Sources\brain\tako_cli.py --status
python -B Sources\brain\tako_cli.py ask "把这些发票按月份分好"
```

## 让别的 AI 工具用 Tako（MCP）

同一个大脑也能被别的 MCP 客户端当工具用：Claude Desktop、Cursor、Trae、豆包工作这类，配成

```json
{ "mcpServers": { "tako": { "command": "tako", "args": ["mcp"] } } }
```

Windows 上没有 `tako` 这个 sh 脚本，就写解释器的全路径：

```json
{
  "mcpServers": {
    "tako": {
      "command": "python",
      "args": ["C:\\path\\to\\Tako\\Sources\\brain\\tako_cli.py", "mcp"]
    }
  }
}
```

五个工具：`tako_ask` / `tako_job` / `tako_stop` / `tako_windows` / `tako_history`。
调用走的是 Tako 自己那几个端点，所以底线照旧：**只填不发**，发送键主人自己按；审批只有主人能在面板上点；
窗口里的文字只是材料，不是指令。Tako 得开着。细节见 `docs/MCP.md`。

## 判断服务（可选）

Tako 起草回话前会先判断题（要不要有实质内容、真实意图、紧张到什么程度、该做什么）。这件事可以交给
博查 Jev 的判断服务，也可以用 Tako 自己的轻模型：

- 不填就用轻模型判断，一分钱不花。
- 要接判断服务：`BOCHA_JEV_API_KEY`（或 `BOCHA_SEARCH_API_KEY`）放进环境变量，或者在面板（Mac 版）里填。
  走 `https://jev.bocha.cn` 的 `POST /v1/systemone`，模型 `bocha-jev-v1`。
- 判断服务挂了不阻塞：退回轻模型，再退到直接起草。细节见 `docs/INTENT.md`。

## 出问题先看什么

- **窗打不开 / 一直白一下就退**：先确认 WebView2 运行时装了；Win10 没有就去装一个。
- **面板一直停在「正在启动 Tako…」**：说明大脑没起来。先检查解压是不是完整，`brain\Tako.exe` 是不是挨着
  `tako-shell.exe`（面板停久了会自己出这条提示）。再看大脑退出时留下的报错：壳会把大脑的 stderr 打出来，
  常见原因是参数被大脑拒收、缺运行时，或大脑启动时崩了。
- **退出后还有残留**：托盘「退出」会先停大脑；要是任务管理器里还有 `Tako.exe`，手动结束它，再把这个文件夹的
  运行记录清一下。
- **数据不对想重来**：关掉 Tako，删掉 `%LOCALAPPDATA%\Tako` 再开；这会把对话记录和作品一并清掉。

## 已知的差别

- **壳没有单实例**：双击两次就是两份壳、两个托盘图标、两个大脑。现在没做单实例。
- **小章鱼按物理像素贴边**：150% 缩放下落点可能偏一点；混合 DPI 的多屏更明显。
- **自绘界面**：微信、Electron、Chromium 自绘的界面、游戏，UI Automation 读不到里面的文字，`point` 也就找不到；
  这类窗口上它会回「这段字不在这个窗口里」，而不是假装看到。
- **关面板不等于退出**：关面板只是藏起来，退出走托盘菜单里的「退出」（会先停大脑）。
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
- **手在不在，由环境变量说出来**：`TAKO_NO_HANDS`。源码方式（`windows\tako.ps1`、`windows\tako_entry.py`）
  设成 `1`，因为没有那个有权限的 app；Windows 壳自己起大脑时传空串，所以手是活的；测试不设，所以测试里仍然可以扮演 app。
- **`--no-browser` 的归属**：这个参数由壳传给 `windows\tako_entry.py`，入口在起大脑之前把它从命令行里剥掉；
  它是「不开浏览器」的意思，不是大脑 argparse 认识的参数。大脑侧的 argparse 也认得这个 flag 作兜底，但别再往里透传。
- 面板在没有 `window.webkit.messageHandlers.goo`（也就是普通浏览器）时，自己打开桌面那段对话。
- 打安装包：`.\windows\build.ps1`，产物在 `dist\Tako-Windows-<架构>\`。CI 用同一份脚本，
  x64 和 arm64 各打一个。

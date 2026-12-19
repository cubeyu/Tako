# freefall 集成（进程级）

> 上游：[`walidboulanouar/freefall`](https://github.com/walidboulanouar/freefall)，**MIT**，本轮钉 **v0.3.0**（上游 2026-12-17 发布）。
>
> 一句话：freefall 是「看着屏幕、用鼠标键盘替你干活」的一个完整产品。我们不搬它的代码，**把它官方发布的 Windows 版原样装进 Tako 的包目录，用两个进程跑**：headless 客户端 `freefall-windows.exe` + Python brain。Tako 侧只写胶水（启动、喂一句话、读 stdout、映射状态）。
>
> **硬契约：`freefall/` 目录里的文件一个字节都不改。** 任何「让它在 Tako 里更好用」的改动都必须在 Tako 侧（`shell/`）完成，不能改上游。升级＝换版本号与哈希后重新跑一次 `scripts/fetch-freefall.py`。

---

## 1. 为什么是进程级，而不是 vendor 或移植

| 方案 | 结论 | 理由 |
| --- | --- | --- |
| 移植 macOS 的 Swift app | 不做 | 上游**自己就有** Windows 实现（官方 release 有 `Freefall-windows-x64.msi`），移植等于重写一遍还要维护 |
| vendor 它的 Rust crate（`clients/{protocol,core,windows}`）进 `shell/src-tauri` | 不做 | 它钉 `windows = "=0.62.2"`，壳是 `windows = "0.58"`，同一份依赖树撞版本；而且 `vm` 上没有 cargo，改了也没法本地编译验证，等于盲改 |
| 直接调 Python brain 源码 | 不做 | brain 依赖 40 多个钉版 wheel（`pyproject.toml`），在 Tako 的 PyInstaller 大脑里再装一套等于自己造运行环境 |
| **跑官方 Windows 构建（本方案）** | 采用 | 上游保证二进制自洽（PSF 的 embeddable Python 3.13 + 全部依赖都在 MSI 里）；升级只改版本号与哈希；协议是公开规格，我们只按规格说话 |

代价：包里多 ~79.5 MB（见 §4），外加一个额外进程。换来的是「上游不欠我们任何 API 兼容承诺，我们也不欠上游任何补丁」。

---

## 2. 两个件是什么

MSI（`Freefall-windows-x64.msi`，30,965,847 B，sha256 `3d8e58fe9de50db96f83176f8855cac56ed002b3a0c885660820832f03c96da9`，**已与 release 的 `SHA256SUMS` 双向核对一致**）解开后是：

| 件 | 大小 | 是什么 |
| --- | --- | --- |
| `bin/freefall-windows.exe` | **1,467,392 B**，sha256 `b1505a9db8569e5c6e1aba9f542b2ee6a3ed99a486b2d28cbab2e93aaf421c2b` | headless Windows 客户端（Rust：`clients/windows` + `clients/core` + `clients/protocol`）。采集屏幕、读写 UIA 树、注入输入、跟 brain 走 WS |
| `brain/python/` | 裁剪后 **81,850,167 B / 2,540 文件** | PSF 签名的 embeddable Python 3.13 + `Lib/site-packages/freefall` 0.3.0 + 全部依赖（含 `vcruntime140.dll`，所以机器上不用再装 VC++ 运行库）。真正的决策者（模型调用、任务循环、安全检查） |
| `freefall-brain.cmd` | 335 B（0.2.0 是 227 B，现在带 `-I`） | 上游给的启脑脚本，随包保留（§6 原文） |
| `bin/freefall-brain.cmd` | 317 B | 给 PATH 用的转发壳：安装器只把 `bin\` 放进 PATH，它再转上一层去跑真脚本 |
| `freefall.cmd` | 4,472 B | 开始菜单入口（交互式起 brain + 逐条喂任务，dry-run）。我们只随包保留，不执行它 |
| `LICENSE.txt` | 1,099 B | MIT 正文，随包保留 |

落位（打包前后一致，`shell.yml` 的 `Compress-Archive` 直接把它带进 zip）：

```
Tako-win\
├── tako-shell.exe
├── brain\Tako.exe              ← Tako 自己的 Python 大脑，别和 freefall 的 brain 混
└── freefall\
    ├── bin\freefall-windows.exe
    ├── bin\freefall-brain.cmd
    ├── brain\python\python.exe
    ├── freefall-brain.cmd
    ├── freefall.cmd
    ├── LICENSE.txt
    ├── MANIFEST.json           ← 本轮实测数字（体积/文件数/exe sha256/逐项裁剪量）
    └── MANIFEST.txt            ← 同上的五行摘要
```

**布局不能改**：客户端自己从 exe 往上一层再往下找 `brain\python\python.exe`（`clients/windows/src/brain.rs::bundled_python()` = `exe.parent().parent().join("brain/python/python.exe")`，上游单测 `the_bundled_python_is_one_folder_above_bin` 就断言这件事）。0.3.0 把 `freefall-brain.cmd` 复制了一份到 `bin\`、新增了 `freefall.cmd`，但 **`bin\` 与 `brain\` 仍是兄弟目录，这条前提没变**。放别处客户端只会报「连不上 brain」。

---

## 3. 怎么拿到（`scripts/fetch-freefall.py`）

```bash
python scripts/fetch-freefall.py                     # 默认落 dist/Tako-win-x64/Tako-win/freefall
python scripts/fetch-freefall.py --msi /tmp/ff.msi   # 复用已下载的 MSI（仍然校验哈希）
python scripts/fetch-freefall.py --no-trim           # 原样保留（约 82 MB）
```

流程：下载 → **双重哈希校验**（脚本内硬编码 `3d8e58fe…6da9`，同时拉 release 的 `SHA256SUMS` 并要求两者一致，任一方对不上就退出）→ 解包（Windows 用 `msiexec /a`，Linux 用 `msiextract`）→ 定位 `freefall-windows.exe` 反推根目录 → 拷贝 → 按 §4 裁剪 → 写 `MANIFEST.json` → 落 stamp 文件（同参数重跑会直接跳过，`--force` 可重建）。

镜像默认先连 `https://github.com`，失败再走 `https://gh-proxy.com/https://github.com`（`--mirror` 可覆盖；**`ghfast.top` 已 NXDOMAIN，别再用**）。**不手工塞文件**：CI 每次都跑这个脚本，包里的 freefall 一定是「某个已知哈希的 MSI 裁出来的」。脚本只放素材不碰代码；`scripts/` 不在 `shell.yml` 的 `paths` 里，单独推它不触发构建。

---

## 4. 体积与裁剪

实测（vm，2026-12-19，`python3 scripts/fetch-freefall.py --msi r23/ff030.msi`，56 秒跑完）：

| | 字节 | 说明 |
| --- | --- | --- |
| MSI 原始 | 30,965,847 | 装完 MSI 自带的东西（0.2.0 是 62,866,553） |
| 解包后 `brain/python` | **84,492,950** | 0.3.0 换 PSF 发行版，本身就不带 pdb/pip/Tk/headers/libs |
| 裁剪掉 | **2,642,783** | 见下表，只剩一项 |
| 裁剪后 `brain/python` | **81,850,167**（2,540 文件） | |
| **整棵 `freefall/`** | **83,323,465（79.5 MiB），2,544 文件** | **在 130 MB 上限内**，余量 46 MB |

> 口径：一律用真实字节（`tree_bytes` 累加），不用 `du`。0.2.0 时代裁掉了 119 MB（pdb/pip/Tk/include/libs），0.3.0 的 PSF 发行版已经不含这些，所以裁剪表从 12 项缩到 1 项——**不是我们放弃裁剪，是上游自己瘦了**。

裁剪清单（`fetch-freefall.py` 的 `TRIM`，每项都带理由；脚本运行时逐项打印删了多少）：

| 项 | 删掉 | 为什么可以删 |
| --- | --- | --- |
| `Lib/site-packages/PyWin32.chm` | 2,642,783 | PyWin32 的离线帮助文件，没有任何模块打开它 |

0.2.0 时期的 `**/*.pdb`（86.7 MB）、`pip`、`pythonwin`、`Tk` 全套、`include/`、`libs/` 在 0.3.0 的解包树里**全都不存在**（已 `ls`/`find` 逐个确认），所以 `TRIM` 表里那些条目已删除，而不是留着永不适配的模式。

**没删但可以再核的**（本轮不动，留给下一轮，因为删它们需要对 brain 做静态导入分析）：

| 候选 | 体积 | 风险 |
| --- | --- | --- |
| `brain/python/Lib` 下只剩 `site-packages` | — | PSF 发行版的标准库全在 `python313.zip` 里，没有 `venv`/`idlelib`/`lib2to3`/`pydoc_data`/`ensurepip`/`tkinter`/`test` 可删（已逐个确认不存在） |
| `PIL`、`cryptography`、`pydantic*`、`mcp` | 合计仍是最大头 | **运行期真依赖**（截图编解码、协议校验、MCP SDK），删了会直接崩，别碰 |

**裁剪的验收方式**：不是「看起来没事」，而是 ① 静态核 import（上面每条理由里的 grep）；② 跑一次 brain（§6 的做法，vm 上已做）；③ CI 里 `--fake` 起客户端连 brain 拿退出码 0（§12）。三条缺一条，这条裁剪就不算成立。

**0.3.0 现状**：① 与 ③ 成立（脚本实跑 + 本文件；CI 见 §12），② 只做过「Linux 源码 venv 起 brain」（0.2.0 树），0.3.0 的 `--fake` 还没跑过——`vm` 是 Linux，wine 托管不了这个 exe（§12）。

---

## 5. 客户端 CLI 契约（照抄上游 `clients/core/src/runner.rs` @ v0.3.0）

上游自己的 `USAGE`（逐字）：

```
usage: --fake [--brain URL] [--text TEXT] [--mode dry-run|background|guide] [--private NAME] [--seconds N] [--yes]
```

| 参数 | 默认 | 语义 |
| --- | --- | --- |
| `--brain` | `ws://127.0.0.1:8765/v1/session` | brain 的 WS 地址；给别的端口时 brain 也要给同一个端口 |
| `--text` | 无 | 一句话任务。**没有 `--text` 时只做连接检查**：不装采集/输入后端（用 fake 顶替）、不发任何帧，连上并建会话即退出 0，stdout 打 `connected, no screen sent (no --text: connection check only)` |
| `--mode` | `dry-run` | 见下 |
| `--private APP` | 无 | 只在这一个 app 上动手（按名字绑定窗口，`background` 模式必需） |
| `--seconds` | `30` | 一次任务的超时秒数 |
| `--fake` | 关 | 假后端（假画面、假 UIA 树、假输入记录器），**不截屏、不碰指针、不问同意** |
| `--yes` | 关 | **0.3.0 新增**：一次性同意这次 run 会拿到的「接收方集合」，答案记在 `~/.freefall/client-consent.json`（按集合记忆，换模型/换托管检查器会再问）。无 TTY 时必须带，否则它会去读 stdin 而我们给的是 null |

**`--max-width` 不在 Windows 客户端上**：它只存在于 `clients/linux/src/lib.rs::take_max_width()`（在共享 parser 之前摘掉），`clients/windows/` 全文没有。给 Windows exe 传 `--max-width` 会命中 `unknown argument` → 退出码 2。壳侧不要传。

**模式限制（这是本轮最重要的约束）**：

| 模式 | 能用吗 | 依据 |
| --- | --- | --- |
| `dry-run` | 能 | 默认。模型照常跑，命令只打印不执行 |
| `background` | 能，**必须配 `--private APP`** | 不配直接报错退出：`background mode acts on one app: add --private APP, for example --private notepad`；且 0.3.0 起 background 会**拒绝抢焦点的动作**（`no_target_app` / 焦点守卫） |
| `guide` | 能 | 只在画面上指，不注入输入 |
| **`drive`（全盘动手）** | **不能** | headless 二进制在 `parse_args` 里直接拒绝：`drive mode needs the app's consent flow, which this headless client does not have`。源码 `TODO(drive)` 列清了还差什么（同意流程 + #55 那批修复没在真机上跑过） |

所以 Tako 上「真动手」只能走 **`background` + 绑定单个目标 exe**。想全盘 drive，要等上游做完同意流程，我们不能自己开，也不加开关。

**stdout 契约（0.3.0，`run_with_output` 逐行）**，人看的提示/错误全在 stderr：

| 行 | 何时 |
| --- | --- |
| `session <id> with <brain>` | 会话建成 |
| `brain verified: it is the brain this launch started` | 这个 run 自己起的 brain，owner token 对上 |
| `brain not verified: this launch did not start the brain at <url>` | 用的是别人已经在跑的 brain（没有 token 可验） |
| disclosure 行 | 说出这次把屏幕/文本/音频发给谁 |
| `connected, no screen sent (no --text: connection check only)` | 无 `--text` 的连接检查 |
| `first capture sent no frame` | 第一次采集被拒（Private 模式的 plan/guard） |
| `<cmd_id> ok=<bool> <err>` | 每条执行结果（**不再是 0.2.0 文档里写的 `click …` / `done "…"` 回显**） |
| `say: <文本>` / `stopped: Esc pressed twice` / `released: <按键…>` | brain 主动说话 / 用户中止 / 松开的键 |

**退出码**（`runner.rs::exit_code`）：

| 码 | 含义 |
| --- | --- |
| `0` | 任务完成，或只是连接检查 |
| `1` | 任务失败（stderr 打 `error: …`，stdout 已打的行照旧保留）；brain 若是这次 run 自己起的并且死了，错误里会附上 **brain 自己的输出**，不再是干巴巴的 connection refused |
| `2` | 参数错 / 后端错（`--max-width`、拼错的 flag、`background` 缺 `--private`、`--text` 全空白都走这里） |
| `3` | `ANOTHER_FREEFALL_EXIT`：另一个 Freefall 的 brain 占着端口并拒绝了这次 run。壳侧要单独识别并提示「关掉那个 Freefall」，不要当 1 处理 |

## 6. brain 怎么起（这块最容易搞错，两个「真值」）

**① 上游 `freefall-brain.cmd` 的原文**（随包保留，0.3.0 是 335 B）：

```bat
@echo off
rem Start the bundled Freefall brain on ws://127.0.0.1:8765 (loopback only).
rem ...
"%~dp0brain\python\python.exe" -I -B -m freefall.cli serve %*
```

0.3.0 起带 **`-I`**（0.2.0 只有 `-B`，那条差异就此消失）。模块名一直是 **`freefall.cli`**——网上/记忆里的 `-I -m freefall serve` 是错的写法。

**② 客户端自己起 brain 时用的命令**（`clients/windows/src/brain.rs::command()`）：

```
python.exe -I -B -m freefall.cli serve --host <ip> --port <port> --only-named-hosted
    env  FREEFALL_EXIT_WITH_APP=1          ← brain 随客户端退出（stdin 一关就退）
    env  FREEFALL_OWNER_TOKEN=<自己生成的 token>  ← 只服务拿着这个 token 的那个 app
```

0.3.0 的 `brain.rs::command()` 与 0.2.0 有三处实质不同，**壳侧必须按这个来**：

1. **设** `FREEFALL_OWNER_TOKEN`（0.2.0 是**移除**它）。token 由客户端 `owner::random_hex()` 生成、留在内存里、从不过网；客户端发 `HMAC-SHA256(token, "freefall owner app\n"+nonce)`，brain 回 `HMAC-SHA256(token, "freefall owner brain\n"+nonce)`，两边对上才算 verified（`clients/core/src/owner.rs`）。
2. 多一个 `--only-named-hosted`：**光有 key 不会把任何东西发给托管服务**，必须是用户在配置/环境变量里点了名（`FREEFALL_DECIDER` / `FREEFALL_STT`）才会。
3. `START_WAIT = 60s`（等 brain 监听），brain 提前退出或超时会带上 brain 自己的输出（`KEEP_LINES = 200`）。

**这条对我们很关键**：`freefall-windows.exe --brain ws://127.0.0.1:8765/v1/session` 在**没有 brain 监听时会自己去起**（`brain::ensure()`：只有 `bundled_python(exe)` 找得到才起；找不到——比如没装 freefall——就静默返回 `unverified`，然后按「连不上 brain」报错，并附 `START_HINT` 教用户手动起）。而且它不只是起进程：**客户端自己生成 owner token 并把它交给 brain**，所以壳侧**不需要也不会**再自己起一个 brain。

`ensure()` 的完整判定顺序（照抄源码注释）：
1. 安装器（开始菜单）留下的 launcher token + 那个端口有人监听 → 直接用，带上这个 token 去验；
2. 否则找 `brain\python\python.exe`，找不到 → `unverified`，不起任何东西；
3. `owner::place()`：端口被**别的程序**（不是 Freefall brain）占着 → **自动挪到下一个空闲端口**并在 stderr 打一行说明；被另一个 Freefall brain 占着 → 用它（`unverified`）；
4. 都没有 → 新 token + 起 brain + 等 60 s 监听，run 结束（客户端退出/崩溃）时停掉。

所以 Tako 的胶水只有一种写法：**交给客户端自启**（run 结束就退，生命周期干净，代价是几秒冷启动）。写 `agent.rs` 时不要自己 `spawn` brain、不要 `--port` 探测 8765、不要等 `freefall-brain.cmd`——0.2.0 版草案里那套（`ensure_brain()` / 8765 探测 / 8 秒等待）在 0.3.0 下就是重复劳动且会和客户端的 token 打架。

**vm 上已实测（Linux，源码 venv，不是 MSI 里的 python.exe）**：

- `.venv/bin/python -I -B -m freefall.cli serve --host 127.0.0.1 --port 8798` 起得来，日志三行：`brain python: …(Python 3.12.11)`、`note: safety checker … offline 'local' checker`、`brain listening on ws://127.0.0.1:8798/v1/session`。
- 对 `/v1/session` 做 WS 握手，返回 **`HTTP/1.1 101 Switching Protocols`**（`Sec-WebSocket-Accept` 正常）。
- 踩到的坑：**stdin 一关 brain 就退**（`FREEFALL_EXIT_WITH_APP=1`，或 stdin EOF）。第一次用 `nohup` 式后台跑，日志打了「listening」但 TCP 立刻 `Connection refused` —— 不是 bug，是它按设计退出。托管它的一方必须留着 stdin。
- 这是 0.2.0 源码树的读数；0.3.0 源码树的同一套流程（`-I -B -m freefall.cli serve --host … --port … --only-named-hosted`）本轮**没有重跑**，`python.exe` 也仍是 Windows 才有的东西（§12）。

---

## 7. 模型怎么接（用户的本地网关）

brain 侧 provider 语法是 `openai-compatible:<model>`，配置走**环境变量**（`src/freefall/config.py`）：

| 变量 | 值 | 说明 |
| --- | --- | --- |
| `--provider`（CLI）或 `FREEFALL_PROVIDER` | `openai-compatible:<模型名>` | 例：`openai-compatible:qwen3-coder` |
| `FREEFALL_OPENAI_COMPATIBLE_BASE_URL` | `http://127.0.0.1:3425/v1` | **注意不是 `OPENAI_BASE_URL`**：freefall 的变量格式是 `FREEFALL_<VENDOR>_BASE_URL`，vendor 大写、连字符换下划线 |
| `OPENAI_COMPATIBLE_API_KEY` | 网关要的任意非空串 | `openai-compatible` 允许无 key（`KEYLESS_VENDORS`），但很多网关要一个占位值 |

- **明文 http 能用**：`check_base_url()` 只对「非 loopback 的 http」报错，`127.0.0.1` 是 loopback，不需要设 `FREEFALL_ALLOW_CLEARTEXT_BASE_URL=1`。
- `-I`（isolated）**不会**屏蔽这些变量：它只忽略 `PYTHON*` 与 user site，环境变量本身照样可读。
- 默认 provider 是 `openrouter:google/gemini-3.1-flash-lite`，没 key 时 brain 只是打 note（「tasks will fail until you export OPENROUTER_API_KEY」）并仍然 listening —— 所以「brain 起来了」不等于「模型通了」，两者要分开验。
- vm 上已验：带 `FREEFALL_OPENAI_COMPATIBLE_BASE_URL=http://127.0.0.1:3425/v1 OPENAI_COMPATIBLE_API_KEY=local --provider openai-compatible:local-model` 启动，日志 `brain listening on … (provider=openai-compatible:local-model decider=local)`，说明配置生效。**网关本身在用户机器上，vm 没有它，所以「模型真的答得上话」这一步未验。**

---

## 8. decider 必须是 Jev（判断层，不是执行层）

默认必须 `--decider jev`，planner 与 decider 是两个独立开关；首选渠道是**博查 Jev（限时免费）**，`TYPESAFE_API_KEY` + `FREEFALL_TYPESAFE_BASE_URL=https://jev.bocha.cn/v1` + `--decider jev:bocha-jev-v1`。**Jev 只判不下发动作**，命令流仍来自 planner。

0.3.0 复核过：**环境变量名没改**——`FREEFALL_DECIDER` / `FREEFALL_STT` / `TYPESAFE_API_KEY` / `FREEFALL_ALLOW_CLEARTEXT_BASE_URL` 都在，`FREEFALL_<VENDOR>_BASE_URL` 的拼法（vendor 大写、连字符换下划线）也照旧（`src/freefall/config.py:335`）。

有一处语义要记住：客户端自启 brain 时传了 **`--only-named-hosted`**（§6），含义是「托管的安全检查/语音识别只有在你**点了名**的时候才用，光有 key 不算」——点名的方式就是配置或 `FREEFALL_DECIDER` / `FREEFALL_STT`。这对我们是好事：只要把 decider 写进环境变量/配置，行为与 0.2.0 一致；忘了写，它也不会偷偷把帧发出去。

这块细节多到必须单独一份（三渠道对比、带帧风险与实测状态码、key 缺失时的静默降级、`doctor` 自检判据、30 s 超时与异常处理）：**看 [`FREEFALL-DECIDER.md`](./FREEFALL-DECIDER.md)**。

## 9. 状态怎么映射（别新造状态名）

freefall 协议（`protocol/freefall-protocol.v1.json`，34 个事件，`ws://127.0.0.1:8765/v1/session`）里跟「它在干嘛」有关的通道是这几个，**用上游的词**：

| 通道 | 取值 | 含义 |
| --- | --- | --- |
| `computer.label.updated` | 自由字符串，上游实际发 `Listening` / `Thinking` / `Working` / `Paused` | brain 当前阶段的**显示标签** |
| `task.updated` | `active` / `queued` / `done` / `stopped` | 任务生命周期 |
| `error` | 结构化错误 | 出错 |
| `say` | 文本 | brain 主动说一句 |

⚠️ 顺手纠一处记忆偏差：上游协议里**没有**「七态 idle/listening/thinking/working/paused/error/done」这样的枚举。实际是上面这两条通道拼出来的（`Idle` 只是协议文档里的示例字符串，`done` 是 `task.updated.state` 的值而不是 label）。写胶水时按**真实通道**映射，别按「七态」硬凑。

映射建议（B 步落地时按这个写，别自己发明第四种）：

| 现象 | 章鱼状态 |
| --- | --- |
| 会话刚建 / `label=Listening` | `listening` |
| `label=Thinking` | `thinking` |
| 收到第一条命令（stdout 有 `click/type/press/scroll` 行）或 `label=Working` | `working` |
| `label=Paused` 或 `error` 事件 | `paused` / `error` |
| `task.updated.state=done` 或进程退出码 0 | `done` |

---

## 10. 必须处理的冲突：它会把章鱼自己截进画面

- **自指**：freefall 全屏采集是整个屏幕，章鱼窗和面板都在里面。章鱼一边「工作」一边看着自己，模型会被自己的截图带跑偏。
- **解法（选它）**：`SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE = 0x11)`，把 goo 与 panel 两个窗口从采集里排除。这样截图里没有它们，但**用户仍然看得见章鱼在干活**。
  - 备选（不选）：会话期间隐藏两窗。看不见章鱼，等于把产品卖点关掉。
  - 注意：`SetWindowDisplayAffinity` 与 `set_ignore_cursor_events(true)` 一样会碰窗口样式，改完要复核 `exstyle` 还是 `0x080C0138`（`WS_EX_NOACTIVATE` 不能丢）——这条 goo 上已经踩过一次。
- **黄色采集边框**：Windows 在屏幕被采集时会画一圈黄框，这是**系统 UX，关不掉**（不是我们的 bug，也不是 freefall 的 bug）。文档写清楚，别当缺陷追。
- **两套执行器并存**：`hands.rs`（UIA + 正则，零模型）保留不动；freefall 是第二套。两者**不要同时跑**——同一个应用被两套输入注入抢焦点，行为不可解释。

---

## 11. 语音为什么这轮没接

Windows 客户端**没有麦克风采集**：`clients/windows/src` 无 audio 模块（`grep -rln 'audio\|microphone'` 零命中），`clients/core/src/media.rs` 只定义音频帧格式、没人往里塞麦克风数据；客户端只吃 `--text`，语音只在上游 macOS Swift app 里。协议侧半条路现成：`input.text.append` / `input.audio.end` 两个事件 + brain 侧 `serve --stt …`（`whisper-local` 只走 loopback）。要做就得**我们录 WAV → 按 `x-media` 的 `audio_in` 帧（PCM16、13 字节头）走 `input.audio.end`**。0.3.0 复核：`clients/windows/src` 与 `clients/core/src` 里 `microphone` / `audio_in` 仍然零命中，结论不变。本轮不做，别在 UI 上放麦克风按钮。

---

## 12. 真机状态（诚实版）

| 项 | 状态 |
| --- | --- |
| 素材下载 + 双哈希校验（v0.3.0） | ✅ 实跑通过：MSI 30,965,847 B，本地算出的 sha256 与 `SHA256SUMS` 那行逐字符一致（`3d8e58fe…6da9`） |
| 0.3.0 bundle 布局 | ✅ 实跑确认：`bin\freefall-windows.exe` 与 `brain\python\python.exe` 仍是兄弟目录；新增 `bin\freefall-brain.cmd`、`freefall.cmd` |
| 解包 + 裁剪 + 落位 | ✅ 脚本实跑通过，**83,323,465 B / 2,544 文件（79.5 MiB）**，≤130 MB |
| brain 能起、WS 能握手 | ✅ 仅在 **0.2.0 源码 venv** 上实测过（§6）。0.3.0 的 MSI 内 `python.exe` 要 Windows，**未验** |
| provider/base_url 配置生效 | ✅ 0.2.0 venv 日志确认（网关本身未验）；0.3.0 未重跑 |
| 协议测试 | ✅ 0.2.0：47 passed；0.3.0 未重跑 |
| key 缺失时 decider 的行为 | ✅ 0.2.0 实测静默降级 `decider=local`（见 `FREEFALL-DECIDER.md`）；0.3.0 加了 `--only-named-hosted`，语义更严，**未重测** |
| 博查端点可达性 | ✅ vm 实测 `jev.bocha.cn/v1/systemone` 回 401（**带帧是否被接受仍未验，缺 key**） |
| Jev 真的给出判定 | ⬜ **未验**：vm 打 `api.typesafe.ai` 返回 451（区域封锁），只能在用户机器上验 |
| brain 默认带 `--decider jev`（博查） | ⬜ **没接**（`agent.rs` 还没写；参数与判据在 `FREEFALL-DECIDER.md` 定死） |
| `freefall-windows.exe --fake` 连接检查 | ⬜ **未跑**：`vm` 是 Linux。0.3.0 的 exe 在 wine64 下 wineboot 建不出 prefix、直接跑 exe 返回 53 且 stdout/stderr 全空——**这是 wine 宿主失败，不是 exe 的读数**。等 Windows |
| 不带 `--text` 的连接检查 | ⬜ **未跑**（同上，wine 托管不了） |
| 壳侧 `agent.rs`（起会话、喂话、状态映射） | 🟡 0.3.0 契约版已写、单测在 CI 跑（§14 的三条验收见 CI），**真机零验证** |
| `SetWindowDisplayAffinity` 排除两窗 | 🟡 代码已写，**真机未验**（exstyle 仍需在真机上复核 `0x080C0138`） |
| 真机（VIBEBOOK）拖动/吸附之外的 freefall 实测 | ⬜ **零读数**（VIBEBOOK 离线） |

**不要把上表读成「已验证可用」**：能说的只有「0.3.0 素材链在 Linux 上成立、布局与体积已实测」，Windows 上的 exe 一行代码都还没跑过。

---

## 13. 回滚

1. 删 `Tako-win\freefall\`整个目录（或打包时不再跑 `fetch-freefall.py`）。
2. 壳侧 `agent.rs` 找不到 `freefall\bin\freefall-windows.exe` 就不启会话，其余功能不受影响——**这是胶水必须遵守的降级契约**。
3. 没有任何注册表项、服务、计划任务：freefall 是纯绿色目录，MSI 只用来解包，**我们不装它**（不留 `Freefall` 程序项、不留卸载项）。
4. 协议/数据：brain 的 `runs_dir` 与配置默认在用户目录；不给 `--runs-dir` 就不写 JSONL 计时日志。

---

## 14. 升级到新版本时要动的地方

1. `scripts/fetch-freefall.py` 顶部：`VERSION`、`MSI_SHA256`（新 release 的 `SHA256SUMS` 里那一行）、必要时 `MSI_BYTES`。
2. 重跑脚本看 `MANIFEST.json`：`total_bytes` 仍 ≤130 MB 吗、`cli_exe_sha256` 变了要同步改本文件与 `HANDOFF.md` §12 的判据；再跑 §4 的三条验收（静态 grep / brain 起 / CI `--fake`）。
   **0.3.0 的教训**：换 Python 发行版会让 `TRIM` 整张表失效（0.2.0 的 12 项里有 11 项在 0.3.0 的树里根本不存在），升级时先 `ls` 一遍再决定删什么，别让脚本带着永不匹配的模式空转。
3. 上游 `brain.rs::command()` 的起脑参数、或 `decide/jev.py` 的接法变了，§6 与 `FREEFALL-DECIDER.md` 要跟着改——那是「真值」，不是我们的选择；`docs/PROGRESS.md` 顶部记一段（版本、哈希、体积、验过什么、没验什么）。

---

## 15. 许可与合规

- freefall 是 MIT：随包保留 `LICENSE.txt`（MSI 里那份，1,099 B，原样）。
- 我们**没有修改**上游任何文件，因此不产生衍生作品声明负担；Tako 侧的胶水代码属于本项目（见仓库 `LICENSE`）。
- 分发时 freefall 与 Tako 各自独立成目录，README/文档里点明「Tako 内含 freefall v0.3.0（MIT）」即可。

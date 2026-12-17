# Tako-win 开发进度

> 每次构建心跳自动更新本文件。最后的更新时间和证据都写在最上面。
>
> **接手先读 [`HANDOFF.md`](./HANDOFF.md)**：两台机器怎么切、一轮心跳的七步命令、推送通道、坐标与缩放约定、形态代码地图、每条验收怎么判、PowerShell 五个坑、不许碰的清单，都在那里。本文件只记「这一轮变了什么」，不重复命令。

> **2026-12-16 23:45 及更早的段已归档到 [`PROGRESS-ARCHIVE.md`](./PROGRESS-ARCHIVE.md)**（单文件推送上限约 23 KB，老段按时间沉下去，新→旧）。

## 2026-12-17 08:00 CST — WechatVibe 吸收（谱系 + 画像）

- **谱系**：`Sources/brain/intents.py`（1,207 行/48,815 B）：45 粗意图（`generic-v12`）+ social 8 组/80 叶子 + display 26 组/529 别名，字段原样、逐字段相等。
- **接线**：`judge.py` 11,023→11,502 B：`INTENT_OPTIONS` 六项保留，新增 `TRUE_INTENT_OPTIONS`（45 项），`CHOICE_LABELS` 合并中文名。
- **画像**：`Sources/brain/portrait.py`（461 行/20,140 B），26 纯函数+常量原样，AST 26/26 一致；阈值 100/30/0.2、`portrait-v2`、`version` 未动。
- **用例**：`test_intents.py` 165 行/7,678 B（17 例）、`test_portrait.py` 326 行/17,471 B（30 例+20 subtests）；`test_intent.py` 23,542→23,665 B；**80 passed, 20 subtests passed**。
- **许可**：`LICENSE` 10,349 B 逐字节一致；`THIRD_PARTY_NOTICES.md` 7,834 B（tar sha256 `f8dc500a…d5fd`）。未搬：`wechat_source.py`、`native-reader/**`、`real_backend.py`、`api_portrait_ledger.py`。
- **通道**：connector 内联 ~48.8 KB 截断，不强推；`intents.py` 与 CRLF LICENSE 走 sync（run 25→`79ebd7c`），读回 sha256 一致。
- **CI**：`shell` #86/#87/#88 success（#88=`79ebd7c`）；`build` #48–#52 failure 既有红：`ProviderCheckWithoutCurl` 期望"无 curl"，`provider.py` 改 `which("curl") or "curl.exe"` 致脱节；基线 `c656e6b` 通过、main 失败，待拍板。
- **本机**：两次重启（07:23、07:28），`/tmp` 全清，迁 `/home/user/tako-work/{main,wv}`。

## 2026-12-17 07:15 CST

- **构建**：无。本轮继续只动文档（`docs/FREEFALL.md`、新增 `docs/FREEFALL-DECIDER.md`、`docs/PROGRESS.md` 拆档 + 本段、`docs/HANDOFF.md` §12 补一条）。最新包仍是 run 85 的 15,146,346 B / 20:33:15 GMT。
- **用户补的硬要求**：**decider 必须走 Jev，不许停在默认的 `local` 启发式**，而且**首选博查 Jev（限时免费）**，不是 TypeSafe 直连、也不是 OpenRouter。freefall 是两层：planner 写命令流、Jev 判四件事（对我说/做完没/危不危险/过期没），**Jev 只判不下发动作**。
- **落地三件套（只变量名，不含值）**：`TYPESAFE_API_KEY=<博查 key>`、`FREEFALL_TYPESAFE_BASE_URL=https://jev.bocha.cn/v1`、`--decider jev:bocha-jev-v1`。freefall 认变量名是 `FREEFALL_<VENDOR>_BASE_URL`（`config.py` 的 `base_url_unchecked()`），vendor 为 `typesafe`，所以不用加新变量；博查与 TypeSafe 协议同构（`predicate`↔`noul`），**freefall 一行不用改**。
- **实测（vm，2026-12-17）**：
  1. `serve --decider jev`（**无 key**）→ 不报错，`note: safety checker jev has no key, using the offline 'local' checker`，末行 `… decider=local`。**静默降级**，所以「没配 Jev」必须由壳显示。
  2. `freefall doctor --decider jev` → `error: unrecognized arguments: --decider jev`；改用 `FREEFALL_DECIDER=jev` 生效，输出 `Configured: provider=… decider=jev stt=…`，key 段 `typesafe  missing (TYPESAFE_API_KEY)` / 有假 key 时 `found in $TYPESAFE_API_KEY`，**退出码恒 0**（不能当判据）。
  3. `POST https://jev.bocha.cn/v1/systemone` 无 key → **HTTP 401 `{"detail":"invalid API key"}` 0.37 s**；带 dummy key + `TypeSafe-Danger-Zone-Images: true` + `assets` → 仍然 **401 `{"detail":"invalid API key"}` 0.34 s**。即**鉴权先于 body 校验**，「带帧是被 200 忽略还是 400 拒绝」**没有答案**，等真 key。
  4. `https://api.typesafe.ai/v1/systemone` 从 vm 返回 **451**（区域封锁），原厂直连在这台机器上不可验。
- **未验风险（已写进 `FREEFALL-DECIDER.md`）**：博查文档 `state` 只有 String/Object/Array，**没有图片字段**；freefall 带截图时会塞顶层 `assets` + 该请求头。若真 key 下回 4xx，博查模式就得剥帧——不改 freefall：① 本地 loopback 剥帧代理（`FREEFALL_TYPESAFE_BASE_URL=http://127.0.0.1:<port>/v1`）；② 换 `jev:openrouter:typesafe/jev-1.14`（Decisions API 支持 `state` 里塞 image_url）。差异记死：**博查 = 文本判断，OpenRouter = 可带图**。
- **文档**：`docs/FREEFALL.md` 的 decider 段已拆成独立文件 `docs/FREEFALL-DECIDER.md`（两层模型、三渠道对比、带帧风险与实测状态码、缺 key 的静默降级、`doctor` 判据、30 s 超时与 `raise_for_status()`）；`docs/FREEFALL.md` 留指针（20,559 B）；`PROGRESS.md` 的 2026-12-16 23:45 及更早四段沉到新增的 `docs/PROGRESS-ARCHIVE.md`（9,353 B），主文件从 24,857 B 降到 15,930 B。
- **issue / PR**：open issue 0、open PR 0。
- **结论**：配置面与判据定死了、博查端点可达但**带帧行为未验（缺 key）**；壳侧还没接（`agent.rs` 未写），**Windows 上依旧零读数**。
- **遗留**：① 拿到博查 key 后跑 `FREEFALL-DECIDER.md` 里那条 curl，记 HTTP 状态码与响应体原文，决定要不要剥帧代理；② `agent.rs` 里 brain 启动默认带 `--decider jev`（planner 另开），并接住 30 s 超时/`raise_for_status()`，面板显示「Jev 未连」而不是静默跑 local；③ `freefall doctor` 解析进面板（`decider=jev` 且 `typesafe found` 才算「已连」）。

- **用户撤回一条设计（同轮内）**：「博查若 400 就剥帧」**作废**。freefall 的运行时行为一律不改（包括「为了适配渠道不带帧」这种看着无害的调整），只有上游作者更新才动它；渠道（博查/OpenRouter/TypeSafe）是用户配置，能力不够就如实记进文档当边界、由用户拍板换不换。Tako 侧只做四件事：拉 brain、拉 `freefall-windows.exe --brain … --text …`、读 stdout 把命令行映射成章鱼状态、`SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE=0x11)` 排除 goo/panel；唯一允许的「适配」是接住超时/`raise_for_status()`/连接失败并显示「Jev 未连」，不许静默回落 `local`。已写进 `FREEFALL-DECIDER.md` 的「硬纪律：只看不动」与 `HANDOFF.md` §12 第 7 条。

- **不能重复造轮子（已核实）**：Tako brain 里已经有 judge 层且默认博查——`Sources/brain/judge.py`（11,023 B，`JUDGE_QUESTIONS` 七题：literal_question(noul)、true_intent(choice)、danger_level(score)、should_reply_now(noul)、best_action(choice)…）、`judge_api.py`（11,317 B，`JUDGE_PRESETS` 的 `bocha` 默认：`https://jev.bocha.cn` + `/v1/systemone` + `bocha-jev-v1` + 探活 `/v1/models`；注释：只允许那三个字段，多传 stream/temperature 会 422）、`intent.py`（12,127 B，judge→轻模型→无 note 起草三级链）。两条线**不合并**：Tako judge 管对话/意图，freefall decider 管它自己的命令流（做完没/危不危险），共用同一把博查 key 与 200 QPS 额度但**不共享代码、不互相调用**；key 读取复用 `judge_api.py`（`ENV_KEYS=("BOCHA_JEV_API_KEY","BOCHA_SEARCH_API_KEY")`，环境优先→brain 文件，`redact_secrets` 掩码，永不进日志），壳只把同一把 key 以 `TYPESAFE_API_KEY` 放进 freefall 子进程环境。已写进 `FREEFALL-DECIDER.md`「两条 Jev 线，别合并」与 `HANDOFF.md` §12。

## 2026-12-17 06:55 CST

- **构建**：无。本轮只推素材脚本与文档（`scripts/fetch-freefall.py`、`docs/FREEFALL.md`、`docs/HANDOFF-REF.md`、`docs/HANDOFF.md`、`docs/PROGRESS.md`）；`scripts/` 与 `docs/` 都不在 `shell.yml` 的 `paths` 里，未触发 `Windows shell`。最新包仍是 run 85 的 15,146,346 B / 20:33:15 GMT。
- **本轮改了什么**：新任务「把 freefall（`walidboulanouar/freefall`，MIT，v0.2.0）以进程级方式集成」。本轮只做 A（素材进包）+ 文档：新增 `scripts/fetch-freefall.py` —— 下载官方 `Freefall-windows-x64.msi` → 用 release 的 `SHA256SUMS` 与脚本内置哈希**双向校验** → 解包（Windows `msiexec /a`，Linux `msiextract`）→ 裁掉调试符号/Tk/pip 等 → 落 `dist\Tako-win-x64\Tako-win\freefall\{bin,brain}` 并写 `MANIFEST.json`。**上游代码零改动。**
- **实测数字（vm，`python3 scripts/fetch-freefall.py --msi /tmp/ff.msi`，3.0 s）**：MSI 62,866,553 B / sha256 `2ffaef85…37ab4`（与 `SHA256SUMS` 一致）；`brain/python` **235,097,559 B → 裁 −119,083,720 B → 116,013,839 B / 4,626 文件**；整棵 `freefall/` **117,033,021 B（111.6 MiB）/ 4,629 文件**，在 130 MB 上限内。`bin/freefall-windows.exe` **1,017,856 B / sha256 `842b7ce6db3f43c56fadc60dfa6d9ceb54889d4ab3677cdbff606a40c9b154ff`**。裁剪：`*.pdb` 40 个 86,745,088、pip+pip-dist-info 11,607,070、pythonwin 4,815,073、`*.chm` 2,642,799、Tk 全套 11,290,008、`include` 1,254,634、`libs` 729,048。
- **口径纠正**：之前记的「解包 246 MB / 裁完约 125 MB」是 `du` 块口径；字节口径是 235,097,559 → 116,013,839（`du` 仍显示 245 M → 122 M）。文档一律用字节。
- **brain 启动链实测（vm，源码 venv，不是 MSI 里的 `python.exe`）**：`python -I -B -m freefall.cli serve --host 127.0.0.1 --port 8798` 起得来，日志 `brain listening on ws://127.0.0.1:8798/v1/session`，对 `/v1/session` WS 握手返回 `HTTP/1.1 101 Switching Protocols`；`pytest tests/test_protocol_spec.py tests/test_brain.py -x -q` → **47 passed**。踩坑：`FREEFALL_EXIT_WITH_APP=1`（或 stdin EOF）会让 brain 立刻退，日志已打 listening 但 TCP 马上 `Connection refused`——不是 bug。
- **两条纠正既有记忆的事实**：① `freefall-brain.cmd` 原文是 `python.exe -B -m freefall.cli serve %*`（`-B`、**无 `-I`**、模块是 `freefall.cli`）；② 客户端自启 brain 用的是 `-I -B -m freefall.cli serve --host 127.0.0.1 --port <port>` + `FREEFALL_EXIT_WITH_APP=1`，并移除 `FREEFALL_OWNER_TOKEN`——只要 `bin` 旁边有 `brain\python\python.exe`，`freefall-windows --brain …` 会自己起脑。
- **模型接入**：`--provider openai-compatible:<model>` + `FREEFALL_OPENAI_COMPATIBLE_BASE_URL`（**不是** `OPENAI_BASE_URL`）+ `OPENAI_COMPATIBLE_API_KEY`；loopback 明文 http 不需要 `FREEFALL_ALLOW_CLEARTEXT_BASE_URL=1`。vm 日志确认 provider 生效（`provider=openai-compatible:local-model`）；网关在用户机器上，**没验答话**。
- **文档**：新增 `docs/FREEFALL.md`；`docs/HANDOFF.md` 的 §11 命令速查拆到新文件 `docs/HANDOFF-REF.md`（主文件 20,907 → 21,995 B），新增 §12「怎么再跑一次集成」。
- **issue / PR**：open issue **0**、open PR **0**，空跑。
- **结论**：A 成立（脚本、数字、落位路径齐），brain 启动链在 Linux 上成立。**Windows 上零读数**：`--fake` 连接检查没跑（vm 是 Linux，跑不了 exe），VIBEBOOK 离线——不许写「已验证可用」。
- **遗留**：① B：`shell/src-tauri/src/agent.rs`（起会话、喂 `--text`、stdout→状态映射、`FREEFALL_OPENAI_COMPATIBLE_*` 可配）未写；② C：`SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE=0x11)` 排除 goo/panel 未做，「`hands.rs` 与 freefall 不同时跑」目前只是文档纪律；③ D：CI 加 `--fake` 连接检查 job、`shell.yml` 打包加 fetch 步骤（包会从 ~15 MB 涨到 ~127 MB）未做；④ 状态映射按协议 `computer.label.updated` / `task.updated` 走——用户记的「七态」在协议里查无实据，已写进 `FREEFALL.md` §8。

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

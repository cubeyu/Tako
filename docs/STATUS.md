# Tako-win 现状（STATUS）

> 一眼看「现在到哪了」。流水账在 [`PROGRESS.md`](./PROGRESS.md)，规格在 [`ARCHITECTURE.md`](./ARCHITECTURE.md)、[`TIMELINE.md`](./TIMELINE.md)、[`FREEFALL.md`](./FREEFALL.md)。
> 本文件只回答三件事：版本是多少、每个模块真到哪一步、下一步做什么。**每次有实质改动就更新，不攒。**

## 一句话

外观与吸附已经能在真机上跑；「替你干活」这条链**只搭到一半**：能识别窗口、能标位置，**还不能点、不能填**；freefall 接入写在分支上没合；记录器有骨架没接线。

## 版本

| 项 | 值 | 说明 |
|---|---|---|
| `VERSION` | **0.3.20** | 2026-12-13 之后**没有再 bump** |
| `CHANGELOG.md` | 最后一条 0.3.20 / 2026-12-13 | 12-17、12-18 两轮改动**没有对应条目** |
| main 最新提交 | `7138a76` 2026-12-18 10:25 | `sync: bundle from the trigger` |
| ci/freefall 最新 | `9b06ec2` 2026-12-18 19:45 | 只多了 `agent.rs`，未合 main |

版本号规则：`0.3.N`，N 每发一次包 +1。**不发包就不 bump**——这是既定纪律，不是漏记。但分支上的改动一旦合 main 并出包，必须同时补 CHANGELOG 条目。

## 分支

| 分支 | HEAD | 有什么 | 状态 |
|---|---|---|---|
| `main` | `7138a76` | 全部已发布内容 | 可出包 |
| `ci/freefall` | `9b06ec2` | main + `agent.rs`（16,681 B） | **未合** |
| `ci/check-goo` | `6aedc90` | 章鱼几何校验 | 已废弃，可删 |

## 模块完成度

「真到哪一步」按证据算，不按写过算。

### 外观与吸附

| 能力 | 文件 | 状态 | 证据 / 缺口 |
|---|---|---|---|
| 章鱼几何（头 R=44、四条腿、不等大眼、月牙高光） | `goo.rs` 31,015 B | ✅ 真机 | r19 抓帧 IoU idle 0.9913 |
| 八种形态 | `goo.rs` | ✅ | 踩着/伸手/被抓/偷看/摆烂/甩出/晕/喷墨 |
| 侧向吸附 + 面板对侧 | `goo.rs` | ✅ 真机 | 979 / 1033 / 2012 与 `drop center=` 日志一致 |
| 落点用身体中心（不用矩形） | `goo.rs` | ✅ 真机 | r92 修复 |
| 拖拽互斥（`DRAGGING` 让跟随让位） | `goo.rs` | ✅ | 12-18 `f744c75` |
| 1.2pt 半透明描边 | — | ❌ 未做 | 按约束等真机调 |

### 手（操作窗口）

| 能力 | 状态 | 说明 |
|---|---|---|
| `look` 读窗口 | ✅ | UIA 树 |
| `windows` 列窗口 | ✅ | |
| `resolve` 找目标 | ✅ | |
| `bringForward` 置前 | ✅ | |
| **`point` 标位置** | ✅ | 只标不动 |
| **`click` 点** | ❌ **没移植到 Windows** | 这是「干活」的最大缺口 |
| **`fill` 填** | ❌ **没移植** | 同上 |
| 寻址优先级 invoke > setValue > click | ❌ 未做 | 参照 deepfall `desktop.ts` |
| 多窗口不猜、列表给模型 | ❌ 未做 | 参照 deepfall |
| 密码字段硬过滤 | ❌ 未做 | 参照 deepfall |
| 窗口暴露判定（被盖住就拒点） | ❌ 未做 | 参照 Sharkode `Window.swift` |
| 礼让（用户一碰键鼠就停） | ❌ 未做 | `GetLastInputInfo`，零权限 |

### freefall 集成

| 项 | 状态 |
|---|---|
| `scripts/fetch-freefall.py` 升 v0.3.0 | ✅ 已进分支（SHA256 双向核对） |
| 裁剪后体积 83,323,465 B / 2,544 文件 | ✅ 实测 |
| `docs/FREEFALL.md` 按 0.3.0 重写 | ✅ |
| `agent.rs` 起会话 / 喂 `--text` / stdout→状态 / exit 1·2·3 | ✅ 分支，6 单测 |
| `SetWindowDisplayAffinity(0x11)` 排除 goo/panel | ✅ 代码在，**实际效果未验** |
| `--fake` 连接检查 | ❌ 跑不了（要 Windows 真机） |
| 合 main、出包 | ❌ **没做** |

### 记录器 / 时间线

| 项 | 状态 |
|---|---|
| `docs/TIMELINE.md` 规格 | ✅ 45,938 B，三层结构 + 隐私四条 |
| `recorder/` 十个模块 | ✅ 在 main |
| 全天候记录 loop（`runner.rs::tick()`） | ❌ `TODO(wire)` 挂着，**从没跑过** |
| 任务级前后帧（`win_capture.rs`） | ❌ **不在任何分支上**，只存在于 CI 用的 tarball |
| 帧落地路径（`%LOCALAPPDATA%\Tako\timeline`） | ❌ 同上 |
| 十种失败原因 | ❌ 同上 |

> **流程漏洞（必须记住）**：CI 是从一个固定 tarball 编译测试的，**不是从仓库里的文件**。所以「CI 36 passed」不等于「仓库里有这段代码」。以后验收必须两条：CI 绿 **且** `get_file_contents` 能看到文件。

### brain（Python）

| 能力 | 状态 |
|---|---|
| provider / `brain.json` utf-8 读写 | ✅ 12-17 修（中文预设名不再读回空） |
| 模型探测（Responses↔Chat 回退、curl 参数顺序） | ✅ 12-17 修 |
| 45 粗意图 + social/display 谱系 | ✅ `intents.py` |
| 画像 `portrait.py` + 接进 `records.save()` | ✅ 计数通了 |
| 画像四轴分类器 | ❌ **未接，证据恒 0，四轴永远「未确定」** |
| `tako_context` MCP 出口（per-client 白名单） | ✅ 门装好了，但没数据源 |

### 语音 / 主动服务

| 项 | 状态 |
|---|---|
| WASAPI 采集 → PCM16 → `input.audio.end` | ❌ **一行没写** |
| 主动服务五开关 | ❌ 未做，缺「开放任务台账」 |
| 闲置开新对话 / 改口 | ❌ 未做 |

## 2026-12-13 之后发生了什么

- **12-17 08:14** 一批 docs 落库（`ARCHITECTURE` 98 KB、`TIMELINE` 46 KB、`HANDOFF` 22.6 KB、`PRIVACY` 24 KB）。
- **12-17 13:25** 画像接真实输入：`records.save()` 写盘后调 `portrait_feed.observe()`，`--portrait-check` 免 key 自检；真机 run 90 包验证 `validTexts=2`。
- **12-17 17:54** `goo.rs` 按 Mac 原版几何重画 + puddle；面板 `FollowSide`；落点改身体中心。包 15,199,959 B。
- **12-17 18:15** `brain.json` 写盘补 `encoding="utf-8"`，中文预设名不再读回空。
- **12-18 10:25** `goo.rs` 加拖拽标志，跟随让位；面板补 fallback。**main 到此为止。**
- **12-18 19:27–19:45** 建 `ci/freefall`：`fetch-freefall.py` 升 0.3.0、`docs/FREEFALL.md` 重写、`agent.rs` 写出、CI 编译 + 单测绿。
- **12-19** 四仓（freefall / deepfall / opensky / Sharkode）+ Rattle 调研，结论见下节。

## 四仓参照：拿什么、还没接

| 来源 | 拿什么 | 状态 |
|---|---|---|
| **freefall** v0.3.0（MIT） | 当「手」的进程级 runtime | 分支上，待合 |
| **deepfall** | 礼让用输入空闲计时、寻址 invoke>setValue>click、多窗口不猜、密码字段过滤、不要自造 JSON DSL、不要早于 24 帧卸图 | **全部未接** |
| **opensky**（MIT） | 编号选控件、先本地 UIA 命中再问模型、Stop 是一等公民 | 未接 |
| **Sharkode**（个人非商业，**代码不可搬**） | 逐层跳过穿透窗口判暴露、用目标应用自己的 AX root 查控件、窗口身份含 frame | **未接** |
| **Rattle** | 不用。只支持 x86-64 Linux 无 glibc、FFI 处证明断裂、不收贡献 | 已否决 |

## 下一步（按顺序，每条带验收）

1. **把 `ci/freefall` 合进 main 并出一次包**。验收：`agent.rs` 在 main、包能起来、`freefall-windows.exe` 能被拉起来。
2. **移植 `click` / `fill` 到 `hands.rs`**。验收：真机上让 Tako 点一个按钮、在一个输入框里写一行字。
3. **接礼让**：`GetLastInputInfo`，用户碰键鼠就停，停手 3 秒重读窗口再继续。验收：操作中碰一下键盘，动作在下一个动作前停住。
4. **接窗口暴露判定**：点之前确认目标点没被别的窗口盖住，被盖就拒点并说原因。验收：故意把记事本盖在按钮上，Tako 不点、说清楚。
5. **把 `recorder` 的 tarball 改动真正提交进仓库**，接 `tick()`。验收：`get_file_contents` 能在分支上看到 `win_capture.rs`。
6. **补 CHANGELOG 与 VERSION**：合 main 出包时一起做，版本进 `0.3.21`。

## 不做什么

- 不用 Rattle 写底层。
- 不 vendor freefall 的 Rust crate，不改它一个字节。
- 不搬 Sharkode / deepfall 的代码，只照思路重写。
- 不在验证里用全局 `SendInput` / `SetCursorPos` / 前台切换。
- 不发包就不 bump 版本。

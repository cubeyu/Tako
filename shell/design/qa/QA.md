# Tako Windows 壳 — 视觉成品独立验收（QA）

- 验收日期：2026-12-15
- 验收方式：只读审计，**未改任何被测文件**；临时副本只写在 `/tmp`；未联网、未 `git` 操作。
- 自动化脚本：`shell/design/qa/run-qa.py`（Playwright + 系统 chromium `/usr/local/bin/chromium`，`file://` 打开，可重跑）。
- 机器报告：`shell/design/qa/qa-results.json`；证据截图：`shell/design/qa/shots/`。
- 被测文件：
  1. `shell/src-tauri/assets/goo.html`（产品态章鱼，180×180 透明窗）
  2. `shell/design/goo/goo-states.html`（14 状态评审页）
  3. `shell/design/panel/panel-card.html`（面板卡，8 状态 × 双皮）
  4. `shell/design/prototype/index.html`（桌面组合原型）
- 参考基准：`design/BRIEF.md` §4 状态画法表、§7 八条验收标准；`Sources/native/GooDrawing.swift`、`Sources/native/Goo.swift`（Mac 原画几何）；`Sources/brain/side.html`（面板 token）。

严重度口径（沿用 hint）：**P0** 违反 BRIEF 第一节硬约束或功能不可用（外部请求、控制台报错、界面打不开、状态调不出来）；**P1** 与 BRIEF 画法/行为不一致、首屏不可见、断行或溢出；**P2** 观感/余量问题。

---

## 一、缺陷清单

| 编号 | 页面 | 状态 / 位置 | 严重度 | 期望（依据） | 实际（量化证据） | 证据图 |
|---|---|---|---|---|---|---|
| D1 | `src-tauri/assets/goo.html` | 任意 `working → 其他状态` 切换后 | **P1** | 离开 `working` 后伸出的工具手臂指数缓出收回；非 working 状态不画伸出臂（MOTION §1；BRIEF §7.3 状态画面对应）。帧间应重绘干净。 | 帧循环里**没有 `ctx.clearRect`**，透明画布上一帧的像素不被清除。新页 idle 臂带（x138–178, y82–104）墨色 **0px**；进入 working 后 **334px**；切回 idle 后 0.2s **336px**、2.0s 仍 **336px**。此时 `armReach` 缓动已到 0.001 以下，残留是上一帧未清的手臂像素（在 `/tmp` 副本里补一行 `clearRect` 后 1.5s 残留归零，已复现验证；被测文件未改）。happy / sleeping / puddle / guilty / oops 帧右侧均可见这条直臂残影。 | `goo-arm-stuck.png`、`goo-working.png`、`goo-happy.png`、`goo-sleeping.png`、`goo-puddle.png`、`goo-guilty.png`、`goo-oops.png` |
| D2 | `design/prototype/index.html` | thinking 占位（面板内） | **P1** | thinking 占位是一团慢慢洇开的墨，**不做三个跳动的点**（PANEL §六；`panel-card.html` 的 ink-blot 已按此实现）。 | 原型 `#thinking` 仍是 3 个 `throb` 跳动圆点（`.blob-row i`，计数 **3**），与面板稿画法不一致。 | `proto-thinking.png` |
| D3 | `src-tauri/assets/goo.html` | `puddle` 态 | **P2** | 塌成一滩（sx 1.22 / sy 0.55），腿压进滩里；一条 1.1pt 横线嘴（BRIEF §4；Mac `puddle` 腿stance 压到 0.45 并随 splat 摊平）。 | 身体确有压扁（整体 bbox h/w **0.86**，idle **1.05**；横线嘴在位），但六条腿仍按原长下垂、没有压进滩里，整体仍是一只站立的胖章鱼；另叠加 D1 的残影直臂。 | `goo-puddle.png` |
| D4 | `design/prototype/index.html` | 1280×800 首屏右侧注释列 | **P2** | 注释列内容首屏可读、不被视口裁切。 | 注释列无横向断行（desc / iface 行 `scrollWidth ≤ clientWidth`），但纵向溢出：`scrollHeight 969 > clientHeight 800`，8 行注释首屏仅 **6 行**可见，末行 “thinking / happy / oops” 下半被裁。 | `proto-1280x800.png` |
| D5 | `design/prototype/index.html` | oops 章鱼脸 | **P2** | 皱眉嘴用身体对比色（Mac GooDrawing frown = white 0.85；产品 `goo.html` frown = `rgba(255,255,255,0.85)`）；accent 只给面板错误/被拒标记，不画到章鱼身上（BRIEF §2、PANEL §6）。 | 原型 `drawFace` 的 oops 分支 `strokeStyle = ACCENT (#b53a2c)`（`index.html:482`），红嘴直接画在墨色脸上。 | `proto-oops.png` |
| D6 | `design/panel/panel-card.html` | 浅色皮 · 次要文字 | **P2** | 次要文字对比度宜 ≥4.5:1（PANEL §1 深色皮次要文字 ≥4.5:1，浅色皮同口径建议）。 | 浅色皮 muted `#77777a` on `#fbfbfa` = **4.31:1**，低于 4.5:1；深色皮 muted `#a3a3a6` on `#1a1a1b` = **6.91:1** 达标；错误色浅皮 5.62:1、深皮 **5.29:1**（作者标注值复核一致）均达标。 | `panel-light-main.png` |
| D7 | `src-tauri/assets/goo.html` / 状态稿 | 六腿轮廓（观感） | **P2** | Mac 腿细长带锥度：根半宽 **0.22R**、腰 **0.11R**、尖 **0.085R**（GooDrawing.taper）。 | Windows 腿根半宽 **0.27R**、尖 **0.068R**，无收腰段；外露长度 **0.37R**（实测最远 reach 60.5px，R=44），并不比 Mac 短多少，但根粗、直三段，视觉偏短粗肉瘤。数量/角度/段数符合 BRIEF §3。 | `goo-idle.png` |

**统计：P0 = 0，P1 = 2（D1、D2），P2 = 5（D3、D4、D5、D6、D7）。**

---

## 一·补、第二轮复验关账（返修后）

- 复验时间：2026-12-15 03:09；复验方式不变：只读审计，未改被测文件，断网 `file://` 打开，Playwright + 系统 chromium。
- 本轮脚本：`run-qa.py` 重跑全量，刷新 `qa-results.json` 与 `shots/`；报告内已锁定被测文件 mtime + md5（见 `qa-results.json.audited_files`）。
- 锁定快照：`goo.html` md5 `76e6bb1953d2`（03:11:04）、`goo-states.html` `f6b6f1d652bf`（03:11:16）、`panel-card.html` `b676765ab5e1`（02:41:37）、`prototype/index.html` `44486eed6c96`（02:45:52）。
- **腿几何状态说明**：复验期间 `goo.html` / `goo-states.html` 仍在美术迭代（本轮内多次落盘）。下表腿相关结论（D3、D7）基于上述锁定快照；若文件再被改动，腿几何条目作废、按 `run-qa.py` 重跑。

### 复验结论表

| 编号 | 复验结论 | 量化证据（本轮快照） | 证据图 |
|---|---|---|---|
| D1 | **已修已验** | 帧循环 `clearRect(0,0,W,H)` 源码在位。臂带（x138–178, y82–104）墨色：idle **0px** → working **261px** → 切回 idle 0.2s **237px**（缓动未走完）→ 2.0s **0px**；再经 happy/sleeping/puddle/oops/guilty 往返后回 idle **0px**，静置 1.2s **0px**；残留上限 **0px**。 | `goo-arm-stuck.png`、`goo-working.png` |
| D2 | **已修已验**（判据已修正，见下注） | 旧类 `.blob-row` 残留 **0**，旧 `@keyframes throb` **无残留**；`.ink-blot` 三团 `<i>` 尺寸 **46×22 / 52×30 / 38×18** 互异；动画 `bleed` **1.6s** ease-in-out，仅 scale + opacity，**无 translate**；`prefers-reduced-motion` 定格规则在位。thinking 占位 0.10s 出现。 | `proto-thinking.png` |
| D3 | **部分（腿组待最终落盘复跑）** | puddle 外接框 **104×76**（h/w **0.73**），idle **90×104**（h/w **1.16**），身体确已压扁；腿随 `flatten` 水平外张进滩，身体外墨色 792px。腿组仍在迭代，摊腿贴合度以最终落盘版重跑为准。 | `goo-puddle.png` |
| D4 | **已修已验** | `#rail` `scrollWidth=clientWidth=249`，desc/iface 行横向溢出 **0**；`overflow-y:auto; min-height:0` 在位；8/8 注释行首屏可见（本轮 sh=ch=800，无需滚动）。 | `proto-1280x800.png` |
| D5 | **已修已验** | oops 皱眉笔触为 `rgba(255,255,255,0.22)`，分支代码段内**无** `#b53a2c` / `ACCENT`；面板错误文字 `rgb(181,58,44)` 属允许的 accent 用法。 | `proto-oops.png` |
| D6 | **已修已验** | 浅皮 muted-2 `#6b6b6e` on `#fbfbfa` = **5.13:1** ✓；深皮 muted-2 `#a3a3a6` on `#1a1a1b` = **6.91:1** ✓；旧 muted `#77777a` 4.31:1 仅保留给边框/空心圆等装饰，不再用于文字；错误色浅 5.62:1、深 5.29:1 ✓。 | `panel-light-main.png`、`panel-dark-main.png` |
| D7 | **部分（锥度偏离 + 腿组待复跑）** | 新 §3 口径已落实：源码腿组数 **4** ✓；蹼 `drawWeb` 在位（`(cx, cy+0.88R)`，0.5R×0.32R）✓；静息侧须带 **0px**，working 侧须带 **260px** ✓。**偏离项**：锥度源码为根 **0.30R** / 腰 **0.16R** / 尖 **0.10R**，BRIEF §3 要求 **0.22R / 0.11R / 0.085R**；竖向外露 **0.32R**（目标约 0.24R）。锥度口径需与美术/BRIEF 核对后定案。 | `goo-idle.png` |

### D2 判据修正说明（第一轮误报）

第一轮 `thinking-placeholder-no-dots` 数的是 `#thinking i` 个数，但 `.ink-blot` 结构本身就是三个不同尺寸的 `<i>` 软形——圆点与墨团都用 `<i>`，数个数无法区分。第二轮判据改为：
1. 旧实现残留：是否还存在旧类 `.blob-row`、旧 `@keyframes throb`；
2. 三团软形尺寸是否互不相同；
3. 动画是否为 1.6s 级 scale/opacity 呼吸（解析 keyframes 不含 `translate`）；
4. reduced-motion 下是否定格。
旧 warn 条目已删除，替换为 `thinking-placeholder-ink-blot`（本轮 pass）。

### 本轮回归关注点（作者加蹼/改腿后专项查看）

- **蹼间漏洞 / 齿状边**：腿根带（y108–138, x40–140）贯通背景缺口 **2 列**；`goo-idle.png` 目视腿根由蹼 + 桥接并成一片，未见成片漏背景或齿状毛边。列为观察项，最终落盘版再核。
- **96 / 40 小档**：14 卡 × 三档画布全部有墨（96px 约 1760–2190px、40px 约 311–395px 墨色），无小档溢出容器；40px 下腿 stub 与侧须仍可辨，未糊、未出框。
- **落地回弹**：`landed()` 对速度是赋值复位而非累加；本轮帧差峰值对采样起帧敏感，尾段能量回落，未判为累积缺陷。

### 本轮新发现（非 D1–D7 范围）

- **原型占位墨团未同步四腿组**（warn）：`prototype/index.html` 内嵌章鱼仍是旧六扇区 `ARM_ANGLES=[28,52,76,104,128,152]`，未随产品 `goo.html` 的 §3 四腿组更新。原型为独立静态占位稿，不影响产品页；后续同步腿几何时一并改。
- **BRIEF 文案残留**：`BRIEF.md` 第 3 行仍写“六条会拖尾的腿”，与 §3 正文“四条短腿”不一致，文档口径需顺手订正。

### 本轮全量结果

**75 项检查：69 pass / 2 warn / 4 info / 0 fail。** 两条 warn：`leg-group-audit`（锥度偏离 + 外露偏长，见 D7）、`mock-leg-count-sync`（原型占位稿六腿未同步）。

---

## 二、hint 四条初判复核结论

### 初判 1：腿像六个小肉瘤，不像章鱼触手 —— **部分成立**
- 实测（180px idle 帧，R=44）：六腿最远 reach 60.5px，超出头圆 **16.5px = 0.37R**；六扇区外露比 0.35–0.37R。
- 代码几何：根半宽 `R*0.27 ≈ 11.9px`，尖 3px（0.068R），三段各 11px；Mac 原画根半宽 0.22R、腰 0.11R、尖 0.085R。
- 结论：腿确实偏粗、无收腰，近看偏短粗；但外露长度并不短于 Mac 量级，且六腿数量、角度 28°/52°/76°/104°/128°/152°、三段关节均符合 BRIEF §3。走样主要来自根宽与锥度，不构成状态错误。对应 D7（P2）。

### 初判 2：puddle 仍是正常章鱼，只是胖一圈 —— **部分成立**
- 身体压扁已做：整体 bbox h/w 0.86（idle 1.05），目标 sx 1.22 / sy 0.55；横线嘴在位。
- 未做足：六条腿没有压进滩里，仍自然下垂；Mac puddle 腿 stance 0.45 并随 splat 摊平。叠加 D1 残影直臂后，画面更不像“一滩”。对应 D3（P2）。

### 初判 3：1280×800 首屏看不到底部控制条，右侧注释列文字被截断 —— **底栏不成立，注释列部分成立**
- 底部控制条：**可见**。`#bar` rect y=754、h=46，bottom=800，落在首屏内（`proto-1280x800.png`）。
- 注释列：无横向断行；纵向溢出，8 行仅 6 行首屏可见，末行下半被裁。对应 D4（P2）。

### 初判 4：章鱼是否真骑在窗口右边线上（半压窗内、半压桌面）—— **成立**
- 实测：章鱼中心 x=440.0，聊天窗右缘 x=440.0；窗内重叠 **90.0px**，窗外 **90.0px**，正好一半压在窗口内、一半在桌面上，不是浮在窗口里。原型拖拽后松手停在桌面（tick “在桌面”），拖动中 `grabbed` 类正确挂上，未在拖动中途回贴。

---

## 三、已通过项（验过什么、怎么验）

脚本 `run-qa.py` 可重跑；以下每条均由 Playwright 真实指针/键盘/DPR/媒体查询驱动，非静态截图推断。

### goo.html（产品态）
- **无外部请求、无失败请求、控制台无 error**：`file://` 打开后监听 `request` / `requestfailed` / `console`，外部请求 0、失败 0、报错 0。
- **Tauri 调用链**：注入 `window.__TAURI_INTERNALS__ = {invoke: …}` 并记录到 `__calls`。mousedown → `drag_start` 入列；单击不触发 `open_panel`；dblclick → `open_panel` 入列（双击过程产生两次 `drag_start` 符合预期）。
- **14 个状态全部可调出且画面真的变了**：`window.tako.set(<state>)` 逐个切换，每档与 idle 基线做像素 diff（差异像素 149–2818，均 >12 阈值）；`state()` 回读一致。证据 `goo-<state>.png` ×14。
- **落地回弹不累积**：`landed(true)` / `landed(false)` 各触发一次帧差能量峰值（4043 / 5198）；连点 5 次后峰值 3921，未叠加放大；尾段能量回落。
- **透明四角 alpha=0**：`--default-background-color=00000000` 下截图四角 alpha 全 0。
- **DPR 背板**：DPR=2 背板 360×360、DPR=3 背板 540×540，尺寸正确（`goo-dpr2.png`、`goo-dpr3.png`）。
- **减弱动效**：`prefers-reduced-motion: reduce` 下连拍两帧（间隔 400ms）像素差异 **0**；头部以上（y<38）无悬浮 Z 残留。
- ** landed / 状态 API**：`window.tako.state()` 回读正确。

### goo-states.html（评审页）
- 14 张状态卡齐全，无缺漏；180px / 96px / 40px 三档画布全部有墨（28 张小档画布无空白）；纸底 / 墨底两版截图（`states-light.png`、`states-ink.png`）；无外部请求、无控制台报错。

### panel-card.html（双皮）
- **360 宽无横向滚动**：浅皮 / 深皮 8 张卡 `scrollWidth ≤ clientWidth`，无一溢出。
- **键盘可达**：连按 Tab 遍历，焦点元素全部是 `BUTTON` / `TEXTAREA`（无非原生可聚焦物）；每个焦点元素都有可见 outline（缺轮廓 0 个）。
- **对比度复核**：错误文字浅皮 5.62:1、深皮 **5.29:1**（作者标注值复核一致，≥4.5）；深皮次要文字 6.91:1。
- **accent 不外溢**：除 `.err` 块外，其余容器/按钮/说明行未检出 accent 色（双皮均通过）。
- 必备文案在位：“这个版本没有手”“这一步要占用鼠标”“发送、提交这一类操作我替你按不了”。
- 8 卡 ×2 皮证据：`panel-light-<id>.png`、`panel-dark-<id>.png`，另存焦点态 `panel-<skin>-focus.png`。

### prototype/index.html（组合原型）
- **1280×800 / 1280×1000 两档截图**：`proto-1280x800.png`、`proto-1280x1000.png`。
- **动作链路**：点“让它做点什么”，**0.10s** 内出现 thinking 占位；随后结果条出现（+1.34s，文案“已记下：把这几条待办整理成清单…”），章鱼切 happy 闭眼笑（`proto-thinking.png`、`proto-result-happy.png`）。点“被拒绝”→ oops 行出现（`proto-oops.png`）。
- **双击开门 / 握条关门**：双击章鱼面板展开，宽 **359px**（≈360），`scrollWidth 359` 无横滚；点右边缘握条后面板隐藏（`proto-panel-open.png`）。
- **深皮无漏底**：html / body / stage / panel / rail 计算背景全部深色（`rgb(19,19,21)`、`rgb(28,28,30)`），无浅色漏出（`proto-dark.png`）。
- **安静模式**：承诺正文 `display:none`，遮罩 `display:block`（`proto-quiet.png`）。
- **拖拽**：按住章鱼拖动中 `grabbed` 类生效，位置随指针移动；拖动中途未回贴窗口；松手后停在桌面，tick 变“在桌面”，拖拽抑制未误触发回贴（`proto-dragging.png`）。
- 无外部请求、无控制台报错。

---

## 四、无法在本环境验证的（环境限制，不计缺陷）

1. **WebView2 真实透明叠窗**：无头 chromium 的透明合成不等于 Windows WebView2 透明窗叠在真实壁纸/其他窗口上的效果；四角 alpha 仅在截图缓冲内验证。
2. **真机 DPI / 缩放**：DPR=2/3 背板尺寸已验，但系统级 125%/150% 缩放、文字与描边在真机上的清晰度未验。
3. **墨底可见性描边**：深壁纸/深窗口上纯墨色身体需要 1.2pt 半透明白描边（MOTION §87）；本环境桌面为浅色，描边是否生效、多宽未验。
4. **Tauri 桥接真机行为**：`drag_start` / `open_panel` / `stuck_window` / `stuck_to(hwnd)` 在 Rust 侧的注册、窗口拖拽接管、面板随窗口位移，需在真实壳里验；页面侧调用签名已验。
5. **系统真实拖窗**：页面收不到 mousemove、由系统接管拖拽的手感与贴边吸附，需真机验。
6. **大脑真实回包排版**：打字机、历史列表、文件卡、工具行、noHands / needsFront / 错误态在真实协议回包下的流式排版未验（稿内为静态演示）。
7. **安静模式真实触发**：演示/录屏/全屏检测的启停与遮罩恢复时序，需真实环境验。
8. **真机弹簧手感**：无头环境 rAF 正常（实测 61fps），但弹簧 k/damping 在真机帧率与掉帧下的回弹观感未验。

---

## 五、证据与复跑

- 截图目录：`shell/design/qa/shots/`；机器报告：`shell/design/qa/qa-results.json`。
- 复跑：`python3 shell/design/qa/run-qa.py`（`--goo-only` 只跑产品章鱼页）。脚本会清空 `shots/` 后重新生成全部证据；不写被测文件、不联网、不执行 git 变更。
- 截图不随仓库分发：`shots/` 下的 PNG 是可复现产物，不入库；在任何一台装有浏览器（Chromium 系）的机器上跑上面的 `run-qa.py`，即可就地重生成到 `shell/design/qa/shots/`。
- 本次核对共 51 张：覆盖 14 个章鱼状态（idle / glance / nibble / grabbed / landing / thinking / speaking / working / happy / oops / sleeping / dizzy / puddle / guilty）、DPR2/3 背板、reduced-motion 定格，以及 mousedown / dblclick / landed(true|false) / grabbed 等交互；面板浅色/深色双皮各 8 个状态；桌面原型各场景与两档尺寸。

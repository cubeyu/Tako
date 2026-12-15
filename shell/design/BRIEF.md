# 视觉简报（shell/design 下所有东西的共同前提）

Tako 是黏在窗口边上的小章鱼：一团墨，湿润的高光，四条短胖腿与一片连成裙边的蹼，两只大小不一的眼睛。
macOS 版的原画是 `Sources/native/GooDrawing.swift`，Windows 壳的第一版是
`shell/src-tauri/assets/goo.html`（180×180 透明窗）。这份简报把两边的共同事实固定下来，
`goo/`、`panel/`、`prototype/` 三个方向都按它画，`qa/` 按它验收。

## 一、硬约束（违反即返工）

- 只写 `shell/design/` 下的文件。唯一允许改的既有文件是 `shell/src-tauri/assets/goo.html`，且只由美术方向改。
- 不碰任何 `.rs`、`.py`、`.json`、`README*`、`docs/` 下已有文件，不改 `shell/src-tauri/assets/index.html`。
- 不 `git push`，不动远端，不连网。页面里不引 CDN、不引外部字体、不引图片资源：断网、单文件、双击能开。
- 中文文案用 Tako 自己的口吻，说主人能拿到什么，不出现产品名/工具名（系统自己的开关名除外）。
  没有 emoji，没有感叹号堆砌，没有「智能」「赋能」「一键」这类词。
- 视觉气质：墨点/软体/湿。不要 AI 感的东西——不要紫蓝渐变、不要玻璃拟态堆阴影、不要发光描边、
  不要几何吉祥物、不要 emoji 表情、不要圆角卡片贴满阴影。留白多、线条少、颜色只有墨与纸。

## 二、颜色与尺寸（从 `Sources/brain/side.html` 抄，别自创）

```
--goo:    #111112   章鱼身上的墨
--paper:  #fbfbfa   面板纸
--ink:    #161617   面板文字
--muted:  #77777a   次要文字
--line:   #e7e7e5   1px 分隔线
--card:   #f1f1ef   块底
--btn:    #111112   主按钮底
--btn-ink:#ffffff
--accent: #b53a2c   只有一个用途：出错/被拒的记号，别拿来做装饰
--bar-h:  52px      面板顶栏高
--w:      360px     面板宽
--corner: 11px      卡片圆角
```

字体：`13px/1.55 -apple-system, "PingFang SC", sans-serif`（Windows 上会回退到
`"Microsoft YaHei UI"`，页面里显式补上 `"Microsoft YaHei UI", "Segoe UI"`）。
等宽只用于代码与文件名：`ui-monospace, Menlo, Consolas, monospace`。

## 三、章鱼的几何（`goo.html` 现值，别改动量级）

- 窗 180×180 pt，透明；backing store 按 `devicePixelRatio`（上限 3）放大。
- 头：圆心 (90, 88)，半径 R=44，正圆，纯色墨填充。
- 四条腿（2026-12-15 校正：先前照 `goo.html` 写成"六条 28°–152° 扇形"，与 Mac 原画不符，
  照 `docs/assets/characters.png` 与 `Goo.swift:576-600` 改成下面这套）。`f = k − 1.5`（k=0..3），`spread = 0.32R`：
  - 髋：`(cx + f*0.256R, cy + 0.62R)`；膝：`mix(髋, 脚, 0.5) + (f*0.08R, 0)`；
    脚（垂着时）：`髋 + (f*0.22R + wiggle, 0.62R)`，`wiggle = sin(t*9 + k*1.7) * 0.14R`，
    也就是脚在 `cy + 1.24R`、`cx ± 0.476R`，只从身下露出约 `0.24R`。
  - 锥度：根 `0.30R` → 腰 `0.16R` → 尖 `0.10R`，尖一枚同半径圆头。（Mac 原画是 `0.22R/0.11R/0.085R`，180px 下按原值画出来是四根独立小棒、读成蜘蛛腿；Windows 这一版刻意加粗到上面这组，蹼加大到 `0.52R × 0.34R`（中心 `cy+0.86R`），让四条腿并成一片裙边。这是**已知且有意**的偏离，不是走样。）
  - 蹼：`(cx, cy + 0.88R)` 处 `0.5R × 0.32R` 的椭圆，画在身体之下、腿之上，把四条腿并进身体；
    相邻两腿关节距离 < `0.28R + 5.2` 时用 `0.24R` 粗的圆头线段桥接，避免两腿之间漏出背景。
  - 关节弹簧跟随 k≈60，damping≈12。
- 侧须（strand）只在"伸手/干活"时才有：根在 `c + 方向*0.55R`，颈宽
  `clamp(0.32R * 22/长度, 1.7, 0.32R)`，根半宽 `0.42R`（中间那条 0.55R），脚垫 `0.24R`（中间 0.34R），
  中段带一点下垂。静息态**不画侧须**——它就是"一颗圆墨加四条短腿"。
- 高光：左上一道内弧月牙，白色 alpha 0.62，中段最厚（`R*0.11` 的正弦包络）。
- 眼：左 (ox−0.33R, oy−0.02R) 半径 0.30R×0.37R；右 (ox+0.33R, oy+0.05R) 0.25R×0.32R——
  左右不一样大，这是它的脸，不许画对称。
- 瞳孔 0.5×眼半径，左上一点高光（0.27×瞳孔）。嘴：白 alpha 0.12 的 1.2pt 圆头细弧。
- 接触阴影：头下一枚 `R*0.85 × 5` 的椭圆，黑 alpha 0.14。除了它，画面上没有别的阴影。

## 四、状态词汇（`GooDrawing.swift` 的表情与动作，Windows 版照这个对齐）

眼睛只有两种画法底子（椭圆白 + 瞳孔，或闭/笑弧），表情靠组合：

| 状态 | 眼睛 | 嘴 | 什么时候 |
| --- | --- | --- | --- |
| idle | 正常，慢慢眨 | 细微笑弧 | 默认；呼吸 ±2%，1.5Hz 左右 |
| glance | 瞳孔朝指针方向偏 0.43 眼半径 | 不变 | 指针靠近、悬停 <0.15s |
| nibble | 正常 | 上下牙 4 颗，开合 | 悬停 >1s：啃指针玩 |
| grabbed | 略放大（+12%） | 小 o（速度越大越圆） | 被按住拖走 |
| landing | 正常 | 不变 | 落下：向上弹一次 + 纵向压扁，带回弹 |
| thinking | 正常，瞳孔略收 | 更小更浅的笑弧 | 在想 |
| speaking | 正常 | 说话：张开合上（0.19R 宽的笑弧 ↔ 0.16R 高的张口） | 说话/念 |
| working | 正常 | 轻抿 | 一条腿伸出画面外（tool 手臂），根在 `(±0.68R, 0.24R)` |
| happy | 上弯两弧（眯眼） | 大张口笑 | 做完了 |
| oops | 正常 | 小小皱眉（下弯） | 被拒绝/填不进去 |
| sleeping | 下弯闭合弧 | 小圆点，慢慢张合 | 长时间没人：闭眼、飘 Z |
| dizzy | 瞳孔变螺旋，缓慢旋转 | 波浪线 | 出错、要占用鼠标、needsFront |
| puddle | 正常 | 一条 1.1pt 横线 | 塌成一小滩（贴住的静息态，macOS 有，Windows 可选） |
| guilty | 正常 | 侧边一个小圈（吹口哨） | 可选，礼物感，不进主线 |

`window.tako.landed(stuck: boolean)` 是 Rust 唯一会调的接口（`bridge.rs` / `goo.rs` 里没有，
但 `main.rs` 落地后可能补），签名不许变；`drag_start` / `open_panel` 两个 invoke 保持原样。

## 五、Windows 这一侧的事实（影响画面，不影响 Mac）

- 两个窗：`panel`（指向大脑的 `side.html`）和 `goo`（180×180、透明、无边框、置顶、不进任务栏、初始隐藏）。
- 两窗都 `WS_EX_NOACTIVATE`：点它不抢前台。所以章鱼不能画"激活态"（不会有的）。
- 没有 OCR、没有窗口内截图，`look` 走 UI Automation，可能回 `ok:false`。
- 手缺席时面板要自己说清楚：「这个版本没有手」，不是等 30 秒。这是文案 + 一个块，不是弹窗。
- `needsFront` 的形状：`{"ok": false, "needsFront": true, "why": "hand_moving", "id", "app", "bundle", "error"}`
  —— 面板上要有一张专门的卡说「这一步要占用鼠标」，一个确认、一个稍后。
- 面板首次显示要 `setFloating(true); setOpen(true)`，否则是空白透明窗；页面 `body` 透明、卡片贴左。

## 六、三个方向的产出与边界

```
shell/design/
  BRIEF.md                  ← 这份，只读
  goo/goo-states.html       ← 一张页面同时摆出全部状态（180 / 96 / 40 px 三档），美术方向
  goo/MOTION.md             ← 参数表：时长、缓动、弹簧、触发条件，美术方向
  panel/panel-card.html     ← 面板卡的静态/交互稿（360 宽，含空态、没有手、needsFront、出错），UI 方向
  panel/PANEL.md            ← 间距、层级、状态表、文案，UI 方向
  prototype/index.html      ← 桌面组合稿：别的窗口 + 贴边的章鱼 + 展开的面板，可拖、可剥、可切皮，原型方向
  qa/shots/*.png            ← chromium 无头截图
  qa/QA.md                  ← 缺陷清单（页面、状态、平台、严重度、证据图）
```

- 美术方向独占 `shell/src-tauri/assets/goo.html`。别的方向只读它，不改。
- 原型方向不许 import 另外两个方向的页面（各自单文件），但颜色/几何/文案必须和 BRIEF 一致。
- `qa/` 只写截图和 QA.md，不改任何人的文件，提缺陷不修。

## 七、验收（qa 按这个判）

1. 断网可用：`file://` 打开，控制台零报错、零 404、零外部请求。
2. 透明：`goo.html` 在 chromium 里 `--default-background-color=00000000` 截图，四角 alpha=0。
3. 缩放：96px、180px、360px 三档下头不糊、腿不出框、眼距不失衡。
4. 状态完整：BRIEF 第四节 14 个状态在 `goo-states.html` 里都看得见，且和上表描述一致。
5. 动作：拖拽时腿拖尾、松手回弹；`landed(true/false)` 都能触发一次落地弹跳，不累积。
6. 减少动效：`prefers-reduced-motion: reduce` 下不做无限循环的呼吸/飘 Z（静态一帧或最小幅度）。
7. 面板：360 宽不出现横向滚动；中文断行正常；没有手/needsFront/出错三张卡文案都在页面里。
8. 键盘：面板内 Tab 能到每个按钮，有 `:focus-visible` 的可见轮廓（不是 outline:none）。
# freefall 决策层（Jev）说明

> 这份只讲 freefall 的 **decider（判断层）**：它判哪几件事、三条渠道分别是什么、缺 key 会怎么静默降级、`doctor` 怎么读、超时与异常怎么接。**planner（命令流）不在本文件**；协议、状态映射见 `FREEFALL.md` §5/§9。

## 1. 两层模型：planner 写命令流，Jev 只判不下发

freefall 的 brain 分两层：

- **planner**：把任务翻译成命令流（`click/type/press/scroll/done/say`），只管「怎么动手」。
- **decider（Jev）**：对每条命令流判四件事——**对我说 / 做完没 / 危不危险 / 过期没**。

**Jev 只给判断结论，不下发任何动作**；命令流始终来自 planner。Tako 侧接 Jev 的返回，只映射成章鱼状态/面板提示，不能让 Jev 的结论直接变成输入注入。

## 2. 两条 Jev 线，别合并

Tako brain 里已经有一条 judge 线，**它和 freefall decider 是两套东西，不共享代码、不互相调用**：

| | Tako judge 线（已有） | freefall decider（本文件） |
| --- | --- | --- |
| 管什么 | Tako 的对话/意图：literal_question、true_intent、danger_level、should_reply_now、best_action | freefall 自己的命令流：做完没 / 危不危险 / 过期没 |
| 实现 | `Sources/brain/judge.py` + `judge_api.py`（`bocha` preset）+ `intent.py` 三级链 | freefall 内部 `decide/jev.py` |
| key | 同一把博查 key，复用 `judge_api.py` 的读取路径（环境优先 → brain 文件，`redact_secrets` 掩码，永不进日志） | 壳只把同一把 key 以 `TYPESAFE_API_KEY` 放进 freefall 子进程环境 |
| 额度 | 共用 **200 QPS** | 共用 **200 QPS**，别再申请第二把 |

**别重复造轮子**：取 key 就走 `judge_api.py` 已有路径，不要新写一套读 key/掩码逻辑。两条线并行存在，互不替代。

## 3. 三条渠道对比

| 渠道 | 配置 | 能力 | 现状（vm，2026-12-17） |
| --- | --- | --- | --- |
| **博查 Jev（首选，限时免费）** | `TYPESAFE_API_KEY` + `FREEFALL_TYPESAFE_BASE_URL=https://jev.bocha.cn/v1` + `--decider jev:bocha-jev-v1` | 文本判断；协议与 TypeSafe 同构（`predicate`↔`noul`） | 无 key → **HTTP 401** `{"detail":"invalid API key"}` 0.37 s；带 dummy key + `TypeSafe-Danger-Zone-Images: true` + `assets` 仍 **401**，即**鉴权先于 body 校验**。文档 `state` 只有 String/Object/Array，**没有图片字段**；带截图时 freefall 会塞顶层 `assets` 与该请求头，**带帧是否被接受未验（缺 key）** |
| **OpenRouter（Decisions API）** | `--decider jev:openrouter:typesafe/jev-1.14` | `state` 里可塞 `image_url`，**可带图** | vm 未直连；仅作博查不可用时的备选 |
| **TypeSafe 直连** | `https://api.typesafe.ai/v1/systemone` | 同构协议 | vm 返回 **451**（区域封锁），这台机器上不可验 |

**差异记死**：博查 = 文本判断，OpenRouter = 可带图。渠道是用户配置，能力不够就如实记进文档当边界，由用户拍板换不换。

## 4. 缺 key 的静默降级（必须由壳显示）

- `serve --decider jev`（**无 key**）：**不报错**，日志 `note: safety checker jev has no key, using the offline 'local' checker`，末行 `… decider=local`。
- **静默降级**：「没配 Jev」不会自己冒出来，必须由壳的显示判断——`doctor` 读出 `decider=jev` 且 `typesafe found` 才算「已连」；只看到 `decider=local` 就是没接上。
- `freefall doctor` 的坑：`--decider jev` 这个参数 **CLI 不认**（`error: unrecognized arguments: --decider jev`）；改用环境变量 `FREEFALL_DECIDER=jev` 生效，输出 `Configured: provider=… decider=jev stt=…`，key 段 `typesafe missing (TYPESAFE_API_KEY)` / 有 key 时 `found in $TYPESAFE_API_KEY`。**退出码恒 0，不能当判据。**

## 5. 超时与异常怎么接

- 一次判断 **30 s 超时**；freefall 内部对失败做 `raise_for_status()`。
- Tako 胶水唯一允许的「适配」：接住超时 / `raise_for_status()` / 连接失败，在面板显示「**Jev 未连**」。
- **不许静默回落 `local`**：没接上就明确报未连，不能让 brain 悄悄退回离线启发式继续跑。

## 6. 硬纪律：只看不动

`freefall` 是**功能基准**：原样搬、原样跑，运行时行为也不改。`JoeSangAI/Tako` 是形态基准。Tako 侧只做四件事：

1. 拉 brain；
2. 拉 `freefall-windows.exe --brain … --text …`；
3. 读 stdout，把命令行映射成章鱼状态；
4. `SetWindowDisplayAffinity(0x11)` 排除 goo/panel。

**别的不加。** 渠道（博查 / OpenRouter / TypeSafe）能力不够，如实记录成边界、由用户决定换不换；**不**为了适配渠道去改 freefall 的运行时行为（包括「不带帧」这类看着无害的调整）。只有上游作者更新才动它。

# freefall 的 decision 层：Jev

> 主文档见 [`FREEFALL.md`](./FREEFALL.md)（素材来源、体积、CLI 契约、brain 启动、采集冲突、回滚）。这里只讲**判断层**：它是什么、三个渠道怎么选、带帧能不能用、缺 key 时会发生什么、壳里怎么自检。
>
> 一句话：**Jev 是判断层，不是执行层**——它不下发 `click`/`type`，命令流永远来自 planner。
## 它是什么

freefall 是**两层**：**planner**（用户的大模型，我们走 `openai-compatible:<model>`）逐行写命令流；**decision 层 = Jev**（TypeSafe 的 typed decision 模型）在流式过程中即时判四件事：① 这句话是不是对我说的 ② 这一步做完了没有 ③ 这个动作危不危险 ④ 计划是不是已经过期。**Jev 只判，不下发 `click/type`**——命令流仍然来自 planner；它把大模型从「每句重判」里摘出来，这是 freefall 敢说「边说边做」的原因。planner 与 decider 是**两个独立开关**（`--provider` vs `--decider`），默认必须 `--decider jev`。

### 三个渠道：首选博查

| 渠道 | 写法 | 端点 | key |
| --- | --- | --- | --- |
| **博查（首选）** 限时免费 | `--decider jev:bocha-jev-v1` | `POST https://jev.bocha.cn/v1/systemone` | `TYPESAFE_API_KEY`（`open.bocha.cn` 注册领免费资源包；200 QPS/用户；官方示例 185 ms） |
| OpenRouter（备选，**可带图**） | `--decider jev:openrouter:typesafe/jev-1.14` | `POST https://openrouter.ai/api/v1/decisions` | `OPENROUTER_API_KEY` |
| TypeSafe 直连（原厂，非首选） | `--decider jev` | `POST https://api.typesafe.ai/v1/systemone` | `TYPESAFE_API_KEY` |

博查与原厂**协议同构**（`{model, state, questions}` → `answers.{id}`；freefall 的 `predicate` 就是博查的 `noul`），所以 freefall **一行不用改**，只换端点。落地只靠三个东西，**别自己加变量**：

```
TYPESAFE_API_KEY=<博查key>
FREEFALL_TYPESAFE_BASE_URL=https://jev.bocha.cn/v1    # freefall 认的覆盖变量：FREEFALL_<VENDOR>_BASE_URL
--decider jev:bocha-jev-v1                            # 也接受 bocha-jev-latest / jev-latest（默认 jev-latest）
```

- 超时 **30 s**（`httpx.AsyncClient(timeout=30)`），失败是 `raise_for_status()` **直接抛**，不静默回落 → 壳必须接住，面板显示「Jev 未连」，不许吞。
- key 只从环境变量或用户配置文件读：**不写死、不进包、不落日志**，文档只出现变量名。

### ⚠️ 带帧风险：博查文档没有多模态字段（**未验，缺 key**）

freefall 带截图调 Jev 时，body 顶层塞 `assets`（`{uuid:{type:"image",format:"jpg",data_base64:…}}`）并加请求头 `TypeSafe-Danger-Zone-Images: true`；OpenRouter 渠道则把图塞进 `state` 数组的 `image_url`。博查文档里 `state` 只写 String/Object/Array，**没有任何图片字段** → 大概率不支持带帧。

2026-12-17 在 vm 实测到哪一步：

```
POST https://jev.bocha.cn/v1/systemone  （无 key）                    → HTTP 401  {"detail":"invalid API key"}   0.37 s
同上 + Bearer dummy + TypeSafe-Danger-Zone-Images: true + assets     → HTTP 401  {"detail":"invalid API key"}   0.34 s
```

结论：**鉴权先于 body 校验**，所以「200 忽略 assets，还是 400 报未知字段」这题**没有答案**，必须等真 key。拿到 key 后第一条命令（原样跑，记录状态码与响应体原文）：

```bash
curl -sS -o /tmp/jev.json -w '%{http_code}\n' -X POST https://jev.bocha.cn/v1/systemone \
  -H "Authorization: Bearer $TYPESAFE_API_KEY" -H 'Content-Type: application/json' \
  -H 'TypeSafe-Danger-Zone-Images: true' \
  -d '{"model":"bocha-jev-v1","state":{"text":"hi"},"assets":{"f":{"type":"image","format":"jpg","data_base64":"<一段真实 JPEG 的 base64>"}},"questions":{"q":{"type":"noul","instructions":"is it done?"}}}'
```

- 返回 200 → 博查接受这个 body（`assets` 是否被用上，看它自己）。
- 返回 4xx 未知字段 → 这是**博查渠道的能力边界**，如实记进本节：博查这条路走不了带帧判断。**我们不剥帧、不改写字段、不做代理改写、不改 freefall 的运行时行为**——带帧判断是上游的设计，它要怎么发就怎么发。要不要换渠道（`jev:openrouter:typesafe/jev-1.14` 支持 `state` 里塞 image_url）由**用户**决定，不是我们改代码去迁就。
- 记死一条差异：**博查 = 文本判断，OpenRouter = 可带图**，两个渠道不等价。

### 两条 Jev 线，别合并（会重复造轮子）

Tako 自己的 brain 里**已经有一套 judge 层，默认就是博查**，不要再实现一遍：

| 位置 | 是什么 |
| --- | --- |
| `Sources/brain/judge.py`（11,023 B） | `JUDGE_QUESTIONS` 七道题原样在：`literal_question`(noul)、`true_intent`(choice)、`danger_level`(score)、`should_reply_now`(noul)、`best_action`(choice) 等 |
| `Sources/brain/judge_api.py`（11,317 B） | `JUDGE_PRESETS`，**`bocha` 是默认 preset**：`base_url=https://jev.bocha.cn`、`endpoint=/v1/systemone`、`model=bocha-jev-v1`、探活 `/v1/models`；另有 `typesafe` / `openrouter` / `custom`。注释写明只允许那三个字段，多传 `stream`/`temperature` 会 422 |
| `Sources/brain/intent.py`（12,127 B） | judge-before-draft 三级链：judge 服务 → 轻模型 → 无 note 直接起草（原注释：*a failed judge falls back to drafting without the note — the chain never breaks over a bad model answer*） |

分工（**不要混、不要合并、不要互相调用**）：

1. **Tako 的 judge 层**管 Tako 自己的对话/意图，配置在 `judge_api.py` 的 preset 里。
2. **freefall 的 decider** 管它自己的命令流判断（这步做完没、动作危险没），走 `TYPESAFE_API_KEY` + `FREEFALL_TYPESAFE_BASE_URL`。
3. 两者**共用同一把博查 key、同一个 200 QPS 额度**，但**不共享代码、不互相调用**：不把 Tako 的 judge 塞进 freefall，也不让 freefall 的 decider 接管 Tako 的意图判断——freefall 是黑盒原样跑。

**引用 key 时复用已有路径，别新写一套**：`judge_api.py` 的 `ENV_KEYS = ("BOCHA_JEV_API_KEY", "BOCHA_SEARCH_API_KEY")` → 环境优先、再读 brain 里保存的那份，配 `redact_secrets` 掩码，**从不进日志、错误串或用量包**。壳要做的是：把同一把 key 以 `TYPESAFE_API_KEY` 放进 brain 子进程的环境（freefall 只认这个名字），值不打印、不落盘。

### 硬纪律：只看不动

- freefall 是**功能基准**：原样搬、原样跑、**一个字节不改**，运行时行为也不改（包括「为了适配某个渠道而不带帧」这类看起来无害的调整）。只有上游作者更新才动它。
- 渠道（博查 / OpenRouter / TypeSafe）是**用户配置**，不是我们改造的对象。渠道能力不够，写进文档当边界，等用户拍板。
- Tako 侧只有四件事：① 拉起 brain ② 拉起 `freefall-windows.exe --brain … --text …` ③ 读 stdout 把命令行映射成章鱼状态 ④ `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` 把 goo/panel 排除出采集。**除此之外不加逻辑。**
- 唯一允许的「适配」是**接住异常并显示**：30 s 超时、`raise_for_status()`、连接失败 → 面板显示「Jev 未连」，不许静默回落 `local` 假装正常。
- 参考项目分两类别混：`walidboulanouar/freefall` 是**功能基准**（原样搬）；`JoeSangAI/Tako`（macOS 原版）是**行为/形态基准**（章鱼长什么样、怎么吸附）。两个都只对齐，不做二次创作。

### key 缺失：不会启动失败，会静默降级（实测）

`python -m freefall.cli serve --host 127.0.0.1 --port 8796 --decider jev`（无 `TYPESAFE_API_KEY`）真实输出：

```
note: safety checker jev has no key, using the offline 'local' checker
brain listening on ws://127.0.0.1:8796/v1/session (provider=openrouter:… decider=local)
```

末行 `decider=local`：**brain 自己不拒，配置里的 `jev` 已经变成 `local`**。所以「没配 Jev」必须由 Tako 侧发现并显示（面板给「未配 Jev / 决策层降级」提示），不能凭 brain 起得来就认为通了。上游文案还有个坑：这条 note 写的是 `set OPENAI_API_KEY`，而 Jev 实际读 `TYPESAFE_API_KEY`。

### 壳里的自检：`freefall doctor`

`doctor` **不接受** `--decider`（实测 `error: unrecognized arguments: --decider jev`），decider 用环境变量 `FREEFALL_DECIDER=jev` 传。可判的位：`typesafe  missing (TYPESAFE_API_KEY)` / `found in $TYPESAFE_API_KEY`（`Provider keys (env var names only, values never printed):` 段）；`Configured: provider=… decider=jev stt=…`。前者是 **key 可见性**，后者是**配置意图**（无 key 时 serve 实际仍跑 `local`）。壳的判据：`decider=jev` **且** `typesafe found` → 「Jev 已连」；否则「未配 key，决策层降级 local」。`doctor` 退出码实测 **0**（无 key 也是 0），**别拿退出码当判据**。

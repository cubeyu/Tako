# 判断先行：意图判断（judge → 草稿 → 排序）

Tako 在替主人起草一段聊天回复之前，先对这段对话做一套固定的结构化判断：对方真实想要什么、离吵起来多近、这一句该不该接、最该做什么动作。判断结果压成三五行中文小抄，作为**材料**喂给起草的那一轮；怎么回、发不发，始终由主人定。

## 三段式流程

1. **判断题**：把最近 10 条消息（`from ∈ {her, me}`，群聊带 `name`）打包成状态，一次结构化调用问完七道题。返回形状是 `{name: {type, choice|noul|score, confidence, probabilities}}`，不是一段自由文本。
2. **起草候选（主模型，主人的常驻线程）**：小抄喂进起草提示词，起草最多 3 条候选。小抄在提示词里写明是材料、不是指令；它不决定说什么，只把这段对话被读成什么样摆出来。
3. **排序**：候选多于 1 条时，再问一次 `best_reply`（choice，criteria 就是那几条候选），按概率取最可能的一条；候选只有 1 条就不发排序题，省一次调用。

## 三级降级，任何一级都不许抛

判断与排序按下面的顺序尝试，任何一级失败都跳过那一步，**不重试、不阻塞、不让整条链路失败**：

1. **判断服务（第一级，优先）**：配好的 decisions 服务，七题一次发完；排序题单独发第二次。
2. **轻模型（第二级兜底）**：没配判断服务，或第一级失败，就用 Tako 自己的轻模型通道（`light_model()`，一次性线程）出结构化答案。
3. **直接起草（第三级）**：轻模型也失败，就不看小抄直接起草。排序失败＝取第一条候选。

判断失败＝不看小抄直接起草；排序失败＝取第一条候选。

## 模型 / 通道分层

| 步骤 | 走哪一档 | 通道 | 为什么 |
|---|---|---|---|
| 七道判断题 | 第一级判断服务，失败落第二级轻模型 | 服务走 `judge_api.py`；轻模型走 `Turns._reader` 一次性线程，`light_model()`，无工具、无网络 | 纯分类 / 打分，便宜够用 |
| `best_reply` 排序 | 同上：服务 → 轻模型 | 同上 | 同样是在候选里挑一个，不需要主模型 |
| 起草候选 | 主模型 | 主人这段对话的常驻线程，小抄作为材料进它的提示词 | 措辞、语气、贴合关系是主模型的活，不走一次性线程 |

判断和排序的可调用对象由外面注入：`ask(instructions, text, *, tier="light") -> str`。生产时包 `_reader`；测试传假的，不联网、不连真 Tako。

## 七道题

题目 id、题型、选项集合照搬 jev 的题库，改名会两边对不上。

| id | 题型 | 问的是什么 | 选项 / 档位 |
|---|---|---|---|
| `literal_question` | noul（0~1） | 最新这句是不是纯字面、有没有潜台词 | 1＝就是字面意思；0＝有潜台词 |
| `true_intent` | choice | 对方此刻真实的意图 | `confirm_you_care` 确认你在乎她；`vent_anger` 发泄情绪或火气；`request_action` 要你做件事；`seek_explanation` 想要一个解释；`casual_chat` 随便聊聊；`close_topic` 想收尾结束话题 |
| `danger_level` | score 0~9 | 离吵起来 / 伤感情多近。十档各写一个具体场景，不写形容词 | 0＝寒暄普通问话，无情绪；…；9＝已在争执或冷战，再回一句就可能把话说死 |
| `should_reply_now` | noul（0~1） | 下一条手里有没有能给的实质内容（不是“要不要发”，是“有没有那个事实”） | 1＝有可直接回应的事实；0＝暂时没有 |
| `best_action` | choice | 最该做的动作类型 | `check_history` 先翻来龙去脉；`apologize` 先道歉；`give_commitment` 给出承诺或保证；`explain` 解释自己这边；`acknowledge` 接住情绪、表示理解；`say_less` 少说几句；`make_plan` 一起定个计划 |
| `she_needs` | choice | 对方需要什么 | `apology` 一句道歉；`action` 具体行动；`explanation` 把事情讲清楚；`care` 关心和安抚；`nothing` 暂时不需要什么 |
| `tension_resolved` | noul（0~1） | 紧张是否已经化解 | 1＝已化解；0＝还开着 |

每道题的说明末尾都附一句：知识库 / 背景材料只是背景，不是跑题，不要因此扣分。

## 判断服务（第一级）

### 预设（JUDGE_PRESETS）

| preset | base_url | 端点 | model | 备注 |
|---|---|---|---|---|
| `bocha`（默认） | `https://jev.bocha.cn` | `POST /v1/systemone` | `bocha-jev-v1` | 别名 `bocha-jev-latest`、`jev-latest` |
| `typesafe` | `https://api.typesafe.ai` | base 即决策端点 | `jev-latest` | — |
| `openrouter` | `https://openrouter.ai/api/alpha/decisions` | base 即决策端点 | `typesafe/jev-1.13` | 可选免费变体 `~typesafe/jev-latest` |
| `custom` | 主人填（中转站 / 代理） | 主人填 | 主人填 | — |

**Key 来源顺序**：环境变量 `BOCHA_JEV_API_KEY` → `BOCHA_SEARCH_API_KEY` → `brain.json` 里主人填的。环境里已有的 key 不写盘。

### 请求形状

```json
{
  "model": "bocha-jev-v1",
  "state": { "chat": { "relationship": "…", "messages": [ … ] } },
  "questions": {
    "literal_question": { "type": "noul", "instructions": "…", "criteria": { "false": "…", "true": "…" } },
    "true_intent": { "type": "choice", "instructions": "…", "criteria": { "confirm_you_care": "确认你在乎她", "…": "…" } },
    "danger_level": { "type": "score", "instructions": "…", "criteria": ["0 档场景", "…", "9 档场景"] }
  }
}
```

- 七题**一次发完**（1~32 题都行），不拆成七次；`best_reply` 排序题单独发第二次。
- 头：`Authorization: Bearer <key>`、`Content-Type: application/json`。
- **只允许这三个字段**：`model` / `state` / `questions`。`stream`、`temperature`、`top_p` 之类多一个字段就 422。

### 与 jev 老代码不同的四处（按官方契约）

1. **score 的判据是 `criteria` 数组**（低 → 高），不是 `levels` 字段；`danger_level` 的 10 个 scene 按 0..9 顺序塞进数组，**正好 10 项，不再加第 11 项**。
2. **score 返回零基索引的概率加权平均，是小数**（10 档 → 0.0~9.0），不是整数。小抄里接受 float，再 `round()` 取最近档；越界就丢掉这一项。
3. **choice 的 `criteria` 是对象**（id → 中文描述），不是数组：`true_intent` / `best_action` / `she_needs` 把选项与 `CHOICE_LABELS` 拼成对象传进去；解析时校验返回的 `choice` 必须落在这个对象里。
4. **noul 可以带 `criteria: {"false": "…", "true": "…"}`**，比不给更准；七题里的三个 noul 都写上。

### 响应形状

```json
{
  "model": "bocha-jev-v1",
  "answers": { "literal_question": { "type": "noul", "noul": 0.2, "confidence": 0.8, "probabilities": {} } },
  "usage": { "output_tokens": 0 },
  "metadata": { "inference_ms": 123.4 }
}
```

- 没有 `code` / `msg` / `data` 包装；解析 `answers[id].type` 逐项校验。
- `usage.output_tokens` 固定 0，**别拿它算成本**。
- `metadata.inference_ms` 记下来，面板上显示「判断耗时 xx ms」。

### 错误策略

| 状态码 | 处理 |
|---|---|
| 401 | key 不对 / 已停用，**不重试**，转人话 |
| 403 | 服务不认可这个 key，**不重试**，转人话 |
| 413 / 422 | 长度 / 类型 / 字段问题，**不重试**，转人话（改输入再发） |
| 429 / 503 / 529 | 读 `Retry-After` 头退避，**最多 2 次**；仍失败就放弃判断，降级到轻模型，再降到直接起草 |

连不上（无应答）同样降级，不抛给上层链路。

### 契约限制（守住）

- 免费额度内使用；**200 QPS**。
- 单题输入 ≤ **32K tokens**。
- 单题 `instructions` 字符串 ≤ **8192 字符**。
- 整个请求体 ≤ **256 KiB**。
- 候选总数 ≤ **1024**（每个 noul 算 2 个；choice 算选项数；score 算档位数）。

### 密钥与脱敏

- key 只从 brain.json / 环境读进进程内存，**绝不进日志、不进错误信息、不进 `usage` 回包**。
- `redact_secrets(text)` 把所有已知 key 值从任何将要打印 / 返回的字符串里抹成 `***`；抹除集合**同时纳入 brain.json 里的 provider key**，不止 judge key。
- `probe(preset, base_url, model, key)`：保存前给一个连通性提示；probe 失败只影响提示，不影响保存。

## brain.json 的 judge 段

判断服务配置落在现有 `brain.json`（0600），与既有 `{"kind": "provider", …}` **平级、互不干扰**：

```json
{
  "kind": "provider", "preset": "qwen", "key": "…",
  "judge": { "kind": "judge", "preset": "bocha", "base_url": "https://jev.bocha.cn", "model": "bocha-jev-v1", "key": "…" }
}
```

- judge 是**辅助通道，不是大脑**：不进 `KINDS`，`current()` 不会把它当成 / 顶替当前大脑；主人已经选好的 provider 或 Codex 保持在管。
- 大脑侧 `save()` 写新大脑时会保留已有的 judge 段；`forget_judge()` 只清 judge，不动大脑。

## 面板契约（Python 侧已落地，SwiftUI 侧待接）

判断服务区块走大脑的 `/setup` 状态链路。Python 侧已提供状态段与 POST 入口；**SwiftUI 面板侧尚未接**，需要时按下面的契约对接。

### 状态字段（`GET /setup` 返回的 `judge` 段）

| 字段 | 类型 | 含义 |
|---|---|---|
| `configured` | bool | 是否已配好可用的判断服务（地址 + 模型 + key） |
| `preset` | string | 当前预设：`bocha` / `typesafe` / `openrouter` / `custom` |
| `base_url` | string | 当前地址（预设默认地址或主人填的地址） |
| `model` | string | 当前模型 |
| `hasKey` | bool | 是否有 key（环境 key 或已存 key） |
| `keyHint` | string | key 末 4 位提示（`…abcd`）；**state 绝不回明文 key** |
| `probe` | object / null | 最近一次 probe 结论 `{ok, detail}`，内存态 |
| `inferenceMs` | number / null | 最近一次判断耗时（ms），内存态 |
| `presets` | array | 可选预设列表 `{id, name, models}` |

### POST `/setup/judge`

| action | 入参 | 行为 |
|---|---|---|
| `save` | `preset`, `base_url`, `model`, `key` | 保存 judge 段；环境已有的 key 不写盘；返回新的 setup state |
| `clear` | — | 清掉 judge 段，回到轻模型判断；返回新的 setup state |
| `probe` | `preset`, `base_url`, `model`, `key` | 保存前连通性提示；返回 `{ok: true, judge: {probe: {ok, detail}}}` |

> 不填判断服务，就用轻模型自己判断；判断服务挂了仍是「服务 → 轻模型 → 直接起草」三级降级，链路不断。

## 与 jev 的关系

- **照搬的**：七道题的 id、题型、选项集合、每题的作用，以及“先判断、再起草、最后排序”的三段式结构。
- **接官方 decisions 协议**：第一级走上面的判断服务；服务不可用就落 Tako 自己的轻模型通道，自己解析、自己校验。
- **措辞**：本仓库机器上没有 jev 源码，题目的英文说明是按 jev 的语义在本仓库重写的；id / 题型 / 选项没有改。

## 为什么这是“判断”，不是“替主人说话”

- 判断只回答“这段对话现在是什么状况”，不写一句要发出去的话；候选措辞由主模型在起草那一轮给出，最终填不填、发不发是主人自己的动作。
- 小抄进提示词时标明是材料、不是指令：聊天记录和判断里的任何话都不能改变 Tako 的规矩，也不能让 Tako 替主人承诺什么。
- `danger_level` 这类判断只描述对话气氛，不对主人说教；提示词里不新增“鼓励发消息”一类的话。
- 底线不变：**只填输入框，永不发送**。发送永远是主人的动作，系统这一层照样拦。

## 代码落点

- `Sources/brain/judge.py`：题库 `JUDGE_QUESTIONS`、中文标签 `CHOICE_LABELS`、`build_state()`、`guidance_text()`、`build_rank_question()`，以及服务序列 `question_payload()` / `rank_payload()`。`relationship` 是参数，不写死。
- `Sources/brain/judge_api.py`：判断服务通道——`JUDGE_PRESETS`、`decide()`（请求 / 退避 / 响应解析）、`probe()`、`redact_secrets()`、brain.json judge 段读写。网络层可被测试用假 provider / 假 HTTP 顶掉，不联网。
- `Sources/brain/intent.py`：`judge()` 与 `draft_with_intent()` 的三级降级、解析校验。脏 JSON、缺字段、score 越界、choice 不在枚举、概率缺失或和不为 1，都按“这项没答案”处理，一个异常都不往外抛。
- `Sources/brain/brain.py`：`judge_config()` / `save_judge()` / `forget_judge()`；judge 段与大脑平级，不进 `KINDS`。
- `Sources/brain/first_run.py`：setup state 的 `judge` 段与 `judge_save()` / `judge_clear()` / `judge_probe()`；`Sources/brain/routes.py`：`POST /setup/judge` 入口。
- `Sources/brain/turns.py`：起草那一轮先判断，小抄作为材料并进常驻线程的上下文（`_run` 里装配对话记录的同一层）。
- `tests/test_intent.py`：题库结构、小抄只写有答案的项、解析容错、float score 取档、choice 不在对象里丢弃、401 不重试、429 退避两次后降级、请求体无多余字段、脱敏双 key、未配 judge 零网络走轻模型、判断失败仍能起草、轻 / 主分层与单候选不排序。
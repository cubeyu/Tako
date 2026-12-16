# 第三方来源与许可证声明

## 来源仓库

- **上游仓库**：[tswawa/WechatVibe](https://github.com/tswawa/WechatVibe)
- **许可证**：Apache-2.0（完整条款见 `licenses/WechatVibe-LICENSE`，与上游 `LICENSE` 逐字节一致）
- **获取方式**：GitHub `main` 分支源码 tar 包（codeload 整包，本地副本 `tako-work/src/wv.tar.gz`）
- **Commit**：未记录。解包目录中不含 `.git`，无法取得提交哈希；此处不臆造。
- **tar 包 SHA-256**：`f8dc500ac01af944556677c2f91affafd011a0ade3a332eb3bf1b3e26c57d5fd`

## 被搬入的文件（纯函数与契约校验）

`Sources/brain/portrait.py` 由下列上游文件中的纯函数、常量与契约校验合并而成。算法、阈值、`version` 参数、常量取值与版本号一律保持上游原样；仅做了 `from __future__` / import 层面的必要调整，未改写函数体。模块只依赖 Python 标准库。

| 上游原路径 | 上游行数 | 搬入内容 |
| --- | ---: | --- |
| `bridge/backend_contracts.py` | 391 | 画像打分相关的纯域变换与画像对象契约（见下） |
| `bridge/profile_signals.py` | 108 | 六维互动风格信号、关键词与摘要汇总（全量搬） |
| `bridge/profile_state.py` | 81 | 画像增量统计状态与风格特质汇总（全量搬） |
| `bridge/portrait_contracts.py` | 100 | MBTI 依据与 v3 证据账本的纯契约校验 |

### `bridge/backend_contracts.py` —— 搬入清单

常量：

- `MOODS`
- `AXES`
- `MIN_PERSONALITY_MESSAGES`（有效文本门槛 100 条）
- `MIN_AXIS_EVIDENCE`（30）
- `MIN_AXIS_MARGIN`（0.2）
- `MBTI_SOURCES`

函数：

- `validate_personality_evidence(evidence)`
- `infer_mbti(results, version)`
- `mbti_from_totals(eligible, supported_messages, axis_totals, version)`
- `affinity(scores)`
- `affinity_from_progress(progress)`
- `mood_from_progress(progress)`
- `valid_api_portrait(value)`
- `empty_api_portrait()`

### `bridge/profile_signals.py` —— 搬入清单（全量）

常量：

- `STYLE_LABELS`（六维互动风格：socialEnergy / humor / composure / initiative / care / affection）
- `STOPWORDS`

函数：

- `validate_style_evidence(evidence)`
- `historical_mood(rows, kaomoji)`
- `style_traits(rows)`
- `keyword_counts(texts)`
- `keywords_from_counts(counts)`
- `keywords_from_texts(texts)`
- `summary_from_signals(rows, mood, keywords, group=False)`
- `summary_from_aggregate(count, broad, mood, keywords, group=False)`

### `bridge/profile_state.py` —— 搬入清单（全量）

- `empty_state()`
- `covers_tail_emotions(state, tails)`
- `add_result(state, result, score, side, position, words, tails=())`
- `traits_from_state(state)`

### `bridge/portrait_contracts.py` —— 搬入清单

常量：

- `API_PORTRAIT_REVISION`（`portrait-v2`）
- `PORTRAIT_EVIDENCE_DIMENSIONS`

函数：

- `empty_portrait_evidence(subject_kind="person")`
- `valid_mbti_basis(value)`
- `valid_portrait_evidence(value)`
- `api_portrait_scope(source_id)`
- `portrait_synthesis_fingerprint(evidence)`
- `valid_synthesis_fingerprint(value)`

## 被搬入的文件（意图谱系）

`Sources/brain/intents.py` 只承载数据，不含上游运行时逻辑：

| 上游原路径 | 上游行数 / 字节 | 搬入内容 |
| --- | ---: | --- |
| `electron/laya/general-intent.ts` | 235 / 16,604 | `GENERAL_LABEL_SCHEMA`（`generic-v12`）；`INTENTS` 45 项粗意图，`{id, zh, en}` 原样，顺序同上游 |
| `scripts/social-intent-source.json` | 541 / 18,077 | `SOCIAL_INTENT_VERSION`；`SOCIAL_GROUPS` 8 组 / 80 叶子，组为 `{id, label, modelLabel, leaves}`，叶为 `{id, label, modelLabel, definition}`，`definition` 逐字符保留、未裁剪 |
| `scripts/intent-display-source.json` | 1000 / 30,456 | `DISPLAY_VERSION`；`DISPLAY_GROUPS` 26 组（`default` + `overrides`）、`DISPLAY_LEGACY_ALIASES` 529 条 |

- 校验：与上游逐字段全量相等（粗意图列表、social 整树、display 分组与别名全部一致）；模块唯一 import 为 `from __future__ import annotations`，零第三方依赖。
- 未搬入：`general-intent.ts` 里的 cues、规则打分与模型指令模板，以及 `electron/` 下的意图分类运行时，一律不搬。Tako 只把这份谱系当作 `true_intent` 的选项集与中文标签来源（见 `Sources/brain/judge.py` 的 `TRUE_INTENT_OPTIONS` 与 `CHOICE_LABELS`）。
- `Sources/brain/judge.py` 只做接线级改动（新增 import、`TRUE_INTENT_OPTIONS`、标签合并、`true_intent.options` 换源），`INTENT_OPTIONS` 六项 legacy 值保留；`Sources/brain/intent.py` 的三级降级链未改动（md5 `ac657f27d6506d70e5e7f966f56eaad4`）。

## 未搬入清单与理由

### 红线排除（读库 / 解密 / 原生读取层）

- **`bridge/wechat_source.py`**：读取微信本地数据库、解密消息的路径，一律不搬。
- **`native-reader/**`**：原生读取层（含 `wr` 可执行程序及其测试、`native-reader/THIRD_PARTY_NOTICES.md`），与画像打分纯函数无关，一律不搬。
- **`bridge/real_backend.py` 的读库 / 解密路径**：后端适配层中访问微信本地库、解密消息的部分不搬；其中对纯函数的调用关系由 Tako 自身装配层负责。

### 本轮不做的配套模块

- **`bridge/api_portrait_ledger.py`**：增量续算账本（断点续算、证据去重与账本重建），本轮不做；其配套的分片、续算锚点函数因此也不搬。

### `bridge/backend_contracts.py` 中未搬入的按需函数与常量

下列条目虽不依赖外部服务，但服务于 provider 适配或账本分片流程，配套模块本轮未搬，搬入后在 brain 内没有调用方，故不搬：

- `ModelSourceUnavailable` 异常类及 `MODEL_CONNECTOR_ERRORS`、各 `API_*_RETRY_*` 重试/错误集合常量：provider 连接与重试策略，属适配层。
- `api_portrait_wire_chars(context_tokens, reserved_tokens=2048)`：provider 上下文字符预算，服务于账本分片；配套账本本轮不做。
- `api_portrait_plan(pieces, wire_chars)`：账本分片分组规划，同上。
- `api_portrait_add_counts(base, delta)`：账本库存计数累加，同上。
- `api_portrait_tail_hashes(rows)`：剩余冻结行的哈希链，服务于断点续算账本。
- `api_portrait_resume_anchor(piece, piece_offset, batch_index, tails)`：续算锚点，同上。
- `model_source_failure(error, fallback)`：provider 错误码映射，属适配层。
- `scope_rank(limit)`：会话范围筛选辅助函数，非画像打分逻辑。
- 其余与画像打分无关的异常类（`ForecastRequestError`、`AccountUnavailableError`、`AccountChangedError`、`MessagesUnavailableError`）、`GROUNDED_INTENT_EVIDENCE`、`SYSTEM_NAMES`、`SESSION_PREVIEWS`、`QUOTED_REPLY_TYPE` 等领域常量与 `MessageWindow` / `MessageWindowBatch` 容器。

## 备注

- `keyword_counts` 内保留了上游对 `jieba` 的可选引入（`try/except ImportError`）；环境未安装 `jieba` 时自动回退到正则分词。brain 模块不把 `jieba` 列为硬依赖，标准库可用。
- 上游摘要文案中的"该联系人 / 群内成员"措辞随函数体原样保留，未改写；Tako 侧画像对象为主人本人，调用方在装配层做语义映射，不引入上游"联系人画像"的选人与读库流程。
- 上游 `bridge/` 内的 TypeScript 测试（`tests/api-mbti-natural-evidence.test.ts`、`tests/api-portrait-classifier.test.ts`、`tests/api-portrait-evidence.test.ts`）主要覆盖服务编排与模型应答流程，不可直接在 Python 运行；可迁移的纯函数断言已翻译到 `tests/test_portrait.py`，期望值取自上游 Python 测试（`bridge/test_mbti_axis_visibility.py`、`bridge/test_analysis_contracts.py`、`bridge/test_real_backend.py`、`bridge/test_api_portrait_statistics.py`）或函数真实输出。

# UI SVG 先行规范

> 新界面先出 SVG 设计稿，评审通过后再写实现；实现完成后截图与 SVG 渲染做像素 diff，接进 `shell/design/qa/` 的 QA 流程。

## 1. 画布 @2x

- 几何按 2 倍像素写：DIP 尺寸（如 1440×900）在 SVG 里画成 2880×1800，`width` / `height` / `viewBox` 均按 @2x 给。
- DIP 口径写在稿子的 `annotation` 层（如 `data-dip="720×120"`），实现方按 1:2 还原到代码布局。
- 字号、圆角、描边宽同样按 @2x 标注；不写模糊、阴影强度等 SVG 表达不了的效果值。

## 2. 分层命名

- 每个逻辑层一个 `<g id="...">`，带 `data-layer` 语义；实现方按层对照写代码，不按零散元素搬。
- 允许的层：`background`（背景）、`container`（卡片/容器）、`content`（文字/条目/控件）、`highlight`（强调/状态标记）、`annotation`（尺寸、字号、占位说明等评审信息，不进成品）。
- 层 id 保持稳定、可读，如 `id="event-card-body" data-layer="container"`；同一稿子跨层复用的语义要同名。

## 3. 颜色只写 token

- 颜色一律写 token 名，形式 `var(--token, #fallback)`；fallback 只作渲染兜底，稿子内不允许出现脱离 `var()` 的裸十六进制色值。
- token 取自面板现有体系（`--paper` / `--ink` / `--muted` / `--line` / `--card` / `--btn` / `--btn-ink` / `--accent` / `--goo`）；稿内新引入的语义 token（如 `--evidence` / `--inference` / `--paused`）在 `annotation` 层注明含义与归属皮。
- 不靠色值区分"证据/推断"等状态；状态必须另有标记（角标、边框线型、文字标签），色盲可读。

## 4. 不嵌字体、不嵌图片

- 文字用 `<text>` 元素，在 `annotation` 层写明字体族、字号（@2x）、字重；不 `@font-face`、不外链字体文件。
- 位图（截图、图标缩略图）一律留空占位框 + 标注（内容来源、占位尺寸），不内嵌 base64、不引外链图片。

## 5. 不画实时模糊

- 亚克力 / 液态玻璃那类背景模糊，SVG 表达不出来：稿面只画扁平的抬高表面（`--surface-elevated` 类 token），模糊、毛玻璃强度在 `annotation` 层注明由实现侧代码施加。
- 稿内禁止 `filter` / `backdrop-filter` 及任何外链资源。

## 6. 流程与验收

1. 新 UI 先出 SVG 稿（落到 `shell/design/<模块>/`，时间线稿在 `shell/design/timeline/`）；
2. 评审过稿，层、token、占位口径锁定；
3. 再写实现；
4. 实现完截图与 SVG 渲染做像素 diff，结果接进 `shell/design/qa/`（`run-qa.py` + `qa-results.json` + `shots/`）。

稿子提交前必须真解析通过（`xmllint --noout` 或 `python3 -c "import xml.dom.minidom; xml.dom.minidom.parse(...)"`），且不含 `filter`、外链字体、外链图片、裸十六进制色值。

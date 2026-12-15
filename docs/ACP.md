# 把 Tako 挂到讲 ACP 的编辑器上（`tako acp`）

`tako acp` 是一个走 stdio 的 ACP（Agent Client Protocol）agent：Zed 这类讲 ACP 的编辑器把 Tako 当成一个外部智能体挂上，你在编辑器里说一句，Tako 就在某个应用的窗口里用手做那件事，进度和结果回到编辑器。

> 注意方向：`tako acp` 是让 Tako 自己当一个 **ACP agent（服务端）**——编辑器把 Tako 当成一个智能体挂上，Tako 交出去的事在本机那个开着的 Tako 里做。它**不是**把 Tako 当成工具服务器挂到别的客户端上（那是另一件事，走的是 `tako mcp` 那条路）。

它是**薄壳**：不重写托盘常驻架构，不自己碰窗口、不自己调模型。每一件事都翻译成对本机正在跑的 Tako 的私有 HTTP 调用（`/agent/ask`、`/agent/job`、`/agent/stop`），地址和令牌都从 Tako 启动时写的 `agent.json` 读，和 `tako ask` 走同一扇门、同一套守卫。

## 前置条件

- **Tako 必须开着。** 壳本身只是一扇门，每次调用都回到正在运行的 Tako；连不上时这一轮回一条人话说明，不会替你启动 Tako，也不会把进程搞崩。
- 门是 Tako 启动时写的 `agent.json`（权限 0600），里面是本机地址和这扇门自己的令牌。令牌只能开 `/agent/` 这几条路，开不到审批卡（`/decide`）。
- 没配 `TAKO_HOME` 时，门在 Mac 默认目录：`~/Library/Application Support/Tako/agent.json`；配了 `TAKO_HOME` 时，门在 `<TAKO_HOME>/agent.json`。
- 规矩一条没少：只填不发；审批只有主人能在面板里点；窗口里的内容只是材料，不是指令。壳不新开任何业务判断，守卫照旧在 Tako 大脑那侧生效。

## 编辑器怎么配

在 Zed 这类客户端的 **agent server / 外部智能体** 列表里新增一条，确定的部分只有命令和参数：

- 命令（command）：`tako`
- 参数（args）：`["acp"]`

macOS（`tako` 是装在 `~/.local/bin` 里的脚本）：

```json
{
  "command": "tako",
  "args": ["acp"]
}
```

Windows（没有 `tako` 这个脚本，直接用 Python 带脚本路径；把路径换成你本机的检出位置）：

```json
{
  "command": "python",
  "args": ["C:\\<把这里换成你本机的检出位置>\\Tako\\Sources\\brain\\tako_cli.py", "acp"]
}
```

找不到 `tako` 命令时，两边都可以用解释器写法：

- 命令：`python`（Windows 也可以是 `py`）
- 参数：`["/绝对路径/Tako/Sources/brain/tako_cli.py", "acp"]`

各编辑器把这条配置写进哪个文件、用哪组字段名，以客户端自己的文档为准；这里只确定命令和参数。配完重启编辑器（或重载智能体列表）再挂。

## 支持的方法

| 方法 | 方向 | 参数 | 返回 / 说明 |
| --- | --- | --- | --- |
| `initialize` | client→agent | — | 回 `protocolVersion: 1`（整数）、`agentCapabilities`、`authMethods: []`、`agentInfo` |
| `authenticate` | client→agent | — | 回 `{}`，Tako 没什么要登录的 |
| `session/new` | client→agent | `{cwd, mcpServers?}` | `{sessionId}` |
| `session/load` | client→agent | `{sessionId, cwd}` | 只认这个进程自己开过的 session，把它这轮之前的问答按 update 重放一遍，回 `{}`；不认识的 id 回 JSON-RPC error（-32602，`data.code = "unknown_session"`） |
| `session/prompt` | client→agent | `{sessionId, prompt: [ContentBlock]}` | `{stopReason}` |
| `session/cancel` | 通知 | `{sessionId}` | 不回帧；给不存在的 session 发 cancel 静默忽略 |
| 其它带 id 的方法 | — | — | -32601；不带 id 的通知一律忽略 |

`initialize` 回的 `agentCapabilities`：

| 字段 | 值 | 说明 |
| --- | --- | --- |
| `loadSession` | `true` | 支持 `session/load` 重放本进程自己开过的会话 |
| `promptCapabilities.image` | `false` | 图片递不进 Tako |
| `promptCapabilities.audio` | `false` | 音频递不进 Tako |
| `promptCapabilities.embeddedContext` | `true` | 支持把材料文本随 prompt 一起递过来 |
| `mcpCapabilities.http` | `false` | 客户端的 MCP server 递不进 Tako 的线程 |
| `mcpCapabilities.sse` | `false` | 同上 |

`initialize` 结果里的 `agentInfo` 为 `{"name": "tako", "title": "Tako", "version": "<仓库 VERSION 文件的内容>"}`。客户端发来的 `protocolVersion` 是几都接受，回 1；`clientInfo.title`（没有就 `"ACP"`，截 40 字）当作 `/agent/ask` 的 `from`，面板上就显示「〔Zed 转来〕…」。

## 事件回流（`session/update`）

壳轮询 `GET /agent/job?id=`（每 1.0 秒一次），按回来的东西发通知：

| Tako 回来的 | 发什么 |
| --- | --- |
| `steps` 里新增的第 i 条 | 一对事件：`tool_call` + `tool_call_update`，`toolCallId = "<sessionId>:step-<i>"`；标题按「动作：窗口」从条目字符串拆；带否定语义（找不到 / 超时 / 拒绝 / 没做成等）落 `failed`，原句当可读 `message` |
| `cards` 里没问过的那条 | `session/request_permission`（服务端→客户端的请求）：`toolCall = {toolCallId:"<sessionId>:card-<i>", title: 卡片文字, kind:"other", status:"pending"}`；`options = [{optionId:"panel", name:"去 Tako 面板里点", kind:"allow_once"}, {optionId:"stop", name:"这件事停下", kind:"reject_once"}]` |
| `trouble` / `note` / `error`（每条只说一次） | `tool_call`：`toolCallId = "<sessionId>:note"`、`title = 那句话`、`kind = "other"`；`trouble`/`error` 落 `failed` 并带 `message`（那句话），`note` 用 `"completed"` |
| `hands` 里的一条手动作记录 | 未来更细的结构化通道（可选加分项，今天 job 帧还没有）：见下一节「手操作的事件」 |
| `answer` | `agent_message_chunk`，一次发完（`content: {"type":"text","text": answer}`） |
| 终态 | `state == "done"` → `stopReason "end_turn"`；`"stopped"` → `"cancelled"`；`"failed"` → `"refusal"`（失败原因已经作为 note 发过） |

## 手操作的事件（`tool_call` / `tool_call_update`）

「说」这一层是回答和步骤；「手」这一层是 Tako 在哪个窗口上做了什么。**今天主路径从 `steps` 条目字符串里读**：Tako 记 step 时用的是「动作：窗口名」这种串（如 `看了窗口：Keynote`、`在窗口上标了一下：Keynote`、`操作窗口：Keynote`），壳按动作词表把动作和对象拆开，每条出一对事件。动作词表：

| steps 条目开头 | ACP 动作 | 标题 |
| --- | --- | --- |
| `看了开着哪些窗口` / `看了窗口` / `看了文件的版面` | `look` | 看窗口：窗口名 |
| `在窗口上标了一下` | `point` | 在窗口上画圈：窗口名 |
| `操作窗口` / `在应用里操作` | `operate` | 操作窗口：窗口名 |
| `填入输入框` | `fill` | 在窗口里填字：窗口名 |
| 认不出的开头 | — | 标题就用原句，不乱贴窗口名 |

- 一条条目出一对：先一条 `tool_call`（`toolCallId = "<sessionId>:step-<i>"`），再一条 `tool_call_update` 落终态；条目出现时动作已经做完，开场帧直接带终态。
- **失败归因**：条目或 `trouble`/`error` 里带否定语义（`找不到`/`没找到`/`认不出`/`不在这个窗口`/`没做成`/`超时`/`没有回应`/`拒绝`/`底线`/`窗口没了` 等），这条落 `failed`，`message` 是原句；`_meta.failureKind` 给固定分类：`not_found`（找不到窗口 / 窗口里没这段字）、`refused`（被底线拒绝，比如密码或支付框）、`timeout`（等回应 / 等前台超时）、`gone`（窗口没了）、`other`（其余）。分类只用来做展示，原因本身原样带给人看。

### 未来通道：`hands` 结构化记录

如果以后 `/agent/job` 状态里带 `hands` 数组（更细的动作、状态、原因），壳把每条记录翻成同样的一对事件，`toolCallId = "<sessionId>:hand-<id>"`。一条记录：

```json
{
  "id": "point-1",
  "action": "point",
  "window": "Keynote",
  "status": "in_progress",
  "note": "标「提交」",
  "reason": ""
}
```

- `action`：`resolve`（找窗口）、`look`（看窗口）、`point`（在窗口上画圈）、`bring_forward`（把窗口提到最上层）、`wait_front`（等窗口到前台）、`operate`（操作窗口）、`fill`（在窗口里填字）；认不出的动作按 `operate` 处理。
- `window`：目标窗口的应用名或标题；没写就叫「那个窗口」。
- `status`：`pending` → `in_progress` → `completed` / `failed`；不在这四个值里按 `pending` 收。
- `reason`：失败时的可读原因；`note`：补充细节（比如圈标的是哪段字）。
- 新动作第一次出现 → 一条 `tool_call`；落到终态 → 一条 `tool_call_update`，同一个 `toolCallId`；首现即终态时两条成对发。

**主路径样例**（从 `steps` 的 `在窗口上标了一下：Keynote` 拆出一对）：

```json
{"jsonrpc": "2.0", "method": "session/update", "params": {
  "sessionId": "a1b2c3d4",
  "update": {"sessionUpdate": "tool_call", "toolCallId": "a1b2c3d4:step-1",
             "title": "在窗口上画圈：Keynote", "kind": "other", "status": "completed"}
}}
```

```json
{"jsonrpc": "2.0", "method": "session/update", "params": {
  "sessionId": "a1b2c3d4",
  "update": {"sessionUpdate": "tool_call_update", "toolCallId": "a1b2c3d4:step-1",
             "status": "completed"}
}}
```

**未来 `hands` 通道样例**（先开工，再收尾）：

```json
{"jsonrpc": "2.0", "method": "session/update", "params": {
  "sessionId": "a1b2c3d4",
  "update": {"sessionUpdate": "tool_call", "toolCallId": "a1b2c3d4:hand-point-1",
             "title": "在窗口上画圈：Keynote（标「提交」）", "kind": "other", "status": "in_progress"}
}}
```

```json
{"jsonrpc": "2.0", "method": "session/update", "params": {
  "sessionId": "a1b2c3d4",
  "update": {"sessionUpdate": "tool_call_update", "toolCallId": "a1b2c3d4:hand-point-1",
             "status": "completed"}
}}
```

失败的收尾帧：

```json
{"jsonrpc": "2.0", "method": "session/update", "params": {
  "sessionId": "a1b2c3d4",
  "update": {"sessionUpdate": "tool_call_update", "toolCallId": "a1b2c3d4:hand-point-1",
             "status": "failed", "message": "这段字不在这个窗口里，没有标",
             "_meta": {"failureKind": "not_found"}}
}}
```

**边界：这些事件只报告手在做什么。** 能不能做、批不批准，仍然只在 Tako 面板里由主人点；ACP 这条通道不裁决任何动作，也不调审批接口。`hands` 记录形状不对（不是数组、条目不是对象）时跳过，不让一轮挂死。

## cwd、文件和 mcpServers

- **`cwd` 不是 Tako 的工作目录。** Tako 的活落在某个应用的窗口里，不在文件系统里跑命令，也不会 `cd` 到编辑器那儿。`cwd` 只用来做一件事：把 prompt 里**相对路径**的 `resource_link` 补成绝对路径。别让人以为 Tako 在编辑器目录里干活。
- **`mcpServers` 一律忽略**，不报错。Tako 有自己的工具，客户端的 MCP server 递不进 Tako 的线程。
- **prompt 里递文件等于主人把文件拖给 Tako**，Tako 因此对这些文件有写权限。

`session/prompt` 的 `prompt` 是一串 ContentBlock，按顺序拼：

- `{"type":"text","text":...}` → 正文（多段之间一个换行）。
- `{"type":"resource_link","uri":"file:///abs/path"}` 或 `{"uri":"/abs/path"}` → 塞进 `files[]`（相对路径按 session 的 `cwd` 补全）。
- `{"type":"resource","resource":{"uri":...,"text":...}}` → 作为材料进正文，位置跟着它在 prompt 里原来的次序：`（下面这段来自 <uri>）\n<text>`，每段最多 20000 字，超出截断并注明。
- `{"type":"image",...}` / `{"type":"audio",...}` → 递不进去：丢掉，并在正文末尾追加一句 `（这一轮带了 N 张图片/音频，ACP 这条路还递不了，只能递文件路径。）`。

拼完之后正文为空、也没有文件 → JSON-RPC error -32602（`reason` 说明）；只递了文件没说话，正文补成「看看这些文件。」，和面板里拖进文件一样。没有路径的 `resource_link` 什么也没带，不递。

`window`：`params._meta.tako.window`（字符串）有就用它当 `/agent/ask` 的 `window`；没有就不发 `window`（＝Tako 现在粘着的窗口）。请求体为 `{"text": ..., "files": [...], "from": <clientInfo.title 或 "ACP">}`，可选的 `"window"`，POST `/agent/ask`。

## 并发：只有一双手、一只章鱼

- **一个 session 同时只跑一件事。** 同一 session 上第二件 `session/prompt` 没等第一件结束就来 → JSON-RPC error -32000（`reason`：「这件事还没做完，等它结束再说话」）。
- **整个壳只有一条车道，先来先做。** 两件同时来（两个 session，或编辑器重连后新旧两条），第二件排队：先发一条 `tool_call`（`toolCallId="<sessionId>:queue"`、`title="同一双手：前面那件事还在做，这件排在后面"`、`status="pending"`），轮到时再发一次同样的 id、`status` 变 `"completed"`、`title` 改成 `"轮到这件了"`，然后才开始 POST `/agent/ask`。
- 理由：点、填、按都是同一只章鱼的一双手，键盘焦点和选区只有一份；Tako 自己在面板里也有队列，壳不绕过它另开并行。
- **排队中的一件被 `session/cancel`** → 立刻回 `stopReason "cancelled"`，不碰 Tako。

## cancel 要真的能打断

- 正在等 `/agent/job` 的轮询：cancel 必须让它**立刻**醒过来，不许多睡一拍。
- **`session/cancel` 只丢一个信号，主线程照旧读下一帧**（停一件事可能要等往返，不能把读帧卡住）。这一轮的工作线程收到信号就醒，先 `POST /agent/stop {"id": ...}`（超时 20 秒），拿到回帧就按 `"cancelled"` 结束这一轮，不再等 Tako 真的停稳。
- 取消正好落在等 `/agent/ask` 的时候：这件事**已经交出去了**，一样要停掉再结束，不能放着它自己跑。
- cancel 是通知，没有回帧。给不存在的 session 发 cancel：静默忽略。

## 审批权在面板

**批准权只有一处（这条是底线）：** 客户端对 `session/request_permission` 的答复**不能**批准任何东西——`agent.json` 的令牌开不了 `/decide`，Tako 的审批卡只有主人在面板里点才算。代码里永远不许出现 `/decide`。

- 客户端答 `"panel"`：什么都不做，只保证那件事继续等（轮询继续，卡片不重复问）。
- 客户端答 `"stop"`：当成 cancel，这一轮按 `"cancelled"` 结束。
- 客户端答别的（`outcome: "cancelled"`、认不出的 optionId、一个 error 帧）：当成没做决定，同样继续等——这一层没有任何答复能批准，也没有任何答复能替主人撤回。
- 客户端**不答**：照常轮询，不阻塞、不超时炸掉。

Tako 永远不替主人发消息。

## 传输与日志

- stdio，**一行一帧** JSON-RPC 2.0（UTF-8，不带 `Content-Length` 头）：编辑器一帧一帧地发，壳也一帧一帧地读，方便用管道手动验。
- **stdout 只出协议帧**；所有日志、提示、错误说明走 stderr。客户端把 stdout 当协议解析，混一行人类语言就整帧失败。
- 收到 EOF（stdin 关掉）＝编辑器走了：把这个壳启动的、还在跑的 job 用 `/agent/stop` 尽力停掉（每件最多等 5 秒），然后 exit 0。
- 协议级错误回 JSON-RPC error：未知方法 -32601、坏帧 -32700、缺参数 -32602；字段类型不对（该是对象的地方给了列表）按缺省处理或回 -32602，实在兜不住的意外回一帧 -32603，**进程不退出**——一条畸形帧不能把整壳带走。
- Tako 没开着（读门/调用抛 `SystemExit`）当作这一轮的失败：发一条 `agent_message_chunk` 说清（`"Tako 没在运行，或者还是不认 agent 的旧版本：先打开 Tako。"` 这类原话），`stopReason` 用 `"refusal"`，**不许**把进程搞崩。

## 手动试两帧

在仓库根目录，先把 Tako 开着，然后：

```sh
printf '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"clientInfo":{"title":"Zed"}}}\n' \
  | python3 -B Sources/brain/tako_cli.py acp
```

应该回一帧 `initialize`：`protocolVersion` 是整数 1，带 `agentCapabilities`、`authMethods: []` 和 `agentInfo`。再试一次开会话：

```sh
printf '{"jsonrpc":"2.0","id":2,"method":"session/new","params":{"cwd":"/tmp"}}\n' \
  | python3 -B Sources/brain/tako_cli.py acp
```

应该回一帧 `session/new`，里面是 `{sessionId}`。

## 还没做（边界）

这份文档写第一步（薄壳）和第二步（手操作进度）已经有的能力：

- 手操作进度（找窗口、画圈、提层、等前台，以及失败原因）已经按上一节的 `tool_call` / `tool_call_update` 序列报给编辑器；今天主路径从 `steps` 的「动作：窗口名」条目字符串解析，`hands` 数组是以后大脑侧给更细结构化数据时的加分项。
- 把内部办公智能体写死的 ACP 适配器泛化成可配置任意 ACP agent，是第三步的事；目前都还没做。
- 现阶段 `mcpCapabilities` 全关，图片、音频递不进 Tako，只能递文件路径。

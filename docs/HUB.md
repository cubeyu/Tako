# 中枢：一个窗口，几个当班的 agent

> 状态：提案，未实现。落地后 `ARCHITECTURE.md` 的布局表加一行，这份文件从「提案」改成「说明」。

Tako 现在是「一个大脑 + 一双手」：`brain.json` 里那一个 agent 算，Tako 的手在窗口里做。这份文件说的是下一步——**同一个窗口里可以有几个 agent 轮流当班，并且它们和 Tako 能互相调用**。

先说清一句容易被误解的地方，后面所有设计都从这一句长出来。

## 一、ACP 不是对称的

「它可以命令那些工具，那些工具也可以命令它」听起来像一条连接上互发指令。ACP 不是这样：它把两端钉死成两个角色。

- **Client（宿主）**：编辑器、工作台，起一个 agent 子进程，发 `session/prompt`，收 `session/update` 流，回答 agent 反过来要的东西（权限、读写文件、终端）。
- **Agent**：被驱动的那个编码智能体，干活、报进度、在要动手之前问一句。

也就是说，「agent 命令 Tako」不可能是 agent 在自己的连接上反过来发 prompt。**要双向，就得让 Tako 两个角色都实现**：一个连接里当 client（现在这样），另一个连接里当 agent（还没有）。这是 P1 的全部内容。

补一句边界：ACP 里也没有 agent 之间对等互调，规范只定义了父子会话（子 agent）。所以「让 Claude 直接指挥 Qoder」在协议层没有现成的路，也不该有——中间隔着 Tako 才有守卫。见第九节。

## 二、已经有的三条边

这三条边都在仓库里跑着，不是设想：

| 边 | 方向 | 现状 | 位置 |
|---|---|---|---|
| Tako 当宿主驱动 agent | Tako → agent | 已实现。Claude Code（走 `claude-agent-acp` 适配器）、豆包工作、Qoder、千问办公；智能体自带工具全部关掉，只留网页搜索 | `office.py:700` `AcpRuntime`、`command()` `office.py:204-230`、`KEPT` `office.py:61` |
| Tako 把工具递给 agent | agent → Tako（工具面） | 已实现。每段会话一个 `tako_mcp.py` 子进程，经回环 Unix socket + 会话令牌回大脑 | `office.py:785-801`、`_serve_tools` `office.py:1059-1076` |
| 外部 MCP 客户端调 Tako | 外部 → Tako（工具面） | 已实现。`tako mcp` 五个工具（ask/job/stop/windows/history），轮询取结局 | `tako_mcp_server.py`、`agents.py:30-113`、`docs/MCP.md` |

所以「那些工具能不能命令它」今天的答案是：**能，但是工具级的**。外面把 Tako 当五个工具用，只能起一件、2 秒问一次进度（`tako_mcp_server.py:105-112`），没有流式、没有取消之外的会话控制、一次连接装不下多段对话。能用，但不像一个 agent。

## 三、缺的两块

| 缺 | 现状 | 位置 | 性质 |
|---|---|---|---|
| **多个 peer 并存** | `brain.json` 只有一个 `kind`；`brain_runtime()` 只造一个 runtime；`Companion` 只有一个 `self.runtime`；进程缓存键只有（提示词，有无工具） | `brain.py:20,30-44`；`office.py:1086-1093`、`704`、`746-755`；`tako_server.py:88`；`turns.py:319-326` | 硬编码单例。路径也是：`SESSIONS`/`SOCKET`/`RUNNING` 固定一份（`office.py:34,384-385`） |
| **Tako 当 ACP agent** | 没有。只有 MCP 那条工具通道 | — | 未做 |

顺带一个必须改掉的旧假设：`AcpRuntime.lost()` 会把整个 runtime 标成 `closed, failure = True`（`office.py:999-1008`）。多 peer 之后这句话会变成「Qoder 崩了，面板上 Claude 也说不出话」。

## 四、四个词

设计只用四个词，别的都从这里推：

- **peer（同伴）**：一份能讲 ACP 的 agent 配置 = 现在 `AGENTS` 表里的一条（id、启动命令、登录态、默认模型、保留哪些工具）。以前它是「大脑」，现在它是「大脑之一」。
- **当班**：`conversation_key → peer`。一个窗口、一个微信聊天、桌面，各自记着这段对话由谁当班。默认来自 `default_peer`。
- **转交（relay）**：A 当班时这件事要 B 做，就落进 B 所在的那段对话，答案回到 A 的 job。这是「互相命令」在 Tako 里的样子。
- **台账**：`records.py` 的那份记录，每条头上多一个 `peer` 字段。仍然只有一份 store。

## 五、目标形状

```
                 真实应用的那个窗口（Tako 贴着它）
                              │
        ┌─────────────────────┴──────────────────────┐
        │  面板  这段对话当班：Claude Code ▾  别处：3  │
        └─────────────────────┬──────────────────────┘
                              ▼
        ┌────────────────────────────────────────────┐
        │  中枢                                       │
        │  当班表：conversation_key → peer             │
        │  台账：一份记录，每条带 peer                  │
        │  守卫：只填不发 / 卡片只给主人 / 工具只有 Tako │
        └──┬──────────┬───────────┬──────────┬───────┘
     ACP client  ACP client   ACP agent   MCP server
           │          │            │            │
       Claude      Qoder        Zed/AionUi    Cursor/Trae
       Code       千问办公      Cherry/…      Claude Desktop
           │          │            │            │
      └────┴──────────┴────────────┴────────────┘
        各自进程、各自登录、各自额度；工具只有 Tako 的
```

左边两条是「Tako 用它们」，第三条是「它们用 Tako」，第四条是「外面的客户端用 Tako 的手」。四条边共用同一份当班表、台账和守卫。

## 六、六条边界（为什么多几个 peer 不会把 Tako 拆掉）

每一条都对着 `AGENTS.md` 里的规矩说，不是事后补的理由：

1. **路由不交给模型。** 当班是对话的一个字段，主人在哪段对话里换了人才换。没有调度模型决定「这件事该给谁」。这本来就是现状：`_brain_for` 只看 `conversation_key`（`turns.py:319-326`），一个模型判断都没有，只是把返回值从「那条线程」变成「(peer, 那条线程)」。
2. **工具只有 Tako 的。** 每个 peer 启动时自带工具照旧全关（`office.py:61,204-230`），能用的只有 Tako 递过去的那份。**所以第 N 个 peer 不会带来第 N 套权限模型**——这正好是别人做聚合最疼的地方（每家的 manual/auto/yolo 语义不同），Tako 的结构天然绕开了。多 peer 安全的前提就是这一条，它已经在。
3. **审批只有主人能点。** 正向：peer 的 `session/request_permission` 由 `permission()` 直裁，放行 Tako 自己的工具、其余拒绝（`office.py:989-997`），不惊动主人。反向同样成立：Tako 当 agent 时**绝不**向宿主发权限请求，凡要主人点的一律回「这件事要主人在 Tako 面板上点」——宿主替不了主人，这条防线不能因为换了方向就破口。
4. **一份记录，一个 store。** peer 只是 `<-- tako {...} -->` 里的一个字段，转交也只是同一份记录里的一行。不新开第二个库、第二份索引。
5. **一次只有一件。** `Ladder.next` 讲的是主人和这台 Mac 的关系，跟哪个模型在算无关。换当班不触发邀请、不占每天那一次。
6. **不新增第二个入口。** 加一个 peer 不是设置页里的一堆开关，是主人在这段对话里说一句「以后这里让 Qoder 来」，或者面板上点一次。沿用现在的做法：主人在场就一次说清。

## 七、分期

每一期都能单独发布、单独回退。P0 和 P1 之间没有依赖，可以并行，也可以只做其中一个。

### P0 多 peer 并存（客户端侧，不动协议）

| 改哪里 | 改什么 | 验收 |
|---|---|---|
| `brain.py:20,30-59` | `peers` 列表 + `default`；老的单个 `kind` 读成只有一项 | 旧的 `brain.json` 不改也能起来 |
| `office.py:704,746-755` | 进程缓存键加 peer；runtime 按 peer 缓存，一个 peer 一套进程组 | 两个 peer 同时活着，互不挤占 |
| `office.py:34,384-385,399-412` | `SESSIONS`/`SOCKET`/`RUNNING` 按 peer 分流；`end_agents` 的匹配条件带上 peer | 停一个 peer 不动另一个，Tako 崩了不会留下别人的进程 |
| `office.py:999-1008` | `closed`/`failure` 改成 per-peer | 一个 peer 掉线，面板只说那一个 |
| `tako_server.py:88`、`turns.py:319-326` | 单个 runtime → 注册表；`_brain_for` 返回 `(peer, brain)` | 两个窗口两个 peer 同时各跑一轮 |
| `side.html`、`/state` 快照 | 快照多一个 `peer`；对话标题旁一个徽标，点开换人，下一句生效 | 主人一眼看出这段由谁当班 |

风险：`problem()` 现在决定整个大脑能不能起来（`office.py:248`）。多 peer 之后一个 peer 登录失效只该让那一个不可用，不该让整机起不来——这条要在 P0 一起改，否则「多 peer」会变成「更脆」。

### P1 `tako acp`：Tako 当 agent（用户说的「它们也能命令它」的正解）

新增 `Sources/brain/tako_acp.py`：stdio、一行一帧的 JSON-RPC，只用标准库，风格照 `tako_mcp_server.py`（stdout 只走协议帧，日志一律 stderr）。`tako_cli.py` 加一个 `acp` 子命令。

| ACP 方法 | 落到哪里 |
|---|---|
| `initialize` | 回 `agentCapabilities`；`clientCapabilities` 里没有 `fs`/`terminal` 就不使用（Tako 的手在自己这儿，不需要宿主借） |
| `session/new` | 一段对话一个会话；`cwd` 记下，窗口目标仍由 Tako 自己认 |
| `session/prompt` | 走 `agents.agent_ask` 同一条 Job（`agents.py:30-66`），主人原话之外的话只能当材料 |
| `session/update` | 推 `agent_message_chunk`、`tool_call`（Tako 的 window/look/point/fill），进度本来就是现成的 `job.steps`（`agents.py:97`） |
| `session/cancel` | `agents.agent_stop`（`agents.py:109-113`） |
| `session/request_permission` | 不发。要主人点的回一句话，等面板 |

验收：`printf` 两帧就能握手，像 `docs/MCP.md` 里那样；然后在 Zed / AionUi / Cherry Studio 里把 Tako 当 agent 挂上，一轮的步骤是实时流出来的，不是 2 秒一跳。

值得单独说一句：如果 Tako 自己的大脑也是 ACP agent（Claude Code 走适配器），P1 之后就成了 Zed → Tako → Claude Code，两层 ACP 套在一起。这不奇怪，因为 Tako 在中间本来就干着中枢的活：拦话、认窗口、守审批。Tako 是那种「可以被别人当工具、同时自己也在用工具」的中间层，P1 是把这个身份在协议上说清楚。

### P2 转交（A 的事交给 B）

不加协议。`/agent/ask` 多一个可选的 `to`（peer id），只有主人的原话或主人托付能发起——别的 agent 转来的一律当作「替主人交来的事」（`agents.py` 现有语义），不能在转交里再指定转交，避免套娃。B 那边是普通的 Job，答案回 A 的 job，记录里一行 `〔转交 Qoder〕`。

验收：在 Claude 当班的窗口说「让 Qoder 看看这段」，Qoder 的回答回到同一段对话，面板上看得出是谁转的、谁做的。

### 不做

- **A2A。** 它解决的是跨机器、跨厂商的发现与委派，代价是第二套身份、第二个网络面、第二个 store。Tako 的 peer 都在同一台机器、同一份记录、同一套守卫下，转交一个函数就够。等真出现「两台机器上的 Tako 互相派活」再谈。
- **agent 直连。** A 直接指挥 B 等于绕开 Tako 的手和守卫，那正是这个设计要防的。
- **多栏聊天界面。** 见下一节。

## 八、和先例差在哪

「一个窗口挂多个 ACP agent」已经有产品做到了：Zed 的 agent panel、AionUi（ACP client + Team MCP + 异步邮箱）、Cherry Studio 的 Agent Services（Beta）、Acpira。它们的做法是把每个 CLI 当独立子进程，各自认证、各自计费，中枢是那个 Client。

Tako 的窗口不一样：**它们的窗口是自己的窗口，Tako 的窗口是真实应用的那个窗口。** 所以这里不是「并排开几个聊天」，是「这个窗口今天由谁当班」——多 agent 的价值不在同时看得见，而在各管一摊：看得懂前端的派谁、要写文案的派谁，落点还是那一个真实的窗口。

第二个差别：它们的 agent 互调都落在自建的 mailbox / Team MCP / CLI 自动化上，因为没有协议可用；Tako 有天然的转交点（Job + 记录 + 当班表），不用造第三套东西。

第三个差别是前一节第 2 条：权限模型。别人要把 N 家的审批语义映射到一张卡上；Tako 一开始就把 N 家削成只有 Tako 的工具。

## 九、协议现状（2026-12）

- ACP：**v1 稳定，v2 仍是 Draft**（2026-07 公告）。现在代码里 `initialize` 固定 `protocolVersion: 1`（`office.py:583`），先别动；多 peer 之后版本要按 peer 记，实验室里的 v2 不要混进默认路径。
- 原生讲 ACP 的：Gemini CLI、Qwen Code、Goose、OpenCode、GitHub Copilot CLI、Qoder CLI（`qodercli --acp`）、TraeCode CLI、Kimi Code、腾讯 CodeBuddy CLI。**靠适配器**的：Claude Code（`claude-agent-acp`）、Codex（`codex-acp`）、Amp、Crush。
- 豆包工作 / 千问办公：公开文档查不到 ACP 入口，但 Tako 已经在用它们自带的那份 agent 讲 ACP（`office.py:215-230`）——私有入口，随版本变，这也是「每多一个 peer 就多一份脆弱」的具体例子。
- A2A v1.0、AG-UI 1.0 各管一段：ACP 宿主↔agent，A2A agent↔agent，AG-UI agent↔界面。ACP 的客户端目录里把 A2A 桥接、AG-UI 桥接单列成 connector，反过来说明 ACP 不承担这两段。

## 十、待定

- **中途换当班，旧会话留不留？** 留下要占内存（每 peer 一套常驻会话），不留下一句就断上下文。倾向：跟常驻线程的空闲释放一起管，不另立规则。
- **转交之后，这件事算谁做的？** 记录里其实有两个作者。倾向：发起者一行、执行者一行，同一件事共用一个 id。
- **面板上 peer 叫什么？** `AGENTS.md` 说文案不出现产品名，但「挑哪个账号」是例外。当班显示应用名，属于这个例外。

## 十一、出处

- 代码：`Sources/brain/office.py`（`AcpRuntime` 700、`command` 204、`_session` 785、`permission` 989、`_serve_tools` 1059、`brain_runtime` 1086）、`brain.py:20-44`、`tako_server.py:88`、`turns.py:319-326`、`agents.py:18-113`、`tako_mcp_server.py`、`docs/MCP.md`
- 规矩：`AGENTS.md`（一次一件、路由、审批、一份记录、工具只有 Tako 的）
- 外部：`agentclientprotocol.com`（v1 / v2 draft、subagents 只父子）、官方 Registry、AionUi / Cherry Studio / Zed 的 ACP 文档、A2A 规范
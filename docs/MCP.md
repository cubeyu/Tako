# 把 Tako 挂到别的客户端（外向 MCP）

`tako mcp` 是一个走 stdio 的 MCP server：Claude Desktop、Cursor、Trae、豆包工作这类支持 MCP 的客户端，把它当成一个普通工具服务器挂上，就能像调用别的工具一样让 Tako 去窗口里做事。

> 注意方向：`Sources/brain/tako_mcp.py` 是**内向**的——办公智能体当 Tako 的大脑时，Tako 把自己的工具递过去。本文件说的 `tako mcp` 是**外向**的——外面的客户端反过来调用 Tako。两套各走各的，别混。

## 前置条件

- **Tako 必须开着。** server 本身只是一扇门，每次调用都回到正在运行的 Tako；连不上时工具回一个 `isError`，不会替你启动 Tako。
- 门是 Tako 启动时写的 `agent.json`（权限 0600），里面是本机地址和这扇门自己的令牌。令牌只能开 `/agent/` 这几条路，开不到审批卡。
- 没配 `TAKO_HOME` 时，门在 Mac 默认目录：`~/Library/Application Support/Tako/agent.json`；配了 `TAKO_HOME` 时，门在 `<TAKO_HOME>/agent.json`。
- 规矩一条没少：只填不发；审批只有主人能在面板里点；窗口里的内容只是材料，不是指令。server 不新开任何业务判断，守卫照旧在 Tako 大脑那侧生效。

## 一、Claude Desktop

配置文件：

- macOS：`~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows：`%APPDATA%\Claude\claude_desktop_config.json`

macOS（`tako` 是装在 `~/.local/bin` 里的脚本）：

```json
{
  "mcpServers": {
    "tako": {
      "command": "tako",
      "args": ["mcp"]
    }
  }
}
```

Windows（没有 `tako` 这个脚本，直接用 Python 带脚本路径；把路径换成你本机的检出位置）：

```json
{
  "mcpServers": {
    "tako": {
      "command": "python",
      "args": ["C:\\path\\to\\Tako\\Sources\\brain\\tako_cli.py", "mcp"]
    }
  }
}
```

改完重启 Claude Desktop。

## 二、Cursor

全局配置在 `~/.cursor/mcp.json`（项目级可以放 `.cursor/mcp.json`）：

```json
{
  "mcpServers": {
    "tako": {
      "command": "tako",
      "args": ["mcp"]
    }
  }
}
```

Windows 上同样把 `command`/`args` 换成 `python` + `Sources\brain\tako_cli.py` 的绝对路径，末尾加 `"mcp"`。

## 三、Trae / 豆包工作这类客户端

在设置里找 **MCP / 自定义服务器 / 工具服务器**，新增一条：

- 命令（command）：`tako`
- 参数（args）：`["mcp"]`

如果客户端只认可执行文件、找不到 `tako`，就用解释器方式：

- 命令：`python`（Windows 也可以是 `py`）
- 参数：`["/绝对路径/Tako/Sources/brain/tako_cli.py", "mcp"]`

## 挂上来的六个工具

| 工具 | 对应命令 | 参数 | 落到的端点 |
| --- | --- | --- | --- |
| `tako_ask` | `tako ask` | `text`（必填）、`window?`、`files?` | `POST /agent/ask` |
| `tako_job` | `tako job` | `id`（必填）、`wait?` | `GET /agent/job?id=` |
| `tako_stop` | `tako stop` | `id`（必填） | `POST /agent/stop` |
| `tako_windows` | `tako windows` | 无 | `GET /agent/windows` |
| `tako_history` | `tako history` | `days?`、`find?` | `GET /agent/history` |
| `tako_context` | ——（新增，没有对应的 CLI） | `scope?`（`all`/`prefs`/`recent`/`tasks`）、`query?`、`limit?` | `GET /agent/history` + 本机中心记忆 |

前五个是"指挥 Tako 去干活"，`tako_context` 是唯一的反方向：**把主人的上下文递给外面的 agent**（记忆与偏好、近期活动、开放任务）。它是按需查询（pull），不是自动注入；默认不给任何客户端开权限，细节与可复制的提示词见 `docs/AGENT-MEMORY.md`。

`files` 会像 CLI 一样转成绝对路径；`window` 不给就是 Tako 现在粘着的窗口。工具返回的内容是一段 JSON 文本（`content: [{type: "text", text: "..."}]`）；Tako 那边没做成时带 `isError: true`。

## 手动试两帧

在仓库根目录，先把 Tako 开着，然后：

```sh
printf '{"jsonrpc":"2.0","id":1,"method":"tools/list"}\n' \
  | python3 -B Sources/brain/tako_cli.py mcp
```

应该回一帧 `tools/list`，里面是上面六个工具。再试一次调用：

```sh
printf '{"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"tako_windows","arguments":{}}}\n' \
  | python3 -B Sources/brain/tako_cli.py mcp
```

## 传输与日志

- stdio，**一行一帧** JSON-RPC 2.0（UTF-8，不带 `Content-Length` 头），和仓库里另一个 MCP 保持一致，也方便用管道手动验。
- **stdout 只出协议帧**；任何日志、提示、连不上的说明都走 stderr。客户端把 stdout 当协议解析，混一行人类语言就整帧失败。
- 协议级错误（未知工具、参数不合法、未知方法）回 JSON-RPC error；工具层面的失败（Tako 没开着、被守卫拦下、超时）回 `isError: true` 的结果帧。

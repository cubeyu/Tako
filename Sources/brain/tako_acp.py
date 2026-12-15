"""Tako as an ACP agent（服务端）：Zed 这类讲 Agent Client Protocol 的编辑器把 Tako 当成一个 agent 挂上，
用户在编辑器里说一句，Tako 就在某个应用的窗口里用手做那件事，进度和结果回到编辑器。

这是薄壳：不重写托盘常驻架构，不自己碰窗口、不自己调模型。每件事都翻译成对本机正在跑的 Tako 的
私有 HTTP 调用（`/agent/ask`、`/agent/job`、`/agent/stop`），地址和令牌从 `agent.json` 读，
一律走 `tako_cli.door()` / `tako_cli.call()`——和 `tako ask`、`tako mcp` 同一扇门、同一套守卫。

传输：stdio，一行一帧 JSON-RPC 2.0，UTF-8，不带 `Content-Length` 头。stdout 只出协议帧，
所有日志、提示、错误说明走 stderr。只许标准库，python3.8 起。

"说"这一层（answer、steps、卡片）和"手"这一层（找窗口、画圈、提层、等前台）都翻成
`session/update` 里的 `tool_call`：一个动作先一条 `tool_call`（pending / in_progress），
做完或做砸再一条 `tool_call_update` 把状态落到 completed / failed；failed 带上可读原因。

审批权只有一处：客户端对 `session/request_permission` 的答复不能批准任何动作，
令牌开不了审批接口，Tako 的审批卡只有主人在面板里点才算。这个壳里不会出现审批接口的调用，
ACP 这条通道只报告手在做什么，不裁决任何动作能不能做。
"""
from __future__ import annotations

import contextlib
import json
import secrets
import sys
import threading
import urllib.parse
from pathlib import Path

import tako_cli  # 共享的那扇门（agent.json）、Bearer 头和 /agent/* 往返

# 轮询节奏：一拍一秒。cancel 用 Event 唤醒，不许睡满一拍。
POLL_SECONDS = 1.0
# cancel 停一件事给 Tako 的时限；EOF 清理时每件最多等 5 秒。
STOP_TIMEOUT = 20
EOF_STOP_TIMEOUT = 5
# resource 块带进正文的材料最多这么多字，超出截断并注明。
MAX_RESOURCE_TEXT = 20000

WRITE_LOCK = threading.Lock()

# 一个 session 一条车道：点、填、按都是同一只章鱼的一双手，键盘焦点和选区只有一份，
# 壳不绕过 Tako 自己的队列另开并行。
LANE = threading.Lock()

# 手动作词汇表：action →（面板上的动作名，ACP kind）。和 hands.py / hands.rs 的原生命令对齐：
# resolve 找窗口、look 看窗口、point 画圈、bringForward 提层、isBack/等前台、step 操作、fill 填字。
HAND_ACTIONS = {
    "resolve": ("找窗口", "other"),
    "look": ("看窗口", "other"),
    "point": ("在窗口上画圈", "other"),
    "bring_forward": ("把窗口提到最上层", "other"),
    "wait_front": ("等窗口到前台", "wait"),
    "operate": ("操作窗口", "other"),
    "fill": ("在窗口里填字", "other"),
}
HAND_STATUSES = ("pending", "in_progress", "completed", "failed")

# 失败原因分类：只给编辑器一个固定的 kind 做展示，原因本身原样带给人看。
def _hand_failure_kind(reason: str) -> str:
    text = str(reason or "")
    if any(word in text for word in ("没有回应", "超时", "没等到", "等不到", "timeout", "noAnswer")):
        return "timeout"
    if any(word in text for word in ("没找到", "找不到", "认不出", "没认出来", "不在这个窗口", "这段字不在")):
        return "not_found"
    if any(word in text for word in ("拒绝", "底线", "密码", "支付", "不填", "不让")):
        return "refused"
    if any(word in text for word in ("窗口没了", "窗口已关", "gone", "没了")):
        return "gone"
    return "other"

# steps 里的中文动作名（STEP_NAMES）→ ACP 手动作。今天的 job 帧只有 steps 字符串，
# 动作和对象按「动作：窗口名」拆开；认不出的动作标题就用原句，不乱贴窗口名。
STEP_ACTIONS = {
    "看了开着哪些窗口": "look",
    "看了窗口": "look",
    "看了文件的版面": "look",
    "在窗口上标了一下": "point",
    "操作窗口": "operate",
    "在应用里操作": "operate",
    "填入输入框": "fill",
}

# 否定语义：steps 条目或 trouble/error 里带这些词，这一步按 failed 收，原句当可读原因。
NEGATIVE_WORDS = (
    "没做成", "失败", "超时", "没有回应", "找不到", "没找到", "认不出", "没认出来",
    "不在这个窗口", "这段字不在", "没标", "没等到", "等不到", "拒绝", "底线", "窗口没了",
)


def _failure_reason(text) -> str:
    t = str(text or "").strip()
    if t and any(word in t for word in NEGATIVE_WORDS):
        return t
    return ""


def _parse_step(text) -> tuple:
    """把 steps 条目拆成 (action, title, window)；认不出动作时 action 为 None、标题用原句。"""
    s = str(text or "").strip()
    head, sep, obj = s.partition("：")
    action = STEP_ACTIONS.get(head.strip())
    if action is None:
        return None, s, ""
    label, _kind = HAND_ACTIONS[action]
    window = obj.strip()
    title = f"{label}：{window}" if sep and window else s
    return action, title, window


def _version() -> str:
    try:
        return (Path(__file__).resolve().parents[2] / "VERSION").read_text(encoding="utf-8").strip()
    except OSError:
        return "1"


class _Session:
    """一条编辑器会话：记着 cwd、这一轮在排队还是在跑、要重放给 session/load 的更新。"""

    def __init__(self, cwd: str):
        self.cwd = cwd or ""
        self.busy = False
        self.cancel = threading.Event()
        self.phase = "idle"  # idle / queued / running / done
        self.job_id = None
        self.history: list = []  # 之前这几轮发出的 update，session/load 时按序重放
        self.hand_seen: dict = {}  # hand 动作 id → 上次报出去的状态，用来算状态流转
        self.worker = None


SESSIONS: dict = {}
SESSIONS_LOCK = threading.Lock()
# 待回的权限请求：帧 id → sessionId。客户端答复只在这张表里查得到。
PERMISSIONS: dict = {}
PERMISSIONS_LOCK = threading.Lock()
_next_perm = 0

# 客户端标题没有就叫 ACP，截 40 字，面板上就显示「〔Zed 转来〕…」。
_client_title = "ACP"


def _send(message: dict) -> None:
    with WRITE_LOCK:
        sys.stdout.write(json.dumps({"jsonrpc": "2.0", **message}, ensure_ascii=False) + "\n")
        sys.stdout.flush()


def _reply(ident, result: dict) -> None:
    _send({"id": ident, "result": result})


def _error(ident, error_code: int, message: str, **data) -> None:
    detail = {"code": error_code, "message": message}
    if data:
        detail["data"] = data
    frame = {"error": detail}
    if ident is not None:
        frame["id"] = ident
    _send(frame)


def _forward(path: str, body=None, timeout: int = 20) -> dict:
    """走现有 CLI 门的一次往返。门没开或 Tako 死了，回来的是失败 dict，不能把 stdio 会话搞崩。"""
    try:
        state = tako_cli.call(path, body, timeout=timeout)
    except SystemExit:
        # door()/call() 在门缺失或服务死掉时退出，话已经写到 stderr；这里要当成这一轮失败。
        return {"ok": False, "error": "Tako 没在运行，或者还是不认 agent 的旧版本：先打开 Tako。"}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"ok": False, "error": "Tako 那边没有回应。"}
    return state if isinstance(state, dict) else {"ok": False, "error": "Tako 回了无法解析的内容。"}


def _update(session_id: str, update: dict) -> None:
    _send({"method": "session/update", "params": {"sessionId": session_id, "update": update}})


def _tool_call(session: _Session, call_id: str, title: str, status: str, message: str = "") -> None:
    update = {"sessionUpdate": "tool_call", "toolCallId": call_id, "title": title,
              "kind": "other", "status": status}
    if status == "failed":
        reason = message or title
        update["message"] = reason
        update["_meta"] = {"failureKind": _hand_failure_kind(reason)}
    _update(session.sid, update)
    session.history.append(update)


def _settle(session: _Session, call_id: str, status: str, message: str = "") -> None:
    settle = {"sessionUpdate": "tool_call_update", "toolCallId": call_id, "status": status}
    if status == "failed":
        reason = message or "这一步没做成"
        settle["message"] = reason
        settle["_meta"] = {"failureKind": _hand_failure_kind(reason)}
    _update(session.sid, settle)
    session.history.append(settle)


def _step_call(session: _Session, index: int, text: str) -> None:
    """一条 steps 条目出一对事件：tool_call 开场，tool_call_update 落终态。

    今天的 job 帧没有 hands 数组，动作和窗口名从「动作：对象」字符串里拆；
    条目带否定语义就落 failed，原句当可读原因。
    """
    _action, title, _window = _parse_step(text)
    reason = _failure_reason(text)
    status = "failed" if reason else "completed"
    call_id = f"{session.sid}:step-{index}"
    _tool_call(session, call_id, title, status, reason)
    _settle(session, call_id, status, reason)


def _hand_call(session: _Session, record: dict, index: int) -> None:
    """把一条手动作记录翻成 ACP 事件（未来更细的 hands 数组通道，今天没有也不影响主路径）。

    record: {"id"?, "action", "window"?, "status"?, "reason"?, "note"?}
    状态不在四个固定值里按 pending 收；failed 没写原因给一句兜底话。
    """
    action = str(record.get("action") or "operate")
    window = str(record.get("window") or "").strip() or "那个窗口"
    note = str(record.get("note") or "").strip()
    status = str(record.get("status") or "pending")
    if status not in HAND_STATUSES:
        status = "pending"
    reason = str(record.get("reason") or "").strip()
    if status == "failed" and not reason:
        reason = "这一步没做成"

    record_id = str(record.get("id") or "").strip() or str(index)
    call_id = f"{session.sid}:hand-{record_id}"
    label, kind = HAND_ACTIONS.get(action, ("动手", "other"))
    title = f"{label}：{window}"
    if note:
        title += f"（{note}）"

    seen = session.hand_seen.get(call_id)
    if seen is None:
        _tool_call(session, call_id, title, status, reason if status == "failed" else "")
    if seen != status and status in ("completed", "failed"):
        _settle(session, call_id, status, reason)

    session.hand_seen[call_id] = status


def _chunk(session: _Session, text: str) -> None:
    update = {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}
    _update(session.sid, update)
    session.history.append(update)


def _request_permission(session: _Session, index: int, card_text: str) -> None:
    global _next_perm
    _next_perm += 1
    perm_id = _next_perm
    with PERMISSIONS_LOCK:
        PERMISSIONS[perm_id] = session.sid
    tool_call = {"toolCallId": f"{session.sid}:card-{index}", "title": card_text,
                  "kind": "other", "status": "pending"}
    options = [
        {"optionId": "panel", "name": "去 Tako 面板里点", "kind": "allow_once"},
        {"optionId": "stop", "name": "这件事停下", "kind": "reject_once"},
    ]
    _send({"id": perm_id, "method": "session/request_permission", "params": {
        "sessionId": session.sid, "toolCall": tool_call, "options": options}})


def _resolve_link(uri, cwd: str) -> str:
    """resource_link 的路径：file:// 前缀剥掉（含 %20 这类转义），相对路径按 session 的 cwd 补成绝对路径。"""
    uri = str(uri or "")
    if uri.startswith("file://"):
        uri = urllib.parse.unquote(urllib.parse.urlparse(uri).path)
    if not uri:  # 空 uri 不能当成 cwd 递过去：那会把编辑器目录当文件交给 Tako
        return ""
    path = Path(uri)
    if not path.is_absolute():
        base = Path(cwd) if cwd else Path.cwd()
        path = base / path
    return str(path.resolve())


def _compose(prompt, cwd: str):
    """把一串 ContentBlock 拼成正文和 files。图片/音频这条路递不进去，只在正文末尾说一句。"""
    parts, files, media = [], [], 0
    for block in prompt or []:
        if not isinstance(block, dict):
            continue
        kind = block.get("type")
        if kind == "text":
            text = str(block.get("text") or "")
            if text:
                parts.append(text)
        elif kind == "resource_link":
            path = _resolve_link(block.get("uri"), cwd)
            if path:  # 没路径的链接什么也没带，不递、也不多说一句
                files.append(path)
        elif kind == "resource":
            resource = block.get("resource")
            if not isinstance(resource, dict):  # 不是对象就当没带材料
                continue
            uri = str(resource.get("uri") or "")
            text = str(resource.get("text") or "")
            if len(text) > MAX_RESOURCE_TEXT:
                text = text[:MAX_RESOURCE_TEXT] + "（超出 20000 字，已截断）"
            parts.append(f"（下面这段来自 {uri}）\n{text}")
        elif kind in ("image", "audio"):
            media += 1
    if media:
        parts.append(f"（这一轮带了 {media} 张图片/音频，ACP 这条路还递不了，只能递文件路径。）")
    return "\n".join(parts).strip(), files


def _new_session(cwd: str) -> _Session:
    session = _Session(cwd)
    session.sid = secrets.token_urlsafe(12)
    with SESSIONS_LOCK:
        SESSIONS[session.sid] = session
    return session


def _stop(session: _Session, timeout: int = STOP_TIMEOUT) -> None:
    """停掉这一轮的 job。只在工作线程里叫：主线程要一直能读帧，不能被一次停等卡住。"""
    job_id = session.job_id
    if job_id:
        _forward("/agent/stop", {"id": job_id}, timeout=timeout)


def _poll(session: _Session) -> str:
    """轮询 /agent/job，把回来的东西翻成 update；终态或 cancel 醒过来就退。"""
    seen_steps = seen_cards = 0
    said = set()
    answered = False
    while True:
        state = _forward(f"/agent/job?id={urllib.parse.quote(session.job_id)}")
        if not state.get("ok"):
            _chunk(session, state.get("error") or "Tako 那边没有回应。")
            return "failed"

        # Tako 回来的东西形状不对（不是列表）时当作没有：一条畸形的状态不能让这一轮挂死。
        steps = state.get("steps")
        steps = steps if isinstance(steps, list) else []
        for i, step in enumerate(steps[seen_steps:], start=seen_steps):
            _step_call(session, i, str(step))
        seen_steps = len(steps)

        cards = state.get("cards")
        cards = cards if isinstance(cards, list) else []
        for i, card in enumerate(cards[seen_cards:], start=seen_cards):
            _request_permission(session, i, str(card))
        seen_cards = len(cards)

        # 手动作：找窗口 / 画圈 / 提层 / 等前台，按记录的状态流转报出去；形状不对的记录跳过。
        hands = state.get("hands")
        if isinstance(hands, list):
            for index, record in enumerate(hands):
                if isinstance(record, dict):
                    _hand_call(session, record, index)

        # trouble/note/error 每条只说一次；note 算 completed，其余算 failed，失败带可读原因。
        for key, status in (("trouble", "failed"), ("error", "failed"), ("note", "completed")):
            msg = state.get(key)
            if msg and msg not in said:
                said.add(msg)
                reason = str(msg) if status == "failed" else ""
                _tool_call(session, f"{session.sid}:note", str(msg), status, reason)

        answer = state.get("answer")
        if answer and not answered:
            answered = True
            _chunk(session, str(answer))

        current = state.get("state")
        if current in ("done", "stopped", "failed"):
            return current
        # cancel 在这里立刻醒，不许睡满一拍；停的动作也在这里做，主线程只管读帧。
        if session.cancel.wait(POLL_SECONDS):
            _stop(session)
            return "stopped"


def _run_prompt(ident, session: _Session, text: str, files: list, window) -> None:
    # 等车道：前面那件事做完才轮到这件。排队中的取消不碰 Tako，直接回 cancelled。
    queued = False
    while not LANE.acquire(blocking=False):
        if not queued:
            queued = True
            session.phase = "queued"
            _tool_call(session, f"{session.sid}:queue",
                       "同一双手：前面那件事还在做，这件排在后面", "pending")
        if session.cancel.wait(POLL_SECONDS):
            _reply(ident, {"stopReason": "cancelled"})
            session.busy = False
            session.phase = "done"
            return
    if queued:
        _tool_call(session, f"{session.sid}:queue", "轮到这件了", "completed")
    session.phase = "running"
    try:
        body = {"text": text, "files": files, "from": _client_title}
        if window:
            body["window"] = window
        asked = _forward("/agent/ask", body)
        if not asked.get("ok"):
            _chunk(session, asked.get("error") or "Tako 没在运行，或者还是不认 agent 的旧版本：先打开 Tako。")
            _reply(ident, {"stopReason": "refusal"})
            return
        session.job_id = str(asked.get("id") or "")
        # 交出去这一下也取消过（cancel 正好落在等 ask 的时候）：这件事已经交出去了，得停掉，不能放着它自己跑。
        if session.cancel.is_set():
            _stop(session)
            _reply(ident, {"stopReason": "cancelled"})
            return
        ended = _poll(session)
        reason = {"done": "end_turn", "stopped": "cancelled", "failed": "refusal"}.get(ended, "refusal")
        _reply(ident, {"stopReason": reason})
    except Exception as problem:
        # 意外不能让这一轮悬空：客户端在等一个 {stopReason}，等到天荒地老就是壳的错。
        print(f"tako acp: 这一轮出了意外：{problem!r}", file=sys.stderr, flush=True)
        with contextlib.suppress(Exception):
            _chunk(session, "这件事在 Tako 这边出了个意外，没有做完。")
            _reply(ident, {"stopReason": "refusal"})
    finally:
        LANE.release()
        session.busy = False
        session.phase = "done"
        with PERMISSIONS_LOCK:
            for perm, owner in list(PERMISSIONS.items()):
                if owner == session.sid:
                    del PERMISSIONS[perm]
        session.job_id = None
        session.hand_seen = {}


def _on_cancel(params: dict) -> None:
    """只丢一个信号。停的动作由这一轮的工作线程去做：主线程要一直能读下一帧。"""
    session_id = str((params or {}).get("sessionId") or "")
    with SESSIONS_LOCK:
        session = SESSIONS.get(session_id)
    if session is None:
        return  # 不认识的 session：静默忽略
    session.cancel.set()


def _on_permission_reply(ident, message: dict) -> None:
    with PERMISSIONS_LOCK:
        session_id = PERMISSIONS.get(ident)
    if session_id is None:
        return
    with SESSIONS_LOCK:
        session = SESSIONS.get(session_id)
    if session is None:
        return
    result = message.get("result")
    result = result if isinstance(result, dict) else {}
    outcome = result.get("outcome")
    outcome = outcome if isinstance(outcome, dict) else {}
    if outcome.get("optionId") == "stop":
        # 客户端选停：当成 cancel，这一轮按 cancelled 结束；真正的停仍由工作线程去做。
        session.cancel.set()
    # 选 panel：什么都不做，继续轮询；卡片已经记过，不会重复问。
    # 这里不会去调审批接口：批准只有主人在 Tako 面板里点才算。


def _on_new(ident, params: dict) -> None:
    cwd = params.get("cwd")
    if not isinstance(cwd, str):
        cwd = ""
    # mcpServers 一律忽略：Tako 有自己的工具，客户端的 MCP server 递不进 Tako 的线程。
    session = _new_session(cwd)
    _reply(ident, {"sessionId": session.sid})


def _on_load(ident, params: dict) -> None:
    session_id = str(params.get("sessionId") or "")
    with SESSIONS_LOCK:
        session = SESSIONS.get(session_id)
    if session is None:
        _error(ident, -32602, "Invalid params", code="unknown_session")
        return
    for update in session.history:
        _update(session_id, update)
    _reply(ident, {})


def _on_prompt(ident, params: dict) -> None:
    session_id = str(params.get("sessionId") or "")
    with SESSIONS_LOCK:
        session = SESSIONS.get(session_id)
    if session is None:
        _error(ident, -32602, "Invalid params", reason="不认识的 session", code="unknown_session")
        return
    if session.busy:
        _error(ident, -32000, "忙", reason="这件事还没做完，等它结束再说话")
        return
    prompt = params.get("prompt")
    if not isinstance(prompt, list):
        _error(ident, -32602, "Invalid params", reason="prompt 必须是内容块数组")
        return
    text, files = _compose(prompt, session.cwd)
    if not text and files:
        # 只递了文件没说话：和面板里拖进文件一样，先让它看看。
        text = "看看这些文件。"
    if not text:
        _error(ident, -32602, "Invalid params", reason="正文为空：带一句话或一个文件路径过来")
        return
    meta = params.get("_meta")
    meta = meta if isinstance(meta, dict) else {}
    tako_meta = meta.get("tako") or {}
    window = tako_meta.get("window")
    if not isinstance(window, str):
        window = None
    session.busy = True
    session.cancel.clear()
    session.worker = threading.Thread(
        target=_run_prompt, args=(ident, session, text, files, window), daemon=True)
    session.worker.start()


def _on_initialize(ident, params: dict) -> None:
    global _client_title
    client_info = params.get("clientInfo")
    client_info = client_info if isinstance(client_info, dict) else {}
    title = str(client_info.get("title") or "ACP")[:40] or "ACP"
    _client_title = title
    _reply(ident, {
        "protocolVersion": 1,
        "agentCapabilities": {
            "loadSession": True,
            "promptCapabilities": {"image": False, "audio": False, "embeddedContext": True},
            "mcpCapabilities": {"http": False, "sse": False},
        },
        "authMethods": [],
        "agentInfo": {"name": "tako", "title": "Tako", "version": _version()},
    })


def _shutdown() -> None:
    """stdin 关掉＝编辑器走了：把这个壳启动的、还在跑的 job 尽力停掉，再退。"""
    with SESSIONS_LOCK:
        sessions = list(SESSIONS.values())
    for session in sessions:
        session.cancel.set()
        if session.job_id:
            _forward("/agent/stop", {"id": session.job_id}, timeout=EOF_STOP_TIMEOUT)
    for session in sessions:
        if session.worker:
            session.worker.join(timeout=EOF_STOP_TIMEOUT)


def main() -> int:
    # 显式 readline：迭代器的预读在交互管道里会把后面几帧一起压住，编辑器是一帧一帧发的。
    while True:
        raw = sys.stdin.buffer.readline()
        if not raw:
            break
        raw = raw.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw.decode("utf-8"))
        except ValueError:
            _error(None, -32700, "Parse error")
            continue
        if not isinstance(message, dict):
            _error(None, -32600, "Invalid request")
            continue

        ident = message.get("id")
        # 一条形状不对的帧（字段是列表、是字符串）不能把整壳带走：挨个方法自己挡不住的地方，这里兜住回一帧错误。
        try:
            if "method" not in message:
                # 权限答复：没有方法，只有 id 和 result。
                if ident is not None:
                    _on_permission_reply(ident, message)
                continue

            method = message.get("method")
            params = message.get("params")
            if not isinstance(params, dict):
                params = {}

            if ident is None:
                # 通知：只有 session/cancel 要接，其余一律忽略。
                if method == "session/cancel":
                    _on_cancel(params)
                continue

            if message.get("jsonrpc") != "2.0" or not isinstance(method, str):
                _error(ident, -32600, "Invalid request")
                continue

            if method == "initialize":
                _on_initialize(ident, params)
            elif method == "authenticate":
                _reply(ident, {})
            elif method == "session/new":
                _on_new(ident, params)
            elif method == "session/load":
                _on_load(ident, params)
            elif method == "session/prompt":
                _on_prompt(ident, params)
            else:
                _error(ident, -32601, "Method not found")
        except Exception as problem:
            print(f"tako acp: 这一帧没能处理：{problem!r}", file=sys.stderr, flush=True)
            if ident is not None:
                with contextlib.suppress(Exception):
                    _error(ident, -32603, "Internal error")

    _shutdown()
    return 0


if __name__ == "__main__":
    sys.exit(main())

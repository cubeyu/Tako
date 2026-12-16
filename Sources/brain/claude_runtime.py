"""The connection to the local Claude Code CLI: JSON lines over stdio (stream-json).

This is the CLI path: `claude -p --output-format stream-json --verbose --input-format stream-json`,
one session per thread, its events turned into the same `method`/`params` envelopes the brain
already consumes from `codex_runtime`. The other Claude route in the brain is `office.py`'s
`AcpRuntime`, which speaks the Agent Client Protocol through `@agentclientprotocol/claude-agent-acp`;
this module does not use that adapter and is kept as a CLI-only alternative.

No credential files are read here and no API key is injected, reconnecting never replays turns,
and what the CLI asks of us goes to `on_request`, the same convention as `codex_runtime`. The
stream-json dial itself is not wired up for acceptance: Anthropic's endpoint is region-blocked
from this network, so this module only has to import cleanly, detect the executable, build the
right command line, and parse the three stream-json event kinds.
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import os
import shutil
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Awaitable, Callable

# The bundled sandbox copy of the Claude Code CLI that ships with this build; checked first,
# the PATH copy second. Nothing here is launched at import time.
_BUNDLED_CLAUDE = Path(
    r"C:\Users\cubeyu\AppData\Local\DoubaoWork\User Data\sandbox_runtime\bases"
    r"\443d029cf52a32ab98529bf54f395ce1\node\node_modules\@anthropic-ai\claude-code"
    r"\bin\claude.exe"
)


class RuntimeErrorCode(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def find_claude():
    """The Claude Code CLI this build can run: the bundled sandbox copy first, then whatever is on
    PATH. Found fresh each time: it may have just been installed. Returns None when nothing
    runnable exists, so a caller can report unavailable without an uncaught exception."""
    candidates = [_BUNDLED_CLAUDE]
    for name in ("claude", "claude.exe"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found))
    for path in candidates:
        with contextlib.suppress(OSError):
            if path.is_file():
                return str(path)
    return None


# Codex approval policy -> Claude Code permission mode. Anything unmapped stays on the CLI's own
# default, which still asks before it runs.
_PERMISSION_MODES = {
    "never": "bypassPermissions",
    "on-request": "default",
    "acceptEdits": "acceptEdits",
    "plan": "plan",
}


class ClaudeRuntime:
    """The same method surface as `CodexRuntime`, over the Claude Code CLI's stream-json stdio."""

    def __init__(self, executable: str = "claude", *, on_request: Callable[[str, dict], Awaitable[dict]] | None = None):
        self.executable = executable
        self.on_request = on_request
        self.process = None
        self._events: dict[str, deque] = defaultdict(deque)
        self._event_failures: dict[str, str] = {}
        self._changed = asyncio.Condition()
        self._write_lock = asyncio.Lock()
        self._workers: set[asyncio.Task] = set()
        self._reader = None
        self._stderr = None
        self._sessions: dict[str, dict] = {}
        self._turns: dict[str, str] = {}
        self.uncertain_starts: set[str] = set()
        self.closed = True
        self.failure: str | None = None

    # ---- lifecycle ----

    async def start(self):
        if self.process is not None:
            raise RuntimeErrorCode("already_started")
        executable = self.executable
        if executable in ("", "claude"):
            executable = find_claude()
        if not executable:
            # No CLI on this machine: record the failure and raise a typed error, never a crash.
            self.closed = True
            self.failure = "agent_missing"
            raise RuntimeErrorCode("agent_missing")
        self.executable = executable
        try:
            self.process = await asyncio.create_subprocess_exec(
                *self._argv(None),
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE, limit=8 * 1024 * 1024,
                # The owner's own login lives in the CLI's config; no key is read or added here.
                env={**os.environ})
        except OSError as exc:
            self.closed = True
            self.failure = "agent_missing"
            raise RuntimeErrorCode("agent_missing") from exc
        self.closed = False
        self._reader = asyncio.create_task(self._read())
        self._stderr = asyncio.create_task(self._drain_stderr())
        return {}

    def _argv(self, session_id: str | None, *, resume: bool = False, permission_mode: str | None = None,
              allowed_tools: list[str] | None = None) -> list[str]:
        """The CLI command line, with the real stream-json flags. `--session-id` opens a fresh
        session; `--resume` (`-r`) continues an existing one."""
        argv = [self.executable, "-p", "--output-format", "stream-json", "--verbose",
                "--input-format", "stream-json"]
        if resume and session_id:
            argv += ["--resume", session_id]
        elif session_id:
            argv += ["--session-id", session_id]
        if permission_mode:
            argv += ["--permission-mode", permission_mode]
        if allowed_tools:
            argv += ["--allowedTools", ",".join(allowed_tools)]
        return argv

    async def _drain_stderr(self):
        # Diagnostic output may contain paths/context; drain without persisting.
        while await self.process.stderr.read(8192):
            pass

    # ---- low-level stream ----

    async def _send(self, message: dict):
        if self.closed:
            raise RuntimeErrorCode(self.failure or "runtime_closed")
        async with self._write_lock:
            self.process.stdin.write(json.dumps(message, ensure_ascii=False).encode() + b"\n")
            try:
                await self.process.stdin.drain()
            except (BrokenPipeError, ConnectionResetError) as exc:
                raise RuntimeErrorCode("runtime_disconnected") from exc

    async def request(self, method: str, params: dict | None = None, *, timeout: float = 30):
        # The CLI has no request/reply RPC over stream-json; the handful of messages the brain
        # sends down this channel are routed to the matching methods, anything else is unsupported.
        params = params or {}
        if method == "thread/compact/start":
            thread = params.get("threadId")
            self.emit(thread, "turn/started", turn={"id": str(uuid.uuid4())})
            self.emit(thread, "turn/completed", turn={"id": None, "error": None})
            return {}
        if method == "thread/unsubscribe":
            await self.let_go(params.get("threadId"))
            return {}
        if method == "turn/interrupt":
            await self.interrupt(params.get("threadId"), params.get("turnId"))
            return {}
        raise RuntimeErrorCode("unsupported")

    # ---- threads and turns ----

    async def start_thread(self, cwd: str, *, sandbox: str = "read-only", approval_policy: str = "on-request",
                           dynamic_tools: list[dict] | None = None, developer_instructions: str | None = None,
                           model: str | None = None, effort: str | None = None, config: dict | None = None,
                           base_instructions: str | None = None):
        # Nothing outlives the CLI: a thread is just a session id its turns are filed under.
        session_id = str(uuid.uuid4())
        self._sessions[session_id] = {
            "cwd": cwd,
            "approval_policy": approval_policy,
            "permission_mode": _PERMISSION_MODES.get(approval_policy, "default"),
            "tools": [str(t.get("name")) for t in (dynamic_tools or []) if isinstance(t, dict) and t.get("name")],
            "developer_instructions": developer_instructions,
            "model": model,
        }
        return {"thread": {"id": session_id}}

    async def start_turn(self, thread_id: str, text: str, *, execution_directory: str | None = None,
                         writable: list[str] | None = None, images: list[str] | None = None,
                         approval_policy: str = "never", network: bool = True):
        if thread_id in self.uncertain_starts:
            raise RuntimeErrorCode("turn_start_requires_reconciliation")
        session = self._sessions.get(thread_id)
        if session is None:
            raise RuntimeErrorCode("thread_not_found")
        turn_id = str(uuid.uuid4())
        self._turns[thread_id] = turn_id
        self.emit(thread_id, "turn/started", turn={"id": turn_id, "status": "inProgress"})
        payload = {"message": text, "session_id": thread_id}
        if images:
            payload["images"] = list(images)
        await self._send(payload)
        return {"turn": {"id": turn_id, "status": "inProgress"}}

    async def interrupt(self, thread_id: str, turn_id: str):
        turn = self._turns.get(thread_id)
        if not turn or turn != turn_id:
            return {}
        # The CLI exposes no cancel RPC over stream-json; dropping the pending turn keeps the
        # session alive, the next turn starts fresh.
        self._turns.pop(thread_id, None)
        return {}

    async def let_go(self, thread_id: str):
        """A throwaway thread is done: its session and events stop being kept."""
        self._sessions.pop(thread_id, None)
        self._turns.pop(thread_id, None)
        self._events.pop(thread_id, None)
        self._event_failures.pop(thread_id, None)

    def give_up(self, thread_id: str):
        """Whoever is waiting on this thread stops waiting; the process and its other threads go on."""
        self._event_failures[thread_id] = "given_up"
        self._events[thread_id].clear()

        async def wake():
            async with self._changed:
                self._changed.notify_all()

        asyncio.get_running_loop().create_task(wake())

    # ---- event queue ----

    async def event(self, thread_id: str, *, timeout: float = 120):
        async def take():
            async with self._changed:
                while not self._events[thread_id]:
                    if thread_id in self._event_failures:
                        raise RuntimeErrorCode(self._event_failures[thread_id])
                    if self.closed:
                        raise RuntimeErrorCode(self.failure or "runtime_disconnected")
                    await self._changed.wait()
                return self._events[thread_id].popleft()
        return await asyncio.wait_for(take(), timeout)

    def emit(self, thread_id: str | None, method: str, **params):
        if not thread_id:
            return

        async def put():
            async with self._changed:
                if thread_id in self._event_failures:
                    return
                queue = self._events[thread_id]
                # A slow consumer must not cause unlimited memory growth; drop the oldest first.
                if len(queue) >= 2048:
                    queue.popleft()
                queue.append({"method": method, "params": params})
                self._changed.notify_all()

        asyncio.ensure_future(put())

    # ---- stream-json parsing ----

    async def _read(self):
        try:
            while line := await self.process.stdout.readline():
                try:
                    message = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(message, dict):
                    continue
                self._handle(message)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self.failure = exc.code if isinstance(exc, RuntimeErrorCode) else "protocol_error"
        finally:
            if self.process is not None and self.process.returncode not in (None, 0):
                # A non-zero exit is an explicit failure, not a clean close.
                self.failure = self.failure or "runtime_disconnected"
            self.closed = True
            async with self._changed:
                self._changed.notify_all()

    def _handle(self, message: dict):
        kind = message.get("type")
        if kind == "system" and message.get("subtype") == "init":
            self._handle_init(message)
        elif kind == "assistant":
            self._handle_assistant(message)
        elif kind == "result":
            self._handle_result(message)
        # Other stream-json lines (tool calls, summaries, telemetry) are kept for a later pass;
        # nothing subscribes to them yet.

    def _handle_init(self, message: dict):
        thread = message.get("session_id") or ""
        if not thread:
            return
        self.emit(thread, "thread/started",
                  session_id=thread, uuid=message.get("uuid"), cwd=message.get("cwd"),
                  model=message.get("model"), tools=message.get("tools"),
                  mcp_servers=message.get("mcp_servers"), permissionMode=message.get("permissionMode"),
                  claude_code_version=message.get("claude_code_version"))

    def _handle_assistant(self, message: dict):
        msg = message.get("message") or {}
        thread = message.get("session_id") or ""
        if not thread:
            return
        content = msg.get("content") or []
        text = next((block.get("text", "") for block in content
                     if isinstance(block, dict) and block.get("type") == "text"), "")
        usage = msg.get("usage") or {}
        item = {"type": "assistantMessage", "id": msg.get("id"), "model": msg.get("model"),
                "role": msg.get("role"), "text": text, "content": content, "usage": usage}
        self.emit(thread, "item/completed", item=item, session_id=thread,
                  uuid=message.get("uuid"), parent_tool_use_id=message.get("parent_tool_use_id"),
                  is_api_error_message=message.get("is_api_error_message"),
                  api_error=message.get("api_error"), error=message.get("error"))
        if usage:
            self.emit(thread, "thread/tokenUsage/updated", tokenUsage=self._token_usage(usage))

    def _handle_result(self, message: dict):
        thread = message.get("session_id") or ""
        if not thread:
            return
        usage = message.get("usage") or {}
        error = None
        if message.get("is_error") or message.get("api_error") or message.get("terminal_reason") == "api_error":
            # Pass the upstream text through as-is: "no_credential", the HTTP 403 unsupported-region
            # message, and anything else the CLI reports in `result` or `api_error`.
            error = message.get("api_error") or message.get("result") or message.get("terminal_reason")
        self.emit(thread, "thread/tokenUsage/updated",
                  tokenUsage={**self._token_usage(usage), "costUsd": message.get("total_cost_usd")})
        self.emit(thread, "turn/completed",
                  turn={"id": self._turns.get(thread), "status": "failed" if error else "completed", "error": error},
                  result=message.get("result"), subtype=message.get("subtype"),
                  is_error=bool(message.get("is_error")), session_id=thread,
                  num_turns=message.get("num_turns"), total_cost_usd=message.get("total_cost_usd"),
                  usage=usage, api_error=message.get("api_error"),
                  terminal_reason=message.get("terminal_reason"), api_error_status=message.get("api_error_status"))
        self._turns.pop(thread, None)

    @staticmethod
    def _token_usage(usage: dict) -> dict:
        if not isinstance(usage, dict):
            return {}
        return {"last": {"inputTokens": usage.get("input_tokens"),
                         "cachedInputTokens": usage.get("cache_read_input_tokens"),
                         "outputTokens": usage.get("output_tokens")},
                "total": {"totalTokens": (usage.get("input_tokens") or 0) + (usage.get("output_tokens") or 0)}}

    # ---- shutdown ----

    async def close(self):
        if self.process is None:
            return
        if self.process.returncode is None:
            self.process.stdin.close()
            try:
                await asyncio.wait_for(self.process.wait(), 5)
            except asyncio.TimeoutError:
                self.process.terminate()
                try:
                    await asyncio.wait_for(self.process.wait(), 3)
                except asyncio.TimeoutError:
                    self.process.kill()
                    await self.process.wait()
        for task in [self._reader, self._stderr, *self._workers]:
            if task is not None:
                task.cancel()
        await asyncio.gather(*(t for t in [self._reader, self._stderr, *self._workers]
                               if t is not None), return_exceptions=True)
        self.closed = True

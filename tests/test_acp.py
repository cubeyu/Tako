"""The ACP agent (`tako acp`) against a stand-in for `/agent/*`: no real Tako, no real action,
no network beyond a local stdlib HTTP server.

Run: python3 tests/test_acp.py  —  or  python -B -m unittest tests.test_acp -v
"""
import json
import os
import pathlib
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = pathlib.Path(__file__).resolve().parent.parent
BRAIN = ROOT / "Sources/brain"
sys.path.insert(0, str(BRAIN))

FAKE_TOKEN = "test-token"


class FakeDoor(BaseHTTPRequestHandler):
    """Stand-in for the `/agent/*` routes: records every request, answers scripted job states."""

    recorded = []  # list of {"method", "path", "body"}
    states = {}    # job_id -> list of state dicts, front pops first
    ask_count = 0
    ask_delay = 0.0
    _lock = threading.Lock()

    def log_message(self, *args):  # keep the fake quiet: stdout stays protocol-only
        pass

    def _reply(self, payload, code=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authed(self):
        return self.headers.get("Authorization", "") == f"Bearer {FAKE_TOKEN}"

    def _read_body(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw.decode("utf-8") or "{}")
        except ValueError:
            return {}

    def do_GET(self):
        url = urlparse(self.path)
        if not self._authed():
            return self._reply({"error": "forbidden"}, 403)
        FakeDoor.recorded.append({"method": "GET", "path": self.path, "body": None})
        query = parse_qs(url.query)
        if url.path == "/agent/job":
            job_id = query.get("id", [""])[0]
            with FakeDoor._lock:
                queue = FakeDoor.states.get(job_id)
                if queue:
                    state = queue.pop(0) if len(queue) > 1 else queue[0]
                else:
                    state = {"ok": True, "id": job_id, "state": "done", "answer": "好的"}
            return self._reply(state)
        self._reply({"error": "bad_request"}, 400)

    def do_POST(self):
        url = urlparse(self.path)
        if not self._authed():
            return self._reply({"error": "forbidden"}, 403)
        body = self._read_body()
        FakeDoor.recorded.append({"method": "POST", "path": url.path, "body": body})
        if url.path == "/agent/ask":
            if FakeDoor.ask_delay:  # 让 cancel 正好落在等 ask 的时候
                time.sleep(FakeDoor.ask_delay)
            FakeDoor.ask_count += 1
            job_id = f"job-{FakeDoor.ask_count}"
            with FakeDoor._lock:
                FakeDoor.states.setdefault(job_id, [
                    {"ok": True, "id": job_id, "state": "done", "answer": "好的"}])
            return self._reply({"ok": True, "id": job_id, "state": "running"})
        if url.path == "/agent/stop":
            job_id = body.get("id")
            with FakeDoor._lock:
                if job_id in FakeDoor.states:
                    FakeDoor.states[job_id] = [{"ok": True, "id": job_id, "state": "stopped"}]
            return self._reply({"ok": True, "id": job_id, "state": "stopped"})
        self._reply({"error": "bad_request"}, 400)


class Harness:
    """One live `tako acp` subprocess, driven frame by frame over pipes.

    A reader thread pumps stdout into a queue: select on the fd misses lines already
    sitting in the reader's internal buffer, which would time out on a quiet turn.
    """

    def __init__(self, home, env):
        self.proc = subprocess.Popen(
            [sys.executable, "-B", str(BRAIN / "tako_cli.py"), "acp"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=home, env=env)
        self._queue = queue.Queue()
        self._reader = threading.Thread(target=self._pump, daemon=True)
        self._reader.start()

    def _pump(self):
        for line in self.proc.stdout:
            try:
                self._queue.put(json.loads(line.decode("utf-8")))
            except ValueError:
                self._queue.put({"_raw": line.decode("utf-8")})

    def send(self, message):
        self.proc.stdin.write((json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8"))
        self.proc.stdin.flush()

    def read(self, timeout=5):
        return self._queue.get(timeout=timeout)

    def run_until_reply(self, ident, timeout=10):
        updates = []
        while True:
            message = self.read(timeout)
            if message.get("id") == ident:
                return message, updates
            updates.append(message)

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            self.proc.kill()


class AcpTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="tako-acp-")
        pathlib.Path(self.home, "note.pdf").write_bytes(b"draft")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeDoor)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        port = self.server.server_address[1]
        pathlib.Path(self.home, "agent.json").write_text(json.dumps(
            {"url": f"http://127.0.0.1:{port}", "token": FAKE_TOKEN, "pid": os.getpid()}))
        os.chmod(pathlib.Path(self.home, "agent.json"), 0o600)
        FakeDoor.recorded.clear()
        FakeDoor.states.clear()
        FakeDoor.ask_count = 0
        FakeDoor.ask_delay = 0.0
        self.env = {**os.environ, "TAKO_HOME": self.home}

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        shutil.rmtree(self.home, ignore_errors=True)

    def _run_batch(self, frames, raw_lines=None, home=None, env=None):
        payload = "\n".join(json.dumps(f, ensure_ascii=False) for f in frames)
        if raw_lines:
            payload += "\n" + "\n".join(raw_lines)
        payload += "\n"
        return subprocess.run(
            [sys.executable, "-B", str(BRAIN / "tako_cli.py"), "acp"],
            input=payload.encode("utf-8"), capture_output=True, cwd=home or self.home,
            env=env or self.env, timeout=15)

    def _start(self):
        h = Harness(self.home, self.env)
        h.send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": 1, "clientInfo": {"title": "Zed"}}})
        reply, _ = h.run_until_reply(1)
        return h, reply

    def _new_session(self, h, ident, cwd=None):
        h.send({"jsonrpc": "2.0", "id": ident, "method": "session/new",
                "params": {"cwd": cwd or self.home, "mcpServers": []}})
        reply, _ = h.run_until_reply(ident)
        return reply["result"]["sessionId"]

    # 1. initialize 字段齐全，protocolVersion 是整数 1。
    def test_01_initialize_fields(self):
        h, reply = self._start()
        try:
            result = reply["result"]
            self.assertEqual(result["protocolVersion"], 1)
            self.assertIsInstance(result["protocolVersion"], int)
            caps = result["agentCapabilities"]
            self.assertTrue(caps["loadSession"])
            self.assertEqual(caps["promptCapabilities"],
                             {"image": False, "audio": False, "embeddedContext": True})
            self.assertEqual(caps["mcpCapabilities"], {"http": False, "sse": False})
            self.assertEqual(result["authMethods"], [])
            info = result["agentInfo"]
            self.assertEqual(info["name"], "tako")
            self.assertEqual(info["title"], "Tako")
            self.assertTrue(info["version"])
        finally:
            h.close()

    # 2. session/new 给 sessionId；相对路径的 resource_link 按 cwd 补成绝对路径。
    def test_02_session_new_and_relative_link(self):
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2, cwd=self.home)
            self.assertTrue(sid)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [
                        {"type": "text", "text": "看看这份"},
                        {"type": "resource_link", "uri": "note.pdf"}]}})
            reply, _ = h.run_until_reply(3)
            ask = next(r for r in FakeDoor.recorded
                       if r["method"] == "POST" and r["path"] == "/agent/ask")
            self.assertEqual(ask["body"]["text"], "看看这份")
            self.assertEqual(len(ask["body"]["files"]), 1)
            self.assertTrue(pathlib.Path(ask["body"]["files"][0]).is_absolute())
            self.assertTrue(ask["body"]["files"][0].startswith(self.home))
            self.assertEqual(reply["result"]["stopReason"], "end_turn")
        finally:
            h.close()

    # 3. prompt → POST /agent/ask：text 拼对、files 绝对路径、from 是客户端标题、window 透传。
    def test_03_prompt_forwarding(self):
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "_meta": {"tako": {"window": "Keynote"}},
                               "prompt": [
                                   {"type": "text", "text": "第一句"},
                                   {"type": "text", "text": "第二句"},
                                   {"type": "resource_link", "uri": pathlib.Path(self.home, "note.pdf").as_uri()}]}})
            reply, _ = h.run_until_reply(3)
            ask = next(r for r in FakeDoor.recorded
                       if r["method"] == "POST" and r["path"] == "/agent/ask")
            self.assertEqual(ask["body"]["text"], "第一句\n第二句")
            self.assertEqual(ask["body"]["from"], "Zed")
            self.assertEqual(ask["body"]["window"], "Keynote")
            self.assertTrue(pathlib.Path(ask["body"]["files"][0]).is_absolute())
            self.assertEqual(reply["result"]["stopReason"], "end_turn")
        finally:
            h.close()

    # 4. steps 变 tool_call、answer 变 agent_message_chunk、done → end_turn。
    def test_04_steps_answer_done(self):
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "working", "steps": ["看了第 3 页"]},
            {"ok": True, "id": "job-1", "state": "done", "steps": ["看了第 3 页"],
             "answer": "核对完了"}]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "核对一遍"}]}})
            reply, updates = h.run_until_reply(3)
            tool_calls = [u["params"]["update"] for u in updates
                          if u.get("method") == "session/update"
                          and u["params"]["update"].get("sessionUpdate") == "tool_call"]
            chunks = [u["params"]["update"] for u in updates
                      if u.get("method") == "session/update"
                      and u["params"]["update"].get("sessionUpdate") == "agent_message_chunk"]
            self.assertEqual(tool_calls[0]["title"], "看了第 3 页")
            self.assertEqual(tool_calls[0]["status"], "completed")
            self.assertEqual(chunks[0]["content"]["text"], "核对完了")
            self.assertEqual(reply["result"]["stopReason"], "end_turn")
        finally:
            h.close()

    # 5. cards → request_permission；答什么都没有审批接口请求；答 stop 才停。
    def test_05_permission_never_decides(self):
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "needs_owner", "cards": ["同意填这格吗"],
             "note": "等主人在面板上点"},
            {"ok": True, "id": "job-1", "state": "needs_owner", "cards": ["同意填这格吗"]},
            {"ok": True, "id": "job-1", "state": "stopped"}]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "填这格"}]}})
            # 等审批请求出来。
            permission = None
            while permission is None:
                message = h.read(5)
                if message.get("method") == "session/request_permission":
                    permission = message
            params = permission["params"]
            self.assertEqual(params["toolCall"]["title"], "同意填这格吗")
            options = {o["optionId"]: o["kind"] for o in params["options"]}
            self.assertEqual(options, {"panel": "allow_once", "stop": "reject_once"})

            # 答 panel：什么都不批准，继续轮询；不得出现审批接口请求。
            h.send({"jsonrpc": "2.0", "id": permission["id"],
                    "result": {"outcome": {"outcome": "selected", "optionId": "panel"}}})
            time.sleep(0.4)
            decisions = [r for r in FakeDoor.recorded if "decide" in r["path"]]
            self.assertEqual(decisions, [])

            # 答 stop：当成 cancel，POST /agent/stop，这一轮 cancelled。
            h.send({"jsonrpc": "2.0", "id": permission["id"],
                    "result": {"outcome": {"outcome": "selected", "optionId": "stop"}}})
            reply, _ = h.run_until_reply(3)
            self.assertEqual(reply["result"]["stopReason"], "cancelled")
            stop = None
            deadline = time.time() + 3
            while time.time() < deadline:
                stop = next((r for r in FakeDoor.recorded
                             if r["method"] == "POST" and r["path"] == "/agent/stop"), None)
                if stop:
                    break
                time.sleep(0.05)
            self.assertIsNotNone(stop)
            self.assertEqual(stop["body"]["id"], "job-1")
        finally:
            h.close()

    # 6. cancel 在 3 秒内结束一轮（job 一直挂 working），并发了 /agent/stop。
    def test_06_cancel_under_three_seconds(self):
        FakeDoor.states["job-1"] = [{"ok": True, "id": "job-1", "state": "working"}]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "一直做"}]}})
            # 等 /agent/ask 出去，再发 cancel。
            deadline = time.time() + 5
            while not any(r["path"] == "/agent/ask" for r in FakeDoor.recorded):
                if time.time() > deadline:
                    raise TimeoutError("ask 没有出去")
                time.sleep(0.05)
            h.send({"jsonrpc": "2.0", "method": "session/cancel",
                    "params": {"sessionId": sid}})
            began = time.time()
            reply, _ = h.run_until_reply(3)
            spent = time.time() - began
            self.assertLess(spent, 3, msg=f"cancel 用了 {spent:.2f} 秒")
            self.assertEqual(reply["result"]["stopReason"], "cancelled")
            # stop 可能还在途：等它落到假门再断言。
            stop = None
            deadline = time.time() + 3
            while time.time() < deadline:
                stop = next((r for r in FakeDoor.recorded
                             if r["method"] == "POST" and r["path"] == "/agent/stop"), None)
                if stop:
                    break
                time.sleep(0.05)
            self.assertIsNotNone(stop)
            self.assertEqual(stop["body"]["id"], "job-1")
        finally:
            h.close()

    # 7. 两个 session 并发：第二件先收到排队 update，第一件结束后才开始。
    def test_07_two_sessions_single_lane(self):
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "working"},
            {"ok": True, "id": "job-1", "state": "done", "answer": "第一件完了"}]
        FakeDoor.states["job-2"] = [
            {"ok": True, "id": "job-2", "state": "done", "answer": "第二件完了"}]
        h, _ = self._start()
        try:
            sid_a = self._new_session(h, 2)
            sid_b = self._new_session(h, 3)
            h.send({"jsonrpc": "2.0", "id": 4, "method": "session/prompt",
                    "params": {"sessionId": sid_a, "prompt": [{"type": "text", "text": "第一件"}]}})
            deadline = time.time() + 5
            while not any(r["path"] == "/agent/ask" for r in FakeDoor.recorded):
                if time.time() > deadline:
                    raise TimeoutError("第一件 ask 没有出去")
                time.sleep(0.05)
            # 第二件进来：先收到排队 update。
            h.send({"jsonrpc": "2.0", "id": 5, "method": "session/prompt",
                    "params": {"sessionId": sid_b, "prompt": [{"type": "text", "text": "第二件"}]}})
            queued = None
            while queued is None:
                message = h.read(5)
                if message.get("method") == "session/update":
                    update = message["params"]["update"]
                    if update.get("toolCallId") == f"{sid_b}:queue":
                        queued = update
            self.assertEqual(queued["status"], "pending")
            self.assertIn("排在后面", queued["title"])

            # 第一件结束，第二件的 ask 才出去；调用顺序可验。
            reply_a, _ = h.run_until_reply(4)
            self.assertEqual(reply_a["result"]["stopReason"], "end_turn")
            asks = []
            deadline = time.time() + 5
            while time.time() < deadline:
                asks = [r for r in FakeDoor.recorded
                        if r["method"] == "POST" and r["path"] == "/agent/ask"]
                if len(asks) == 2:
                    break
                time.sleep(0.05)
            self.assertEqual(len(asks), 2)
            self.assertEqual(asks[0]["body"]["text"], "第一件")
            self.assertEqual(asks[1]["body"]["text"], "第二件")
            reply_b, updates_b = h.run_until_reply(5)
            self.assertEqual(reply_b["result"]["stopReason"], "end_turn")
            done_queue = [u["params"]["update"] for u in updates_b
                          if u.get("method") == "session/update"
                          and u["params"]["update"].get("toolCallId") == f"{sid_b}:queue"]
            self.assertEqual(done_queue[-1]["status"], "completed")
            self.assertEqual(done_queue[-1]["title"], "轮到这件了")
        finally:
            h.close()

    # 8. Tako 连不上：refusal + 一句人话，进程 exit 0。
    def test_08_dead_door_refusal(self):
        shutil.rmtree(self.home)
        os.makedirs(self.home)
        pathlib.Path(self.home, "agent.json").write_text(json.dumps(
            {"url": "http://127.0.0.1:1", "token": FAKE_TOKEN}))
        h = Harness(self.home, self.env)
        try:
            h.send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}})
            h.run_until_reply(1)
            h.send({"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": self.home}})
            reply_new, _ = h.run_until_reply(2)
            sid = reply_new["result"]["sessionId"]
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "试试"}]}})
            reply, updates = h.run_until_reply(3)
            chunks = [u["params"]["update"] for u in updates
                      if u.get("method") == "session/update"
                      and u["params"]["update"].get("sessionUpdate") == "agent_message_chunk"]
            self.assertTrue(chunks)
            self.assertIn("Tako 没在运行", chunks[0]["content"]["text"])
            self.assertEqual(reply["result"]["stopReason"], "refusal")
        finally:
            h.close()
        self.assertEqual(h.proc.returncode, 0)

    # 9. 未知方法 -32601、坏帧 -32700、缺参数 -32602。
    def test_09_error_codes(self):
        frames = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}},
            {"jsonrpc": "2.0", "id": 2, "method": "no/such-method"},
            {"jsonrpc": "2.0", "id": 3, "method": "session/prompt", "params": {"sessionId": "x"}}]
        proc = self._run_batch(frames, raw_lines=["not-a-json-frame"])
        self.assertEqual(proc.returncode, 0)
        messages = [json.loads(l) for l in proc.stdout.decode("utf-8").splitlines() if l.strip()]
        by_id = {m["id"]: m for m in messages if "id" in m}
        self.assertEqual(by_id[2]["error"]["code"], -32601)
        self.assertEqual(by_id[3]["error"]["code"], -32602)
        parse_errors = [m for m in messages if m.get("error", {}).get("code") == -32700]
        self.assertEqual(len(parse_errors), 1)

    # 10. stdout 每一行都是 JSON-RPC 帧，没有人类语言混进去。
    def test_10_stdout_pure_frames(self):
        frames = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}},
            {"jsonrpc": "2.0", "id": 2, "method": "session/new", "params": {"cwd": self.home}},
            {"jsonrpc": "2.0", "id": 3, "method": "no/such-method"}]
        proc = self._run_batch(frames)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8"))
        raw = proc.stdout.decode("utf-8")
        lines = [l for l in raw.splitlines() if l.strip()]
        for line in lines:
            message = json.loads(line)
            self.assertEqual(message.get("jsonrpc"), "2.0")
        self.assertEqual(raw.strip(), "\n".join(lines))

    # 11. session/load 不认识的 id → error，data.code == "unknown_session"。
    def test_11_load_unknown_session(self):
        frames = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": 1}},
            {"jsonrpc": "2.0", "id": 2, "method": "session/load", "params": {"sessionId": "nope"}}]
        proc = self._run_batch(frames)
        self.assertEqual(proc.returncode, 0)
        messages = [json.loads(l) for l in proc.stdout.decode("utf-8").splitlines() if l.strip()]
        reply = next(m for m in messages if m.get("id") == 2)
        self.assertEqual(reply["error"]["code"], -32602)
        self.assertEqual(reply["error"]["data"]["code"], "unknown_session")


    # 12. 只递文件不说话：正文补成「看看这些文件。」；没路径的链接不把 cwd 当文件递过去。
    def test_12_files_only_prompt(self):
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt", "params": {
                "sessionId": sid, "prompt": [
                    {"type": "resource_link", "uri": ""},
                    {"type": "resource_link", "uri": "file://" + str(pathlib.Path(self.home, "note.pdf"))}]}})
            reply, _ = h.run_until_reply(3)
            self.assertEqual(reply["result"]["stopReason"], "end_turn")
            ask = next(r for r in FakeDoor.recorded
                       if r["method"] == "POST" and r["path"] == "/agent/ask")
            self.assertEqual(ask["body"]["text"], "看看这些文件。")
            self.assertEqual(ask["body"]["files"], [str(pathlib.Path(self.home, "note.pdf"))])
        finally:
            h.close()

    # 13. cancel 正好落在等 ask 的时候：这件事已经交出去了，要停掉，不能放着它自己跑。
    def test_13_cancel_while_asking(self):
        FakeDoor.ask_delay = 1.5
        FakeDoor.states["job-1"] = [{"ok": True, "id": "job-1", "state": "working"}]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "交出去"}]}})
            deadline = time.time() + 5
            while not any(r["path"] == "/agent/ask" for r in FakeDoor.recorded):
                if time.time() > deadline:
                    raise TimeoutError("ask 没有出去")
                time.sleep(0.05)
            h.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid}})
            reply, _ = h.run_until_reply(3, timeout=10)
            self.assertEqual(reply["result"]["stopReason"], "cancelled")
            stop = next((r for r in FakeDoor.recorded
                         if r["method"] == "POST" and r["path"] == "/agent/stop"), None)
            self.assertIsNotNone(stop, msg="取消落在等 ask 时，交出去的 job 也要停掉")
            self.assertEqual(stop["body"]["id"], "job-1")
        finally:
            h.close()

    # 14. 同一 session 上第二件还没等第一件结束就来：-32000，不排队、不抢线程。
    def test_14_second_prompt_on_busy_session(self):
        FakeDoor.states["job-1"] = [{"ok": True, "id": "job-1", "state": "working"}]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "第一件"}]}})
            deadline = time.time() + 5
            while not any(r["path"] == "/agent/ask" for r in FakeDoor.recorded):
                if time.time() > deadline:
                    raise TimeoutError("ask 没有出去")
                time.sleep(0.05)
            h.send({"jsonrpc": "2.0", "id": 4, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "插一句"}]}})
            reply, _ = h.run_until_reply(4)
            self.assertEqual(reply["error"]["code"], -32000)
            h.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid}})
            first, _ = h.run_until_reply(3)
            self.assertEqual(first["result"]["stopReason"], "cancelled")
        finally:
            h.close()


    # 15. 形状不对的帧（字段是列表）不许把整壳打崩：回错误帧或按缺省处理，接着服务下一帧。
    def test_15_malformed_fields_do_not_crash(self):
        frames = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": 1, "clientInfo": ["not", "a", "dict"]}},
            {"jsonrpc": "2.0", "id": 2, "method": "authenticate", "params": {}}]
        proc = self._run_batch(frames)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8"))
        messages = [json.loads(l) for l in proc.stdout.decode("utf-8").splitlines() if l.strip()]
        by_id = {m["id"]: m for m in messages if "id" in m}
        self.assertEqual(by_id[1]["result"]["agentInfo"]["name"], "tako")
        self.assertEqual(by_id[2]["result"], {})

    # 16. Tako 回来的状态形状不对（steps 不是列表）时，这一轮也要有结尾，不能悬着。
    def test_16_odd_job_state_still_ends(self):
        FakeDoor.states["job-1"] = [{"ok": True, "id": "job-1", "state": "working",
                                     "steps": {"k": "v"}, "cards": "no"}]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "看看"}],
                               "_meta": ["not", "a", "dict"]}})
            deadline = time.time() + 5
            while not any(r["path"] == "/agent/ask" for r in FakeDoor.recorded):
                if time.time() > deadline:
                    raise TimeoutError("ask 没有出去")
                time.sleep(0.05)
            h.send({"jsonrpc": "2.0", "method": "session/cancel", "params": {"sessionId": sid}})
            reply, _ = h.run_until_reply(3, timeout=10)
            self.assertEqual(reply["result"]["stopReason"], "cancelled")
        finally:
            h.close()
        self.assertEqual(h.proc.returncode, 0)


    # 17. 一次画圈动作：先一条 tool_call（in_progress），做完再一条 tool_call_update（completed），
    #     两条同一个 toolCallId，标题写清在哪个窗口做什么。
    def test_17_hand_point_pair(self):
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "working", "hands": [
                {"id": "point-1", "action": "point", "window": "Keynote",
                 "status": "in_progress", "note": "标「提交」"}]},
            {"ok": True, "id": "job-1", "state": "done", "answer": "标好了", "hands": [
                {"id": "point-1", "action": "point", "window": "Keynote",
                 "status": "completed", "note": "标「提交」"}]},
        ]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "标一下提交按钮"}]}})
            reply, updates = h.run_until_reply(3)
            self.assertEqual(reply["result"]["stopReason"], "end_turn")
            calls = [u["params"]["update"] for u in updates
                     if u.get("method") == "session/update"
                     and u["params"]["update"].get("toolCallId") == f"{sid}:hand-point-1"]
            opened = [c for c in calls if c["sessionUpdate"] == "tool_call"]
            settled = [c for c in calls if c["sessionUpdate"] == "tool_call_update"]
            self.assertEqual(len(opened), 1)
            self.assertEqual(len(settled), 1)
            self.assertEqual(opened[0]["status"], "in_progress")
            self.assertIn("在窗口上画圈", opened[0]["title"])
            self.assertIn("Keynote", opened[0]["title"])
            self.assertIn("提交", opened[0]["title"])
            self.assertEqual(settled[0]["status"], "completed")
        finally:
            h.close()

    # 18. 画圈失败：tool_call 和 tool_call_update 都落 failed，message 带可读原因，
    #     原因分类成找不到窗口这一类。
    def test_18_hand_failed_with_reason(self):
        reason = "这段字不在这个窗口里，没有标"
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "done", "answer": "没标到", "hands": [
                {"id": "point-1", "action": "point", "window": "Keynote",
                 "status": "failed", "reason": reason}]},
        ]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "标一下提交按钮"}]}})
            reply, updates = h.run_until_reply(3)
            self.assertEqual(reply["result"]["stopReason"], "end_turn")
            calls = [u["params"]["update"] for u in updates
                     if u.get("method") == "session/update"
                     and u["params"]["update"].get("toolCallId") == f"{sid}:hand-point-1"]
            opened = [c for c in calls if c["sessionUpdate"] == "tool_call"]
            settled = [c for c in calls if c["sessionUpdate"] == "tool_call_update"]
            self.assertEqual(len(opened), 1)
            self.assertEqual(len(settled), 1)
            for call in (opened[0], settled[0]):
                self.assertEqual(call["status"], "failed")
                self.assertIn(reason, call["message"])
                self.assertEqual(call["_meta"]["failureKind"], "not_found")
            self.assertIn("Keynote", opened[0]["title"])
        finally:
            h.close()

    # 19. 等窗口到前台超时：wait_front 动作落 failed，原因写成超时，编辑器看得懂等了多久没等到。
    def test_19_wait_front_timeout(self):
        reason = "等了很久 Keynote 都没到前台，超时了"
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "done", "answer": "没做成", "hands": [
                {"id": "wait-1", "action": "wait_front", "window": "Keynote",
                 "status": "failed", "reason": reason}]},
        ]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "切过去再填"}]}})
            reply, updates = h.run_until_reply(3)
            self.assertEqual(reply["result"]["stopReason"], "end_turn")
            calls = [u["params"]["update"] for u in updates
                     if u.get("method") == "session/update"
                     and u["params"]["update"].get("toolCallId") == f"{sid}:hand-wait-1"]
            opened = [c for c in calls if c["sessionUpdate"] == "tool_call"]
            settled = [c for c in calls if c["sessionUpdate"] == "tool_call_update"]
            self.assertEqual(len(opened), 1)
            self.assertEqual(len(settled), 1)
            self.assertEqual(opened[0]["status"], "failed")
            self.assertIn("等窗口到前台", opened[0]["title"])
            self.assertIn("Keynote", opened[0]["title"])
            self.assertEqual(settled[0]["status"], "failed")
            self.assertIn(reason, settled[0]["message"])
            self.assertEqual(settled[0]["_meta"]["failureKind"], "timeout")
        finally:
            h.close()

    # 20. 找窗口、提层两个动作各自成一对：标题说清动作和窗口，completed 收尾。
    def test_20_resolve_and_bring_forward(self):
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "working", "hands": [
                {"id": "resolve-1", "action": "resolve", "window": "Keynote", "status": "in_progress"},
                {"id": "front-1", "action": "bring_forward", "window": "Keynote", "status": "in_progress"}]},
            {"ok": True, "id": "job-1", "state": "done", "answer": "在前面了", "hands": [
                {"id": "resolve-1", "action": "resolve", "window": "Keynote", "status": "completed"},
                {"id": "front-1", "action": "bring_forward", "window": "Keynote", "status": "completed"}]},
        ]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "把 Keynote 提到前面"}]}})
            reply, updates = h.run_until_reply(3)
            self.assertEqual(reply["result"]["stopReason"], "end_turn")

            def hand(call_id):
                return [u["params"]["update"] for u in updates
                        if u.get("method") == "session/update"
                        and u["params"]["update"].get("toolCallId") == f"{sid}:hand-{call_id}"]

            for call_id, label in (("resolve-1", "找窗口"), ("front-1", "把窗口提到最上层")):
                calls = hand(call_id)
                opened = [c for c in calls if c["sessionUpdate"] == "tool_call"]
                settled = [c for c in calls if c["sessionUpdate"] == "tool_call_update"]
                self.assertEqual(len(opened), 1)
                self.assertEqual(len(settled), 1)
                self.assertIn(label, opened[0]["title"])
                self.assertIn("Keynote", opened[0]["title"])
                self.assertEqual(settled[0]["status"], "completed")
        finally:
            h.close()

    # 21. 只有 steps（没有 hands 数组）：画圈、操作窗口条目各出一对 tool_call / tool_call_update，
    #     标题带上动作和窗口名，终态 completed。这是今天真实 job 帧的主路径。
    def test_21_steps_only_hand_pairs(self):
        steps = ["看了窗口：Keynote", "在窗口上标了一下：Keynote", "操作窗口：Keynote"]
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "working", "steps": steps},
            {"ok": True, "id": "job-1", "state": "done", "answer": "标好了", "steps": steps},
        ]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "标一下提交按钮"}]}})
            reply, updates = h.run_until_reply(3)
            self.assertEqual(reply["result"]["stopReason"], "end_turn")

            def step(call_id):
                return [u["params"]["update"] for u in updates
                        if u.get("method") == "session/update"
                        and u["params"]["update"].get("toolCallId") == f"{sid}:step-{call_id}"]

            # 没有 hands 通道带来的 hand-* 事件。
            self.assertFalse([u for u in updates
                              if ":hand-" in str(u["params"]["update"].get("toolCallId", ""))])

            point = step(1)
            opened = [c for c in point if c["sessionUpdate"] == "tool_call"]
            settled = [c for c in point if c["sessionUpdate"] == "tool_call_update"]
            self.assertEqual(len(opened), 1)
            self.assertEqual(len(settled), 1)
            self.assertIn("在窗口上画圈", opened[0]["title"])
            self.assertIn("Keynote", opened[0]["title"])
            self.assertEqual(opened[0]["status"], "completed")
            self.assertEqual(settled[0]["status"], "completed")

            operate = step(2)
            opened = [c for c in operate if c["sessionUpdate"] == "tool_call"]
            settled = [c for c in operate if c["sessionUpdate"] == "tool_call_update"]
            self.assertEqual(len(opened), 1)
            self.assertEqual(len(settled), 1)
            self.assertIn("操作窗口", opened[0]["title"])
            self.assertIn("Keynote", opened[0]["title"])
            self.assertEqual(settled[0]["status"], "completed")
        finally:
            h.close()

    # 22. 只有 trouble 的帧：落 failed，message 非空且带可读原因，分类成找不到窗口。
    def test_22_trouble_failed_message(self):
        reason = "找不到 Keynote 窗口，没法继续"
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "working", "trouble": reason},
            {"ok": True, "id": "job-1", "state": "done", "answer": "没做成"},
        ]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "看看 Keynote"}]}})
            reply, updates = h.run_until_reply(3)
            self.assertEqual(reply["result"]["stopReason"], "end_turn")
            notes = [u["params"]["update"] for u in updates
                     if u.get("method") == "session/update"
                     and u["params"]["update"].get("toolCallId") == f"{sid}:note"]
            self.assertTrue(notes)
            failed = [c for c in notes if c["status"] == "failed"]
            self.assertTrue(failed)
            self.assertTrue(failed[0]["message"].strip())
            self.assertIn(reason, failed[0]["message"])
            self.assertEqual(failed[0]["_meta"]["failureKind"], "not_found")
        finally:
            h.close()

    # 23. steps 条目带否定语义（找不到/没这段字）：这条落 failed，成对事件都带可读原因。
    def test_23_negative_step_failed(self):
        reason = "在窗口上标了一下：这段字不在这个窗口里"
        FakeDoor.states["job-1"] = [
            {"ok": True, "id": "job-1", "state": "done", "answer": "没标到", "steps": [reason]},
        ]
        h, _ = self._start()
        try:
            sid = self._new_session(h, 2)
            h.send({"jsonrpc": "2.0", "id": 3, "method": "session/prompt",
                    "params": {"sessionId": sid, "prompt": [{"type": "text", "text": "标一下"}]}})
            reply, updates = h.run_until_reply(3)
            self.assertEqual(reply["result"]["stopReason"], "end_turn")
            calls = [u["params"]["update"] for u in updates
                     if u.get("method") == "session/update"
                     and u["params"]["update"].get("toolCallId") == f"{sid}:step-0"]
            opened = [c for c in calls if c["sessionUpdate"] == "tool_call"]
            settled = [c for c in calls if c["sessionUpdate"] == "tool_call_update"]
            self.assertEqual(len(opened), 1)
            self.assertEqual(len(settled), 1)
            self.assertEqual(opened[0]["status"], "failed")
            self.assertEqual(settled[0]["status"], "failed")
            self.assertIn(reason, opened[0]["message"])
            self.assertEqual(settled[0]["_meta"]["failureKind"], "not_found")
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)

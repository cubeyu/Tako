"""The outward MCP server (`tako mcp`) against a stand-in for `/agent/*`: no real Tako,
no real action, no network beyond a local stdlib HTTP server.

Run: python3 tests/test_mcp.py  —  or  python -B -m unittest tests.test_mcp -v
"""
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

ROOT = pathlib.Path(__file__).resolve().parent.parent
BRAIN = ROOT / "Sources/brain"
sys.path.insert(0, str(BRAIN))

import tako_cli  # noqa: E402  —  the shared door this server forwards through

FAKE_TOKEN = "test-token"
EXPECTED_TOOLS = {"tako_ask", "tako_job", "tako_stop", "tako_windows", "tako_history",
                  "tako_context"}


class FakeAgentDoor(BaseHTTPRequestHandler):
    """Stand-in for the `/agent/*` routes: records what arrived, answers fixed JSON."""

    recorded = []  # list of {"method", "path", "body"}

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
        FakeAgentDoor.recorded.append({"method": "GET", "path": self.path, "body": None})
        query = parse_qs(url.query)
        if url.path == "/agent/job":
            return self._reply({"ok": True, "id": query.get("id", ["job-1"])[0],
                                "state": "done", "answer": "核对完了", "steps": ["看了第 3 页"]})
        if url.path == "/agent/windows":
            return self._reply({"ok": True, "windows": [
                {"id": "w1", "app": "Keynote", "title": "第 3 页"}]})
        if url.path == "/agent/history":
            return self._reply({"ok": True, "days": query.get("days", ["7"])[0],
                                "find": query.get("find", [""])[0], "rows": [], "records": 2})
        self._reply({"error": "bad_request"}, 400)

    def do_POST(self):
        url = urlparse(self.path)
        if not self._authed():
            return self._reply({"error": "forbidden"}, 403)
        body = self._read_body()
        FakeAgentDoor.recorded.append({"method": "POST", "path": url.path, "body": body})
        if url.path == "/agent/ask":
            return self._reply({"ok": True, "id": "job-1",
                                "window": body.get("window") or "Keynote",
                                "state": "running", "files": body.get("files")})
        if url.path == "/agent/stop":
            return self._reply({"ok": True, "id": body.get("id"), "state": "stopped"})
        self._reply({"error": "bad_request"}, 400)


def frames():
    return [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-03-26"}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "tako_windows", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call",
         "params": {"name": "tako_ask",
                    "arguments": {"text": "把第 3 页标题改成蓝色", "window": "Keynote",
                                   "files": ["note.pdf"]}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call",
         "params": {"name": "tako_job", "arguments": {"id": "job-1"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call",
         "params": {"name": "tako_stop", "arguments": {"id": "job-1"}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call",
         "params": {"name": "tako_history", "arguments": {"days": 3, "find": "标题"}}},
        {"jsonrpc": "2.0", "id": 8, "method": "tools/call",
         "params": {"name": "tako_nope", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 9, "method": "no/such-method"},
        {"jsonrpc": "2.0", "id": 10, "method": "ping"},
        {"jsonrpc": "2.0", "id": 11, "method": "tools/call",
         "params": {"name": "tako_ask", "arguments": {"window": "Keynote"}}},
    ]


class McpServerTest(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="tako-mcp-")
        pathlib.Path(self.home, "note.pdf").write_bytes(b"draft")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), FakeAgentDoor)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        port = self.server.server_address[1]
        pathlib.Path(self.home, "agent.json").write_text(json.dumps(
            {"url": f"http://127.0.0.1:{port}", "token": FAKE_TOKEN, "pid": os.getpid()}))
        os.chmod(pathlib.Path(self.home, "agent.json"), 0o600)
        FakeAgentDoor.recorded.clear()
        self.env = {**os.environ, "TAKO_HOME": self.home}

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        shutil.rmtree(self.home, ignore_errors=True)

    def _run_frames(self, given):
        payload = "\n".join(json.dumps(f, ensure_ascii=False) for f in given) + "\n"
        proc = subprocess.run(
            [sys.executable, "-B", str(BRAIN / "tako_cli.py"), "mcp"],
            input=payload.encode("utf-8"), capture_output=True, cwd=self.home,
            env=self.env, timeout=15)
        return proc

    def _run(self):
        return self._run_frames(frames())

    def _frames_by_id(self, stdout: bytes):
        replies = {}
        lines = [line for line in stdout.decode("utf-8").splitlines() if line.strip()]
        for line in lines:
            message = json.loads(line)  # every stdout line must be a JSON-RPC frame
            self.assertEqual(message.get("jsonrpc"), "2.0")
            if "id" in message:
                replies[message["id"]] = message
        return replies, lines

    def test_protocol_frames_and_forwarding(self):
        proc = self._run()
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8"))
        replies, lines = self._frames_by_id(proc.stdout)

        # initialize: protocolVersion echoes the client's, capabilities.tools, serverInfo name.
        init = replies[1]["result"]
        self.assertEqual(init["protocolVersion"], "2025-03-26")
        self.assertIn("tools", init["capabilities"])
        self.assertEqual(init["serverInfo"]["name"], "tako")

        # tools/list: exactly the five outward tools, names in the agreed set.
        listed = {tool["name"] for tool in replies[2]["result"]["tools"]}
        self.assertEqual(listed, EXPECTED_TOOLS)
        self.assertEqual(len(replies[2]["result"]["tools"]), 6)
        for tool in replies[2]["result"]["tools"]:
            self.assertIn("inputSchema", tool)
            self.assertTrue(tool["description"])

        # notifications/initialized has no reply frame back.
        self.assertNotIn(None, replies)

        # tako_windows forwards to GET /agent/windows; payload is a text content block.
        windows = replies[3]["result"]
        self.assertNotIn("isError", windows)
        body = json.loads(windows["content"][0]["text"])
        self.assertTrue(body["ok"])
        self.assertEqual(body["windows"][0]["app"], "Keynote")

        # tako_ask: POST /agent/ask; files resolved to absolute paths; source tagged MCP.
        ask_body = next(r["body"] for r in FakeAgentDoor.recorded
                        if r["method"] == "POST" and r["path"] == "/agent/ask")
        self.assertEqual(ask_body["text"], "把第 3 页标题改成蓝色")
        self.assertEqual(ask_body["window"], "Keynote")
        self.assertEqual(ask_body["from"], "MCP")
        self.assertEqual(len(ask_body["files"]), 1)
        self.assertTrue(pathlib.Path(ask_body["files"][0]).is_absolute())
        self.assertTrue(ask_body["files"][0].startswith(self.home))
        self.assertFalse(replies[4]["result"].get("isError"))

        # tako_job forwards to GET /agent/job?id=...
        job_path = next(r["path"] for r in FakeAgentDoor.recorded
                        if r["method"] == "GET" and r["path"].startswith("/agent/job"))
        self.assertIn("id=job-1", job_path)
        job = json.loads(replies[5]["result"]["content"][0]["text"])
        self.assertEqual(job["state"], "done")

        # tako_stop forwards to POST /agent/stop.
        stop_body = next(r["body"] for r in FakeAgentDoor.recorded
                         if r["method"] == "POST" and r["path"] == "/agent/stop")
        self.assertEqual(stop_body["id"], "job-1")
        self.assertEqual(json.loads(replies[6]["result"]["content"][0]["text"])["state"], "stopped")

        # tako_history forwards days and find through the query string.
        history_path = next(r["path"] for r in FakeAgentDoor.recorded
                           if r["method"] == "GET" and r["path"].startswith("/agent/history"))
        self.assertIn("days=3", history_path)
        self.assertIn("find=", history_path)

        # Unknown tool and unknown method: protocol-level error frames, not isError results.
        self.assertEqual(replies[8]["error"]["code"], -32601)
        self.assertEqual(replies[9]["error"]["code"], -32601)

        # ping: empty result.
        self.assertEqual(replies[10]["result"], {})

        # Missing required text: invalid params protocol error.
        self.assertEqual(replies[11]["error"]["code"], -32602)

        # stdout carries no human text: every non-empty line parsed as a frame above.
        self.assertEqual(proc.stdout.decode("utf-8").strip(), "\n".join(lines))


    def test_context_is_pull_default_off_and_never_writes(self):
        # The one outward tool that hands the owner's context to another agent. Three
        # things must hold: nothing arrives without being asked, the door is closed
        # until the owner names the client, and asking never touches anything but reads.
        ask = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
                "params": {"protocolVersion": "2025-03-26",
                           "clientInfo": {"name": "Cursor", "version": "0"}}},
               {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": "tako_context", "arguments": {"scope": "all"}}}]

        # 1) No config.json: the client is not on any list, so the answer is a refusal
        #    with a next_step the client can repeat to the owner verbatim.
        proc = self._run_frames(ask)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8"))
        replies, _ = self._frames_by_id(proc.stdout)
        closed = replies[2]["result"]
        self.assertTrue(closed.get("isError"))
        body = json.loads(closed["content"][0]["text"])
        self.assertFalse(body["ok"])
        self.assertEqual(body["for"], "Cursor")
        self.assertIn("没给", body["next_step"])

        # 2) The owner names the client: reads go through, and the missing screen
        #    timeline is reported as missing rather than as an empty day.
        pathlib.Path(self.home, "config.json").write_text(json.dumps(
            {"context_clients": ["Cursor"]}), encoding="utf-8")
        os.chmod(pathlib.Path(self.home, "config.json"), 0o600)
        FakeAgentDoor.recorded.clear()
        proc = self._run_frames(ask)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr.decode("utf-8"))
        replies, _ = self._frames_by_id(proc.stdout)
        opened = replies[2]["result"]
        self.assertNotIn("isError", opened)
        body = json.loads(opened["content"][0]["text"])
        self.assertTrue(body["ok"])
        self.assertIn("recent:timeline", body["missing"])
        self.assertIn("尚未接入中心记忆", body["next_step"] or "")

        # 3) Asking is a read: history may be fetched, nothing is posted, no job is made.
        self.assertTrue(all(r["method"] == "GET" for r in FakeAgentDoor.recorded))
        self.assertTrue(any(r["path"].startswith("/agent/history") for r in FakeAgentDoor.recorded))

    def test_dead_door_is_a_tool_error_not_a_crash(self):
        # Point the door at a closed port: the call must come back as isError, exit 0.
        shutil.rmtree(self.home)
        os.makedirs(self.home)
        pathlib.Path(self.home, "agent.json").write_text(json.dumps(
            {"url": "http://127.0.0.1:1", "token": FAKE_TOKEN}))
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "tako_windows", "arguments": {}}}) + "\n"
        proc = subprocess.run(
            [sys.executable, "-B", str(BRAIN / "tako_cli.py"), "mcp"],
            input=payload.encode("utf-8"), capture_output=True, cwd=self.home,
            env=self.env, timeout=15)
        self.assertEqual(proc.returncode, 0)
        reply = json.loads(proc.stdout.decode("utf-8").strip())
        self.assertTrue(reply["result"].get("isError"))
        self.assertIn("error", json.loads(reply["result"]["content"][0]["text"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)

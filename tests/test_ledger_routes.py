"""The ledger's HTTP doors in `routes.py`, over a real socket: three reads, three writes.

Run: python3 tests/test_ledger_routes.py. A made-up home keeps ledger.json apart from anything
real, and the server runs on an ephemeral port with a token of its own.

What this file is careful about:
- a fresh machine answers with empty arrays, not a 500 and not a made-up row;
- a refusal is a 400 with the ledger's own words, never a 200 that quietly dropped the field;
- twelve writers at once lose nothing: every task is on disk, and ledger.json still parses.
"""
import atexit
import json
import os
import pathlib
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
if "TAKO_HOME" not in os.environ:
    _home = tempfile.mkdtemp(prefix="tako-ledger-routes-test-")
    atexit.register(shutil.rmtree, _home, True)
    os.environ["TAKO_HOME"] = _home
sys.path.insert(0, str(ROOT / "Sources/brain"))

import ledger  # noqa: E402
import routes  # noqa: E402
import settings  # noqa: E402

TOKEN = "ledger-routes-test"


class LedgerRoutes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # The ledger doors never touch the companion, so a placeholder is enough to start the server.
        cls.port = routes.serve(object(), TOKEN, 0)
        cls.base = f"http://127.0.0.1:{cls.port}"

    def setUp(self):
        ledger._reset()
        file = settings.RUNTIME / "ledger.json"
        if file.exists():
            file.unlink()

    # ---- helpers ----

    def call(self, path, body=None, token=TOKEN, raw=None):
        """One request; returns (status, parsed JSON). A refusal is read, not raised."""
        url = f"{self.base}{path}{'&' if '?' in path else '?'}t={token}"
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        request = urllib.request.Request(url, data=data, method="POST" if data is not None else "GET",
                                         headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(request, timeout=15) as answer:
                return answer.status, json.loads(answer.read() or b"null")
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read() or b"null")

    def open(self, what, **fields):
        status, body = self.call("/ledger/open", {"what": what, **fields})
        self.assertEqual(status, 200, body)
        return body["task"]

    # ---- a fresh machine is empty, and says so ----

    def test_today_on_a_fresh_machine_is_two_empty_lists_not_a_500(self):
        status, body = self.call("/ledger/today")
        self.assertEqual(status, 200, body)
        self.assertEqual(body["due"], [])
        self.assertEqual(body["waiting"], [])
        # Nothing writes tasks yet: the door says so instead of leaving the panel to guess.
        self.assertIsNone(body["producer"])
        self.assertTrue(body["date"])

    def test_tasks_and_waiting_are_empty_lists_before_anything_is_opened(self):
        status, body = self.call("/ledger/tasks")
        self.assertEqual((status, body), (200, {"tasks": []}))
        status, body = self.call("/ledger/waiting")
        self.assertEqual(status, 200)
        self.assertEqual((body["for_owner"], body["on_others"]), ([], []))

    # ---- the reads answer the three lists ----

    def test_the_two_waiting_buckets_split_the_open_set(self):
        owner = self.open("决定周末去哪", created_by="owner", waiting_on="")
        other = self.open("等小林发样稿", created_by="owner", waiting_on="小林")
        tako = self.open("也许该整理一下聊天记录", created_by="tako", waiting_on="归档")
        status, body = self.call("/ledger/waiting")
        self.assertEqual(status, 200)
        self.assertEqual([t["id"] for t in body["for_owner"]], [owner["id"]])
        self.assertEqual(sorted(t["id"] for t in body["on_others"]), sorted([other["id"], tako["id"]]))
        # Nothing is in both, and the two together are every open task.
        self.assertFalse({owner["id"]} & {other["id"], tako["id"]})

    def test_tasks_can_be_narrowed_to_one_status(self):
        kept = self.open("还在办")
        gone = self.open("办完了")
        self.call("/ledger/finish", {"id": gone["id"], "evidence": "回执截图"})
        status, body = self.call("/ledger/tasks?status=open")
        self.assertEqual(status, 200)
        self.assertEqual([t["id"] for t in body["tasks"]], [kept["id"]])
        status, body = self.call("/ledger/tasks?status=done")
        self.assertEqual([t["id"] for t in body["tasks"]], [gone["id"]])
        self.assertEqual(body["tasks"][0]["evidence"], "回执截图")

    def test_today_carries_a_task_due_today_and_leaves_a_future_one_out(self):
        import datetime as dt
        today = dt.datetime.now(settings.ZONE).date().isoformat()
        later = (dt.datetime.now(settings.ZONE).date() + dt.timedelta(days=2)).isoformat()
        due_today = self.open("交房租", created_by="owner", due_at=today)
        self.open("年后再说", created_by="owner", due_at=later)
        status, body = self.call("/ledger/today")
        self.assertEqual(status, 200)
        self.assertEqual([t["id"] for t in body["due"]], [due_today["id"]])

    # ---- the writes ----

    def test_open_update_and_finish_move_one_task_through_its_life(self):
        task = self.open("把报价发出去", who_requested="主人", created_by="owner", waiting_on="主人")
        self.assertEqual(task["status"], "open")
        status, body = self.call("/ledger/update", {"id": task["id"], "waiting_on": "小林", "due_at": "2026-12-20"})
        self.assertEqual(status, 200, body)
        self.assertEqual((body["task"]["waiting_on"], body["task"]["due_at"]), ("小林", "2026-12-20"))
        status, body = self.call("/ledger/finish", {"id": task["id"], "evidence": "邮件已发"})
        self.assertEqual(status, 200, body)
        self.assertEqual((body["task"]["status"], body["task"]["evidence"]), ("done", "邮件已发"))

    # ---- refusals are 400 with the ledger's own words ----

    def test_bad_input_is_a_400_and_changes_nothing(self):
        cases = [
            ("/ledger/open", {"what": ""}, "what must not be empty"),
            ("/ledger/open", {"what": "有的事", "status": "done"}, "a new task starts open"),
            ("/ledger/open", {"what": "有的事", "nonsense": 1}, "unknown ledger fields"),
            ("/ledger/open", {"what": "有的事", "due_at": "下周三"}, "due_at is not ISO-8601"),
            ("/ledger/update", {"id": "t-nope", "what": "改一下"}, "unknown task"),
            ("/ledger/update", {"what": "没有 id"}, "id is required"),
            ("/ledger/update", {"id": "t-nope", "status": "halfway"}, "status must be one of"),
            ("/ledger/finish", {"id": "t-nope"}, "unknown task"),
            ("/ledger/finish", {"id": "t-nope", "sid": 1}, "unknown ledger fields"),
        ]
        for path, body, expected in cases:
            status, answer = self.call(path, body)
            self.assertEqual(status, 400, f"{path} {body} -> {answer}")
            self.assertFalse(answer["ok"])
            self.assertIn(expected, answer["error"], f"{path} {body}")
        # Nothing was written by any of those.
        self.assertEqual(self.call("/ledger/tasks")[1], {"tasks": []})

    def test_a_bad_status_in_the_query_is_a_400(self):
        status, body = self.call("/ledger/tasks?status=halfway")
        self.assertEqual(status, 400, body)
        self.assertIn("status must be one of", body["error"])

    def test_a_body_that_is_not_a_json_object_is_a_400_not_a_dropped_connection(self):
        status, body = self.call("/ledger/open", raw=b"{not json")
        self.assertEqual(status, 400, body)
        self.assertIn("body is not JSON", body["error"])
        status, body = self.call("/ledger/open", raw=b"[1, 2]")
        self.assertEqual(status, 400, body)
        self.assertIn("body must be a JSON object", body["error"])

    def test_every_door_needs_the_token(self):
        for path in ("/ledger/today", "/ledger/tasks", "/ledger/waiting"):
            self.assertEqual(self.call(path, token="wrong")[0], 403, path)
        for path in ("/ledger/open", "/ledger/update", "/ledger/finish"):
            self.assertEqual(self.call(path, {"what": "x", "id": "t-1"}, token="wrong")[0], 403, path)
        self.assertEqual(self.call("/ledger/tasks")[1], {"tasks": []})

    def test_an_unknown_ledger_path_is_a_404(self):
        self.assertEqual(self.call("/ledger/nope")[0], 404)
        self.assertEqual(self.call("/ledger/nope", {"what": "x"})[0], 404)

    # ---- many writers at once ----

    def test_twelve_writers_at_once_lose_nothing_and_leave_a_file_that_parses(self):
        total = 12
        said = []
        lock = threading.Lock()

        def writer(index):
            status, body = self.call("/ledger/open", {"what": f"并发写入 {index}", "created_by": "owner"})
            with lock:
                said.append((status, body))

        threads = [threading.Thread(target=writer, args=(index,)) for index in range(total)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        self.assertEqual([status for status, _ in said], [200] * total, said)
        status, body = self.call("/ledger/tasks?status=open")
        self.assertEqual(status, 200)
        self.assertEqual(len({task["id"] for task in body["tasks"]}), total)
        self.assertEqual(len({task["what"] for task in body["tasks"]}), total)

        # The file on disk is whole: one JSON array, every task in it, and nothing left half-written beside it.
        file = settings.RUNTIME / "ledger.json"
        rows = json.loads(file.read_text(encoding="utf-8"))
        self.assertEqual(len(rows), total)
        self.assertEqual(os.stat(file).st_mode & 0o777, 0o600)
        self.assertEqual([p.name for p in file.parent.glob(".ledger-*.tmp")], [])


if __name__ == "__main__":
    unittest.main()

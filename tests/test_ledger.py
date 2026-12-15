"""The open-task ledger (`ledger.py`): data and rules for what still has to be done, no door.

Run: python3 tests/test_ledger.py. A made-up home keeps the file apart from anything real.
"""
import atexit
import datetime as dt
import json
import os
import pathlib
import shutil
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
if "TAKO_HOME" not in os.environ:
    _home = tempfile.mkdtemp(prefix="tako-ledger-test-")
    atexit.register(shutil.rmtree, _home, True)
    os.environ["TAKO_HOME"] = _home
sys.path.insert(0, str(ROOT / "Sources/brain"))

import ledger  # noqa: E402
import settings  # noqa: E402

NOW = dt.datetime(2026, 12, 16, 12, 0, tzinfo=settings.ZONE)
TODAY = NOW.strftime("%Y-%m-%d")
PAST = (NOW - dt.timedelta(days=1)).strftime("%Y-%m-%d")
FUTURE = (NOW + dt.timedelta(days=2)).strftime("%Y-%m-%d")


class LedgerTest(unittest.TestCase):
    def setUp(self):
        # Start every test from an empty ledger in the same throwaway home.
        ledger._reset()
        file = settings.RUNTIME / "ledger.json"
        if file.exists():
            file.unlink()

    def test_open_task_defaults_created_by_to_tako(self):
        task = ledger.open_task("把 Q4 报价发出去", who_requested="主人")
        self.assertEqual(task["created_by"], "tako")
        self.assertEqual(task["status"], "open")
        self.assertEqual(task["due_at"], "")
        self.assertEqual(task["waiting_on"], "")

    # ---- the two hard rules ----

    def test_task_with_neither_waiting_on_nor_due_at_never_reminds(self):
        """Rule 1: both empty means no reminder point, whatever status or evidence say."""
        open_blank = ledger.open_task("心里记着一件事", evidence="frame-1")
        done_blank = ledger.open_task("已经做完的事")
        ledger.finish(done_blank["id"], evidence="frame-2")
        dropped_blank = ledger.open_task("放下的事")
        ledger.drop(dropped_blank["id"], evidence="frame-3")

        for task in (open_blank, done_blank, dropped_blank):
            self.assertFalse(ledger.remindable(task), f"{task['status']} blank task must not remind")
        reminded = {task["id"] for task in ledger.reminders()}
        self.assertNotIn(open_blank["id"], reminded)
        self.assertNotIn(done_blank["id"], reminded)
        self.assertNotIn(dropped_blank["id"], reminded)

    def test_tako_created_tasks_are_kept_out_of_waiting_for_owner(self):
        """Rule 2: a task Tako opened itself does not enter the 等你处理 bucket."""
        owner_task = ledger.open_task("等主人定", created_by="owner", waiting_on="主人")
        other_task = ledger.open_task("等小林发样稿", created_by="owner", waiting_on="小林")
        tako_task = ledger.open_task("也许该整理一下聊天记录", created_by="tako", waiting_on="归档")

        waiting = {task["id"] for task in ledger.waiting_for_owner()}
        others = {task["id"] for task in ledger.waiting_on_others()}
        self.assertIn(owner_task["id"], waiting)
        self.assertNotIn(tako_task["id"], waiting)
        # An owner-originated task held for someone outside the owner goes to the others bucket only.
        self.assertNotIn(other_task["id"], waiting)
        self.assertIn(other_task["id"], others)
        self.assertIn(tako_task["id"], others)

    def test_waiting_buckets_split_the_open_set_with_no_overlap(self):
        """The two buckets are mutually exclusive and cover every open task: union is all open,
        intersection is empty."""
        ledger.open_task("等主人回", created_by="owner", waiting_on="主人")
        ledger.open_task("等对方确认", created_by="owner", waiting_on="小林")
        ledger.open_task("自己记的跟进", created_by="tako", waiting_on="归档")
        done_task = ledger.open_task("已了结", created_by="owner", waiting_on="主人")
        ledger.finish(done_task["id"])

        owner_ids = {task["id"] for task in ledger.waiting_for_owner()}
        others_ids = {task["id"] for task in ledger.waiting_on_others()}
        open_ids = {task["id"] for task in ledger.tasks(status="open")}

        self.assertEqual(owner_ids | others_ids, open_ids)
        self.assertEqual(owner_ids & others_ids, set())
        self.assertNotIn(done_task["id"], owner_ids | others_ids)

    # ---- persistence ----

    def test_persisted_round_trip_reads_back_the_same_fields(self):
        first = ledger.open_task("发报价", who_requested="主人", waiting_on="对方确认",
                                 due_at=PAST, evidence="frame-1")
        second = ledger.open_task("跟进合同", created_by="owner", waiting_on="法务", due_at=TODAY)
        ledger.update(first["id"], evidence="frame-9")
        ledger.finish(second["id"], evidence="frame-4")

        raw = json.loads((settings.RUNTIME / "ledger.json").read_text(encoding="utf-8"))
        on_disk = {item["id"]: item for item in raw}
        self.assertEqual(set(on_disk), {first["id"], second["id"]})

        for live in ledger.tasks():
            disk = on_disk[live["id"]]
            for field in ("what", "who_requested", "waiting_on", "due_at", "status",
                          "evidence", "created_by"):
                self.assertEqual(live[field], disk[field], f"{live['id']} {field}")

    def test_atomic_write_leaves_no_temporary_residue(self):
        ledger.open_task("第一件", waiting_on="别人")
        second = ledger.open_task("第二件", due_at=TODAY)
        ledger.update(second["id"], evidence="frame-7")
        ledger.finish(second["id"])

        leftovers = [name for name in os.listdir(settings.RUNTIME)
                     if name.startswith(".ledger-") or name.endswith(".tmp")]
        self.assertEqual(leftovers, [])
        self.assertTrue((settings.RUNTIME / "ledger.json").exists())

    # ---- validation ----

    def test_unknown_field_status_creator_and_bad_deadline_raise(self):
        task = ledger.open_task("要校验的事", waiting_on="对方")

        with self.assertRaises(ValueError):
            ledger.update(task["id"], note="随意写的字段")
        with self.assertRaises(ValueError):
            ledger.update(task["id"], status="waiting")
        with self.assertRaises(ValueError):
            ledger.update(task["id"], created_by="bot")
        with self.assertRaises(ValueError):
            ledger.update(task["id"], due_at="soon")
        with self.assertRaises(ValueError):
            ledger.open_task("时间写坏了", due_at="32/13/99")
        with self.assertRaises(ValueError):
            ledger.open_task("")
        with self.assertRaises(ValueError):
            ledger.update("no-such-id", waiting_on="谁")

    # ---- deadlines and today ----

    def test_due_includes_today_and_past_but_not_the_future(self):
        past = ledger.open_task("昨天就该回的", due_at=PAST)
        today = ledger.open_task("今天要交的", due_at=TODAY)
        future = ledger.open_task("后天再说", due_at=FUTURE)

        due_ids = {task["id"] for task in ledger.due(NOW)}
        self.assertIn(past["id"], due_ids)
        self.assertIn(today["id"], due_ids)
        self.assertNotIn(future["id"], due_ids)

    def test_reminders_only_list_open_tasks(self):
        open_task = ledger.open_task("在等回复", waiting_on="小林")
        done_task = ledger.open_task("已了结", waiting_on="小林")
        ledger.finish(done_task["id"])
        dropped_task = ledger.open_task("不做了", waiting_on="小林")
        ledger.drop(dropped_task["id"])

        remind_ids = {task["id"] for task in ledger.reminders(NOW)}
        self.assertIn(open_task["id"], remind_ids)
        self.assertNotIn(done_task["id"], remind_ids)
        self.assertNotIn(dropped_task["id"], remind_ids)

    def test_today_groups_due_and_waiting(self):
        due_task = ledger.open_task("今天到期", due_at=TODAY)
        wait_task = ledger.open_task("等主人定", created_by="owner", waiting_on="主人")
        view = ledger.today(NOW)

        self.assertEqual({task["id"] for task in view["due"]}, {due_task["id"]})
        self.assertEqual({task["id"] for task in view["waiting"]}, {wait_task["id"]})

    def test_filters_by_status_and_created_by(self):
        owner_open = ledger.open_task("主人的事", created_by="owner", waiting_on="对方")
        tako_open = ledger.open_task("自己记的事", created_by="tako", waiting_on="对方")
        ledger.finish(owner_open["id"])

        self.assertEqual({t["id"] for t in ledger.tasks(status="open")}, {tako_open["id"]})
        self.assertEqual({t["id"] for t in ledger.tasks(created_by="owner")}, {owner_open["id"]})

        with self.assertRaises(ValueError):
            ledger.tasks(status="waiting")
        with self.assertRaises(ValueError):
            ledger.tasks(created_by="bot")


if __name__ == "__main__":
    unittest.main()

"""The portrait's feed: what counts as the owner speaking, how it adds up, and that writing a conversation feeds it.

The numbers come from `portrait.py` (upstream WechatVibe, unchanged): 100 texts before a type is offered, 30 evidence
texts per axis, a 0.2 margin. With no classifier wired the axes stay 未确定; a short sample is never turned into a letter.
"""
from __future__ import annotations

import json
import pathlib
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Sources/brain"))

import portrait  # noqa: E402
import portrait_feed  # noqa: E402
import records  # noqa: E402
import settings  # noqa: E402


class FeedAt(unittest.TestCase):
    """Every test gets its own Tako folder, the way the owner's folder is moved: `settings.OUTPUT_ROOT` is the one switch."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.old_root = settings.OUTPUT_ROOT
        settings.OUTPUT_ROOT = pathlib.Path(self.directory.name)
        self.addCleanup(setattr, settings, "OUTPUT_ROOT", self.old_root)

    def state(self):
        return json.loads((pathlib.Path(self.directory.name) / portrait_feed.FILE_NAME).read_text(encoding="utf-8"))


class Eligible(FeedAt):
    def test_a_sentence_the_owner_typed_counts(self):
        self.assertEqual(portrait_feed.eligible("今天有点累，先不聊了"), "今天有点累，先不聊了")

    def test_blank_and_punctuation_do_not(self):
        for text in ("", "   ", "\n\t ", "……", "🙂"):
            self.assertEqual(portrait_feed.eligible(text), "", text)

    def test_a_sticker_name_and_a_hand_over_note_do_not(self):
        self.assertEqual(portrait_feed.eligible("[微笑]"), "")
        self.assertEqual(portrait_feed.eligible("（系统提示，不是 麦希屿 说的：背景）"), "")

    def test_observe_only_counts_what_eligible_keeps(self):
        self.assertFalse(portrait_feed.observe("   "))
        self.assertFalse(portrait_feed.observe("[微笑]"))
        self.assertEqual(portrait_feed._read()["count"], 0)
        self.assertTrue(portrait_feed.observe("晚上吃面吧", at=1000.0))
        self.assertEqual(portrait_feed._read()["count"], 1)


class Counting(FeedAt):
    def test_the_count_and_its_span_are_kept_and_read_back(self):
        portrait_feed.observe("第一句", at=1000.0)
        portrait_feed.observe("第二句", at=1060.0)
        state = self.state()
        self.assertEqual(state["count"], 2)
        self.assertEqual(state["chars"], 6)
        self.assertEqual((state["first"], state["last"]), (1000.0, 1060.0))
        self.assertIsNone(state["error"])

    def test_the_file_is_the_owners_alone(self):
        portrait_feed.observe("只有我自己看", at=1000.0)
        path = pathlib.Path(self.directory.name) / portrait_feed.FILE_NAME
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)


class Report(FeedAt):
    def test_under_a_hundred_texts_nothing_is_named(self):
        for n in range(99):
            portrait_feed.observe(f"第{n}句", at=float(n))
        found = portrait_feed.report()
        self.assertEqual(found["validTexts"], 99)
        self.assertEqual(found["unlockAt"], portrait.MIN_PERSONALITY_MESSAGES)
        self.assertEqual(found["status"], "insufficient")
        self.assertIsNone(found["type"])
        for axis, values in found["axes"].items():
            self.assertEqual(values["preference"], "未确定", axis)
            self.assertEqual(values["evidenceCount"], 0, axis)

    def test_at_a_hundred_the_basis_is_partial_and_the_axes_still_wait_for_evidence(self):
        for n in range(100):
            portrait_feed.observe(f"第{n}句", at=float(n))
        found = portrait_feed.report()
        self.assertEqual(found["validTexts"], 100)
        self.assertEqual(found["status"], "partial")
        self.assertIsNone(found["type"], "no classifier evidence yet: a type here would be invented")
        self.assertEqual({axis: values["preference"] for axis, values in found["axes"].items()},
                         {"EI": "未确定", "SN": "未确定", "TF": "未确定", "JP": "未确定"})

    def test_an_empty_folder_reports_zero_rather_than_failing(self):
        found = portrait_feed.report()
        self.assertEqual(found["validTexts"], 0)
        self.assertEqual(found["status"], "insufficient")
        self.assertEqual(found["record"], str(pathlib.Path(self.directory.name) / portrait_feed.FILE_NAME))

    def test_lines_already_in_the_record_folder_count_even_with_no_count_file(self):
        """The first check after an update must not say zero while the owner's own record already holds their words."""
        now = time.time()
        chat = {"username": "wechat:2", "name": "窗口", "kind": "wechat"}
        records.save({"wechat:2": (chat, [{"role": "owner", "text": "这句是之前说的", "at": now},
                                         {"role": "tako", "text": "嗯。", "at": now + 1}])})
        (pathlib.Path(self.directory.name) / portrait_feed.FILE_NAME).unlink()
        self.assertEqual(portrait_feed.report()["validTexts"], 1)


class WritingAConversationFeedsThePortrait(FeedAt):
    """The real path: `records.save` is what writes a panel conversation to disk, and the owner's lines in it are counted."""

    def test_an_owner_line_counts_and_takos_answer_does_not(self):
        now = time.time()
        conversations = {"wechat:1": ({"username": "wechat:1", "name": "文件传输助手", "kind": "wechat"},
                                     [{"role": "owner", "text": "帮我看下这个报错", "at": now},
                                      {"role": "tako", "text": "看起来是端口占用了。", "at": now + 1},
                                      {"role": "owner", "text": "[微笑]", "at": now + 2},
                                      {"role": "owner", "text": "那要怎么改", "at": now + 3}])}
        records.save(conversations)
        self.assertTrue((pathlib.Path(self.directory.name) / "对话记录").is_dir(), "the record itself still gets written")
        found = portrait_feed.report()
        self.assertEqual(found["validTexts"], 2, "the two lines the owner typed; not Tako's answer, not the sticker")

    def test_the_same_conversation_written_twice_counts_once(self):
        now = time.time()
        event = {"role": "owner", "text": "重复保存不该重复计", "at": now}
        chat = {"username": "x", "name": "窗口", "kind": "wechat"}
        records.save({"x": (chat, [dict(event)])})
        records.save({"x": (chat, [dict(event)])})
        self.assertEqual(portrait_feed.report()["validTexts"], 1)


if __name__ == "__main__":
    unittest.main()

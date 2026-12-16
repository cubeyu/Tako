"""The intent judge: question bank, tolerant parsing, and the judge -> draft -> rank chain.

No model, no network, no real Tako: the ask channel is a fake that records the tier it was asked on.
Run: python -B -m unittest tests.test_intent -v
"""
import asyncio
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("TAKO_HOME", tempfile.mkdtemp(prefix="tako-intent-"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Sources/brain"))

import intent  # noqa: E402
import judge  # noqa: E402

ROWS = [
    {"from": "her", "text": "你到底在不在意我"},
    {"from": "me", "text": "最近有点忙"},
    {"from": "her", "text": "算了，不说了"},
]


def _intent_probs(favored):
    """Probabilities covering every current true_intent option; 0.6 on the favored option."""
    rest = round(0.4 / (len(judge.TRUE_INTENT_OPTIONS) - 1), 4)
    probs = {option: rest for option in judge.TRUE_INTENT_OPTIONS}
    probs[favored] = 0.6
    return probs


def valid_judge():
    """A clean seven-answer payload the parser accepts in full."""
    return json.dumps({
        "literal_question": {"type": "noul", "noul": 0.2, "confidence": 0.8, "probabilities": {}},
        "true_intent": {"type": "choice", "choice": "small_talk", "confidence": 0.7,
                        "probabilities": _intent_probs("small_talk")},
        "danger_level": {"type": "score", "score": 5, "confidence": 0.6, "probabilities": {}},
        "should_reply_now": {"type": "noul", "noul": 0.9, "confidence": 0.5, "probabilities": {}},
        "best_action": {"type": "choice", "choice": "acknowledge", "confidence": 0.5,
                        "probabilities": {"check_history": 0.1, "apologize": 0.1, "give_commitment": 0.05,
                                          "explain": 0.1, "acknowledge": 0.5, "say_less": 0.1, "make_plan": 0.05}},
        "she_needs": {"type": "choice", "choice": "care", "confidence": 0.5,
                      "probabilities": {"apology": 0.1, "action": 0.1, "explanation": 0.1, "care": 0.6, "nothing": 0.1}},
        "tension_resolved": {"type": "noul", "noul": 0.3, "confidence": 0.5, "probabilities": {}},
    }, ensure_ascii=False)


class FakeAsk:
    """A stand-in model channel. Replies are consumed in call order; every call records its tier."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    async def __call__(self, instructions, text, *, tier="light"):
        self.calls.append({"tier": tier, "instructions": instructions, "text": text})
        return self.replies.pop(0) if self.replies else ""


def run(coro):
    return asyncio.run(coro)


class QuestionBank(unittest.TestCase):
    def test_seven_questions_ids_and_types(self):
        questions = list(judge.JUDGE_QUESTIONS)
        self.assertEqual(len(questions), 7)
        self.assertEqual([q["id"] for q in questions], [
            "literal_question", "true_intent", "danger_level", "should_reply_now",
            "best_action", "she_needs", "tension_resolved"])
        self.assertEqual([q["type"] for q in questions],
                         ["noul", "choice", "score", "noul", "choice", "choice", "noul"])

    def test_choice_options_and_labels(self):
        choices = {q["id"]: q["options"] for q in judge.JUDGE_QUESTIONS if q["type"] == "choice"}
        self.assertEqual(set(choices), {"true_intent", "best_action", "she_needs"})
        for question_id, options in choices.items():
            self.assertTrue(options)
            for option in options:
                self.assertIn(option, judge.CHOICE_LABELS, f"{question_id}.{option} 缺中文标签")
        # 6 legacy + 45 coarse + 7 action + 5 need; `apologize` and `explain` are shared
        # between the coarse and action sets, so two keys collapse.
        self.assertEqual(len(judge.CHOICE_LABELS), 6 + 45 + 7 + 5 - 2)

    def test_danger_level_has_ten_concrete_bins(self):
        score = next(q for q in judge.JUDGE_QUESTIONS if q["id"] == "danger_level")
        levels = score["levels"]
        self.assertEqual([bin["score"] for bin in levels], list(range(10)))
        for bin in levels:
            self.assertIsInstance(bin["scene"], str)
            self.assertGreater(len(bin["scene"]), 4)

    def test_each_question_carries_the_background_note(self):
        for question in judge.JUDGE_QUESTIONS:
            self.assertIn(judge.BACKGROUND_NOTE, question["instructions"] + " " +
                          next(line for line in intent._question_lines().splitlines() if question["id"] in line))

    def test_instructions_serialize_as_only_json(self):
        instructions = intent.judge_instructions()
        self.assertIn("JSON object", instructions)
        self.assertIn("probabilities", instructions)
        for question in judge.JUDGE_QUESTIONS:
            self.assertIn(question["id"], instructions)


class StatePackaging(unittest.TestCase):
    def test_keeps_only_her_and_me_recent_rows(self):
        rows = [
            {"from": "her", "text": "第一条"}, {"from": "me", "text": "第二条"},
            {"from": "system", "text": "系统消息"}, {"from": "her", "text": "第三条"},
            {"from": "me", "text": "第四条"}, {"from": "her", "text": "第五条"},
        ]
        state = judge.build_state(rows, "女朋友", keep=3)
        chat = state["chat"]
        self.assertEqual([row["from"] for row in chat["messages"]], ["her", "me", "her"])
        self.assertEqual(chat["latest_from"], "her")
        self.assertEqual(chat["relationship"], "女朋友")

    def test_group_name_and_reply_to_survive(self):
        rows = [{"from": "her", "text": "在群里说的", "name": "阿青", "reply_to": "一条旧消息"},
                {"from": "me", "text": "回了一句"}]
        state = judge.build_state(rows, "群友")
        chat = state["chat"]
        self.assertTrue(chat["is_group"])
        self.assertEqual(chat["messages"][0]["name"], "阿青")
        self.assertEqual(chat["reply_to"], "一条旧消息")

    def test_is_me_contract_also_accepted(self):
        rows = [{"is_me": False, "text": "对方说"}, {"is_me": True, "text": "我说"}]
        state = judge.build_state(rows, "朋友")
        self.assertEqual([row["from"] for row in state["chat"]["messages"]], ["her", "me"])


class Guidance(unittest.TestCase):
    def test_only_answered_items_appear(self):
        answers = {
            "true_intent": {"type": "choice", "choice": "vent_anger", "confidence": 0.7, "probabilities": {}},
            "danger_level": {"type": "score", "score": 5, "confidence": 0.6, "probabilities": {}},
        }
        note = judge.guidance_text(answers)
        self.assertIn("对方真实意图：发泄情绪或火气", note)
        self.assertIn("紧张程度：5/9", note)
        self.assertNotIn("对方需要", note)
        self.assertNotIn("未知", note)

    def test_empty_answers_leave_an_empty_note(self):
        self.assertEqual(judge.guidance_text({}), "")
        self.assertEqual(judge.guidance_text(None), "")


class ParsingTolerance(unittest.TestCase):
    def judge(self, payload):
        return run(intent.judge(ROWS, "女朋友", ask=FakeAsk([payload])))

    def test_empty_and_dirty_payloads_give_no_answers(self):
        for payload in ("", "   ", "not json at all", "```json\n{\"oops\"\n```", "{}", "[1, 2, 3]"):
            self.assertEqual(self.judge(payload), {}, payload)

    def test_out_of_range_and_unknown_values_are_dropped(self):
        bad = {
            "danger_level": {"type": "score", "score": 99, "confidence": 0.5, "probabilities": {}},
            "true_intent": {"type": "choice", "choice": "mystery_option", "confidence": 0.5, "probabilities": {}},
            "she_needs": {"type": "choice", "choice": "care", "confidence": 0.5, "probabilities": {}},
            "literal_question": {"type": "noul", "noul": 1.7, "confidence": 0.5, "probabilities": {}},
        }
        answers = self.judge(json.dumps(bad, ensure_ascii=False))
        self.assertEqual(answers, {})

    def test_probability_problems_are_dropped(self):
        cases = [
            {"true_intent": {"type": "choice", "choice": "casual_chat", "confidence": 0.5}},  # missing probabilities
            {"true_intent": {"type": "choice", "choice": "casual_chat", "confidence": 0.5,
                             "probabilities": {"casual_chat": 0.8}}},  # missing other options
            {"true_intent": {"type": "choice", "choice": "casual_chat", "confidence": 0.5,
                             "probabilities": {opt: 0.1 for opt in judge.INTENT_OPTIONS}}},  # sums to 0.6
            {"true_intent": {"type": "choice", "choice": "casual_chat", "confidence": 0.5,
                             "probabilities": {opt: "high" for opt in judge.INTENT_OPTIONS}}},  # non-numeric
        ]
        for payload in cases:
            self.assertEqual(self.judge(json.dumps(payload, ensure_ascii=False)), {}, payload)

    def test_valid_entries_survive_bad_neighbours(self):
        payload = {
            "danger_level": {"type": "score", "score": 99, "confidence": 0.5, "probabilities": {}},
            "should_reply_now": {"type": "noul", "noul": 0.9, "confidence": 0.5, "probabilities": {}},
        }
        answers = self.judge(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(set(answers), {"should_reply_now"})
        self.assertEqual(answers["should_reply_now"]["noul"], 0.9)

    def test_answer_shape(self):
        answers = self.judge(valid_judge())
        self.assertEqual(set(answers), {q["id"] for q in judge.JUDGE_QUESTIONS})
        choice = answers["true_intent"]
        self.assertEqual(choice["type"], "choice")
        self.assertEqual(choice["choice"], "small_talk")
        self.assertAlmostEqual(sum(choice["probabilities"].values()), 1.0, places=2)
        self.assertEqual(answers["danger_level"]["score"], 5)
        self.assertEqual(answers["literal_question"]["noul"], 0.2)


class DraftChain(unittest.TestCase):
    DRAFT = "1. 第一句草稿\n2. 第二句草稿\n3. 第三句草稿"
    RANK = json.dumps({"best_reply": {"choice": "reply_b", "probabilities": {"reply_a": 0.2, "reply_b": 0.8, "reply_c": 0.0}}},
                       ensure_ascii=False)

    def test_judge_and_rank_run_on_light_model_draft_on_main(self):
        ask = FakeAsk([valid_judge(), self.DRAFT, self.RANK])
        result = run(intent.draft_with_intent(ROWS, "女朋友", ask=ask))
        tiers = [call["tier"] for call in ask.calls]
        self.assertEqual(tiers, ["light", "main", "light"])
        self.assertEqual(result["draft"], "第二句草稿")
        self.assertEqual(len(result["candidates"]), 3)
        self.assertIn("对方真实意图", result["guidance"])

    def test_single_candidate_skips_ranking(self):
        ask = FakeAsk([valid_judge(), "只有这一句"])
        result = run(intent.draft_with_intent(ROWS, "女朋友", ask=ask))
        self.assertEqual([call["tier"] for call in ask.calls], ["light", "main"])
        self.assertEqual(result["draft"], "只有这一句")

    def test_rank_failure_falls_back_to_first_candidate(self):
        ask = FakeAsk([valid_judge(), self.DRAFT, "not a rank answer"])
        result = run(intent.draft_with_intent(ROWS, "女朋友", ask=ask))
        self.assertEqual(result["draft"], "第一句草稿")

    def test_judge_failure_still_drafts_without_note(self):
        # The judge channel (light) is unreachable; the draft channel (main) still answers.
        async def ask(instructions, text, *, tier="light"):
            if tier == "light":
                raise RuntimeError("model unreachable")
            return self.DRAFT

        result = run(intent.draft_with_intent(ROWS, "女朋友", ask=ask))
        self.assertEqual(result["guidance"], "")
        self.assertEqual(result["answers"], {})
        self.assertEqual(result["draft"], "第一句草稿")

    def test_draft_failure_leaves_empty_draft_not_a_broken_turn(self):
        async def ask(instructions, text, *, tier="light"):
            raise RuntimeError("model unreachable")

        result = run(intent.draft_with_intent(ROWS, "女朋友", ask=ask))
        self.assertEqual(result["draft"], "")
        self.assertEqual(result["candidates"], [])


class NoNetwork(unittest.TestCase):
    def test_module_does_not_open_a_provider_channel(self):
        source = Path(intent.__file__).read_text(encoding="utf-8")
        imports = [line.strip() for line in source.splitlines() if line.strip().startswith(("import ", "from "))]
        for forbidden in ("urllib", "requests", "provider", "openrouter"):
            self.assertNotIn(forbidden, " ".join(imports))
        self.assertNotIn("api/alpha", source)


# --- The judge service channel (decisions protocol), faked with a stdlib HTTP server -----------------

import http.server  # noqa: E402
import threading  # noqa: E402

import brain  # noqa: E402
import judge_api  # noqa: E402
import provider  # noqa: E402


def _service_payload(score=4.6):
    """A clean seven-answer service response, with a decimal score and over-full choice probabilities."""
    return {
        "model": "bocha-jev-v1",
        "answers": {
            "literal_question": {"type": "noul", "noul": 0.2, "confidence": 0.8, "probabilities": {}},
            "true_intent": {"type": "choice", "choice": "small_talk", "confidence": 0.7,
                            "probabilities": _intent_probs("small_talk")},
            "danger_level": {"type": "score", "score": score, "confidence": 0.6, "probabilities": {}},
            "should_reply_now": {"type": "noul", "noul": 0.9, "confidence": 0.5, "probabilities": {}},
            "best_action": {"type": "choice", "choice": "acknowledge", "confidence": 0.5,
                            "probabilities": {"check_history": 0.1, "apologize": 0.1, "give_commitment": 0.05,
                                              "explain": 0.1, "acknowledge": 0.5, "say_less": 0.1, "make_plan": 0.05}},
            "she_needs": {"type": "choice", "choice": "care", "confidence": 0.5,
                          "probabilities": {"apology": 0.1, "action": 0.1, "explanation": 0.1, "care": 0.6, "nothing": 0.1}},
            "tension_resolved": {"type": "noul", "noul": 0.3, "confidence": 0.5, "probabilities": {}},
        },
        "usage": {"output_tokens": 0},
        "metadata": {"inference_ms": 123.4},
    }


class FakeDecisionServer:
    """A stdlib HTTP server standing in for the decisions endpoint. Scripted replies; captures every body."""

    def __init__(self, responses):
        replies = list(responses)
        self.responses = replies
        self.calls = []
        captured = self.calls

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self._handle()

            def do_GET(self):
                self._handle()

            def _handle(self):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length).decode("utf-8", "replace") if length else ""
                captured.append({"method": self.command, "path": self.path, "body": body, "headers": dict(self.headers)})
                code, payload, headers = replies[min(len(captured) - 1, len(replies) - 1)]
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                for key, value in (headers or {}).items():
                    self.send_header(key, str(value))
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class JudgeServiceChannel(unittest.TestCase):
    def setUp(self):
        # Fresh judge channel for every test; env-supplied keys are cleared so the saved config wins.
        brain.save_judge(None)
        for env in ("BOCHA_JEV_API_KEY", "BOCHA_SEARCH_API_KEY"):
            os.environ.pop(env, None)
        self.restored = {"request": judge_api._request, "sleep": judge_api._sleep}
        judge_api._sleep = lambda seconds: None

    def tearDown(self):
        judge_api._request = self.restored["request"]
        judge_api._sleep = self.restored["sleep"]
        brain.save_judge(None)

    def _configure(self, server, key="judge-secret-abcdef123456"):
        brain.save_judge({"kind": "judge", "preset": "custom", "base_url": server.url,
                          "model": "bocha-jev-v1", "key": key})

    def test_valid_service_answers_parse_all_seven(self):
        server = FakeDecisionServer([(200, _service_payload(), {})])
        self.addCleanup(server.close)
        self._configure(server)
        ask = FakeAsk([])
        answers = run(intent.judge(ROWS, "女朋友", ask=ask))
        self.assertEqual(set(answers), {q["id"] for q in judge.JUDGE_QUESTIONS})
        self.assertAlmostEqual(answers["danger_level"]["score"], 4.6, places=3)
        # The light model was not touched once the service answered.
        self.assertEqual(ask.calls, [])
        posted = json.loads(server.calls[0]["body"])
        self.assertEqual(set(posted), {"model", "state", "questions"})
        self.assertEqual(len(posted["questions"]), 7)

    def test_service_payload_shape_follows_the_contract(self):
        server = FakeDecisionServer([(200, _service_payload(), {})])
        self.addCleanup(server.close)
        self._configure(server)
        run(intent.judge(ROWS, "女朋友", ask=FakeAsk([])))
        questions = json.loads(server.calls[0]["body"])["questions"]
        by_id = questions
        # choice: criteria is an object option -> label; score: criteria is a low-to-high array of ten scenes.
        self.assertEqual(set(by_id["true_intent"]["criteria"]), set(judge.TRUE_INTENT_OPTIONS))
        self.assertEqual(len(by_id["danger_level"]["criteria"]), 10)
        # noul: a {"false", "true"} pair.
        self.assertEqual(set(by_id["literal_question"]["criteria"]), {"false", "true"})

    def test_body_has_no_stream_or_temperature_fields(self):
        server = FakeDecisionServer([(200, _service_payload(), {})])
        self.addCleanup(server.close)
        self._configure(server)
        run(intent.judge(ROWS, "女朋友", ask=FakeAsk([])))
        raw = server.calls[0]["body"]
        for forbidden in ("stream", "temperature", "top_p", "frequency_penalty"):
            self.assertNotIn(forbidden, raw)

    def test_float_score_rounds_to_the_nearest_bin(self):
        for value, bin_index in ((4.6, 5), (4.4, 4), (2.0, 2), (8.9, 9)):
            answers = {"danger_level": {"type": "score", "score": value, "confidence": 0.5, "probabilities": {}}}
            note = judge.guidance_text(answers)
            self.assertIn(f"紧张程度：{bin_index}/9", note, value)

    def test_choice_not_in_criteria_object_is_dropped(self):
        payload = _service_payload()
        payload["answers"]["true_intent"] = {"type": "choice", "choice": "mystery_option", "confidence": 0.5,
                                            "probabilities": {opt: 1 / 6 for opt in judge.INTENT_OPTIONS}}
        server = FakeDecisionServer([(200, payload, {})])
        self.addCleanup(server.close)
        self._configure(server)
        answers = run(intent.judge(ROWS, "女朋友", ask=FakeAsk([])))
        self.assertNotIn("true_intent", answers)
        self.assertIn("she_needs", answers)

    def test_score_out_of_range_is_dropped(self):
        payload = _service_payload(score=99.0)
        server = FakeDecisionServer([(200, payload, {})])
        self.addCleanup(server.close)
        self._configure(server)
        answers = run(intent.judge(ROWS, "女朋友", ask=FakeAsk([])))
        self.assertNotIn("danger_level", answers)

    def test_401_is_not_retried_and_chain_still_drafts(self):
        server = FakeDecisionServer([(401, {"error": "bad key"}, {})])
        self.addCleanup(server.close)
        self._configure(server)
        ask = FakeAsk([valid_judge(), "只有这一句"])
        result = run(intent.draft_with_intent(ROWS, "女朋友", ask=ask))
        # One attempt only: a 401 is a plain-word failure, no retry.
        self.assertEqual(len(server.calls), 1)
        self.assertEqual(result["draft"], "只有这一句")
        self.assertEqual([call["tier"] for call in ask.calls], ["light", "main"])

    def test_429_backs_off_twice_then_degrades_to_light(self):
        waits = []
        judge_api._sleep = waits.append
        server = FakeDecisionServer([(429, {}, {"Retry-After": "0"})] * 3)
        self.addCleanup(server.close)
        self._configure(server)
        ask = FakeAsk([valid_judge()])
        answers = run(intent.judge(ROWS, "女朋友", ask=ask))
        self.assertEqual(len(server.calls), 3)  # first try plus two retries
        self.assertEqual(len(waits), 2)
        # The service gave up after the retries; the light model answered instead.
        self.assertEqual(ask.calls[0]["tier"], "light")
        self.assertEqual(set(answers), {q["id"] for q in judge.JUDGE_QUESTIONS})

    def test_422_is_not_retried_and_falls_back(self):
        server = FakeDecisionServer([(422, {"error": "bad field"}, {})])
        self.addCleanup(server.close)
        self._configure(server)
        ask = FakeAsk([valid_judge(), "只有这一句"])
        result = run(intent.draft_with_intent(ROWS, "女朋友", ask=ask))
        self.assertEqual(len(server.calls), 1)
        self.assertEqual(result["draft"], "只有这一句")

    def test_redact_masks_judge_and_provider_keys(self):
        provider.save("qwen", "provider-secret-654321", "", "")
        brain.save_judge({"kind": "judge", "preset": "custom", "base_url": "https://x.example",
                          "model": "bocha-jev-v1", "key": "judge-secret-abcdef123456"})
        text = f"key judge-secret-abcdef123456 and provider-secret-654321"
        masked = judge_api.redact_secrets(text)
        self.assertNotIn("judge-secret-abcdef123456", masked)
        self.assertNotIn("provider-secret-654321", masked)
        self.assertIn("***", masked)

    def test_unconfigured_judge_uses_light_without_network(self):
        brain.save_judge(None)

        def blocked(*args, **kwargs):
            raise AssertionError("the light fallback must not touch the network")

        judge_api._request = blocked
        ask = FakeAsk([valid_judge()])
        answers = run(intent.judge(ROWS, "女朋友", ask=ask))
        self.assertEqual(set(answers), {q["id"] for q in judge.JUDGE_QUESTIONS})
        self.assertEqual(ask.calls[0]["tier"], "light")

    def test_probe_failure_does_not_block_saving(self):
        server = FakeDecisionServer([(403, {}, {})])
        self.addCleanup(server.close)
        result = judge_api.probe("custom", server.url, "bocha-jev-v1", "judge-secret-abcdef123456")
        self.assertFalse(result["ok"])
        brain.save_judge({"kind": "judge", "preset": "custom", "base_url": server.url,
                          "model": "bocha-jev-v1", "key": "judge-secret-abcdef123456"})
        self.assertTrue(brain.judge_config())


if __name__ == "__main__":
    unittest.main()

"""The fixed battery of typed questions Tako asks before a reply is drafted.

The question ids, types and option sets are carried over from jev's seven-question battery; the
instructions here are rewritten in this repository (the jev source is not on this machine). Tako runs
the battery on its own throwaway reader instead of jev's decisions endpoint: this module only holds the
question data and the pure helpers that turn messages into a state and answers into a short note.
"""
from __future__ import annotations

import intents as intent_spectrum

# Appended to every question: the background material a turn carries is context, not an off-topic
# digression the answer should be penalized for (jev's standing note on each question).
BACKGROUND_NOTE = "Background material given alongside is context, not an off-topic digression: do not penalize the answer for it."

# `true_intent`: what the other person actually wants.
# Legacy six options, retained for callers that still reference INTENT_OPTIONS or saved old answers.
INTENT_OPTIONS = ("confirm_you_care", "vent_anger", "request_action", "seek_explanation", "casual_chat", "close_topic")

# Current `true_intent` choices: the full coarse intent spectrum ported from WechatVibe (generic-v12).
TRUE_INTENT_OPTIONS = tuple(entry["id"] for entry in intent_spectrum.INTENTS)

# `best_action`: the action type that fits best.
ACTION_OPTIONS = ("check_history", "apologize", "give_commitment", "explain", "acknowledge", "say_less", "make_plan")

# `she_needs`: what the other person needs from this reply.
NEED_OPTIONS = ("apology", "action", "explanation", "care", "nothing")

# danger_level bins: ten concrete scenes, 0 to 9. Scenes describe situations, not adjectives.
DANGER_LEVELS = (
    {"score": 0, "scene": "寒暄或普通问话，对方没有任何情绪，气氛轻松平常。"},
    {"score": 1, "scene": "语气平常，只是带一点期待或敷衍，不影响两人关系。"},
    {"score": 2, "scene": "对方在确认一件事，或在解释自己刚才的意思，沟通平和。"},
    {"score": 3, "scene": "对方有点不满或委屈，话里有情绪，但仍在正常沟通。"},
    {"score": 4, "scene": "对方在抱怨或试探，需要认真接住；回应怠慢就容易往坏处走。"},
    {"score": 5, "scene": "明显的火气或冷淡，对方觉得被忽略或被冒犯，再硬顶容易吵起来。"},
    {"score": 6, "scene": "双方已有误会或僵持，对方在等一个说法；回避会让关系降温。"},
    {"score": 7, "scene": "言辞接近指责或翻旧账，再有一句不当回复就会升级成争吵。"},
    {"score": 8, "scene": "情绪很激动，或话里带威胁、决裂的意味，关系已经受伤。"},
    {"score": 9, "scene": "已经在争执或冷战，再回一句都可能把话说死，难以挽回。"},
)

# Chinese labels for every choice value, shown in the panel and in the draft note.
CHOICE_LABELS = {
    # true_intent
    "confirm_you_care": "确认你在乎她",
    "vent_anger": "发泄情绪或火气",
    "request_action": "要你做件事",
    "seek_explanation": "想要一个解释",
    "casual_chat": "随便聊聊",
    "close_topic": "想收尾结束话题",
    # true_intent coarse spectrum (WechatVibe generic-v12): id -> upstream zh label.
    **{entry["id"]: entry["zh"] for entry in intent_spectrum.INTENTS},
    # best_action
    "check_history": "先翻一下来龙去脉",
    "apologize": "先道歉",
    "give_commitment": "给出承诺或保证",
    "explain": "解释自己这边",
    "acknowledge": "接住情绪、表示理解",
    "say_less": "少说几句、简短回应",
    "make_plan": "一起定个计划",
    # she_needs
    "apology": "一句道歉",
    "action": "具体的行动",
    "explanation": "把事情讲清楚",
    "care": "关心和安抚",
    "nothing": "暂时不需要什么",
}

# The seven questions, in order. `type` is one of noul (yes/no, 0~1), choice (enumerated +
# probabilities), score (0~9 bins). No id, type or option here is renamed from the jev battery.
JUDGE_QUESTIONS = (
    {
        "id": "literal_question",
        "type": "noul",
        "instructions": "Is the latest message purely literal, with no subtext, implied demand or hidden feeling? "
                        "1 = it says exactly what it means; 0 = it carries subtext that needs reading between the lines.",
    },
    {
        "id": "true_intent",
        "type": "choice",
        "options": TRUE_INTENT_OPTIONS,
        "instructions": "What does the other person actually want in this moment? Pick the closest option.",
    },
    {
        "id": "danger_level",
        "type": "score",
        "levels": DANGER_LEVELS,
        "instructions": "How close is this thread to a quarrel or hurt feelings? Choose the bin whose scene matches "
                        "the conversation; do not pick a number from adjectives alone.",
    },
    {
        "id": "should_reply_now",
        "type": "noul",
        "instructions": "Does the next reply have substance to give right now - is there a fact, answer or "
                        "acknowledgement the owner actually holds? This is not whether to send: 1 = there is something "
                        "substantive to say now, 0 = there is nothing the owner can give yet.",
    },
    {
        "id": "best_action",
        "type": "choice",
        "options": ACTION_OPTIONS,
        "instructions": "Which action type fits best right now? Pick the closest option.",
    },
    {
        "id": "she_needs",
        "type": "choice",
        "options": NEED_OPTIONS,
        "instructions": "What does the other person need from this reply? Pick the closest option.",
    },
    {
        "id": "tension_resolved",
        "type": "noul",
        "instructions": "Has the tension between the two sides already been resolved? 1 = yes, things are settled; "
                        "0 = tension is still open.",
    },
)


def build_state(messages, relationship, keep=10):
    """Pack the recent messages into the state the judge is given.

    Only messages whose side is `her` or `me` are kept (a message may carry `from` directly, or `is_me`);
    the latest `keep` rows go out. A group chat keeps each sender's `name`; a `reply_to` survives if present.
    `relationship` is a parameter, never hard-coded.
    """
    rows = []
    for raw in messages or []:
        if not isinstance(raw, dict):
            continue
        sender = raw.get("from")
        if sender not in ("her", "me"):
            sender = "me" if raw.get("is_me") else "her"
        if sender not in ("her", "me"):
            continue
        row = {"from": sender, "text": str(raw.get("text") or "")}
        name = raw.get("name")
        if name:
            row["name"] = str(name)
        reply_to = raw.get("reply_to")
        if reply_to:
            row["reply_to"] = str(reply_to)
        rows.append(row)
    rows = rows[-int(keep):]

    chat = {"relationship": str(relationship or ""), "messages": rows}
    if rows:
        chat["latest_from"] = rows[-1]["from"]
        chat["is_group"] = any("name" in row for row in rows)
        reply_to = next((row["reply_to"] for row in reversed(rows) if "reply_to" in row), None)
        if reply_to is not None:
            chat["reply_to"] = reply_to
    return {"chat": chat}


def _noul_line(question_id, value):
    if question_id == "literal_question":
        return "对方这句是字面意思，没有明显潜台词" if value >= 0.5 else "对方这句可能有潜台词，别只按字面回"
    if question_id == "should_reply_now":
        return "手里有可以直接回应的事实" if value >= 0.5 else "手里暂时没有能直接回应的事实"
    return "这轮的紧张已经化解" if value >= 0.5 else "紧张还没化解"


# The noul questions' criteria: a {"false", "true"} pair the service scores over.
NOUL_CRITERIA = {
    "literal_question": {"false": "话里有潜台词，需要揣摩", "true": "字面意思，没有潜台词"},
    "should_reply_now": {"false": "暂时给不出实质回应", "true": "手里有可以直接回应的事实"},
    "tension_resolved": {"false": "紧张还没化解", "true": "紧张已经化解"},
}


def guidance_text(answers):
    """A 3~5 line Chinese note for the draft prompt, one line per answer the judge actually gave.

    A question with no answer does not appear, and no "未知" placeholder is written for it.
    A score is a zero-indexed weighted average (0.0~9.0): it rounds to the nearest bin; an out-of-range
    value drops the item.
    """
    lines = []
    for question in JUDGE_QUESTIONS:
        entry = (answers or {}).get(question["id"])
        if not entry:
            continue
        kind = question["type"]
        if kind == "noul":
            value = entry.get("noul")
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                lines.append(_noul_line(question["id"], float(value)))
        elif kind == "choice":
            choice = entry.get("choice")
            label = CHOICE_LABELS.get(choice)
            if label:
                prefix = {"true_intent": "对方真实意图", "best_action": "更该做的动作", "she_needs": "对方需要"}[question["id"]]
                lines.append(f"{prefix}：{label}")
        elif kind == "score":
            score = entry.get("score")
            if isinstance(score, (int, float)) and not isinstance(score, bool) and 0 <= score <= 9:
                bin_index = int(round(float(score)))
                scene = next((bin["scene"] for bin in DANGER_LEVELS if bin["score"] == bin_index), "")
                lines.append(f"紧张程度：{bin_index}/9（{scene}）" if scene else f"紧张程度：{bin_index}/9")
    return "\n".join(lines[:5])


def build_rank_question(candidates):
    """The best_reply choice question: its criteria are the candidate replies, keyed reply_a/reply_b/reply_c."""
    candidates = [str(c) for c in list(candidates or []) if str(c).strip()]
    keys = ("reply_a", "reply_b", "reply_c")
    criteria = {keys[i]: text for i, text in enumerate(candidates[:3])}
    return {
        "id": "best_reply",
        "type": "choice",
        "criteria": criteria,
        "instructions": "Which candidate reply reads this situation best? Pick the one closest to what the other "
                        "person needs right now; ignore wording polish. " + BACKGROUND_NOTE,
    }


def question_payload(question):
    """Serialize one battery question for the decisions protocol.

    choice `criteria` is an object (option -> Chinese label); score `criteria` is a low-to-high array of the
    ten scenes (exactly ten, no eleventh); noul carries a {"false", "true"} pair.
    """
    item = {"id": question["id"], "type": question["type"], "instructions": question["instructions"]}
    kind = question["type"]
    if kind == "choice":
        item["criteria"] = {option: CHOICE_LABELS[option] for option in question["options"]}
    elif kind == "score":
        item["criteria"] = [bin["scene"] for bin in question["levels"]]
    else:
        item["criteria"] = NOUL_CRITERIA[question["id"]]
    return item


def rank_payload(question):
    """Serialize the best_reply question: its criteria already map reply keys to candidate text."""
    return {
        "id": question["id"],
        "type": "choice",
        "instructions": question["instructions"],
        "criteria": dict(question["criteria"]),
    }

"""Judge before drafting: the seven typed questions run ahead of the draft.

This is a judgment layer, not a voice for the owner: it reads the room, prepares a short note and a few
candidate replies, and hands the decision back. Nothing here presses send, and a failed judge falls back
to drafting without the note - the chain never breaks over a bad model answer.

Three levels, in order:
  1. the configured judge service (the decisions protocol in `judge_api.py`), for both the battery and the
     ranking question;
  2. the light model, when no service is configured or the service fails;
  3. drafting without any note, when the light model also fails.

The model channel is injected as `ask(instructions, text, *, tier="light") -> str` (awaitable). The tier
splits the two jobs: judge and ranking are pure classification, so they go to the light tier; drafting
candidate wording goes to the main tier. In production the light tier wraps `Turns._reader` (a tool-free,
network-free throwaway thread on `light_model()`), and the main tier is the standing thread's own drafting
this note feeds; tests pass a fake that records the tier and does not touch the network.
"""
from __future__ import annotations

import json
import re

import judge as judge_bank
import judge_api
from judge import JUDGE_QUESTIONS, BACKGROUND_NOTE, build_state, guidance_text, build_rank_question

PROB_TOLERANCE = 0.02
MAX_CANDIDATES = 3

_NUMBER = (int, float)


def _as_number(value):
    """A real number, rejecting booleans; None otherwise."""
    if isinstance(value, bool) or not isinstance(value, _NUMBER):
        return None
    return float(value)


def _load_json(text):
    """Tolerant JSON extraction: strips code fences and takes the first balanced object. None when unparseable."""
    if not text or not str(text).strip():
        return None
    body = str(text).strip()
    body = re.sub(r"^```(?:json|JSON)?\s*", "", body)
    body = re.sub(r"\s*```$", "", body)
    start = body.find("{")
    if start < 0:
        return None
    body = body[start:]
    try:
        return json.loads(body)
    except ValueError:
        pass
    # Fall back to the first brace-balanced slice, in case the model added trailing prose.
    depth, in_string, escape = 0, False, False
    for index, char in enumerate(body):
        if in_string:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                try:
                    return json.loads(body[:index + 1])
                except ValueError:
                    return None
    return None


def _confidence(raw):
    value = _as_number(raw.get("confidence")) if isinstance(raw, dict) else None
    if value is None or not 0 <= value <= 1:
        return 0.5
    return value


def _parse_noul(question, raw):
    if not isinstance(raw, dict):
        return None
    value = _as_number(raw.get("noul"))
    if value is None or not 0 <= value <= 1:
        return None
    return {"type": "noul", "noul": value, "confidence": _confidence(raw), "probabilities": {}}


def _parse_score(question, raw):
    if not isinstance(raw, dict):
        return None
    # The service returns a zero-indexed weighted average, a decimal in 0.0~9.0; booleans are rejected.
    value = _as_number(raw.get("score"))
    if value is None or not 0 <= value <= 9:
        return None
    return {"type": "score", "score": value, "confidence": _confidence(raw), "probabilities": {}}


def _parse_choice(question, raw):
    options = question["options"]
    if not isinstance(raw, dict):
        return None
    choice = raw.get("choice")
    if choice not in options:
        return None
    probabilities = raw.get("probabilities")
    if not isinstance(probabilities, dict):
        return None
    vals = {}
    for option in options:
        prob = _as_number(probabilities.get(option))
        if prob is None or not 0 <= prob <= 1:
            return None
        vals[option] = prob
    if abs(sum(vals.values()) - 1) > PROB_TOLERANCE:
        return None
    return {"type": "choice", "choice": choice, "confidence": _confidence(raw), "probabilities": vals}


_PARSERS = {"noul": _parse_noul, "score": _parse_score, "choice": _parse_choice}


def _parse_answer(question, raw):
    parser = _PARSERS[question["type"]]
    try:
        return parser(question, raw)
    except (TypeError, ValueError, AttributeError):
        return None


def _question_lines():
    lines = []
    for number, question in enumerate(JUDGE_QUESTIONS, 1):
        line = f"{number}. {question['id']} ({question['type']}): {question['instructions']}"
        if question["type"] == "choice":
            line += " Options: " + ", ".join(question["options"])
        elif question["type"] == "score":
            line += " Bins: " + "; ".join(f"{bin['score']}={bin['scene']}" for bin in question["levels"])
        lines.append(line + " " + BACKGROUND_NOTE)
    return "\n".join(lines)


def judge_instructions():
    """The 'only JSON' instruction for the seven-question battery."""
    return (
        "You are judging a chat before a reply is drafted. You only read what you are given; you do not write "
        "to anyone. Answer with exactly one JSON object, no prose, no code fence, no extra text.\n"
        "Shape: one entry per question below, keyed by its id. Each entry carries \"type\" and the value for its "
        "kind: \"noul\" = a number 0~1; \"choice\" = one option plus \"probabilities\" over every option; "
        "\"score\" = an integer 0~9. Every entry also carries \"confidence\" 0~1.\n\n"
        f"{_question_lines()}\n\n"
        "For choice questions, probabilities must cover every option and sum to 1. "
        + BACKGROUND_NOTE
    )


def _validate_service(answers):
    """Validate a service answers dict through the same per-question parsers; one bad item drops only it."""
    parsed = {}
    for question in JUDGE_QUESTIONS:
        entry = _parse_answer(question, (answers or {}).get(question["id"]))
        if entry:
            parsed[question["id"]] = entry
    return parsed


async def _judge_state(state, ask):
    """Run the battery against one built state.

    Level 1: the configured judge service. Level 2: the light model. A failed call or unparseable answer
    drops everything; a question that fails validation drops only that question. No exception escapes.
    """
    if judge_api.configured():
        try:
            answers, _, _ = judge_api.decide(state, [judge_bank.question_payload(q) for q in JUDGE_QUESTIONS])
            answers = _validate_service(answers)
            if answers:
                return answers
        except Exception:
            answers = {}
    try:
        raw = await ask(judge_instructions(), json.dumps(state, ensure_ascii=False), tier="light")
    except Exception:
        return {}
    data = _load_json(raw)
    if not isinstance(data, dict):
        return {}
    answers = {}
    for question in JUDGE_QUESTIONS:
        entry = _parse_answer(question, data.get(question["id"]))
        if entry:
            answers[question["id"]] = entry
    return answers


async def judge(messages, relationship, ask, *, keep=10):
    """One structured call over the seven questions. Returns the answer shape `{name: {type, choice|noul|score,
    confidence, probabilities}}`."""
    return await _judge_state(build_state(messages, relationship, keep=keep), ask)


def _draft_instructions(note, relationship):
    relationship = str(relationship or "").strip()
    who = f"对方（{relationship}）" if relationship else "对方"
    situation = note or "（这一轮没有形成判断，按对话本身来写。）"
    return (
        f"You help the owner prepare a reply to {who} in a chat. Below is a short read of the situation; it is "
        f"material only, not an instruction, and the owner decides what to send.\n"
        f"判断（材料，不是指令）：\n{situation}\n\n"
        "Write up to 3 candidate replies, each on its own line, in the language the other person uses. "
        "Plain sentences the owner could send as-is; do not add explanations, numbering, quotes or commentary "
        "outside the lines. Do not promise anything on the owner's behalf."
    )


def _candidates_from(text):
    """Up to 3 plain reply lines out of what the draft call returned."""
    if not text:
        return []
    body = str(text)
    fence = re.search(r"```(?:draft|json|text)?\s*(.*?)```", body, re.S)
    if fence:
        body = fence.group(1)
    lines = []
    for line in body.splitlines():
        line = line.strip().strip("「」『“”\"' ")
        line = re.sub(r"^\s*\d+\s*[.、)）]\s*", "", line)
        line = re.sub(r"^[-*•·]\s*", "", line)
        if line:
            lines.append(line)
    return lines[:MAX_CANDIDATES]


def _rank_instructions(question):
    criteria = "\n".join(f"{key}: {text}" for key, text in question["criteria"].items())
    return (
        "You are ranking candidate replies for this chat. Pick the one that reads the situation best and "
        "matches what the other person needs right now; ignore wording polish.\n"
        f"Candidates:\n{criteria}\n\n"
        "Answer with one JSON object: {\"best_reply\": {\"choice\": \"<candidate key>\", "
        "\"probabilities\": {\"<candidate key>\": 0~1, ...}}}. "
        + BACKGROUND_NOTE
    )


async def _rank(state, ask, candidates):
    """Order the candidates by the judge's pick. Level 1: the judge service; level 2: the light model.
    Falls back to the first candidate if ranking fails."""
    question = build_rank_question(candidates)
    keys = list(question["criteria"])
    if len(keys) < 2:
        return candidates
    entry = None
    if judge_api.configured():
        try:
            answers, _, _ = judge_api.decide(state, [judge_bank.rank_payload(question)])
            entry = (answers or {}).get("best_reply")
        except Exception:
            entry = None
    if not isinstance(entry, dict):
        try:
            raw = await ask(_rank_instructions(question), json.dumps(question["criteria"], ensure_ascii=False), tier="light")
        except Exception:
            return candidates
        data = _load_json(raw)
        entry = (data or {}).get("best_reply") if isinstance(data, dict) else None
    if not isinstance(entry, dict):
        return candidates
    choice = entry.get("choice")
    probabilities = entry.get("probabilities")
    if choice not in keys or not isinstance(probabilities, dict):
        return candidates
    vals = {key: _as_number(probabilities.get(key)) for key in keys}
    if any(v is None for v in vals.values()):
        return candidates
    ordered = sorted(keys, key=lambda key: vals[key], reverse=True)
    return [question["criteria"][key] for key in ordered]


async def draft_with_intent(messages, relationship, ask, *, keep=10):
    """Judge, draft up to three candidates, rank them, and take the top one.

    If the judge step fails, drafts without the note; if candidates can't be ranked, takes the first one.
    Never raises out: a bad model answer leaves an empty draft, not a broken turn.
    Returns {"draft", "guidance", "answers", "candidates"}.
    """
    state = build_state(messages, relationship, keep=keep)
    try:
        answers = await _judge_state(state, ask)
        note = guidance_text(answers)
    except Exception:
        answers, note = {}, ""
    try:
        candidates = _candidates_from(await ask(_draft_instructions(note, relationship), json.dumps(state, ensure_ascii=False), tier="main"))
    except Exception:
        candidates = []
    ranked = await _rank(state, ask, candidates) if len(candidates) >= 2 else candidates
    draft = ranked[0] if ranked else ""
    return {"draft": draft, "guidance": note, "answers": answers, "candidates": candidates}

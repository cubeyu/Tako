"""The judge → draft → rank chain: questions the reader can answer, parsing the answers, and the
short chain that runs the battery on a light reader, drafts on the owner's main model, ranks the
candidates on the light reader. The chain talks only through `judge_api` and a fake ask channel; it
opens no provider connection of its own.

The reader speaks plain text. A valid answer body is one JSON object with the battery's seven answer
fields, tolerating fences, prose around it, trailing prose, and the model's own prefixes. Anything it
cannot parse gives empty answers, never a raise.
"""
from __future__ import annotations

import contextlib
import json
import re

import judge
import judge_api

# The seven answer fields in battery order. Each entry keeps only the shape the chain consumes.
ANSWER_IDS = tuple(question["id"] for question in judge.JUDGE_QUESTIONS)

# Ranking answer: the one chosen candidate among reply_a/reply_b/reply_c.
RANK_KEY = "best_reply"

# The service fallback: when the judge channel answered, the light reader is not asked again; its tier
# is recorded as `service` so the chain's own tier bookkeeping stays honest.
SERVICE_TIER = "service"


def _question_lines():
    """The serialized battery questions: one line per question, for a reader that reads text.

    The line is `id <type>: instructions` plus the option labels (choice), the ten scenes (score), or
    the false/true pair (noul). The whole battery's fixed, so the strings here are built once and kept
    alongside `judge.JUDGE_QUESTIONS`.
    """
    lines = []
    for question in judge.JUDGE_QUESTIONS:
        kind = question["type"]
        if kind == "choice":
            options = "; ".join(f"{option}={judge.CHOICE_LABELS[option]}" for option in question["options"])
            line = f"{question['id']} <choice>: {question['instructions']} 选项: {options}"
        elif kind == "score":
            scenes = "；".join(f"{bin['score']}={bin['scene']}" for bin in question["levels"])
            line = f"{question['id']} <score>: {question['instructions']} 档位: {scenes}"
        else:
            pair = judge.NOUL_CRITERIA[question["id"]]
            line = f"{question['id']} <noul>: {question['instructions']} 0={pair['false']}; 1={pair['true']}"
        lines.append(line)
    return lines


def question_lines():
    return list(_question_lines())


def judge_instructions():
    """What the reader is told before answering the battery. Plain text; the answer expected is one
    JSON object with the seven fields (the reader is told the field names and the allowed shapes)."""
    return (
        "You are the other-side judge in a chat between two people. Read the conversation state and "
        "answer the seven questions below. Reply with exactly one JSON object; no prose, no code fence. "
        "Every probabilities map must be a plain {option: number} with the option value exactly as listed, "
        "numbers between 0 and 1, summing to 1.\n\n"
        + "\n".join(question_lines())
    )


def rank_instructions(candidates):
    """The ranking question alone, its candidates the actual replies this turn."""
    question = judge.build_rank_question(candidates)
    options = "; ".join(f"{key}={text}" for key, text in question["criteria"].items())
    return (
        "Pick the single best reply for the situation. Reply with exactly one JSON object, no prose, no "
        "code fence; the probabilities map must be a plain {option: number} summing to 1.\n"
        f"{question['id']} <choice>: {question['instructions']} 选项: {options}"
    )


def _strip_answer(body):
    """From a plain-text reply, pull the first JSON object; fences, prose before/after, and a leading
    `{`-on-its-own-line are tolerated. What stays after the object is ignored."""
    if not body:
        return ""
    text = body.strip()
    text = re.sub(r"^```(?:json|JSON)?\s*", "", text)
    text = re.sub(r"\s*```$", "", text)
    start = text.find("{")
    if start < 0:
        return ""
    depth, in_string, escape = 0, False, False
    for index, char in enumerate(text[start:], start):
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
                return text[start:index + 1]
    return ""


def _as_probabilities(entry, options):
    """A probabilities map kept only if every listed option is present and the values are plain numbers
    in (0, 1] summing to 1 (tolerance for rounding). Missing options, non-numeric, or a wrong sum
    drops the whole entry.
    """
    raw = entry.get("probabilities")
    if not isinstance(raw, dict) or not options:
        return None
    probabilities = {}
    total = 0.0
    for option in options:
        value = raw.get(option)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        if not (0 <= float(value) <= 1):
            return None
        probabilities[option] = float(value)
        total += float(value)
    if abs(total - 1.0) > 0.05:
        return None
    return probabilities


def _parse_noul(entry, question):
    value = entry.get("noul")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    value = float(value)
    if not (0 <= value <= 1):
        return None
    return {"type": "noul", "noul": value, "confidence": _confidence(entry), "probabilities": {}}


def _parse_choice(entry, question):
    choice = entry.get("choice")
    options = tuple(question["options"])
    if choice not in options:
        return None
    probabilities = _as_probabilities(entry, options)
    if probabilities is None:
        return None
    return {"type": "choice", "choice": choice, "confidence": _confidence(entry), "probabilities": probabilities}


def _parse_score(entry, question):
    score = entry.get("score")
    if isinstance(score, bool) or not isinstance(score, (int, float)):
        return None
    score = float(score)
    if not (0 <= score <= 9):
        return None
    return {"type": "score", "score": score, "confidence": _confidence(entry), "probabilities": {}}


def _confidence(entry):
    raw = entry.get("confidence")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None
    return float(raw) if 0 <= float(raw) <= 1 else None


def parse_answers(body):
    """Parse a reader's plain-text reply into the seven answer entries.

    Each entry is kept only if its type and values are in range and its probabilities are complete.
    A choice the reader invented, a score out of 0~9, or an out-of-range noul drops that question; the
    other answers survive. An unparseable body gives `{}`.
    """
    object_text = _strip_answer(body)
    if not object_text:
        return {}
    with contextlib.suppress(ValueError, TypeError, AttributeError):
        raw = json.loads(object_text)
    else:
        parsed = {}
        if isinstance(raw, dict):
            for question in judge.JUDGE_QUESTIONS:
                entry = raw.get(question["id"])
                if not isinstance(entry, dict):
                    continue
                kind = question["type"]
                kept = (_parse_noul(entry, question) if kind == "noul" else
                        _parse_choice(entry, question) if kind == "choice" else
                        _parse_score(entry, question))
                if kept:
                    parsed[question["id"]] = kept
        return parsed
    return {}


def _parse_rank(body, candidates):
    """The ranking answer: one chosen candidate among the actual ones; a wrong choice falls back to None."""
    question = judge.build_rank_question(candidates)
    options = tuple(question["criteria"].keys())
    raw = json.loads(_strip_answer(body)) if _strip_answer(body) else {}
    entry = raw.get(RANK_KEY) if isinstance(raw, dict) else None
    if not isinstance(entry, dict):
        return None
    choice = entry.get("choice")
    probabilities = _as_probabilities(entry, options) if choice in options else None
    if choice not in options or probabilities is None:
        return None
    return {"choice": choice, "probabilities": probabilities}


def _candidate_texts(text):
    """Split a draft reply into numbered candidates. The reader is asked for `1. ... 2. ... 3. ...`;
    any numbering the reader used is accepted. A bare line without a number is kept as its own candidate.
    """
    lines = [line.strip() for line in str(text).splitlines() if line.strip()]
    candidates, current = [], None
    number = re.compile(r"^\s*(\d+)[.、)]\s*(.*)$")
    for line in lines:
        match = number.match(line)
        if match:
            current = match.group(2).strip()
            if current:
                candidates.append(current)
        elif line:
            candidates.append(line)
    return [candidate for candidate in candidates if candidate]


def _pick_ranked(rank, candidates):
    """Map the chosen reply key back to the candidate text; a missing key falls back to the first."""
    if not candidates:
        return ""
    question = judge.build_rank_question(candidates)
    keys = tuple(question["criteria"].keys())
    choice = (rank or {}).get("choice")
    if choice in keys:
        index = keys.index(choice)
        if index < len(candidates):
            return candidates[index]
    return candidates[0]


async def judge(messages, relationship, ask=None):
    """Run the seven-question battery on the auxiliary channel.

    Order: the configured judge service first; if it is unconfigured, fails, or returns nothing usable,
    the light-model reader (the `ask` channel). A service answer is recorded on tier `service`, so the
    fallback only runs when the service gave no answers.

    Returns the parsed `answers` dict (empty when nothing usable came back) and the tier the last
    answer came from. The chain never raises here.
    """
    state = judge.build_state(messages, relationship)
    questions = [judge.question_payload(question) for question in judge.JUDGE_QUESTIONS]
    answers, tier = {}, None

    if judge_api.configured():
        service_answers, _, error = judge_api.decide(state, questions)
        if not error:
            kept = {}
            for question in judge.JUDGE_QUESTIONS:
                entry = service_answers.get(question["id"])
                if isinstance(entry, dict):
                    # The service answers are already in battery shape; re-validate them here so an out-of-range
                    # or malformed service field does not reach the chain.
                    kind = question["type"]
                    parsed = (_parse_noul(entry, question) if kind == "noul" else
                              _parse_choice(entry, question) if kind == "choice" else
                              _parse_score(entry, question))
                    if parsed:
                        kept[question["id"]] = parsed
            if kept:
                answers, tier = kept, SERVICE_TIER

    if not answers and ask is not None:
        body = await ask(judge_instructions(), state, tier="light")
        answers = parse_answers(body)
        if answers:
            tier = "light"
    return answers, tier


def _draft_instructions(candidates_hint, guidance):
    """What the main model is told when drafting: pick from the context, write the numbered replies.
    The guidance line is the judge's note; empty when the judge gave nothing."""
    note = f"\n对方情况判断：\n{guidance}" if guidance else ""
    return (
        "You are drafting replies on behalf of the owner. Read the conversation and write 2-3 candidate "
        "replies, each on its own numbered line `1. ...`. Keep them in the owner's voice, fit the other "
        "person's need, and do not invent facts the owner does not have."
        + note + candidates_hint
    )


async def draft_with_intent(messages, relationship, ask=None, history_context="", current_job=None):
    """The full judge → draft → rank chain for one turn.

    1. Battery on the auxiliary channel (service first, light reader second).
    2. Draft 2-3 candidates on the main model (`ask` called with tier `main`); the judge note rides along.
    3. Rank the candidates on the light reader; a single candidate skips ranking; a ranking failure falls
       back to the first candidate.

    Returns `{"draft", "candidates", "guidance", "answers", "judge_tier"}`. No model, no network here:
    the `ask` channel and `judge_api` are the only way out.
    """
    answers, judge_tier = await judge(messages, relationship, ask=ask)
    guidance = judge.guidance_text(answers)
    candidates = []
    draft = ""
    if ask is not None:
        context = f"\n背景：{history_context}" if history_context else ""
        body = await ask(_draft_instructions(context, guidance), messages, tier="main")
        candidates = _candidate_texts(body)
        if len(candidates) == 1:
            draft = candidates[0]
        elif len(candidates) > 1:
            rank_body = await ask(rank_instructions(candidates), candidates, tier="light")
            try:
                rank = _parse_rank(rank_body, candidates)
            except (ValueError, TypeError, AttributeError):
                rank = None
            draft = _pick_ranked(rank, candidates) if rank else candidates[0]
    return {
        "draft": draft,
        "candidates": candidates,
        "guidance": guidance,
        "answers": answers,
        "judge_tier": judge_tier,
    }

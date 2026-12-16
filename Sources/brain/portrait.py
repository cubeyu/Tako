# From tswawa/WechatVibe (Apache-2.0): bridge/backend_contracts.py, bridge/profile_signals.py, bridge/profile_state.py, bridge/portrait_contracts.py
"""Pure portrait-scoring transformations migrated from WechatVibe.

This module must not import services, adapters, storage, or third-party
packages. Only the Python standard library is allowed. Algorithms, thresholds,
``version`` parameters, constants and version numbers are carried over
verbatim from the upstream sources; see THIRD_PARTY_NOTICES.md for the file
inventory and what was intentionally left behind.

Upstream semantics describe a contact/group portrait. In Tako the portrait is
the owner's own self-portrait; the numeric rules below are unchanged by that
context mapping.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter

# --- bridge/profile_signals.py (verbatim) ---------------------------------

STYLE_LABELS = {
    "socialEnergy": "表达活力", "humor": "幽默表达", "composure": "情绪平和",
    "initiative": "话题主动", "care": "关怀支持", "affection": "亲近表达",
}
STOPWORDS = {"这个", "那个", "我们", "你们", "他们", "自己", "就是", "可以", "一下", "然后", "不是", "没有", "什么", "怎么", "真的", "还是", "还有"}


def validate_style_evidence(evidence):
    if evidence is None:
        return None
    if not isinstance(evidence, dict) or set(evidence) != set(STYLE_LABELS):
        raise RuntimeError("invalid style evidence axes")
    if any(isinstance(value, bool) or not isinstance(value, (int, float)) or
           not math.isfinite(value) or not 0 <= value <= 1 for value in evidence.values()):
        raise RuntimeError("invalid style evidence probability")
    return evidence


def historical_mood(rows, kaomoji):
    signals = []
    for _, result, _, _ in rows:
        emotion = result.get("emotion") or []
        if emotion:
            signals.append(emotion)
    if not signals:
        return None
    totals = {}
    labels = {}
    count = len(signals)
    for index, emotion in enumerate(signals):
        weight = 1 if count == 1 else .5 + .5 * index / (count - 1)
        for entry in emotion:
            raw = entry.get("rawLabel") or entry["label"]
            totals[raw] = totals.get(raw, 0) + weight * entry["probability"]
            labels[raw] = entry["label"]
    dominant = max(totals, key=totals.get)
    return {"label": labels[dominant], "rawLabel": dominant, "kaomoji": kaomoji.get(dominant),
            "sampleCount": count, "scope": "analyzed-history"}


def style_traits(rows):
    values = {key: [] for key in STYLE_LABELS}
    for _, result, _, _ in rows:
        evidence = result.get("styleEvidence")
        if evidence is None:
            continue
        validate_style_evidence(evidence)
        for key in STYLE_LABELS:
            values[key].append(evidence[key])
    return [{"key": key, "label": label, "val": int(100 * sum(values[key]) / len(values[key]) + .5),
             "sampleCount": len(values[key])}
            for key, label in STYLE_LABELS.items() if values[key]]


def keyword_counts(texts):
    try:
        import jieba
    except ImportError:
        jieba = None
    counts = Counter()
    for text in texts:
        tokens = jieba.lcut(text) if jieba else re.findall(r"[\u4e00-\u9fff]+|[A-Za-z]{3,}", text)
        for token in tokens:
            word = token.strip().lower()
            if word in STOPWORDS or (not re.fullmatch(r"[\u4e00-\u9fff]{2,8}|[a-z]{3,24}", word)):
                continue
            counts[word] += 1
    return counts


def keywords_from_counts(counts):
    return [{"word": word, "count": count} for word, count in
            sorted(counts.items(), key=lambda item: (-item[1], item[0])) if count >= 2][:6]


def keywords_from_texts(texts):
    return keywords_from_counts(keyword_counts(texts))


def summary_from_signals(rows, mood, keywords, group=False):
    if not rows:
        return None
    broad = Counter()
    for _, result, _, _ in rows:
        for entry in result.get("intentBroad") or []:
            broad[entry["label"]] += entry["probability"]
    return summary_from_aggregate(len(rows), broad, mood, keywords, group)


def summary_from_aggregate(count, broad, mood, keywords, group=False):
    if not count:
        return None
    subject = "群内成员" if group else "该联系人"
    parts = [f"已分析{count}条{subject}消息"]
    if broad:
        parts.append(f"常见交流意图为{max(broad, key=broad.get)}")
    if mood:
        parts.append(f"情绪信号以{mood['label']}为主")
    if keywords:
        parts.append("常见用词有" + "、".join(item["word"] for item in keywords[:3]))
    return "，".join(parts) + "。"


# --- bridge/profile_state.py (verbatim) -----------------------------------


def empty_state():
    return {"count": 0, "targetCount": 0, "scoreCount": 0, "scoreSum": 0.0,
            "scoreWeighted": 0.0, "moodCount": 0, "mood": {}, "latest": None,
            "emotion": {}, "intent": {}, "broad": {}, "words": {},
            "styleCount": 0, "style": {key: 0.0 for key in STYLE_LABELS},
            "axes": {axis: [0.0, 0.0, 0, 0] for axis in ("EI", "SN", "TF", "JP")},
            "supported": 0}


def covers_tail_emotions(state, tails):
    labels = {entry.get("rawLabel") or entry["label"] for emotion in tails for entry in emotion}
    return len(tails) <= state["moodCount"] and labels <= set(state["mood"])


def add_result(state, result, score, side, position, words, tails=()):
    """Append normally in O(new evidence); tails are only for out-of-order backfill."""
    tail_emotions = [item.get("emotion") for item, _score in tails if item.get("emotion")]
    if not covers_tail_emotions(state, tail_emotions):
        raise ValueError("profile statistics do not cover stored tail evidence")
    state["count"] += 1
    for field in ("emotion", "intent"):
        for entry in result.get(field) or []:
            label = entry["label"]
            state[field][label] = state[field].get(label, 0.0) + entry["probability"]
    if side != "other":
        return
    state["targetCount"] += 1
    tail_scores = [value for _result, value in tails if value is not None]
    if score is not None:
        state["scoreWeighted"] += (state["scoreCount"] - len(tail_scores)) * score + sum(tail_scores)
        state["scoreSum"] += score
        state["scoreCount"] += 1
    emotion = result.get("emotion") or []
    if emotion:
        rank = state["moodCount"] - len(tail_emotions)
        for tail in tail_emotions:
            for entry in tail:
                raw = entry.get("rawLabel") or entry["label"]
                state["mood"][raw]["weighted"] += entry["probability"]
        for entry in emotion:
            raw = entry.get("rawLabel") or entry["label"]
            values = state["mood"].setdefault(raw, {"label": entry["label"], "sum": 0.0, "weighted": 0.0})
            values["sum"] += entry["probability"]
            values["weighted"] += rank * entry["probability"]
            values["label"] = entry["label"]
        state["moodCount"] += 1
    if state["latest"] is None or tuple(position) > tuple(state["latest"]):
        state["latest"] = list(position)
    for word, count in words.items():
        state["words"][word] = state["words"].get(word, 0) + count
    for entry in result.get("intentBroad") or []:
        label = entry["label"]
        state["broad"][label] = state["broad"].get(label, 0.0) + entry["probability"]
    evidence = result.get("styleEvidence")
    if evidence:
        state["styleCount"] += 1
        for key in STYLE_LABELS:
            state["style"][key] += evidence[key]
    evidence = result.get("personalityEvidence")
    supported = False
    for axis, totals in state["axes"].items():
        left, right = axis
        distribution = evidence[axis] if evidence else None
        if distribution is None or distribution["insufficient"] >= max(distribution[left], distribution[right]):
            totals[3] += 1
            continue
        totals[0] += distribution[left]
        totals[1] += distribution[right]
        totals[2] += 1
        supported = True
    state["supported"] += int(supported)


def traits_from_state(state):
    count = state["styleCount"]
    return [{"key": key, "label": label, "val": int(100 * state["style"][key] / count + .5),
             "sampleCount": count} for key, label in STYLE_LABELS.items()] if count else []


# --- bridge/portrait_contracts.py (verbatim) ------------------------------

API_PORTRAIT_REVISION = "portrait-v2"

PORTRAIT_EVIDENCE_DIMENSIONS = frozenset({
    "summary", "communication", "emotionExpression", "interactionPreferences",
    "topics", "patterns", "boundaries", "uncertain",
    "mbti_EI", "mbti_SN", "mbti_TF", "mbti_JP",
})


def empty_portrait_evidence(subject_kind="person"):
    return {"version": 3, "items": [], "targetCount": 0, "batchCount": 0,
            "subjectKind": subject_kind}


def valid_mbti_basis(value):
    """Optional axis explanations, separate from the eleven-field portrait."""
    if not isinstance(value, dict) or set(value) != {"EI", "SN", "TF", "JP"}:
        return False
    for axis in value.values():
        if (not isinstance(axis, dict) or
                set(axis) != {"status", "kind", "reason", "evidenceCount"} or
                axis["status"] not in ("supported", "insufficient", "unverified") or
                axis["kind"] not in ("pattern", "self-report", "unspecified") or
                not isinstance(axis["reason"], str) or len(axis["reason"]) > 160 or
                any(ord(char) < 32 or ord(char) == 127 for char in axis["reason"]) or
                type(axis["evidenceCount"]) is not int or
                not 0 <= axis["evidenceCount"] <= 100000):
            return False
    return True


def valid_portrait_evidence(value):
    """The v3 axis-specific ledger; keep in sync with api-portrait-evidence.ts.

    The database scope stays stable so earlier portraits remain visible. Older
    ledgers are intentionally invalidated for an explicit observation rebuild.
    """
    if (not isinstance(value, dict) or set(value) != {
            "version", "items", "targetCount", "batchCount", "subjectKind"} or
            type(value["version"]) is not int or value["version"] != 3 or
            type(value["targetCount"]) is not int or not 0 <= value["targetCount"] <= 9007199254740991 or
            type(value["batchCount"]) is not int or not 0 <= value["batchCount"] <= 9007199254740991 or
            value["subjectKind"] not in ("person", "group")):
        return False
    items = value.get("items")
    if not isinstance(items, list) or len(items) > 10000:
        return False
    def text_valid(text, maximum, *, quote=False):
        return (isinstance(text, str) and bool(text.strip()) and len(text) <= maximum and
                all((ord(char) >= 32 and ord(char) != 127) or
                    quote and char in "\n\r\t" for char in text))
    seen = set()
    for item in items:
        if not isinstance(item, dict) or set(item) != {"id", "dimension", "text", "sources"}:
            return False
        item_id, dimension, text, sources = (item["id"], item["dimension"],
                                              item["text"], item["sources"])
        if (not text_valid(item_id, 200) or item_id in seen or
                not isinstance(dimension, str) or dimension not in PORTRAIT_EVIDENCE_DIMENSIONS or
                not text_valid(text, 160) or not isinstance(sources, list) or not 1 <= len(sources) <= 8):
            return False
        for source in sources:
            if (not isinstance(source, dict) or set(source) != {"messageId", "quote", "time", "speaker"} or
                    not text_valid(source["messageId"], 200) or not text_valid(source["quote"], 240, quote=True) or
                    not text_valid(source["speaker"], 200) or
                    source["time"] is not None and (type(source["time"]) is not int or
                                                     not 0 <= source["time"] <= 9007199254740991)):
                return False
        seen.add(item_id)
    return True


def api_portrait_scope(source_id):
    return source_id + ":" + API_PORTRAIT_REVISION


def portrait_synthesis_fingerprint(evidence):
    """Identify semantic inputs, excluding bookkeeping-only progress changes."""
    if not valid_portrait_evidence(evidence):
        return None
    payload = {"items": sorted(evidence["items"], key=lambda item: item["id"]),
               "mbtiEligible": evidence["targetCount"] >= 100,
               "subjectKind": evidence["subjectKind"]}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                                    separators=(",", ":")).encode("utf-8")).hexdigest()


def valid_synthesis_fingerprint(value):
    return (isinstance(value, str) and len(value) == 64 and
            all(char in "0123456789abcdef" for char in value))


# --- bridge/backend_contracts.py (verbatim, portrait scoring only) ---------


MOODS = {"happy": "(＾▽＾)", "affectionate": "(❤´艸｀❤)", "neutral": "(￣▽￣)",
         "amused": "(≧▽≦)", "sad": "(╥﹏╥)", "anxious": "(；´д｀)", "angry": "(｀皿´)"}


AXES = {"EI": ("E", "I"), "SN": ("S", "N"), "TF": ("T", "F"), "JP": ("J", "P")}


MIN_PERSONALITY_MESSAGES = 100


MIN_AXIS_EVIDENCE = 30


MIN_AXIS_MARGIN = .2


MBTI_SOURCES = [
    "https://www.myersbriggs.org/my-mbti-personality-type/the-mbti-preferences/",
    "https://www.themyersbriggs.com/en-US/Products-and-Services/Myers-Briggs",
]


def validate_personality_evidence(evidence):
    if evidence is None:
        return None
    if not isinstance(evidence, dict) or set(evidence) != set(AXES):
        raise RuntimeError("invalid personality evidence axes")
    for axis, (left, right) in AXES.items():
        distribution = evidence[axis]
        if not isinstance(distribution, dict) or set(distribution) != {left, right, "insufficient"}:
            raise RuntimeError("invalid personality evidence distribution")
        probabilities = list(distribution.values())
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) or
               not math.isfinite(value) or not 0 <= value <= 1 for value in probabilities) or sum(probabilities) <= 0:
            raise RuntimeError("invalid personality evidence probability")
    return evidence


def infer_mbti(results, version):
    axes = {}
    supported_messages = 0
    axis_totals = {axis: [0.0, 0.0, 0, 0] for axis in AXES}
    for result in results:
        evidence = result.get("personalityEvidence")
        supported = False
        for axis, (left, right) in AXES.items():
            totals = axis_totals[axis]
            distribution = evidence[axis] if evidence else None
            if distribution is None or distribution["insufficient"] >= max(distribution[left], distribution[right]):
                totals[3] += 1
                continue
            totals[0] += distribution[left]
            totals[1] += distribution[right]
            totals[2] += 1
            supported = True
        if supported:
            supported_messages += 1

    return mbti_from_totals(len(results), supported_messages, axis_totals, version)


def mbti_from_totals(eligible, supported_messages, axis_totals, version):
    axes = {}
    preferences = []
    for axis, (left, right) in AXES.items():
        left_total, right_total, evidence_count, insufficient_count = axis_totals[axis]
        mass = left_total + right_total
        # Display observed scores before enough evidence exists to assign a type.
        left_share = left_total / mass if evidence_count > 0 and mass > 0 else None
        right_share = right_total / mass if left_share is not None else None
        if (evidence_count < MIN_AXIS_EVIDENCE or left_share is None or
                abs(left_share - right_share) < MIN_AXIS_MARGIN):
            preference = None
        else:
            preference = left if left_share > right_share else right
        axes[axis] = {"left": left, "right": right, "leftShare": left_share,
                      "rightShare": right_share, "evidenceCount": evidence_count,
                      "insufficientCount": insufficient_count, "preference": preference}
        preferences.append(preference)

    inferred_type = "".join(preferences) if eligible >= MIN_PERSONALITY_MESSAGES and all(preferences) else None
    return {"basis": "chat-inference", "theory": "MBTI preferences", "version": version,
            "eligibleMessages": eligible, "supportedMessages": supported_messages,
            "minMessages": MIN_PERSONALITY_MESSAGES, "axes": axes, "sources": MBTI_SOURCES,
            "type": inferred_type,
            "status": "estimated" if inferred_type else "insufficient" if eligible < MIN_PERSONALITY_MESSAGES else "partial"}


def affinity(scores):
    """The linear-recency aggregate in electron/native/aggregate.ts, oldest first."""
    count = len(scores)
    if not count:
        return None
    if count == 1:
        weighted = scores[0]
    else:
        weighted = (.5 * sum(scores) + .5 * sum(index * score for index, score in enumerate(scores)) / (count - 1)) / (.75 * count)
    return int(50 + 50 * max(-1, min(1, weighted)) + .5)


def affinity_from_progress(progress):
    count = progress["scoreCount"]
    if not count:
        return None
    weighted = (progress["scoreSum"] if count == 1 else
                (.5 * progress["scoreSum"] + .5 * progress["scoreWeighted"] / (count - 1)) /
                (.75 * count))
    return int(50 + 50 * max(-1, min(1, weighted)) + .5)


def mood_from_progress(progress):
    count = progress["moodCount"]
    if not count:
        return None
    totals = {raw: (values["sum"] if count == 1 else
                    .5 * values["sum"] + .5 * values["weighted"] / (count - 1))
              for raw, values in progress["mood"].items()}
    dominant = max(totals, key=totals.get)
    return {"label": progress["mood"][dominant]["label"], "rawLabel": dominant,
            "kaomoji": MOODS.get(dominant), "sampleCount": count,
            "scope": "analyzed-history"}


def valid_api_portrait(value):
    if not isinstance(value, dict) or set(value) != {
            "summary", "communication", "emotionExpression", "interactionPreferences",
            "topics", "patterns", "boundaries", "uncertain",
            "affinity", "mbtiAxes", "traits"}:
        return False
    if any(not isinstance(value[key], str) or len(value[key]) > maximum
           for key, maximum in (("summary", 240), ("communication", 120),
                                ("emotionExpression", 120), ("interactionPreferences", 120))):
        return False
    if not all(isinstance(value[key], list) and len(value[key]) <= 6 and
               all(isinstance(item, str) and 0 < len(item) <= maximum for item in value[key])
               for key, maximum in (("topics", 30), ("patterns", 80),
                                    ("boundaries", 80), ("uncertain", 80))):
        return False
    def score(number):
        return number is None or (type(number) is int and 0 <= number <= 100)
    axes = value["mbtiAxes"]
    traits = value["traits"]
    return (score(value["affinity"]) and isinstance(axes, dict) and
            set(axes) == {"EI", "SN", "TF", "JP"} and all(map(score, axes.values())) and
            isinstance(traits, dict) and
            set(traits) == {"socialEnergy", "humor", "composure", "initiative", "care", "affection"} and
            all(map(score, traits.values())))


def empty_api_portrait():
    return {"summary": "", "communication": "", "emotionExpression": "",
            "interactionPreferences": "", "topics": [], "patterns": [],
            "boundaries": [], "uncertain": [], "affinity": None,
            "mbtiAxes": {key: None for key in ("EI", "SN", "TF", "JP")},
            "traits": {key: None for key in ("socialEnergy", "humor", "composure",
                                              "initiative", "care", "affection")}}

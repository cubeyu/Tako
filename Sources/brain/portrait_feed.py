"""The owner's own words, kept for the portrait: `records.save` hands over every entry the owner speaks as it is written,
and this counts them in the owner's own folder. `Tako.exe --portrait-check` prints what it holds; no model key needed.

The numbers are the upstream ones, unchanged (`portrait.py`, from WechatVibe): 100 eligible texts before any axis is
named (`MIN_PERSONALITY_MESSAGES`), 30 evidence texts per axis (`MIN_AXIS_EVIDENCE`) and a 0.2 margin
(`MIN_AXIS_MARGIN`). The classifier that reads personality evidence out of a text is not wired yet — it needs a model —
so every axis reports 未确定 and `mbti_from_totals` says why (`insufficient` under 100 texts, `partial` above it).
Nothing is guessed from a short sample.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import threading
import time

import portrait
import settings

FILE_NAME = "画像.json"
CLASSIFIER_VERSION = "portrait-feed-v1"  # what `mbti_from_totals` records as the basis it was computed from
_SPOKEN = re.compile(r"[0-9A-Za-z\u4e00-\u9fff]")  # a line has to hold at least one word, not just punctuation or an emoji
_STICKER = re.compile(r"^\[[^\]]{1,10}\]$")  # `[微笑]`: a sticker the chat app named, not a sentence the owner wrote
_lock = threading.Lock()


def _file():
    return settings.output_root() / FILE_NAME


def _empty():
    return {"count": 0, "chars": 0, "first": None, "last": None, "error": None}


def _read():
    """The count so far, and the last time writing it failed (`error`), so `--portrait-check` can show that too."""
    with contextlib.suppress(OSError, ValueError):
        found = json.loads(_file().read_text(encoding="utf-8"))
        if isinstance(found, dict):
            return {**_empty(), **{key: found.get(key) for key in _empty() if key in found}}
    return _empty()


def _write(state):
    path = _file()
    path.parent.mkdir(parents=True, exist_ok=True)
    spare = path.with_name(FILE_NAME + ".part")
    fd = os.open(spare, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(state, out, ensure_ascii=False)
    os.replace(spare, path)


def eligible(text):
    """What counts as the owner speaking: a line with a word in it. A blank, a timestamp, a sticker name and one of the
    notes Tako sets in front of a hand-over are not the owner's own words."""
    said = str(text or "").strip()
    if (said.startswith("（") and said.endswith("）")) or _STICKER.match(said):
        return ""
    return said if _SPOKEN.search(said) else ""


def observe(text, at=None, now=None):
    """One entry the owner spoke, in the order the record was written. Returns whether it counted.
    A count is never worth losing a record over: when the file can't be written the error is kept and shown, not raised."""
    said = eligible(text)
    if not said:
        return False
    stamp = float(at) if at else (time.time() if now is None else now)
    with _lock:
        state = _read()
        state["count"] += 1
        state["chars"] += len(said)
        state["first"] = state["first"] or stamp
        state["last"] = stamp
        state["error"] = None
        try:
            _write(state)
        except OSError as error:
            state["error"] = f"{type(error).__name__}: {error}"
    return True


def _scan():
    """What the owner already said, read off the record folder itself: the count is not zero just because this file
    was never written before today. `records` is imported here, not at the top — it hands lines to `observe`."""
    import records  # noqa: F401  — the record folder is the source of truth for what is already spoken

    said = 0
    with contextlib.suppress(OSError, ValueError):
        for conversation in records.load().values():
            said += sum(1 for event in conversation["events"] if event.get("role") == "owner" and eligible(event.get("text")))
    return said


def report():
    """What the portrait holds right now: how many texts count, and the four axes as `mbti_from_totals` decides them."""
    state = _read()
    count = max(int(state.get("count") or 0), _scan())
    basis = portrait.mbti_from_totals(count, 0, {axis: [0.0, 0.0, 0, 0] for axis in portrait.AXES}, CLASSIFIER_VERSION)
    axes = {axis: {"preference": values["preference"] or "未确定", "evidenceCount": values["evidenceCount"]}
            for axis, values in basis["axes"].items()}
    return {"validTexts": count, "unlockAt": portrait.MIN_PERSONALITY_MESSAGES, "status": basis["status"],
            "type": basis["type"], "axes": axes, "first": state.get("first"), "last": state.get("last"),
            "chars": state.get("chars"), "classifier": "not wired yet: no personality evidence without a model",
            "record": str(_file()), "error": state.get("error")}


def main(argv=None):
    """`Tako.exe --portrait-check` (and `python -m portrait_feed` beside the source): the count and the four axes, plain JSON."""
    del argv
    print(json.dumps(report(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

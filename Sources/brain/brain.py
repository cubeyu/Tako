"""Which brain Tako runs on, in one place: `brain.json` (0600) in Tako's folder. Changing brains is changing this one file.

  {"kind": "codex", "model": "...", "light_model": "..."}            the owner's Codex on their ChatGPT login (models default to config.json's)
  {"kind": "provider", "preset": "qwen", "key": "...", ...}          a service that speaks Responses, through the same Codex (`provider.py`)
  {"kind": "acp", "agent": "claude", "model": "sonnet", ...}         an agent that speaks ACP (`office.py`)

A brain.json that isn't there yet is read from what came before it: `office.json` over `provider.json`, then config.json's `brain`, `office`
or `provider`. The first write moves Tako onto brain.json and the old files go, so nothing older can win over it again.
"""
from __future__ import annotations

import contextlib
import json
import os

from settings import CONFIG, RUNTIME

FILE = RUNTIME / "brain.json"
LEGACY = (("acp", RUNTIME / "office.json"), ("provider", RUNTIME / "provider.json"))
KINDS = ("codex", "provider", "acp")


def _read(path):
    with contextlib.suppress(OSError, ValueError):
        found = json.loads(path.read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else None
    # A brain written before save() pinned its encoding came out in the ANSI code page — the custom preset's
    # own name is Chinese — so the utf-8 read above raises, a brain that is on disk looks absent, and the
    # panel asks for a model that is already saved. Read it once the way it was written; the next save
    # rewrites it as utf-8. `mbcs` is a Windows-only codec, hence LookupError elsewhere.
    with contextlib.suppress(OSError, ValueError, LookupError):
        found = json.loads(path.read_bytes().decode("mbcs"))
        return found if isinstance(found, dict) else None
    return None


def current():
    """The brain picked, always with a `kind`; {"kind": "codex"} when nothing else is."""
    found = _read(FILE)
    if found and found.get("kind") in KINDS:
        return found
    for kind, path in LEGACY:
        found = _read(path)
        if found:
            return {"kind": kind, **found}
    if isinstance(CONFIG.get("brain"), dict) and CONFIG["brain"].get("kind") in KINDS:
        return dict(CONFIG["brain"])
    for kind, name in (("acp", "office"), ("provider", "provider")):
        if isinstance(CONFIG.get(name), dict):
            return {"kind": kind, **CONFIG[name]}
    return {"kind": "codex"}


def save(found):
    """This brain from now on, and only it: the file the panel and the owner both change, readable by the owner alone (a key may be in it).
    The judge channel sits beside the brain as a sibling entry; writing a new brain never drops it."""
    existing = _read(FILE)
    if isinstance(existing, dict) and "judge" in existing and "judge" not in found:
        found = {**found, "judge": existing["judge"]}
    FILE.parent.mkdir(parents=True, exist_ok=True)
    part = FILE.with_name(FILE.name + ".part")
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    # utf-8, spelled out: the platform default here is the ANSI code page on a Chinese Windows, and this
    # file holds Chinese ("中转站" is the custom preset's name), so what save() wrote could never be read
    # back by _read — the brain came back as no brain at all and the panel kept asking for a model.
    with os.fdopen(fd, "w", encoding="utf-8") as out:
        json.dump(found, out, ensure_ascii=False)
    os.chmod(part, 0o600)
    os.replace(part, FILE)
    for _, path in LEGACY:
        with contextlib.suppress(OSError):
            path.unlink()


def leave(kind):
    """Back to the owner's Codex (on config.json's models), if this kind is the brain now."""
    if current()["kind"] == kind:
        save({"kind": "codex"})


def judge_config():
    """The auxiliary judge channel, kept beside the brain. It is not a brain kind: `current()` never
    returns it as the active brain, and the owner's picked provider or Codex stays in charge."""
    found = _read(FILE)
    entry = (found or {}).get("judge")
    return entry if isinstance(entry, dict) else None


def save_judge(entry):
    """Write the judge channel alongside the brain, leaving the brain part untouched. `None` clears it."""
    found = _read(FILE) or {}
    if entry:
        found["judge"] = entry
    else:
        found.pop("judge", None)
    save(found)


def forget_judge():
    save_judge(None)

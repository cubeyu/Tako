"""First run: the welcome screen and the two setup choices that leave a working brain behind.

Tako's first thing after install is the welcome panel. It asks two things:
  1. The judge channel — the auxiliary model that reads the thread before a reply is drafted. It can be
     left off (the light reader judges itself); this step only saves the channel beside the brain.
  2. The main brain — the model Tako drafts with. The owner's Codex on their login, a provider through
     the same Codex, or an ACP agent. A Codex brain needs no setup here; the others get their address
     and key saved the same way the settings screen does.

Nothing here opens a model call: the welcome panel collects choices and the routes save them. A
finished first run leaves a `brain.json` (and an optional judge entry) the app reads on the next start."""
from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path

import provider
import settings

from . import brain, judge_api, office

# The welcome flow's fixed order: judge channel first, then the main brain. The panel walks the two
# steps; this module only knows what each step asks and what a saved choice looks like.
STEP_JUDGE = "judge"
STEP_BRAIN = "brain"

# Judge presets shown on the welcome step. A relay the owner fills in themselves is the last one.
JUDGE_PRESET_LIST = tuple(judge_api.JUDGE_PRESETS.items())

# Brain kinds offered. ACP appears only where its bridge exists; Codex needs no saved address or key.
BRAIN_KIND_LIST = ("codex", "provider", "acp")


def _read_json(path):
    with contextlib.suppress(OSError, ValueError):
        found = json.loads(path.read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else None
    return None


def already_done():
    """Whether a brain has already been picked. A first-run welcome is only shown when there is no
    brain.json yet; once the owner has chosen a brain, returning to the welcome never asks again."""
    return brain.FILE.exists()


def _welcome_state():
    """What the panel draws for the first-run screen: the two steps, their presets and the saved bits."""
    judge_entry = brain.judge_config()
    brain_entry = brain.current()
    return {
        "done": already_done(),
        "steps": [STEP_JUDGE, STEP_BRAIN],
        "judge": {
            "current": _judge_view(judge_entry),
            "presets": {name: {"name": preset["name"], "model": preset["model"],
                               "models": preset["models"]} for name, preset in JUDGE_PRESET_LIST},
        },
        "brain": {
            "current": _brain_view(brain_entry),
            "kinds": BRAIN_KIND_LIST,
            "providers": provider.PRESETS,
            "acp_available": office.available(),
        },
    }


def _judge_view(entry):
    entry = entry or {}
    return {"preset": entry.get("preset") or "bocha", "base_url": entry.get("base_url") or "",
            "model": entry.get("model") or "", "key": "" if entry.get("key") else ""}


def _brain_view(entry):
    entry = entry or {}
    view = {"kind": entry.get("kind") or "codex"}
    if entry.get("kind") == "provider":
        view.update({"preset": entry.get("preset") or "qwen", "base_url": entry.get("base_url") or "",
                     "model": entry.get("model") or "", "light_model": entry.get("light_model") or "",
                     "key": "" if entry.get("key") else ""})
    elif entry.get("kind") == "acp":
        view.update({"agent": entry.get("agent") or "claude", "model": entry.get("model") or "",
                     "light_model": entry.get("light_model") or ""})
    else:
        view.update({"model": entry.get("model") or "", "light_model": entry.get("light_model") or ""})
    return view


def _parse_payload(body_text):
    if not body_text:
        return None
    with contextlib.suppress(ValueError, TypeError):
        return json.loads(body_text)
    return None


def _save_judge(payload):
    """Save the judge channel beside the brain. An empty/cleared payload clears it; a filled one must
    have a preset address and model. The judge is auxiliary: it never becomes the active brain."""
    if not payload:
        brain.save_judge(None)
        return {"ok": True, "current": _judge_view(brain.judge_config())}
    preset = str(payload.get("preset") or "bocha")
    known = judge_api.JUDGE_PRESETS.get(preset)
    if not known:
        return {"ok": False, "error": "Unknown judge preset."}
    entry = {
        "preset": preset,
        "base_url": str(payload.get("base_url") or known["base_url"]).strip().rstrip("/"),
        "model": str(payload.get("model") or known["model"] or "").strip(),
        "key": str(payload.get("key") or "").strip(),
    }
    if not entry["base_url"] or not entry["model"]:
        return {"ok": False, "error": "Judge address and model are required."}
    brain.save_judge(entry)
    return {"ok": True, "current": _judge_view(brain.judge_config())}


def _save_brain(payload):
    """Save the main brain chosen on the welcome step. Same rules as the settings screen: a provider
    needs address and model; ACP needs its bridge present; Codex needs nothing saved."""
    payload = payload or {}
    kind = payload.get("kind") or "codex"
    if kind not in BRAIN_KIND_LIST:
        return {"ok": False, "error": "Unknown brain kind."}
    if kind == "provider":
        preset = str(payload.get("preset") or "qwen")
        found = provider.PRESETS.get(preset)
        if not found:
            return {"ok": False, "error": "Unknown provider preset."}
        entry = {
            "kind": "provider", "preset": preset,
            "base_url": str(payload.get("base_url") or found["base_url"]).strip(),
            "model": str(payload.get("model") or found["model"] or "").strip(),
            "light_model": str(payload.get("light_model") or found.get("light_model") or "").strip(),
            "key": str(payload.get("key") or "").strip(),
        }
        if not entry["base_url"] or not entry["model"]:
            return {"ok": False, "error": "Provider address and model are required."}
    elif kind == "acp":
        if not office.available():
            return {"ok": False, "error": "The ACP bridge is not installed on this machine."}
        entry = {"kind": "acp", "agent": str(payload.get("agent") or "claude"),
                 "model": str(payload.get("model") or "").strip(),
                 "light_model": str(payload.get("light_model") or "").strip()}
    else:
        entry = {"kind": "codex", "model": str(payload.get("model") or "").strip(),
                 "light_model": str(payload.get("light_model") or "").strip()}
    brain.save(entry)
    return {"ok": True, "current": _brain_view(brain.current())}


def dispatch(method, path, body_text, query):
    """First-run routes. GET returns the welcome state; POST `/judge` and `/brain` save one step each.
    Returns `(status, content_type, body_text)`; an unknown path falls through so the main app can 404."""
    if path == "/api/first-run" and method == "GET":
        return 200, "application/json", json.dumps(_welcome_state(), ensure_ascii=False)
    if path == "/api/first-run/judge" and method == "POST":
        result = _save_judge(_parse_payload(body_text))
        return (200 if result["ok"] else 400, "application/json", json.dumps(result, ensure_ascii=False))
    if path == "/api/first-run/brain" and method == "POST":
        result = _save_brain(_parse_payload(body_text))
        return (200 if result["ok"] else 400, "application/json", json.dumps(result, ensure_ascii=False))
    return None


def install_missing_config():
    """Lay down the config and folders a first run needs, before the welcome panel draws.

    A fresh install has no `config.json`; settings creates it with the defaults (branch, effort, feedback).
    The Tako home and working directory are created here too, so the first brain save has somewhere to
    write. Nothing here prompts a model call or touches the network."""
    settings.ensure_dirs()
    settings.write_config(settings.CFG)
    return _welcome_state()

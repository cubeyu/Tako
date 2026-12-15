"""HTTP routes the panel talks to: brains, providers, the judge channel, memory and the few app
settings. A route here only checks the request and calls the brain/provider/memory helpers; it keeps
no state of its own. Anything a route must do that touches a model or the thread goes through turns."""
from __future__ import annotations

import contextlib
import json
import sys
from pathlib import Path

import provider
import settings

from . import brain, memory, office

# The brain kinds the panel can switch between; the ACP kind is only shown where the bridge exists.
BRAIN_KINDS = ("codex", "provider", "acp")


def _json(body, status=200):
    return status, "application/json", json.dumps(body, ensure_ascii=False)


def _bad(message, status=400):
    return _json({"ok": False, "error": message}, status)


def _read_json(body):
    """The panel sends a JSON body; an empty or unreadable one is reported, never raised."""
    if not body:
        return None
    with contextlib.suppress(ValueError, TypeError):
        return json.loads(body)
    return None


def _provider_current():
    return provider.current()


def _brain_view(entry):
    """What the panel shows for a brain: kind, its model choices, and the provider key masked."""
    entry = entry or {}
    view = {"kind": entry.get("kind") or "codex"}
    if entry.get("kind") == "provider":
        view.update({
            "preset": entry.get("preset") or "qwen",
            "base_url": entry.get("base_url") or "",
            "model": entry.get("model") or "",
            "light_model": entry.get("light_model") or "",
            "key": "" if entry.get("key") else "",
        })
    elif entry.get("kind") == "acp":
        view.update({
            "agent": entry.get("agent") or "claude",
            "model": entry.get("model") or "",
            "light_model": entry.get("light_model") or "",
        })
    else:
        view.update({"model": entry.get("model") or "", "light_model": entry.get("light_model") or ""})
    return view


def _provider_presets():
    return {name: preset for name, preset in provider.PRESETS.items()}


def _judge_presets():
    from . import judge_api
    return {name: {"name": preset["name"], "model": preset["model"], "models": preset["models"]}
            for name, preset in judge_api.JUDGE_PRESETS.items()}


def _judge_view(entry):
    entry = entry or {}
    view = {"preset": entry.get("preset") or "bocha", "base_url": entry.get("base_url") or "",
            "model": entry.get("model") or "", "key": "" if entry.get("key") else ""}
    return view


def _dispatch(method, path, body, headers, query):
    """Route one request. Returns `(status, content_type, body_text)`. The panel's own socket never
    serves outside this machine."""
    if method == "GET":
        if path == "/api/state":
            return _state()
        if path == "/api/brains":
            return _json({"current": _brain_view(brain.current()), "kinds": BRAIN_KINDS,
                           "providers": _provider_presets(), "acp_available": office.available()})
        if path == "/api/judge":
            return _json({"current": _judge_view(brain.judge_config()), "presets": _judge_presets(),
                          "configured": __import__("judge_api", fromlist=["configured"]).configured()})
        if path == "/api/memory":
            return _json(memory.snapshot())
        if path == "/api/settings":
            return _json(_settings_view())
        if path == "/api/branch":
            return _json({"branch": settings.CONFIG.get("branch", ""), "branches": settings.branches()})
        return _bad("Not found", 404)

    if method == "POST":
        if path == "/api/brain":
            return _set_brain(body)
        if path == "/api/judge":
            return _set_judge(body)
        if path == "/api/memory/reset":
            memory.reset()
            return _json({"ok": True})
        if path == "/api/memory/refresh":
            memory.refresh()
            return _json({"ok": True})
        if path == "/api/settings":
            return _set_settings(body)
        if path == "/api/branch":
            return _set_branch(body)
        return _bad("Not found", 404)

    return _bad("Method not allowed", 405)


def _state():
    view = {"brain": _brain_view(brain.current()), "judge": _judge_view(brain.judge_config()),
            "memory": memory.snapshot(), "settings": _settings_view()}
    return _json(view)


def _settings_view():
    config = settings.CONFIG
    return {
        "branch": config.get("branch", ""),
        "effort": config.get("effort", "medium"),
        "feedback": config.get("feedback", True),
        "workdir": str(settings.WORKDIR),
        "version": settings.VERSION,
    }


def _set_brain(body_text):
    payload = _read_json(body_text)
    if not isinstance(payload, dict):
        return _bad("Request body must be JSON.")
    kind = payload.get("kind")
    if kind not in BRAIN_KINDS:
        return _bad("Unknown brain kind.")
    if kind == "provider":
        preset = str(payload.get("preset") or "qwen")
        found = provider.PRESETS.get(preset)
        if not found:
            return _bad("Unknown provider preset.")
        entry = {
            "kind": "provider",
            "preset": preset,
            "base_url": str(payload.get("base_url") or found["base_url"]).strip(),
            "model": str(payload.get("model") or found["model"] or "").strip(),
            "light_model": str(payload.get("light_model") or found.get("light_model") or "").strip(),
            "key": str(payload.get("key") or "").strip(),
        }
        if not entry["base_url"] or not entry["model"]:
            return _bad("Provider address and model are required.")
    elif kind == "acp":
        if not office.available():
            return _bad("The ACP bridge is not installed on this machine.")
        entry = {"kind": "acp", "agent": str(payload.get("agent") or "claude"),
                 "model": str(payload.get("model") or "").strip(),
                 "light_model": str(payload.get("light_model") or "").strip()}
    else:
        entry = {"kind": "codex", "model": str(payload.get("model") or "").strip(),
                 "light_model": str(payload.get("light_model") or "").strip()}
    brain.save(entry)
    return _json({"ok": True, "current": _brain_view(brain.current())})


def _set_judge(body_text):
    payload = _read_json(body_text)
    if payload is None:
        return _bad("Request body must be JSON.")
    if not payload:
        brain.save_judge(None)
        return _json({"ok": True, "current": _judge_view(brain.judge_config())})
    preset = str(payload.get("preset") or "bocha")
    from . import judge_api
    known = judge_api.JUDGE_PRESETS.get(preset)
    if not known:
        return _bad("Unknown judge preset.")
    entry = {
        "preset": preset,
        "base_url": str(payload.get("base_url") or known["base_url"]).strip().rstrip("/"),
        "model": str(payload.get("model") or known["model"] or "").strip(),
        "key": str(payload.get("key") or "").strip(),
    }
    if not entry["base_url"] or not entry["model"]:
        return _bad("Judge address and model are required.")
    brain.save_judge(entry)
    return _json({"ok": True, "current": _judge_view(brain.judge_config())})


def _set_settings(body_text):
    payload = _read_json(body_text)
    if not isinstance(payload, dict):
        return _bad("Request body must be JSON.")
    if "effort" in payload:
        settings.CFG["effort"] = str(payload["effort"])
    if "feedback" in payload:
        settings.CFG["feedback"] = bool(payload["feedback"])
    settings.write_config(settings.CFG)
    return _json({"ok": True, "settings": _settings_view()})


def _set_branch(body_text):
    payload = _read_json(body_text)
    if not isinstance(payload, dict) or not payload.get("branch"):
        return _bad("A branch name is required.")
    branch = str(payload["branch"]).strip()
    if branch not in settings.branches():
        return _bad("Unknown branch.")
    settings.CFG["branch"] = branch
    settings.write_config(settings.CFG)
    return _json({"ok": True, "branch": branch})

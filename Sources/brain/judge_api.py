"""The judge service channel, ahead of the light-model fallback (Bocha Jev decisions protocol).

Request contract:
  POST {base_url}{endpoint}
    Authorization: Bearer <key>
    Content-Type: application/json
  body: {"model": "...", "state": {"chat": {...}}, "questions": [...]}
  Only those three fields are allowed: an extra `stream`, `temperature` and so on makes the service
  refuse with 422. The seven questions go in one call; the ranking question goes in a second call.

Response contract:
  {model, answers, usage, metadata} — there is no code/msg/data wrapper. `usage.output_tokens` is fixed
  at 0 and must not be used to compute cost; `metadata.inference_ms` is kept for the panel to show.

Error policy:
  401/403/413/422 are reported in plain words and never retried. 429/503/529 honour `Retry-After` and
  back off at most twice, then the call gives up and the chain falls back to the light model, then to
  drafting without a note. Nothing here raises out to the turn.

Keys are read from the environment first, then the brain file; they never reach a log, an error string
or the usage packet. `redact_secrets` masks every known key (judge and provider alike) in anything that
gets printed or returned.
"""
from __future__ import annotations

import contextlib
import json
import os
import time
import urllib.error
import urllib.request

import brain
import provider

# Judge service presets. `bocha` is the default; `typesafe` and `openrouter` keep their own decisions
# address; `custom` is a relay or proxy the owner fills in themselves.
JUDGE_PRESETS = {
    "bocha": {
        "name": "博查 Jev",
        "base_url": "https://jev.bocha.cn",
        "endpoint": "/v1/systemone",
        "model": "bocha-jev-v1",
        "models": ["bocha-jev-v1", "bocha-jev-latest", "jev-latest"],
        "probe": "/v1/models",
    },
    "typesafe": {
        "name": "TypeSafe",
        "base_url": "https://api.typesafe.ai",
        "endpoint": "",
        "model": "jev-latest",
        "models": ["jev-latest"],
        "probe": "/v1/models",
    },
    "openrouter": {
        "name": "OpenRouter",
        "base_url": "https://openrouter.ai/api/alpha/decisions",
        "endpoint": "",
        "model": "typesafe/jev-1.13",
        "models": ["typesafe/jev-1.13", "~typesafe/jev-latest"],
        "probe": "https://openrouter.ai/api/v1/auth/key",
    },
    "custom": {
        "name": "其他地址",
        "base_url": "",
        "endpoint": "",
        "model": "",
        "models": [],
        "probe": "/v1/models",
    },
}

# Key source order: environment first, then what the owner saved in brain.json.
ENV_KEYS = ("BOCHA_JEV_API_KEY", "BOCHA_SEARCH_API_KEY")

# Contract limits.
MAX_BODY_BYTES = 256 * 1024        # whole request body, ≤ 256 KiB
MAX_INSTRUCTION_CHARS = 8192        # per-question instructions string
MAX_CANDIDATES = 1024               # total candidates: each noul counts 2
MAX_QUESTIONS = 32                  # per request, 1..32
MAX_RETRIES = 2                     # 429/503/529 only, honouring Retry-After
RETRY_STATUSES = (429, 503, 529)
NO_RETRY_STATUSES = (401, 403, 413, 422)

# Swapped in tests so no real network or real sleep happens.
_request = None
_sleep = time.sleep


def configured():
    """Whether a usable judge service is set up (address, model and a key)."""
    _, base_url, _, model, key = _resolve()
    return bool(base_url and model and key)


def _resolve():
    entry = brain.judge_config() or {}
    preset = entry.get("preset") or "bocha"
    known = JUDGE_PRESETS.get(preset) or JUDGE_PRESETS["custom"]
    base_url = str(entry.get("base_url") or known["base_url"] or "").strip().rstrip("/")
    endpoint = known["endpoint"]
    model = str(entry.get("model") or known["model"] or "").strip()
    key = ""
    for env in ENV_KEYS:
        if os.environ.get(env):
            key = os.environ[env].strip()
            break
    if not key:
        key = str(entry.get("key") or "").strip()
    return preset, base_url, endpoint, model, key


def secrets():
    """Every known key that must be masked in anything printed or returned. Judge key and provider key."""
    _, _, _, _, key = _resolve()
    values = [key] if key else []
    own = provider.current()
    if own and own.get("key"):
        values.append(str(own["key"]).strip())
    for env in ENV_KEYS:
        if os.environ.get(env):
            values.append(os.environ[env].strip())
    return [value for value in dict.fromkeys(values) if len(value) >= 4]


def redact_secrets(text):
    """Mask every known key value in a string as `***`. Empty/short values are skipped."""
    if text is None:
        return ""
    text = str(text)
    for secret in sorted(secrets(), key=len, reverse=True):
        text = text.replace(secret, "***")
    return text


def _request_default(method, url, key, body=None):
    """Through a no-proxy opener; a system curl trusts the Mac's keychain, but the judge channel talks
    plain HTTPS to a public service, so Python's own opener is enough. Returns (status, headers, body)."""
    headers = {"Authorization": f"Bearer {key}"}
    data = None
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=15) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read().decode("utf-8", "replace")
    except (OSError, urllib.error.URLError):
        return 0, {}, ""


def _retry_after(headers, attempt):
    """Honour `Retry-After`; fall back to an exponential backoff when the header is absent."""
    raw = headers.get("Retry-After") or headers.get("retry-after")
    if raw:
        with contextlib.suppress(ValueError, TypeError):
            return max(0.0, float(raw))
    return 2 ** attempt


def _candidate_count(questions):
    total = 0
    for question in questions:
        kind = question.get("type")
        if kind == "noul":
            total += 2
        elif kind == "choice":
            total += len(question.get("criteria", {}))
        else:
            total += len(question.get("criteria", []))
    return total


def _load_json(text):
    with contextlib.suppress(ValueError, TypeError, AttributeError):
        return json.loads(text)
    return None


def _questions_object(questions):
    """The wire shape is an object keyed by question id; the id must not also sit inside the question.

    The contract rejects any extra field with a 422, so `{"id": ..., "type": ...}` is folded to
    `{"<id>": {"type": ...}}` here and nowhere else.
    """
    out = {}
    for index, question in enumerate(questions or []):
        if not isinstance(question, dict):
            continue
        name = str(question.get("id") or f"q{index + 1}")
        out[name] = {key: value for key, value in question.items() if key != "id"}
    return out


def decide(state, questions):
    """Ask the judge service once (the seven questions, or the ranking question).

    Returns `(answers, meta, error)`; `meta` is `{"inference_ms": float|None, "usage": dict}`.
    A failure gives empty answers and a plain-word error, never an exception.
    """
    _, base_url, endpoint, model, key = _resolve()
    meta = {"inference_ms": None, "usage": {}}
    if not (base_url and model and key):
        return {}, meta, "判断服务还没配好：不填就用轻模型自己判断。"
    for question in questions:
        if len(str(question.get("instructions", ""))) > MAX_INSTRUCTION_CHARS:
            return {}, meta, "题目说明太长，发不出去。"
    if _candidate_count(questions) > MAX_CANDIDATES:
        return {}, meta, "候选项超出上限。"

    # The body carries exactly model/state/questions: any extra field makes the service 422, and the
    # questions map must be an object keyed by id (1..32 of them).
    payload = _questions_object(questions)
    if not payload or len(payload) > MAX_QUESTIONS:
        return {}, meta, "题目的数量不对，发不出去。"
    body = {"model": model, "state": state, "questions": payload}
    encoded = json.dumps(body, ensure_ascii=False).encode("utf-8")
    if len(encoded) > MAX_BODY_BYTES:
        return {}, meta, "请求体太大，发不出去。"

    url = base_url + endpoint
    transport = _request or _request_default
    for attempt in range(MAX_RETRIES + 1):
        code, headers, text = transport("POST", url, key, body)
        if code in RETRY_STATUSES and attempt < MAX_RETRIES:
            _sleep(_retry_after(headers, attempt))
            continue
        if code == 401:
            return {}, meta, "这个判断服务的 key 不对，或者已经停用了。"
        if code == 403:
            return {}, meta, "这个判断服务不认可这个 key。"
        if code in (413, 422):
            return {}, meta, "判断服务不认这次的请求（字段或长度有问题），改输入再试。"
        if code != 200:
            return {}, meta, redact_secrets(f"判断服务没回答（{code}），稍后再试。")
        data = _load_json(text)
        if not isinstance(data, dict):
            return {}, meta, "判断服务返回的不是结构化答案。"
        answers = data.get("answers")
        if not isinstance(answers, dict):
            return {}, meta, "判断服务没给出 answers。"
        usage = data.get("usage")
        meta["usage"] = usage if isinstance(usage, dict) else {}
        metadata = data.get("metadata")
        if isinstance(metadata, dict):
            ms = metadata.get("inference_ms")
            if isinstance(ms, (int, float)) and not isinstance(ms, bool):
                meta["inference_ms"] = float(ms)
        return answers, meta, ""
    return {}, meta, "判断服务重试后仍没回答。"


def probe(preset, base_url, model, key):
    """A best-effort reachability hint before saving. A probe failure only changes the hint; it never
    blocks saving the configuration. `model` is kept for the panel's shape but the probe sends no body."""
    known = JUDGE_PRESETS.get(preset) or JUDGE_PRESETS["custom"]
    # A probe must be a GET: the decision endpoint itself answers POST only and would 405 here.
    probe = known.get("probe") or "/v1/models"
    url = probe if probe.startswith("http") else (base_url or known["base_url"] or "").strip().rstrip("/") + probe
    key = (key or "").strip()
    if not key:
        return {"ok": False, "detail": "先填判断服务的 key。"}
    if not url:
        return {"ok": False, "detail": "先填判断服务地址。"}
    transport = _request or _request_default
    code, _, _ = transport("GET", url, key)
    if code == 200:
        return {"ok": True, "detail": "判断服务可达。"}
    if code in (401, 403):
        return {"ok": False, "detail": "这个 key 不对，或者已经停用了。"}
    if code == 0:
        return {"ok": False, "detail": "连不上判断服务，检查地址和网络。"}
    return {"ok": False, "detail": f"判断服务返回（{code}）。"}

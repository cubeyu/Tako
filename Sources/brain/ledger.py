"""The open-task ledger: what still has to be done, who it waits on, and when it is due.

This module keeps only the data and the rules for it. It has no HTTP door, never touches the
server or the routes, and nothing here registers itself anywhere else. A task records the
one thing in plain words, who asked for it, who or what it is held for, an optional deadline,
its ending, the evidence that supports it, and who opened it.

Two rules are load-bearing and are checked on purpose, not left to the caller:
- A task with neither a waiting-on point nor a deadline never raises a reminder, whatever its
  status or evidence say.
- A task Tako opened itself (`created_by` `tako`) does not enter the "等你处理" bucket, even
  while it stays open; it is an inference Tako made, and defaults to keeping the owner's
  attention free.

The ledger lives in `settings.RUNTIME / "ledger.json"`. The folder is made on first write; the
file is written through a temporary file and replaced atomically, owned by the owner alone
(`0o600`). A write that fails raises, so the caller can tell it did not go through. All access
is guarded by one in-process lock.
"""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
import tempfile
import threading
import time
from pathlib import Path

import settings

STATUSES = ("open", "done", "dropped")
CREATED_BY = ("owner", "tako")
# Who a task is held for. An empty waiting_on, or the words for the owner themselves, mean
# there is no outside party on the line: it is the owner's turn. Anything else names a person,
# a reply, a file or an approval the task waits on.
OWNER_ADDRESSES = ("", "owner", "主人", "我")
# The fields a caller may set on a task. `id`, `created` and `updated` are kept internal.
EDITABLE = ("what", "who_requested", "waiting_on", "due_at", "status", "evidence", "created_by")

_lock = threading.Lock()
_tasks: dict[str, dict] | None = None
_counter = 0


def _path() -> Path:
    return settings.RUNTIME / "ledger.json"


def _next_id() -> str:
    global _counter
    _counter += 1
    return f"t-{time.time_ns():x}-{_counter}"


# ---- input checking ----

def _check_due_at(value) -> str:
    """Keep an ISO-8601 date or datetime string; an empty string means no deadline. Anything else raises ValueError."""
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("due_at must be an ISO-8601 string")
    text = value.strip()
    if not text:
        return ""
    try:
        dt.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"due_at is not ISO-8601: {value!r}") from exc
    return text


def _check_status(value: str) -> str:
    if value not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)}: {value!r}")
    return value


def _check_created_by(value: str) -> str:
    if value not in CREATED_BY:
        raise ValueError(f"created_by must be one of {', '.join(CREATED_BY)}: {value!r}")
    return value


def _validate(fields: dict) -> dict:
    """Reject unknown keys and validate the known ones; never drop a bad field on the floor."""
    unknown = sorted(set(fields) - set(EDITABLE))
    if unknown:
        raise ValueError(f"unknown ledger fields: {', '.join(unknown)}")
    cleaned: dict = {}
    for key, value in fields.items():
        if key == "what":
            text = str(value)
            if not text.strip():
                raise ValueError("what must not be empty")
            cleaned[key] = text
        elif key in ("who_requested", "waiting_on", "evidence"):
            cleaned[key] = str(value)
        elif key == "due_at":
            cleaned[key] = _check_due_at(value)
        elif key == "status":
            cleaned[key] = _check_status(value)
        elif key == "created_by":
            cleaned[key] = _check_created_by(value)
    return cleaned


# ---- load and save ----

def _ensure() -> dict[str, dict]:
    """Load the ledger from disk on first use; a missing or broken file starts empty."""
    global _tasks
    if _tasks is None:
        try:
            data = json.loads(_path().read_text(encoding="utf-8"))
        except (OSError, TypeError, ValueError):
            data = []
        items = data.values() if isinstance(data, dict) else data if isinstance(data, list) else []
        _tasks = {str(item["id"]): dict(item) for item in items
                  if isinstance(item, dict) and "id" in item}
    return _tasks


def _save() -> None:
    """Write the whole ledger through a temporary file, then replace the target atomically.

    The folder is created as needed, the temporary file is owned by the owner alone, and any
    OS error is raised back to the caller rather than reported as a success.
    """
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=".ledger-", suffix=".tmp")
        temporary = Path(name)
        with os.fdopen(fd, "w", encoding="utf-8") as out:
            json.dump(list(_ensure().values()), out, ensure_ascii=False)
        os.chmod(temporary, 0o600)
        os.replace(temporary, path)
    except OSError:
        if temporary is not None:
            with contextlib.suppress(OSError):
                temporary.unlink()
        raise


def _reset() -> None:
    """Test-only: drop the in-memory copy so the next call starts from the file."""
    global _tasks
    with _lock:
        _tasks = None


# ---- reading time ----

def _now(now=None) -> dt.datetime:
    """Normalize a caller-supplied moment to a timezone-aware datetime in the owner's zone."""
    if now is None:
        return dt.datetime.now(settings.ZONE)
    if isinstance(now, (int, float)):
        return dt.datetime.fromtimestamp(now, settings.ZONE)
    if isinstance(now, dt.datetime):
        return now.replace(tzinfo=settings.ZONE) if now.tzinfo is None else now
    raise ValueError("now must be a datetime, an epoch number, or None")


def _due_stamp(task: dict) -> dt.datetime | None:
    """The parsed deadline, timezone-aware; None when there is none."""
    due_at = task.get("due_at") or ""
    if not due_at:
        return None
    stamp = dt.datetime.fromisoformat(due_at.replace("Z", "+00:00"))
    return stamp.replace(tzinfo=settings.ZONE) if stamp.tzinfo is None else stamp


# ---- opening and changing ----

def open_task(what, *, who_requested="", waiting_on="", due_at="", evidence="", created_by="tako") -> dict:
    """Open a new task. Tako opens its own as `created_by` `tako`; an owner-originated task says `owner`."""
    cleaned = _validate({
        "what": what,
        "who_requested": who_requested,
        "waiting_on": waiting_on,
        "due_at": due_at,
        "evidence": evidence,
        "created_by": created_by,
    })
    now = time.time()
    task = {
        "id": _next_id(),
        "what": cleaned["what"],
        "who_requested": cleaned["who_requested"],
        "waiting_on": cleaned["waiting_on"],
        "due_at": cleaned["due_at"],
        "status": "open",
        "evidence": cleaned["evidence"],
        "created_by": cleaned["created_by"],
        "created": now,
        "updated": now,
    }
    with _lock:
        _ensure()[task["id"]] = task
        _save()
    return dict(task)


def update(task_id, **fields) -> dict:
    """Change any editable fields on one task. Unknown fields, statuses, owners or deadlines raise ValueError."""
    cleaned = _validate(fields)
    with _lock:
        store = _ensure()
        task = store.get(str(task_id))
        if task is None:
            raise ValueError(f"unknown task: {task_id!r}")
        task.update(cleaned)
        task["updated"] = time.time()
        _save()
        return dict(task)


def finish(task_id, *, evidence="") -> dict:
    """Close a task as done. `evidence` records what shows it is finished; an empty note keeps the old one."""
    with _lock:
        task = _ensure().get(str(task_id))
        if task is None:
            raise ValueError(f"unknown task: {task_id!r}")
        task["status"] = "done"
        if evidence:
            task["evidence"] = str(evidence)
        task["updated"] = time.time()
        _save()
        return dict(task)


def drop(task_id, *, evidence="") -> dict:
    """Close a task as dropped. `evidence` records why it was set aside; an empty note keeps the old one."""
    with _lock:
        task = _ensure().get(str(task_id))
        if task is None:
            raise ValueError(f"unknown task: {task_id!r}")
        task["status"] = "dropped"
        if evidence:
            task["evidence"] = str(evidence)
        task["updated"] = time.time()
        _save()
        return dict(task)


# ---- listings ----

def tasks(*, status=None, created_by=None) -> list[dict]:
    """Every task, newest first, optionally narrowed to one status or one creator."""
    if status is not None:
        _check_status(status)
    if created_by is not None:
        _check_created_by(created_by)
    with _lock:
        rows = list(_ensure().values())
    rows = [dict(row) for row in rows
            if (status is None or row.get("status") == status)
            and (created_by is None or row.get("created_by") == created_by)]
    rows.sort(key=lambda row: row.get("updated", 0), reverse=True)
    return rows


def _held_for_owner(task: dict) -> bool:
    """Whether an open task is the owner's turn: owner-originated and waiting on no outside party."""
    if task.get("created_by") == "tako":
        return False
    return (task.get("waiting_on") or "").strip() in OWNER_ADDRESSES


def waiting_for_owner() -> list[dict]:
    """The "等你处理" bucket: open tasks the owner originated and has to look at or answer.

    A task waits on the owner only when it has no outside party on the line (its `waiting_on`
    is empty or names the owner). Tasks Tako opened itself (`created_by` `tako`) are left out on
    purpose: an inference Tako made must not take up the owner's attention by default.
    """
    return [task for task in tasks(status="open") if _held_for_owner(task)]


def waiting_on_others() -> list[dict]:
    """The other bucket: open tasks not held for the owner — waiting on a person, a reply, a file,
    an approval, or Tako's own follow-up. The two buckets split the open set with no overlap and
    nothing left out.
    """
    return [task for task in tasks(status="open") if not _held_for_owner(task)]


def due(now=None) -> list[dict]:
    """Open tasks whose deadline is today or already past, soonest first."""
    moment = _now(now)
    rows = [task for task in tasks(status="open") if (stamp := _due_stamp(task)) is not None]
    rows.sort(key=lambda task: _due_stamp(task))
    today = moment.astimezone(settings.ZONE).date()
    return [task for task in rows if _due_stamp(task).astimezone(settings.ZONE).date() <= today]


# ---- reminders ----

def remindable(task: dict, now=None) -> bool:
    """Whether a task should be brought up.

    The first rule: a task waiting on no one and with no deadline never reminds, whatever its
    status or evidence. Beyond that, only an open task with a real point to raise is remindable.
    """
    if not isinstance(task, dict):
        return False
    waiting_on = (task.get("waiting_on") or "").strip()
    due_at = (task.get("due_at") or "").strip()
    if not waiting_on and not due_at:
        return False
    return task.get("status") == "open"


def reminders(now=None) -> list[dict]:
    """The open tasks that have a point to raise now, due soonest first."""
    rows = [dict(task) for task in tasks() if remindable(task, now)]
    rows.sort(key=lambda task: (_due_stamp(task) or dt.datetime.max.replace(tzinfo=settings.ZONE)))
    return rows


def today(now=None) -> dict:
    """What the panel shows under "今天有什么": what is due, and what is held for the owner."""
    return {"due": due(now), "waiting": waiting_for_owner()}

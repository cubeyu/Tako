"""The scenes of the Mac's own suite that need no Mac, run here and reported: not the promise itself (that is tests/test_windows.py).

Run: python -B tests/on_windows.py

Every group runs in a process of its own with a time limit. The Mac's suite is written for a Mac that is there — its windows to point at,
its sandbox, its `sh` — and the scenes that need those are the Mac's business; the ones below are the ones that hold when there is only a brain
and a panel in a browser. A group that waits on something that will never answer here fails at the limit instead of hanging CI.
A group that fails is given one more try before it is called a failure: a runner under load answers in five what a quiet machine answers in one.

This is a report rather than a gate on purpose. These scenes were written against a Mac with a queue of its own behind them; on a shared runner
a few of them race over a folder the turn leaves behind, which says nothing about Windows and would otherwise decide whether the preview is built
at all. The platform itself — where the folder is, `.cmd` through the shell, no hands, which paths can be pointed at — is gated in
tests/test_windows.py, and this file prints `::error`/`::notice` lines so a scene that stops holding is still visible on the run's page.
"""
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIMIT = 420  # a scene that needs a Mac's window waits for good; the whole group is given this long, and then called a failure

GROUPS = (
    "test_turns.py::AQuestion",
    "test_turns.py::PointingAtThings",
    "test_turns.py::WhereScriptsGo",
    "test_turns.py::WhereItWritesWithoutAsking",
    "test_turns.py::ShowingWithControl",
    "test_turns.py::WhenTheModelFails",
    "test_turns.py::Stop",
    "test_turns.py::AnotherAgent",
    "test_turns.py::ATool",
    "test_turns.py::AReplacement",
    "test_turns.py::TwoTiers",
    "test_turns.py::OwnerSettings",
    "test_turns.py::ChosenBrain",
    "test_turns.py::Throwaways",
    "test_turns.py::TheSwitch",
    "test_turns.py::Summarizing",
    "test_turns.py::ASummaryAfterTheJob",
    "test_turns.py::AQuietThread",
    "test_turns.py::TheModelCantBeReached",
    "test_turns.py::OneThingAWindow",
    "test_turns.py::OneThingOnTheDesktop",
    "test_turns.py::StuckFromTheDesktop",
    "test_turns.py::TheOwnerMovesOn",
    "test_turns.py::WhereItsHandsAre",
    "test_turns.py::TheRecord",
    "test_turns.py::NeedingTheRealPointer",
    "test_turns.py::FillingAWebPage",
    "test_turns.py::HandingAFileToAnotherApp",
    "test_turns.py::SeeingAFileWithoutAnApp",
    "test_turns.py::WaitingOnAnotherWindow",
    "test_turns.py::SpeakingDuringATurn",
    "test_turns.py::DingTalkChats",  # a window that can't be read: the owner names the chat in the panel, and each chat keeps its own words
)


def run(group):
    """One group, in a process of its own. Returns (passed, seconds, output)."""
    file, _, chosen = group.partition("::")
    command = [sys.executable, "-B", str(ROOT / "tests" / file)]
    if chosen:
        command += ["-k", chosen]
    environment = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    environment.pop("TAKO_HOME", None)  # each scene makes its own home
    environment.pop("TAKO_TEST_THREADS", None)  # one thread per conversation: the way it runs by default
    started = time.time()
    # A file, not a pipe: a scene that hangs leaves children behind holding the pipe, and a reader of that pipe waits with them.
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as sink:
        try:
            done = subprocess.run(command, cwd=ROOT, env=environment, stdout=sink, stderr=subprocess.STDOUT, timeout=LIMIT)
            passed = done.returncode == 0
        except subprocess.TimeoutExpired:
            passed = False
            sink.write(f"\n没有在 {LIMIT} 秒内结束：这一组等的东西在这里不会来。\n")
        sink.seek(0)
        return passed, time.time() - started, sink.read()


def main():
    if os.name != "nt":
        print("这是 Windows 预览版的检查；Mac 上跑 tests/ 里自己的那些。")
        return 0
    failures, second_time = [], []
    for group in GROUPS:
        passed, seconds, output = run(group)
        note = ""
        if not passed:
            again, more, output_again = run(group)
            seconds += more
            if again:
                passed, note = True, "（第二遍才过）"
                second_time.append(group)
            else:
                output = output_again  # the failure to read is the one that stayed a failure
        print(f"{'ok  ' if passed else 'FAIL'} {group} ({seconds:.1f}s){note}", flush=True)
        if not passed:
            failures.append(group)
            print(output[-4000:], flush=True)
    print(f"\n{len(GROUPS) - len(failures)}/{len(GROUPS)} 组通过", flush=True)
    if second_time:
        print("第二遍才过的：" + "、".join(second_time), flush=True)
        print("::notice title=Windows scenes::第二遍才过：" + "、".join(second_time), flush=True)
    if failures:
        print("没过的：" + "、".join(failures), flush=True)
        print("::error title=Windows scenes::这些场景在这台机器上没成立：" + "、".join(failures), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

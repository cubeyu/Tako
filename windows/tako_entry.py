"""The frozen Windows build's entry: the same brain the Mac app starts.

Two ways to arrive. The Windows shell starts this with `--no-browser` and an empty
`TAKO_NO_HANDS` (hands alive, panel in the shell's own window); a source run has no app
beside it, so `TAKO_NO_HANDS` defaults to `1` and the panel opens in the browser.
"""
from __future__ import annotations

import asyncio
import os
import sys

os.environ.setdefault("TAKO_NO_HANDS", "1")

# `Tako.exe acp` / `Tako.exe mcp` / `Tako.exe ask ...`: the same words the `tako` command
# answers on the Mac. The packaged build has no separate `tako` script, so a client that wants
# to hang Tako on (an editor speaking ACP, an assistant speaking MCP) points at this exe with
# the subcommand as its first argument. Anything else is the brain starting up as usual.
CLI_COMMANDS = ("ask", "job", "stop", "windows", "history", "memory", "mcp", "acp")
if len(sys.argv) > 1 and sys.argv[1] == "--portrait-check":
    # What the owner's own words add up to: the count and the four axes, printed as JSON, with no model key and no
    # window. The packaged build has no python beside it, so the check has to be a word this exe answers.
    from portrait_feed import main as portrait_check  # noqa: E402  — after TAKO_NO_HANDS is settled, before the brain starts

    sys.exit(portrait_check(sys.argv[2:]))
if len(sys.argv) > 1 and sys.argv[1] in CLI_COMMANDS:
    from tako_cli import main as cli_main  # noqa: E402  — the CLI owns stdio end to end from here

    sys.exit(cli_main())
# `--no-browser` is this entry's own cue: the Windows shell passes it to say "don't open a
# browser", but the brain's argparse (`tako_server.py`) does not know that flag. Strip it off
# before the brain parses argv — otherwise argparse exits 2 with "unrecognized arguments:
# --no-browser". Keep the decision separate from the strip: when --no-browser was given, do
# not append `--open-browser`; otherwise, with no browser flag at all, append it (panel in
# the owner's browser).
no_browser = "--no-browser" in sys.argv
if no_browser:
    sys.argv[:] = [arg for arg in sys.argv if arg != "--no-browser"]
if not no_browser and "--open-browser" not in sys.argv:
    sys.argv.append("--open-browser")

from tako_server import main  # noqa: E402  — after the two decisions above, so the brain starts up knowing them

if __name__ == "__main__":
    asyncio.run(main())

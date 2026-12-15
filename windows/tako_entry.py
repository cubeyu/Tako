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

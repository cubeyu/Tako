"""The frozen Windows build's entry: the same brain the Mac app starts, with the panel in the owner's browser.

No app stands beside this one, so there are no hands, and the panel is a page: both said here, before the brain begins.
"""
from __future__ import annotations

import asyncio
import os
import sys

os.environ.setdefault("TAKO_NO_HANDS", "1")
if not any(flag in sys.argv for flag in ("--open-browser", "--no-browser")):
    sys.argv.append("--open-browser")

from tako_server import main  # noqa: E402  — after the two decisions above, so the brain starts up knowing them

if __name__ == "__main__":
    asyncio.run(main())

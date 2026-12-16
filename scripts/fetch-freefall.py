#!/usr/bin/env python3
"""Put freefall's official Windows build inside Tako, byte for byte as upstream ships it.

Freefall (https://github.com/walidboulanouar/freefall, MIT) is not vendored as code:
Tako runs it as two processes, the CLI (`freefall-windows.exe`) and the brain
(`brain\\python\\python.exe -B -m freefall.cli serve`). So the only thing this script
does is fetch the release MSI, check it against upstream's SHA256SUMS, unpack it and
copy the two pieces into the app folder. Nothing inside `freefall/` is edited afterwards
- that is the contract behind docs/FREEFALL.md.

What it removes is installer weight the brain never imports at run time (debug
symbols, pip, Tk, headers, import libraries). The list is in TRIM below, each entry
with the reason, and every run prints what it dropped so the numbers can be checked.

    python scripts/fetch-freefall.py                        # into dist\\Tako-win-x64\\Tako-win\\freefall
    python scripts/fetch-freefall.py --msi /tmp/ff.msi      # reuse a downloaded MSI (still hash-checked)
    python scripts/fetch-freefall.py --no-trim              # keep the MSI as-is (~246 MB)
    python scripts/fetch-freefall.py --mirror https://gh-proxy.com/https://github.com
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

VERSION = "0.2.0"
ASSET = "Freefall-windows-x64.msi"
UPSTREAM = "https://github.com/walidboulanouar/freefall"
RELEASE_URL = f"{UPSTREAM}/releases/download/v{VERSION}"
# The digest upstream publishes in SHA256SUMS for v0.2.0's Windows asset. Kept here
# too, so a tampered SHA256SUMS alone is not enough to pass; both must agree.
MSI_SHA256 = "2ffaef857ce97a0719af6f79349a1a11cac9f1d2ec482842788fdda46cc37ab4"
MSI_BYTES = 62_866_553
MIRRORS = ["https://github.com", "https://gh-proxy.com/https://github.com"]

# Relative to freefall/brain/python. Each entry: (pattern, why it can go).
# Verified against src/freefall in the same release: no module imports tkinter,
# pythonwin, pip or Tk at import time (`grep -rn tkinter src/freefall` -> no hits;
# pip/pythonwin only appear inside message strings).
TRIM: list[tuple[str, str]] = [
    ("**/*.pdb", "debug symbols; the brain is not debugged and they are 83 MB"),
    ("Lib/site-packages/pip", "installer; the brain imports nothing from it"),
    ("Lib/site-packages/pip-*.dist-info", "pip's metadata, same reason"),
    ("Lib/site-packages/pythonwin", "PyWin32's IDE; pywin32.pth does not pull it"),
    ("**/*.chm", "PyWin32 help file"),
    ("Lib/tkinter", "no module in src/freefall imports tkinter"),
    ("DLLs/_tkinter.pyd", "Tk's binding, unused"),
    ("DLLs/tcl86t.dll", "Tk runtime, unused"),
    ("DLLs/tk86t.dll", "Tk runtime, unused"),
    ("tcl", "Tcl library tree, unused"),
    ("include", "C headers, only needed to build extensions"),
    ("libs", "import libraries, only needed to link extensions"),
]

WANT_BIN = "freefall-windows.exe"
WANT_BRAIN = Path("brain/python/python.exe")
BUDGET_MB = 130


def log(msg: str) -> None:
    print(msg, flush=True)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def tree_bytes(root: Path) -> tuple[int, int]:
    total = 0
    count = 0
    for base, _dirs, files in os.walk(root):
        for name in files:
            try:
                total += (Path(base) / name).stat().st_size
                count += 1
            except OSError:
                pass
    return total, count


def mb(n: int) -> str:
    return f"{n / 1048576:.1f} MB"


def download(url: str, dest: Path, mirrors: list[str]) -> str:
    """Try each mirror in turn; return the one that worked."""
    last = ""
    for mirror in mirrors:
        full = url.replace("https://github.com", mirror.rstrip("/"), 1)
        log(f"  fetching {full}")
        started = time.time()
        proc = subprocess.run(
            ["curl", "-fL", "--retry", "2", "--connect-timeout", "20", "-o", str(dest), full],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and dest.exists() and dest.stat().st_size > 0:
            log(f"  got {mb(dest.stat().st_size)} in {time.time() - started:.0f}s via {mirror}")
            return mirror
        last = (proc.stderr or "").strip().splitlines()[-1:] and proc.stderr.strip().splitlines()[-1] or f"exit {proc.returncode}"
        log(f"  mirror failed: {last}")
    raise SystemExit(f"could not download {url}: {last}")


def check_msi(msi: Path) -> str:
    digest = sha256(msi)
    if digest != MSI_SHA256:
        raise SystemExit(
            f"{msi} is not v{VERSION}'s Windows asset\n  got      {digest}\n  expected {MSI_SHA256}"
        )
    log(f"  msi sha256 ok: {digest} ({msi.stat().st_size:,} B)")
    return digest


def check_sums(msi_name: str, mirrors: list[str], work: Path) -> None:
    """Second opinion from the release's SHA256SUMS; unreachable is not fatal."""
    dest = work / "SHA256SUMS"
    for mirror in mirrors:
        full = f"{RELEASE_URL}/SHA256SUMS".replace("https://github.com", mirror.rstrip("/"), 1)
        proc = subprocess.run(
            ["curl", "-fsSL", "--connect-timeout", "20", "-o", str(dest), full],
            capture_output=True,
            text=True,
        )
        if proc.returncode == 0 and dest.exists():
            for line in dest.read_text(encoding="utf-8", errors="replace").splitlines():
                parts = line.split()
                if len(parts) == 2 and parts[1].lstrip("*") == msi_name:
                    if parts[0].lower() != MSI_SHA256:
                        raise SystemExit(
                            f"upstream SHA256SUMS disagrees with this script: {parts[0]} vs {MSI_SHA256}"
                        )
                    log(f"  SHA256SUMS agrees ({mirror})")
                    return
            log("  SHA256SUMS fetched but lists no Windows asset; keeping the built-in digest")
            return
    log("  SHA256SUMS not reachable; the built-in digest was checked, that is all")


def extract(msi: Path, out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    if sys.platform == "win32":
        log_path = out.parent / "msiexec.log"
        proc = subprocess.run(
            ["msiexec", "/a", str(msi), "/qn", f"TARGETDIR={out}", "/L*v", str(log_path)],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            tail = ""
            if log_path.exists():
                tail = "\n".join(log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-15:])
            raise SystemExit(f"msiexec /a failed (exit {proc.returncode})\n{tail}")
    else:
        tool = shutil.which("msiextract")
        if not tool:
            raise SystemExit("msiextract not found (Debian/Ubuntu: apt install msitools)")
        proc = subprocess.run([tool, "-C", str(out), str(msi)], capture_output=True, text=True)
        if proc.returncode != 0:
            raise SystemExit(f"msiextract failed (exit {proc.returncode}): {proc.stderr.strip()[:800]}")
    exes = list(out.rglob(WANT_BIN))
    if len(exes) != 1:
        raise SystemExit(f"expected exactly one {WANT_BIN} under {out}, found {len(exes)}")
    log(f"  unpacked: {exes[0].relative_to(out)}")


def find_root(out: Path) -> Path:
    """The folder that holds bin/ and brain/ (layout differs between msiexec and msiextract)."""
    exe = list(out.rglob(WANT_BIN))[0]
    root = exe.parent.parent
    if not (root / WANT_BRAIN).exists():
        raise SystemExit(f"{root} has no {WANT_BRAIN}; the MSI layout changed")
    return root


def trim(brain_python: Path) -> tuple[list[dict], int]:
    dropped = []
    freed = 0
    for pattern, why in TRIM:
        hits = sorted(glob.glob(str(brain_python / pattern), recursive=True))
        if not hits:
            log(f"  trim: {pattern:38s} MISSING (expected it; upstream layout changed?)")
            continue
        size = 0
        for hit in hits:
            target = Path(hit)
            if target.is_dir():
                size += tree_bytes(target)[0]
            else:
                size += target.stat().st_size
        for hit in hits:
            target = Path(hit)
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        freed += size
        dropped.append({"pattern": pattern, "bytes": size, "why": why, "matches": len(hits)})
        log(f"  trim: {pattern:38s} -{mb(size):>9s}  {why}")
    return dropped, freed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dest", default="dist/Tako-win-x64/Tako-win/freefall", help="where bin/ and brain/ land")
    ap.add_argument("--msi", help="reuse this MSI instead of downloading one (hash still checked)")
    ap.add_argument("--mirror", action="append", help="mirror base to try first (repeatable)")
    ap.add_argument("--no-trim", action="store_true", help="copy the MSI's brain untouched")
    ap.add_argument("--force", action="store_true", help="re-extract even if the stamp matches")
    ap.add_argument("--work", help="scratch dir (default: a temp dir)")
    args = ap.parse_args()

    started = time.time()
    dest = Path(args.dest).resolve()
    stamp = dest / f".freefall-v{VERSION}-{MSI_SHA256[:12]}"
    if stamp.exists() and not args.force:
        body, count = tree_bytes(dest / "brain")
        log(f"already there: {dest} ({mb(body)}, {count} files) - --force to rebuild")
        return 0

    mirrors = (args.mirror or []) + MIRRORS
    work = Path(args.work).resolve() if args.work else Path(tempfile.mkdtemp(prefix="freefall-"))
    work.mkdir(parents=True, exist_ok=True)
    unpacked = work / "unpacked"

    log(f"freefall v{VERSION} -> {dest}")
    if args.msi:
        msi = Path(args.msi).resolve()
        if not msi.exists():
            raise SystemExit(f"{msi} does not exist")
        log(f"  using {msi} ({msi.stat().st_size:,} B)")
    else:
        msi = work / ASSET
        if msi.exists() and sha256(msi) == MSI_SHA256:
            log(f"  reusing {msi} ({msi.stat().st_size:,} B)")
        else:
            download(f"{RELEASE_URL}/{ASSET}", msi, mirrors)
    check_msi(msi)
    check_sums(ASSET, mirrors, work)

    log("  unpacking")
    extract(msi, unpacked)
    src = find_root(unpacked)

    log(f"  copying into {dest}")
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "bin").mkdir(parents=True)
    (dest / "brain").mkdir(parents=True)
    shutil.copy2(src / "bin" / WANT_BIN, dest / "bin" / WANT_BIN)
    shutil.copytree(src / "brain", dest / "brain", dirs_exist_ok=True)
    for extra in ("LICENSE.txt", "freefall-brain.cmd"):
        if (src / extra).exists():
            shutil.copy2(src / extra, dest / extra)

    before = tree_bytes(dest / "brain")
    dropped: list[dict] = []
    freed = 0
    if not args.no_trim:
        log("  trimming installer weight")
        dropped, freed = trim(dest / "brain/python")
    after = tree_bytes(dest / "brain")
    exe_bytes = (dest / "bin" / WANT_BIN).stat().st_size

    total, count = tree_bytes(dest)
    manifest = {
        "freefall": VERSION,
        "upstream": UPSTREAM,
        "license": "MIT",
        "asset": ASSET,
        "msi_sha256": MSI_SHA256,
        "msi_bytes": msi.stat().st_size,
        "cli_exe_bytes": exe_bytes,
        "cli_exe_sha256": sha256(dest / "bin" / WANT_BIN),
        "brain_bytes": after[0],
        "brain_files": after[1],
        "brain_bytes_before_trim": before[0],
        "trimmed_bytes": freed,
        "trimmed": dropped,
        "total_bytes": total,
        "total_files": count,
        "fetched_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "script": "scripts/fetch-freefall.py",
    }
    (dest / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (dest / "MANIFEST.txt").write_text(
        "\n".join(
            [
                f"freefall v{VERSION} (MIT) - https://github.com/walidboulanouar/freefall",
                f"asset      {ASSET}  {MSI_SHA256}",
                f"cli        bin/{WANT_BIN}  {exe_bytes:,} B  {manifest['cli_exe_sha256']}",
                f"brain      brain/python  {after[0]:,} B  {after[1]} files"
                + (f"  (trimmed from {before[0]:,} B, -{freed:,} B)" if freed else ""),
                "unmodified upstream files; see docs/FREEFALL.md",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    stamp.write_text(manifest["fetched_at"] + "\n", encoding="utf-8")
    if not args.work and not args.msi:
        log(f"  leaving {work} in place for inspection")

    log("")
    log(f"  total      {mb(total)} ({total:,} B), {count} files, {time.time() - started:.0f}s")
    log(f"  cli        {exe_bytes:,} B  {manifest['cli_exe_sha256']}")
    log(f"  brain      {mb(after[0])} ({after[0]:,} B), {after[1]} files")
    if args.no_trim:
        log("  --no-trim: nothing dropped")
    elif total > BUDGET_MB * 1048576:
        log(f"  OVER BUDGET: {mb(total)} > {BUDGET_MB} MB - report this number before shipping")
    else:
        log(f"  within budget: {mb(total)} <= {BUDGET_MB} MB")
    log(f"  {dest}")
    print(json.dumps({"ok": True, "dest": str(dest), **{k: manifest[k] for k in ("total_bytes", "total_files", "brain_bytes", "cli_exe_bytes")}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())

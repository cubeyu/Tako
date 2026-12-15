"""Where a turn writes its work, and replacing a document only after a backup."""
from __future__ import annotations

import base64
import contextlib
import datetime as dt
import glob
import os
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

import settings
from file_access import protected_denial
from settings import BACKUPS, RUNTIME, WORK, ZONE, WINDOWS

# Pictures the model can be shown; documents need a renderer, which the Windows preview build does not carry.
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".heic"}

PRODUCTS = "产出文件"
RECORDS = "对话记录"
WORK_DAYS, BACKUP_DAYS = 7, 30
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def products_root():
    return settings.output_root() / PRODUCTS


def output_roots():
    """Where a turn's work may be: Tako's folder, the fallback when that can't be written, and the scratch."""
    return (settings.output_root(), RUNTIME / "output", WORK)


def folder_name(chat):
    return re.sub(r"[^\w\u4e00-\u9fff-]+", "-", chat["name"] if chat else "tako").strip("-")[:24] or "tako"


def file_pictures(path, first=1, count=6):
    """A document as pictures of its pages, with nothing on screen. This runs out here because the model's sandbox stops LibreOffice and Quick Look, and it would otherwise ask the owner, or open Word in front of them, just to see its own work. No profile or copy stays behind."""
    source = Path(path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(path)
    tools = (os.environ.get("PATH", "") if WINDOWS else
             f"{os.environ.get('PATH', '')}:/opt/homebrew/bin:/usr/local/bin:/Applications/LibreOffice.app/Contents/MacOS")
    def run(*command):
        result = subprocess.run(command, capture_output=True, timeout=90, check=False)
        detail = (result.stdout + result.stderr).decode(errors="replace")
        if protected_denial(detail, path=source):
            raise PermissionError("protected folder")

    with tempfile.TemporaryDirectory(dir=RUNTIME) as work:
        work = Path(work)
        pdf = source if source.suffix.lower() == ".pdf" else None
        soffice = shutil.which("soffice", path=tools)
        if not pdf and soffice:
            run(soffice, "--headless", "--norestore", f"-env:UserInstallation=file://{work}/profile", "--convert-to", "pdf", "--outdir", str(work), str(source))
            pdf = next(work.glob("*.pdf"), None)
        poppler = shutil.which("pdftoppm", path=tools)
        if pdf and poppler:
            run(poppler, "-jpeg", "-r", "80", "-f", str(first), "-l", str(first + count - 1), str(pdf), str(work / "page"))
            pages = sorted(work.glob("page*.jpg"))
        elif WINDOWS:
            # No Quick Look or sips on Windows: read pictures through Pillow if the packaged build carries it,
            # falling back to PowerShell's System.Drawing. An unreadable file comes back as an empty list, never an exception.
            pages = _windows_picture_pages(source, work)
        else:  # Quick Look comes with every Mac, and shows the first page only.
            run("/usr/bin/qlmanage", "-t", "-s", "1200", "-o", str(work), str(source))
            pages = []
            for picture in work.glob("*.png"):
                run("/usr/bin/sips", "-s", "format", "jpeg", str(picture), "--out", str(picture.with_suffix(".jpg")))
                pages.append(picture.with_suffix(".jpg"))
        return [base64.b64encode(page.read_bytes()).decode() for page in pages if page.is_file()]


def _windows_picture_pages(source, work):
    """One picture as a JPEG on Windows: Pillow if packaged, else PowerShell System.Drawing. [] when neither can read this file."""
    if source.suffix.lower() not in IMAGE_SUFFIXES:
        return []
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image is not None:
        try:
            with Image.open(source) as picture:
                picture = picture.convert("RGB")
                picture.thumbnail((1600, 1600))
                out = work / f"{source.stem}.jpg"
                picture.save(out, "JPEG", quality=80)
            return [out] if out.is_file() else []
        except (OSError, ValueError, TypeError):
            return []
    out = work / f"{source.stem}.jpg"
    try:
        escaped = str(source).replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Drawing; "
              f"$img = [System.Drawing.Image]::FromFile('{escaped}'); "
              f"$img.Save('{out}', [System.Drawing.Imaging.ImageFormat]::Jpeg); $img.Dispose()")
        result = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return []
    return [out] if result.returncode == 0 and out.is_file() else []


LIGHT_PICTURE_BYTES = 400_000  # A picture handed over above this goes to the model as a smaller copy.


def light_picture(path, work):
    """What the model looks at, not what it works with: a phone poster or screenshot is often a few MB of PNG, and every request
    of the turn uploads it again, so on a slow uplink it never arrives. A JPEG at the size the model sees anyway carries the same."""
    source = Path(path)
    if not work or source.stat().st_size <= LIGHT_PICTURE_BYTES:
        return str(source)
    if WINDOWS:
        light = _windows_light_copy(source, work)
        return str(light) if light else str(source)
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        with tempfile.NamedTemporaryFile(dir=work, prefix="看图-", suffix=".jpg", delete=False) as copy:
            light = Path(copy.name)
        keep = False
        try:
            converted = subprocess.run(
                ["/usr/bin/sips", "-Z", "1600", "-s", "format", "jpeg", "-s", "formatOptions", "80", str(source), "--out", str(light)],
                capture_output=True, timeout=30, check=False,
            )
            keep = converted.returncode == 0 and 0 < light.stat().st_size < source.stat().st_size
            if keep:
                return str(light)
        finally:
            if not keep:
                light.unlink(missing_ok=True)
    return str(source)


def _windows_light_copy(source, work):
    """A smaller JPEG copy for the request on Windows: Pillow if packaged, else PowerShell System.Drawing. None when neither works."""
    try:
        from PIL import Image
    except ImportError:
        Image = None
    if Image is not None:
        with tempfile.NamedTemporaryFile(dir=work, prefix="看图-", suffix=".jpg", delete=False) as copy:
            light = Path(copy.name)
        try:
            with Image.open(source) as picture:
                picture = picture.convert("RGB")
                picture.thumbnail((1600, 1600))
                picture.save(light, "JPEG", quality=80)
            if 0 < light.stat().st_size < source.stat().st_size:
                return light
            light.unlink(missing_ok=True)
        except (OSError, ValueError, TypeError):
            light.unlink(missing_ok=True)
        return None
    with tempfile.NamedTemporaryFile(dir=work, prefix="看图-", suffix=".jpg", delete=False) as copy:
        light = Path(copy.name)
    try:
        escaped = str(source).replace("'", "''")
        ps = ("Add-Type -AssemblyName System.Drawing; "
              f"$img = [System.Drawing.Image]::FromFile('{escaped}'); "
              f"$img.Save('{light}', [System.Drawing.Imaging.ImageFormat]::Jpeg); $img.Dispose()")
        result = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=30, check=False)
        if result.returncode == 0 and 0 < light.stat().st_size < source.stat().st_size:
            return light
        light.unlink(missing_ok=True)
    except (OSError, subprocess.SubprocessError):
        light.unlink(missing_ok=True)
    return None


def file_in_title(title):
    """A window that only names its document: WPS doesn't hold a Word file open, so no process can say where it is. WeChat's folder first, then Spotlight, and only when one file fits."""
    name = Path(str(title or "").replace("[只读]", "").strip()).name
    if not re.fullmatch(r".+\.(docx?|xlsx?|pptx?|pdf|csv|txt|md|key|numbers|pages)", name, re.I):
        return None
    if WINDOWS:
        # Spotlight (mdfind) and the Mac's WeChat container do not exist here; this preview build has no window resolver either.
        return None
    wechat = Path.home() / "Library/Containers/com.tencent.xinWeChat/Data/Documents/xwechat_files"
    found = sorted(wechat.glob(f"*/msg/file/*/{glob.escape(name)}"), key=lambda path: path.stat().st_mtime)
    if found:
        return str(found[-1])
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        lines = subprocess.run(["/usr/bin/mdfind", "-name", name], capture_output=True, text=True, timeout=3).stdout.splitlines()
        exact = [line for line in lines if Path(line).name == name]
        if len(exact) == 1:
            return exact[0]
    return None


def make_output_dir(chat):
    """Where a turn puts what it hands the owner. A folder the owner refused or that can't exist never stops the work: it goes to Tako's own."""
    day = dt.datetime.now(ZONE).strftime("%Y-%m-%d")
    for root in (products_root(), RUNTIME / "output"):
        path = root / day / folder_name(chat)
        with contextlib.suppress(OSError):
            path.mkdir(parents=True, exist_ok=True)
            return path
    raise OSError("no folder to write in")


def make_work_dir(chat):
    """The turn's scratch, where commands run: what it needs on the way and nobody asked for."""
    path = WORK / dt.datetime.now(ZONE).strftime("%Y-%m-%d") / folder_name(chat)
    path.mkdir(parents=True, exist_ok=True)
    return path


def tidy_output_dir(path):
    """Nothing landed in it: it goes, and so do the day's folder and 产出文件 if they are empty now."""
    with contextlib.suppress(OSError):
        path.rmdir()
        path.parent.rmdir()
        path.parent.parent.rmdir()


def files_in(folder):
    """Every file under a folder and when it last changed, hidden ones left out."""
    found = {}
    with contextlib.suppress(OSError):
        for path in Path(folder).rglob("*"):
            if path.is_file() and not any(part.startswith(".") for part in path.relative_to(folder).parts):
                with contextlib.suppress(OSError):
                    found[str(path)] = path.stat().st_mtime
    return found


def made_since(folder, before):
    """What this one ask made or changed in the folder, not what earlier asks left there."""
    return sorted(path for path, changed in files_in(folder).items() if before.get(path) != changed)


def _to_trash(path):
    trash = Path.home() / ".Trash"
    target = trash / path.name
    if target.exists():
        target = trash / f"{path.stem} {time.strftime('%H.%M.%S')}{path.suffix}"
    shutil.move(str(path), str(target))


def tidy_runtime(now=None):
    """Tako's own leftovers, without asking: scratch after a week is gone, backups after a month go to the Trash. What the owner was handed is theirs to delete."""
    now = now or time.time()
    with contextlib.suppress(OSError):
        for day in WORK.iterdir():
            if day.is_dir() and now - day.stat().st_mtime > WORK_DAYS * 86400:
                shutil.rmtree(day, ignore_errors=True)
    with contextlib.suppress(OSError):
        for backup in BACKUPS.iterdir():
            if now - backup.stat().st_mtime > BACKUP_DAYS * 86400:
                with contextlib.suppress(OSError):
                    _to_trash(backup)


def move_old_layout(root=None):
    """Before 对话记录 and 产出文件, a day's folders sat in Tako's folder itself as TAKO-name: they go where they belong now. Only Tako's own, never anything else in there."""
    root = Path(root or settings.output_root())
    with contextlib.suppress(OSError):
        for day in root.iterdir():
            if not (day.is_dir() and DAY.fullmatch(day.name)):
                continue
            for old in day.iterdir():
                if old.is_dir() and old.name.startswith("TAKO-"):
                    target = root / PRODUCTS / day.name / (old.name[5:] or "tako")
                    if not target.exists():
                        target.parent.mkdir(parents=True, exist_ok=True)
                        old.rename(target)
            with contextlib.suppress(OSError):
                (day / ".DS_Store").unlink(missing_ok=True)
                day.rmdir()


def change_problem(source, copy):
    if not source.is_file() or not copy.is_file():
        return "原文件或副本不存在"
    if not any(copy.resolve().is_relative_to(root.resolve()) for root in output_roots()):
        return "副本要放在本轮草稿目录或作品目录里"
    if source.stat().st_mtime > copy.stat().st_mtime:
        return "原文件在复制之后又变过，这份副本已经旧了。重新复制再改。"
    return None


def back_up(source):
    BACKUPS.mkdir(parents=True, exist_ok=True)
    backup = BACKUPS / f"{dt.datetime.now(ZONE).strftime('%Y%m%d-%H%M%S')}-{source.name}"
    shutil.copy2(source, backup)
    return backup


def replace_file(source, copy):
    """Whole or not at all: a failure halfway never leaves a truncated original. Returns what went wrong."""
    temporary = source.with_name(f".{source.name}.tako")
    try:
        shutil.copy2(copy, temporary)
        os.replace(temporary, source)
        return None
    except OSError as exc:
        temporary.unlink(missing_ok=True)
        return type(exc).__name__

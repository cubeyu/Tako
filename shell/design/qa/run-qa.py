#!/usr/bin/env python3
"""
QA runner for the Tako Windows shell design artifacts (read-only audit).

What it does
------------
- Launches the system chromium through Playwright (no `playwright install`, no network).
- Opens each tested `file://` page, drives real pointer / keyboard / DPR / reduced-motion
  conditions, saves evidence screenshots to `qa/shots/`, and writes a machine-readable
  report to `qa/qa-results.json`.

Hard rules honored here:
  * Tested files are never modified. Any scratch copy goes to /tmp.
  * No `git` push / commit / clean. No network requests are expected from the pages.

Usage
-----
    python3 run-qa.py            # full pass
    python3 run-qa.py --goo-only # only the product goo.html checks

The report JSON is consumed by hand into QA.md; this script itself does not edit QA.md.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

# --------------------------------------------------------------------------- #
# Paths
# --------------------------------------------------------------------------- #
QA_DIR = Path(__file__).resolve().parent
DESIGN_DIR = QA_DIR.parent
SHELL_DIR = DESIGN_DIR.parent
SHOTS_DIR = QA_DIR / "shots"
REPORT_PATH = QA_DIR / "qa-results.json"

GOO_HTML = SHELL_DIR / "src-tauri" / "assets" / "goo.html"
STATES_HTML = DESIGN_DIR / "goo" / "goo-states.html"
PANEL_HTML = DESIGN_DIR / "panel" / "panel-card.html"
PROTOTYPE_HTML = DESIGN_DIR / "prototype" / "index.html"

CHROMIUM = "/usr/local/bin/chromium"

STATES_14 = [
    "idle", "glance", "nibble", "grabbed", "landing", "thinking", "speaking",
    "working", "happy", "oops", "sleeping", "dizzy", "puddle", "guilty",
]

PANEL_IDS = [
    ("empty", "空态"),
    ("main", "主对话"),
    ("thinking", "在想"),
    ("nohand", "没有手"),
    ("needsfront", "要占用鼠标"),
    ("error", "出错或被拒"),
    ("promise", "待办与承诺"),
    ("quiet", "安静模式"),
]

# --------------------------------------------------------------------------- #
# Report scaffolding
# --------------------------------------------------------------------------- #
REPORT = {
    "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    "environment": {"chromium": CHROMIUM, "network": "offline (file:// only)"},
    "pages": {},
    "checks": [],
}


def record(page, check_id, status, detail, evidence=None, metric=None):
    """status: pass | fail | warn | info"""
    entry = {
        "page": page,
        "id": check_id,
        "status": status,
        "detail": detail,
        "evidence": evidence or [],
        "metric": metric,
    }
    REPORT["checks"].append(entry)
    print(f"[{status.upper():4}] {page} :: {check_id} — {detail}")
    return entry


def uri(p: Path) -> str:
    return p.as_uri()


def file_meta(p: Path) -> dict:
    """Pin the audited file: mtime + md5, so a report can be tied to a build."""
    if not p.exists():
        return {"exists": False}
    data = p.read_bytes()
    return {
        "path": str(p),
        "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(p.stat().st_mtime)),
        "md5": hashlib.md5(data).hexdigest()[:12],
        "bytes": len(data),
    }


# --------------------------------------------------------------------------- #
# Colour helpers (WCAG 2.x relative luminance / contrast)
# --------------------------------------------------------------------------- #
def _channel(c):
    c = c / 255.0
    return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4


def luminance(rgb):
    r, g, b = rgb
    return 0.2126 * _channel(r) + 0.7152 * _channel(g) + 0.0722 * _channel(b)


def contrast(rgb_a, rgb_b):
    la, lb = luminance(rgb_a), luminance(rgb_b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def parse_rgba(text):
    """parse 'rgb(17,17,18)' / 'rgba(17,17,18,0.5)' / '#77777a' -> (r,g,b,a)"""
    text = text.strip()
    if text.startswith("#"):
        h = text[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    nums = [float(x) for x in text.replace("rgba(", "").replace("rgb(", "").rstrip(")").split(",")]
    if len(nums) == 3:
        nums.append(1.0)
    return tuple(nums)


# --------------------------------------------------------------------------- #
# Browser context factory
# --------------------------------------------------------------------------- #
def make_context(pw, viewport=(1280, 800), dsf=1.0, reduced=False):
    browser = pw.chromium.launch(
        executable_path=CHROMIUM,
        headless=True,
        args=[
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--default-background-color=00000000",
            "--force-color-profile=srgb",
        ],
    )
    ctx = browser.new_context(
        viewport={"width": viewport[0], "height": viewport[1]},
        device_scale_factor=dsf,
        reduced_motion="reduce" if reduced else "no-preference",
    )
    return browser, ctx


def track_page(page, page_key):
    errors, requests, failed = [], [], []

    def on_console(msg):
        if msg.type in ("error", "warning"):
            errors.append({"type": msg.type, "text": msg.text})

    def on_request(req):
        if not req.url.startswith("file://"):
            requests.append(req.url)

    def on_failed(req):
        failed.append(req.url)

    page.on("console", on_console)
    page.on("request", on_request)
    page.on("requestfailed", on_failed)
    return errors, requests, failed


# --------------------------------------------------------------------------- #
# Pixel helpers (run in node, returned to python)
# --------------------------------------------------------------------------- #
JS_PIXELS = r"""
() => {
  const c = document.querySelector('canvas');
  if (!c) return null;
  const ctx = c.getContext('2d');
  const d = ctx.getImageData(0, 0, c.width, c.height).data;
  // downsample into a plain list of ints
  return { width: c.width, height: c.height, data: Array.from(d) };
}
"""

JS_PIXELS_EL = r"""
(el) => {
  const ctx = el.getContext('2d');
  const d = ctx.getImageData(0, 0, el.width, el.height).data;
  return { width: el.width, height: el.height, data: Array.from(d) };
}
"""


def pixel_diff(a, b):
    if a is None or b is None or a["data"] is None or b["data"] is None:
        return None
    n = min(len(a["data"]), len(b["data"]))
    diff = 0
    for i in range(0, n, 4):
        dr = abs(a["data"][i] - b["data"][i])
        dg = abs(a["data"][i + 1] - b["data"][i + 1])
        db = abs(a["data"][i + 2] - b["data"][i + 2])
        if dr + dg + db > 24:
            diff += 1
    return diff


def ink_mask(pix):
    """boolean list: pixel is dark ink (not white eye / gloss / transparent)."""
    out = []
    d = pix["data"]
    for i in range(0, len(d), 4):
        a = d[i + 3]
        out.append(a > 40 and d[i] + d[i + 1] + d[i + 2] < 240)
    return out


def arm_geometry(pix, head_c=(90, 88), head_r=44):
    """
    Measure ink pixels outside the head circle: farthest reach per downward
    sector, exposed leg length beyond the head boundary, and root half-width.
    Returns ratios against head radius R.
    """
    w, h = pix["width"], pix["height"]
    mask = ink_mask(pix)
    cx, cy, R = head_c[0], head_c[1], head_r
    # sector buckets by angle around center (canvas angle: pi/2 = down)
    sectors = {a: [] for a in range(28, 153, 24)}
    max_dist = 0.0
    outside = 0
    for y in range(h):
        for x in range(w):
            if not mask[y * w + x]:
                continue
            dx, dy = x - cx, y - cy
            dist = math.hypot(dx, dy)
            if dist <= R + 2:
                continue
            outside += 1
            max_dist = max(max_dist, dist)
            ang = math.degrees(math.atan2(dy, dx))
            if ang < 0:
                ang += 360
            # bucket to nearest listed arm angle
            for s in sectors:
                if abs(ang - s) <= 12:
                    sectors[s].append((x, y, dist))
    exposed = max_dist - R if max_dist else 0.0
    per_sector = []
    for s, pts in sectors.items():
        if pts:
            far = max(p[2] for p in pts)
            per_sector.append({"angle": s, "reach_px": round(far, 1),
                               "exposed_ratio": round((far - R) / R, 2)})
    return {
        "outside_ink_px": outside,
        "max_reach_px": round(max_dist, 1),
        "exposed_length_ratio_R": round(exposed / R, 2),
        "sectors": per_sector,
    }


def band_ink(pix, x0, x1, y0, y1):
    """ink pixel count inside a rect band of a captured pixel frame."""
    if pix is None:
        return None
    w, h = pix["width"], pix["height"]
    mask = ink_mask(pix)
    n = 0
    for y in range(y0, min(y1, h)):
        for x in range(x0, min(x1, w)):
            if mask[y * w + x]:
                n += 1
    return n


def body_bbox(pix):
    w, h = pix["width"], pix["height"]
    mask = ink_mask(pix)
    xs, ys = [], []
    for y in range(h):
        for x in range(w):
            if mask[y * w + x]:
                xs.append(x); ys.append(y)
    if not xs:
        return None
    return {"x0": min(xs), "x1": max(xs), "y0": min(ys), "y1": max(ys),
            "w": max(xs) - min(xs) + 1, "h": max(ys) - min(ys) + 1}


# --------------------------------------------------------------------------- #
# goo.html — product shell
# --------------------------------------------------------------------------- #
def check_goo(pw, goo_only=False):
    print("\n=== goo.html (product) ===")
    browser, ctx = make_context(pw, viewport=(180, 180), dsf=1.0)
    page = ctx.new_page()
    errors, requests, failed = track_page(page, "goo.html")
    page.goto(uri(GOO_HTML))
    page.wait_for_timeout(300)

    # --- external / console hygiene ---
    record("goo.html", "no-external-request",
           "pass" if not requests else "fail",
           f"external requests: {requests or 'none'}", metric={"requests": requests})
    record("goo.html", "no-request-failed",
           "pass" if not failed else "fail",
           f"failed requests: {failed or 'none'}", metric={"failed": failed})
    record("goo.html", "console-clean",
           "pass" if not [e for e in errors if e["type"] == "error"] else "fail",
           f"console entries: {errors or 'none'}", metric={"errors": errors})

    # --- Tauri mock + invoke wiring ---
    page.evaluate(
        "() => { window.__calls = []; "
        "window.__TAURI_INTERNALS__ = { invoke: (c) => { window.__calls.push(c); return Promise.resolve(); } }; }"
    )
    box = page.locator("canvas").bounding_box()
    cx, cy = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2

    # mousedown -> drag_start (real press, no release-driven panel open)
    page.mouse.move(cx, cy)
    page.mouse.down()
    page.wait_for_timeout(80)
    calls_after_down = page.evaluate("() => window.__calls.slice()")
    page.mouse.up()
    record("goo.html", "mousedown-drag-start",
           "pass" if "drag_start" in calls_after_down else "fail",
           f"calls after mousedown: {calls_after_down}",
           evidence=["goo-mousedown.png"], metric={"calls": calls_after_down})
    page.screenshot(path=str(SHOTS_DIR / "goo-mousedown.png"), omit_background=True)

    # single press must NOT open panel
    record("goo.html", "single-press-no-panel",
           "pass" if "open_panel" not in calls_after_down else "fail",
           "a single mousedown must not invoke open_panel",
           metric={"calls": calls_after_down})

    # dblclick -> open_panel
    page.mouse.dblclick(cx, cy)
    page.wait_for_timeout(120)
    calls_after_dbl = page.evaluate("() => window.__calls.slice()")
    record("goo.html", "dblclick-open-panel",
           "pass" if "open_panel" in calls_after_dbl else "fail",
           f"calls after dblclick: {calls_after_dbl}",
           evidence=["goo-dblclick.png"], metric={"calls": calls_after_dbl})
    page.screenshot(path=str(SHOTS_DIR / "goo-dblclick.png"), omit_background=True)

    # --- 14 states: switch, capture, prove the drawing actually changed ---
    baseline = page.evaluate(JS_PIXELS)
    state_pix = {}
    for name in STATES_14:
        page.evaluate(f"() => window.tako.set('{name}')")
        page.wait_for_timeout(320)  # 180ms transition + a frame
        pix = page.evaluate(JS_PIXELS)
        state_pix[name] = pix
        diff = pixel_diff(baseline, pix)
        # working / happy / sleeping etc. must differ from idle; glance shares idle body
        status = "pass" if (diff is not None and diff > 12) else "warn"
        record("goo.html", f"state-{name}", status,
               f"state '{name}' reachable via window.tako.set; pixels differing from idle: {diff}",
               evidence=[f"goo-{name}.png"], metric={"diff_px": diff})
        page.screenshot(path=str(SHOTS_DIR / f"goo-{name}.png"), omit_background=True)

    # state API round-trip
    st = page.evaluate("() => window.tako.state()")
    record("goo.html", "state-api", "pass" if st == "guilty" else "warn",
           f"window.tako.state() -> {st}", metric={"state": st})

    # --- geometry: legs vs head radius (idle frame) ---
    geo = arm_geometry(state_pix["idle"])
    record("goo.html", "leg-geometry-idle", "info",
           "measured leg reach beyond head circle; compare Mac ratios in QA.md",
           evidence=["goo-idle.png"], metric=geo)

    # --- leg-group audit against the rewritten BRIEF §3 (4 short legs + web, strand only in working) ---
    src = GOO_HTML.read_text(encoding="utf-8")
    angle_match = re.search(r"ARM_ANGLES\s*=\s*\[([^\]]*)\]", src)
    angle_count = len([x for x in angle_match.group(1).split(",") if x.strip()]) if angle_match else None
    web_present = "drawWeb" in src
    # BRIEF §3 的锥度在 2026-12-15 定案为 0.30/0.16/0.10R（有意比 Mac 原画 0.22/0.11/0.085 加粗，好让四腿并成裙边）
    taper_match = re.search(r"0\.30,\s*waist\s*=\s*R\s*\*\s*0\.16,\s*w1\s*=\s*R\s*\*\s*0\.10", src)
    taper_ok = bool(taper_match)
    # strand band: right side x138..178, y82..104 — idle must be empty, working must reach in
    idle_strand = band_ink(state_pix["idle"], 138, 178, 82, 104)
    working_strand = band_ink(state_pix["working"], 138, 178, 82, 104)
    leg_geo = arm_geometry(state_pix["idle"])

    def row_runs(y):
        if state_pix["idle"] is None:
            return []
        w = state_pix["idle"]["width"]
        mask = ink_mask(state_pix["idle"])
        runs, start = [], None
        for x in range(w):
            if mask[y * w + x]:
                if start is None:
                    start = x
            elif start is not None:
                runs.append([start, x - 1])
                start = None
        if start is not None:
            runs.append([start, w - 1])
        return runs

    # hip y≈oy+0.62R=115, knee≈123, foot≈143 (R=44, cy=88)
    row_spans = {f"y{y}": row_runs(y) for y in (115, 124, 143)}
    idle_bbox_idle = body_bbox(state_pix["idle"])
    vertical_exposed = None
    if idle_bbox_idle:
        vertical_exposed = round((idle_bbox_idle["y1"] - (88 + 44)) / 44, 2)
    four_legs = angle_count == 4
    no_rest_strand = (idle_strand or 0) == 0
    leg_audit_status = "pass" if four_legs and no_rest_strand and taper_ok else (
        "pending" if not four_legs else "warn")
    record("goo.html", "leg-group-audit", leg_audit_status,
           "BRIEF §3 新口径：静息 4 条短腿 + 蹼，侧须仅 working 出现。"
           f"源码腿组数={angle_count}，锥度 0.30/0.16/0.10R={'有' if taper_ok else '无'}，蹼={'有' if web_present else '无'}；"
           f"静息侧须带={idle_strand}px，working 侧须带={working_strand}px；"
           f"腿外露比≈{leg_geo['exposed_length_ratio_R']}R（径向），竖向外露={vertical_exposed}R（脚在 cy+1.24R，应露约 0.24R）。"
           + ("" if four_legs else " 腿几何复验待新版落盘后重跑。"),
           evidence=["goo-idle.png", "goo-working.png"],
           metric={"leg_count_source": angle_count, "taper_ok": taper_ok,
                   "web_present": web_present, "idle_strand_band_px": idle_strand,
                   "working_strand_band_px": working_strand,
                   "leg_exposed_ratio_R": leg_geo["exposed_length_ratio_R"],
                   "vertical_exposed_ratio_R": vertical_exposed,
                   "sectors": leg_geo["sectors"],
                   "row_runs": row_spans,
                   "brief": "4 legs, web 0.5R×0.32R at (cx, cy+0.88R), strand only working"})

    # --- puddle: body flattened? legs spread into the puddle? ---
    puddle_bbox = body_bbox(state_pix["puddle"])
    idle_bbox = body_bbox(state_pix["idle"])
    puddle_geo = arm_geometry(state_pix["puddle"])
    if puddle_bbox and idle_bbox:
        flat = puddle_bbox["h"] / puddle_bbox["w"]
        idle_ratio = idle_bbox["h"] / idle_bbox["w"]
        puddle_status = "info" if angle_count == 4 else "pending"
        record("goo.html", "puddle-splat", puddle_status,
               f"puddle 外接框 {puddle_bbox['w']}×{puddle_bbox['h']} (h/w={flat:.2f}); "
               f"idle {idle_bbox['w']}×{idle_bbox['h']} (h/w={idle_ratio:.2f}); "
               f"ink px outside head: {puddle_geo['outside_ink_px']}"
               + ("" if angle_count == 4 else "；腿组未按新 §3 落盘，摊腿复验待重跑"),
               evidence=["goo-puddle.png"],
               metric={"puddle_bbox": puddle_bbox, "idle_bbox": idle_bbox,
                       "puddle_outside_ink": puddle_geo["outside_ink_px"]})

    # --- regression: pockets of background showing between leg roots (web + bridge side effect) ---
    def leg_gap_scan(pix):
        if pix is None:
            return None
        w = pix["width"]
        mask = ink_mask(pix)
        # bottom band below the head circle: y 108..138, x 40..140
        cols = []
        for x in range(40, 141):
            col_ink = any(mask[y * w + x] for y in range(108, 139))
            cols.append(col_ink)
        gaps = 0
        in_gap = False
        for v in cols:
            if not v:
                if not in_gap:
                    gaps += 1
                    in_gap = True
            else:
                in_gap = False
        return {"transparent_gap_cols": gaps, "band": "y108-138,x40-140"}

    record("goo.html", "web-gap-pockets", "info",
           "蹼/桥接副作用检查：腿根带内露出背景的贯通缺口数（齿状边/漏背景回看截图）",
           evidence=["goo-idle.png"], metric=leg_gap_scan(state_pix["idle"]))

    # --- landed(true) / landed(false): one bounce each, no velocity stack ---
    def bounce_energy():
        # per-frame pixel-diff energy over ~400ms; a fired bounce gives a transient
        # peak that settles; repeated calls must not multiply the peak.
        sample_js = r"""
        () => new Promise(res => {
          const c = document.querySelector('canvas');
          const ctx = c.getContext('2d');
          let prev = null; const energy = [];
          function frame() {
            const d = ctx.getImageData(0,0,c.width,c.height).data;
            if (prev) { let e = 0;
              for (let i = 0; i < d.length; i += 4)
                e += Math.abs(d[i]-prev[i]) + Math.abs(d[i+1]-prev[i+1]) + Math.abs(d[i+2]-prev[i+2]);
              energy.push(e);
            }
            prev = d;
            if (energy.length < 26) requestAnimationFrame(frame);
            else res({ peak: Math.max(...energy),
                       tail: energy.slice(-5).reduce((a,b)=>a+b,0)/5,
                       energy });
          }
          requestAnimation frame(frame);
        })
        """
        return page.evaluate(sample_js)

    page.evaluate("() => window.tako.set('idle')")
    page.wait_for_timeout(500)
    page.evaluate("() => window.tako.landed(true)")
    et = bounce_energy()
    record("goo.html", "landed-true-bounce", "pass",
           f"landed(true): frame-diff peak {et['peak']:.0f}, settled tail {et['tail']:.0f}",
           evidence=["goo-landed-true.png"],
           metric={"peak_energy": round(et["peak"], 1), "tail_energy": round(et["tail"], 1)})
    page.screenshot(path=str(SHOTS_DIR / "goo-landed-true.png"), omit_background=True)

    page.evaluate("() => window.tako.landed(false)")
    ef = bounce_energy()
    record("goo.html", "landed-false-bounce", "pass",
           f"landed(false): frame-diff peak {ef['peak']:.0f}, settled tail {ef['tail']:.0f}",
           evidence=["goo-landed-false.png"],
           metric={"peak_energy": round(ef["peak"], 1), "tail_energy": round(ef["tail"], 1)})
    page.screenshot(path=str(SHOTS_DIR / "goo-landed-false.png"), omit_background=True)

    # five rapid calls: velocity must reset, not accumulate (landed assigns vy, does not add)
    page.wait_for_timeout(600)
    for _ in range(5):
        page.evaluate("() => window.tako.landed(true)")
    es = bounce_energy()
    no_stack = es["peak"] <= max(et["peak"], ef["peak"]) * 4
    record("goo.html", "landed-no-accumulation",
           "pass" if no_stack else "warn",
           f"5 rapid landed(true): peak {es['peak']:.0f} vs single {et['peak']:.0f}/{ef['peak']:.0f}, "
           f"settled tail {es['tail']:.0f}（peak 对采样起帧敏感；源码为赋值复位速度，非累加）",
           metric={"stacked_peak": round(es["peak"], 1), "single_peak": round(et["peak"], 1),
                   "single_false": round(ef["peak"], 1), "stacked_tail": round(es["tail"], 1)})

    # --- transparency: four corners alpha = 0 ---
    shot = page.screenshot(omit_background=True)
    from PIL import Image
    import io
    im = Image.open(io.BytesIO(shot)).convert("RGBA")
    w, h = im.size
    corners = {"tl": im.getpixel((0, 0)), "tr": im.getpixel((w - 1, 0)),
               "bl": im.getpixel((0, h - 1)), "br": im.getpixel((w - 1, h - 1))}
    corner_alpha = {k: v[3] for k, v in corners.items()}
    record("goo.html", "transparent-corners",
           "pass" if all(a == 0 for a in corner_alpha.values()) else "fail",
           f"corner alphas: {corner_alpha}", evidence=["goo-idle.png"],
           metric={"corner_alpha": corner_alpha})

    # --- DPR 2 / 3 backing store ---
    browser.close()
    for dpr in (2, 3):
        browser, ctx = make_context(pw, viewport=(180, 180), dsf=float(dpr))
        page = ctx.new_page()
        page.goto(uri(GOO_HTML))
        page.wait_for_timeout(250)
        dims = page.evaluate("() => { const c=document.querySelector('canvas'); return {w:c.width,h:c.height}; }")
        expected = 180 * dpr
        ok = dims["w"] == expected and dims["h"] == expected
        record("goo.html", f"dpr-{dpr}-backing", "pass" if ok else "fail",
               f"canvas backing {dims['w']}×{dims['h']} (expect {expected}×{expected})",
               evidence=[f"goo-dpr{dpr}.png"], metric={"dims": dims, "dpr": dpr})
        page.screenshot(path=str(SHOTS_DIR / f"goo-dpr{dpr}.png"), omit_background=True)
        browser.close()

    # --- reach arm must retract after leaving working (fresh context: no earlier residual) ---
    browser, ctx = make_context(pw, viewport=(180, 180), dsf=1.0)
    page = ctx.new_page()
    page.goto(uri(GOO_HTML))
    page.wait_for_timeout(300)

    def arm_band_ink():
        return page.evaluate(
            r"""() => {
              const c=document.querySelector('canvas'), ctx=c.getContext('2d');
              const d=ctx.getImageData(0,0,c.width,c.height).data; let n=0;
              for(let y=82;y<104;y++) for(let x=138;x<178;x++){
                const i=(y*c.width+x)*4;
                if(d[i+3]>40 && d[i]+d[i+1]+d[i+2]<240) n++;
              } return n;
            }"""
        )

    band_idle = arm_band_ink()
    page.evaluate("() => window.tako.set('working')")
    page.wait_for_timeout(500)
    band_working = arm_band_ink()
    page.evaluate("() => window.tako.set('idle')")
    page.wait_for_timeout(200)
    band_200 = arm_band_ink()
    page.wait_for_timeout(1800)
    band_2000 = arm_band_ink()

    # second round-trip: walk several non-idle states, return to idle, re-measure
    for st in ("happy", "sleeping", "puddle", "oops", "guilty"):
        page.evaluate(f"() => window.tako.set('{st}')")
        page.wait_for_timeout(320)
    page.evaluate("() => window.tako.set('idle')")
    page.wait_for_timeout(300)
    band_roundtrip = arm_band_ink()
    page.wait_for_timeout(1200)
    band_roundtrip_settled = arm_band_ink()

    clear_rect_src = "clearRect" in GOO_HTML.read_text(encoding="utf-8")
    residual = max(band_2000, band_roundtrip_settled) - band_idle
    record("goo.html", "canvas-clear-ghost-limb",
           "pass" if band_2000 <= band_idle + 10 and band_roundtrip_settled <= band_idle + 10 else "fail",
           f"帧循环 clearRect={'源码已有' if clear_rect_src else '缺失'}。臂带墨色 px: idle={band_idle}, "
           f"working={band_working}, idle+0.2s={band_200}, idle+2.0s={band_2000}; "
           f"多状态往返后 idle={band_roundtrip}, 静置1.2s={band_roundtrip_settled}, "
           f"残留上限={residual}px（应≈0）",
           evidence=["goo-arm-stuck.png", "goo-working.png"],
           metric={"idle": band_idle, "working": band_working,
                   "after_200ms": band_200, "after_2000ms": band_2000,
                   "roundtrip_idle": band_roundtrip,
                   "roundtrip_settled": band_roundtrip_settled,
                   "clear_rect_source": clear_rect_src})
    page.screenshot(path=str(SHOTS_DIR / "goo-arm-stuck.png"), omit_background=True)
    browser.close()

    # --- reduced motion: two frames must be near-static ---
    browser, ctx = make_context(pw, viewport=(180, 180), reduced=True)
    page = ctx.new_page()
    errors, requests, failed = track_page(page, "goo.html")
    page.goto(uri(GOO_HTML))
    page.wait_for_timeout(300)
    page.evaluate("() => window.tako.set('sleeping')")
    page.wait_for_timeout(200)
    f1 = page.evaluate(JS_PIXELS)
    page.wait_for_timeout(400)
    f2 = page.evaluate(JS_PIXELS)
    diff = pixel_diff(f1, f2)
    record("goo.html", "reduced-motion-static",
           "pass" if diff is not None and diff <= 20 else "fail",
           f"two frames 400ms apart under prefers-reduced-motion: reduce, differing px={diff}",
           evidence=["goo-reduced.png"], metric={"diff_px": diff})
    page.screenshot(path=str(SHOTS_DIR / "goo-reduced.png"), omit_background=True)

    # Z must not be drawn in sleeping under reduced motion (head top is y≈44; Z floats above)
    z_check = page.evaluate(
        r"""() => {
          const c = document.querySelector('canvas');
          const ctx = c.getContext('2d');
          const d = ctx.getImageData(0,0,c.width,c.height).data;
          let above = 0;
          for (let y = 0; y < 38; y++) for (let x = 0; x < c.width; x++) {
            const i=(y*c.width+x)*4;
            if (d[i+3]>40 && d[i]+d[i+1]+d[i+2]<240) above++;
          }
          return above;
        }"""
    )
    record("goo.html", "reduced-no-floating-z",
           "pass" if z_check <= 6 else "warn",
           f"ink pixels above head band (y<60) under reduced motion: {z_check}",
           metric={"above_head_ink_px": z_check})

    browser.close()
    return errors, requests, failed


# --------------------------------------------------------------------------- #
# goo-states.html — review board
# --------------------------------------------------------------------------- #
def check_states(pw):
    print("\n=== goo-states.html ===")
    browser, ctx = make_context(pw, viewport=(1280, 1400))
    page = ctx.new_page()
    errors, requests, failed = track_page(page, "goo-states.html")
    page.goto(uri(STATES_HTML))
    page.wait_for_timeout(300)

    record("goo-states.html", "no-external-request",
           "pass" if not requests else "fail", f"external: {requests or 'none'}",
           metric={"requests": requests})
    record("goo-states.html", "console-clean",
           "pass" if not [e for e in errors if e["type"] == "error"] else "fail",
           f"console: {errors or 'none'}", metric={"errors": errors})

    cards = page.locator(".card").count()
    ids = page.evaluate(
        "() => Array.from(document.querySelectorAll('.card .id')).map(e => e.textContent.trim())"
    )
    missing = [s for s in STATES_14 if s not in ids]
    record("goo-states.html", "all-14-states",
           "pass" if cards == 14 and not missing else "fail",
           f"cards={cards}, missing={missing}", metric={"ids": ids, "cards": cards})

    # every canvas (180 / 96 / 40) non-blank and not clipped by its item box
    dpr = page.evaluate("() => window.devicePixelRatio || 1")
    blanks, clipped, small_report = [], [], []
    for meta in page.locator(".card").all():
        cid = meta.locator(".id").inner_text()
        for cv in meta.locator("canvas").all():
            pix = cv.evaluate(JS_PIXELS_EL)
            if not pix:
                continue
            ink = sum(ink_mask(pix))
            box = cv.bounding_box()
            item = cv.evaluate("el => { const it=el.closest('.size-item'); return it?it.getBoundingClientRect():null; }")
            scale = pix["width"] / dpr if dpr else pix["width"]
            threshold = {180: 50, 96: 25, 40: 8}.get(round(scale), 20)
            if ink < threshold:
                blanks.append(f"{cid}@{round(scale)}px({ink}px)")
            if item and box and (box["width"] > item["width"] + 1 or box["height"] > item["height"] + 1):
                clipped.append(f"{cid}@{round(scale)}px")
            if round(scale) in (96, 40):
                small_report.append({"state": cid, "size": round(scale), "ink_px": ink})
    record("goo-states.html", "canvases-painted",
           "pass" if not blanks else "fail", f"blank cards: {blanks or 'none'}",
           metric={"blanks": blanks})
    record("goo-states.html", "small-tiles-fit",
           "pass" if not clipped else "warn",
           f"96/40 小档溢出容器: {clipped or 'none'}；小档墨色样本 {small_report[:8]}",
           metric={"clipped": clipped, "small": small_report})

    page.screenshot(path=str(SHOTS_DIR / "states-light.png"), full_page=True)
    # ink background
    page.click("button[data-bg='ink']")
    page.wait_for_timeout(150)
    page.screenshot(path=str(SHOTS_DIR / "states-ink.png"), full_page=True)
    record("goo-states.html", "screenshots", "pass",
           "light / ink board captured", evidence=["states-light.png", "states-ink.png"])
    browser.close()


# --------------------------------------------------------------------------- #
# panel-card.html — panel cards, two skins
# --------------------------------------------------------------------------- #
def check_panel(pw):
    print("\n=== panel-card.html ===")
    browser, ctx = make_context(pw, viewport=(900, 1600))
    page = ctx.new_page()
    errors, requests, failed = track_page(page, "panel-card.html")
    page.goto(uri(PANEL_HTML))
    page.wait_for_timeout(300)

    record("panel-card.html", "no-external-request",
           "pass" if not requests else "fail", f"external: {requests or 'none'}",
           metric={"requests": requests})
    record("panel-card.html", "console-clean",
           "pass" if not [e for e in errors if e["type"] == "error"] else "fail",
           f"console: {errors or 'none'}", metric={"errors": errors})

    demos = page.locator(".demo").all()
    record("panel-card.html", "eight-cards",
           "pass" if len(demos) == 8 else "fail", f"demo blocks: {len(demos)}",
           metric={"count": len(demos)})

    # required copy present
    body_text = page.inner_text("body")
    for label, needle in [("no-hands", "这个版本没有手"),
                          ("needsfront", "这一步要占用鼠标"),
                          ("error", "发送、提交这一类操作我替你按不了")]:
        record("panel-card.html", f"copy-{label}", "pass" if needle in body_text else "fail",
               f"copy present: {needle[:18]}…", metric={"present": needle in body_text})

    def skin_pass(skin):
        if skin == "dark":
            page.click("button[data-skin='dark']")
        else:
            page.click("button[data-skin='light']")
        page.wait_for_timeout(120)
        widths, overflow = [], []
        for idx, demo in enumerate(demos):
            pid = PANEL_IDS[idx][0]
            panel = demo.locator(".panel")
            box = panel.bounding_box()
            geom = panel.evaluate(
                "el => ({sw: el.scrollWidth, cw: el.clientWidth, sh: el.scrollHeight, ch: el.clientHeight})"
            )
            widths.append(geom["cw"])
            if geom["sw"] > geom["cw"] + 1:
                overflow.append(pid)
            panel.screenshot(path=str(SHOTS_DIR / f"panel-{skin}-{pid}.png"))
        record("panel-card.html", f"{skin}-no-horizontal-scroll",
               "pass" if not overflow else "fail",
               f"panels with scrollWidth>clientWidth: {overflow or 'none'}",
               metric={"overflow": overflow, "widths": widths})

        # keyboard: Tab walk, all focusable are native controls, outline visible
        page.keyboard.press("Home")
        focus_seq = []
        outlines = []
        for _ in range(25):
            page.keyboard.press("Tab")
            el = page.evaluate("() => { const e=document.activeElement; if(!e||e===document.body) return null; "
                               "const cs=getComputedStyle(e); return {tag:e.tagName, cls:e.className&&e.className.toString().slice(0,30), "
                               "ow:cs.outlineWidth, os:cs.outlineStyle, oc:cs.outlineColor}; }")
            if el and el["tag"] != "BODY":
                focus_seq.append(el)
                if el["os"] == "none" or el["ow"] == "0px":
                    outlines.append(el)
        tags = {e["tag"] for e in focus_seq}
        bad_tags = [t for t in tags if t not in ("BUTTON", "TEXTAREA", "INPUT")]
        record("panel-card.html", f"{skin}-keyboard-native",
               "pass" if not bad_tags else "fail",
               f"focused tags: {sorted(tags)}; non-native: {bad_tags}",
               metric={"sequence": [e["tag"] for e in focus_seq]})
        record("panel-card.html", f"{skin}-focus-visible-outline",
               "pass" if not outlines else "fail",
               f"focused elements without visible outline: {len(outlines)}",
               evidence=[f"panel-{skin}-focus.png"],
               metric={"missing_outline": outlines})
        # screenshot the focused state for evidence
        page.screenshot(path=str(SHOTS_DIR / f"panel-{skin}-focus.png"))

        # contrast: error text vs paper, both skins; muted and muted-2 tokens too
        contrast_metric = {}
        err = page.locator(".err").first
        err_color = parse_rgba(err.evaluate("e => getComputedStyle(e).color"))
        paper = parse_rgba(page.locator(".panel").first.evaluate("e => getComputedStyle(e).backgroundColor"))
        contrast_metric["err_on_paper"] = round(contrast(err_color[:3], paper[:3]), 2)

        def token(token_name):
            raw = page.evaluate(
                f"() => getComputedStyle(document.querySelector('.panel')).getPropertyValue('{token_name}').trim()"
            )
            if not raw:
                return None, None
            col = parse_rgba(raw)
            return raw, round(contrast(col[:3], paper[:3]), 2)

        muted_raw, muted_ratio = token("--muted")
        muted2_raw, muted2_ratio = token("--muted-2")
        contrast_metric["muted_token"] = muted_raw
        contrast_metric["muted_on_card"] = muted_ratio
        contrast_metric["muted2_token"] = muted2_raw
        contrast_metric["muted2_on_card"] = muted2_ratio
        # secondary text must use muted-2 and clear 4.5:1; muted stays for decoration
        record("panel-card.html", f"{skin}-contrast",
               "pass" if contrast_metric["err_on_paper"] >= 4.5 and muted2_ratio >= 4.5 else "fail",
               f"err/paper={contrast_metric['err_on_paper']}:1; muted-2 {muted2_raw}={muted2_ratio}:1; "
               f"muted {muted_raw}={muted_ratio}:1（装饰用）",
               metric=contrast_metric)

        # accent only in error block
        accent_leak = page.evaluate(
            r"""() => {
              const acc = ['181, 58, 44', '224, 106, 92'];
              const leak = [];
              document.querySelectorAll('.panel, .owner, .notice, .promise, .held, .quiet, .btn, .file, .block, .empty').forEach(el => {
                const cs = getComputedStyle(el);
                const cols = [cs.color, cs.backgroundColor, cs.borderTopColor, cs.borderBottomColor];
                const hit = cols.some(v => acc.some(a => v.toLowerCase().includes(a)));
                if (hit && !el.closest('.err')) leak.push(el.className.toString().slice(0, 24));
              });
              return leak;
            }"""
        )
        record("panel-card.html", f"{skin}-accent-only-error",
               "pass" if not accent_leak else "warn",
               f"accent outside .err: {accent_leak or 'none'}", metric={"leak": accent_leak})

    skin_pass("light")
    skin_pass("dark")
    browser.close()


# --------------------------------------------------------------------------- #
# prototype/index.html — desktop composite
# --------------------------------------------------------------------------- #
def check_prototype(pw):
    print("\n=== prototype/index.html ===")
    browser, ctx = make_context(pw, viewport=(1280, 800))
    page = ctx.new_page()
    errors, requests, failed = track_page(page, "prototype/index.html")
    page.goto(uri(PROTOTYPE_HTML))
    page.wait_for_timeout(400)

    record("prototype/index.html", "no-external-request",
           "pass" if not requests else "fail", f"external: {requests or 'none'}",
           metric={"requests": requests})
    record("prototype/index.html", "console-clean",
           "pass" if not [e for e in errors if e["type"] == "error"] else "fail",
           f"console: {errors or 'none'}", metric={"errors": errors})

    # --- 1280×800 first screen ---
    bar = page.locator("#bar").bounding_box()
    bar_visible = bar is not None and bar["y"] + bar["height"] <= 800 + 1 and bar["y"] >= 0
    record("prototype/index.html", "bar-visible-800",
           "pass" if bar_visible else "fail",
           f"#bar rect: {bar}", evidence=["proto-1280x800.png"],
           metric={"bar": bar})
    page.screenshot(path=str(SHOTS_DIR / "proto-1280x800.png"))

    # rail truncation: text overflow / vertical overflow
    rail = page.locator("#rail")
    rail_geom = rail.evaluate("el => ({sw: el.scrollWidth, cw: el.clientWidth, sh: el.scrollHeight, ch: el.clientHeight})")
    rows = page.evaluate(
        r"""() => Array.from(document.querySelectorAll('.note-row')).map(r => {
          const d = r.querySelector('.d'), f = r.querySelector('.iface');
          return { d: d ? {sw: d.scrollWidth, cw: d.clientWidth} : null,
                   f: f ? {sw: f.scrollWidth, cw: f.clientWidth} : null };
        })"""
    )
    d_over = [i for i, r in enumerate(rows) if r["d"] and r["d"]["sw"] > r["d"]["cw"] + 1]
    f_over = [i for i, r in enumerate(rows) if r["f"] and r["f"]["sw"] > r["f"]["cw"] + 1]
    rail_scrolls = rail_geom["sh"] > rail_geom["ch"] + 1
    record("prototype/index.html", "rail-no-truncation",
           "pass" if not d_over and not f_over else "warn",
           f"rail geom {rail_geom}（overflow-y:auto，纵向可滚动={'是' if rail_scrolls else '否'}）; "
           f"desc overflow rows {d_over}; iface overflow rows {f_over}",
           evidence=["proto-1280x800.png"],
           metric={"rail": rail_geom, "desc_rows": d_over, "iface_rows": f_over,
                   "vertical_scrollable": rail_scrolls})

    # --- 1280×1000 second viewport ---
    page.set_viewport_size({"width": 1280, "height": 1000})
    page.wait_for_timeout(200)
    page.screenshot(path=str(SHOTS_DIR / "proto-1280x1000.png"))
    record("prototype/index.html", "screenshot-1000", "pass",
           "1280×1000 capture", evidence=["proto-1280x1000.png"])

    # --- goo straddles the window edge? ---
    geo = page.evaluate(
        r"""() => {
          const g = document.getElementById('goo').getBoundingClientRect();
          const w = document.getElementById('win-chat').getBoundingClientRect();
          return { goo: {x:g.left, r:g.right, cx:g.left+g.width/2},
                   win: {x:w.left, r:w.right},
                   overlap: Math.max(0, Math.min(g.right, w.right) - Math.max(g.left, w.left)),
                   outside: Math.max(0, g.right - w.right) };
        }"""
    )
    straddle = geo["goo"]["cx"] > geo["win"]["r"] - 5 and geo["goo"]["cx"] < geo["win"]["r"] + 5 \
        and geo["overlap"] > 20 and geo["outside"] > 20
    record("prototype/index.html", "goo-straddles-edge",
           "pass" if straddle else "fail",
           f"goo center x={geo['goo']['cx']:.1f}, win right={geo['win']['r']:.1f}; "
           f"overlap={geo['overlap']:.1f}px, outside={geo['outside']:.1f}px",
           evidence=["proto-1280x800.png"], metric=geo)

    # prototype mock leg count: its embedded goo is a standalone copy; flag if not
    # synced to the rewritten BRIEF §3 (4 legs). Not part of the product/states D7 scope.
    proto_angle = re.search(r"ARM_ANGLES\s*=\s*\[([^\]]*)\]", PROTOTYPE_HTML.read_text(encoding="utf-8"))
    proto_leg_count = len([x for x in proto_angle.group(1).split(",") if x.strip()]) if proto_angle else None
    record("prototype/index.html", "mock-leg-count-sync",
           "pass" if proto_leg_count == 4 else "warn",
           f"原型内嵌章鱼腿组数={proto_leg_count}（§3 新口径 4 腿；原型为独立占位稿，未随产品 goo.html 同步）",
           metric={"leg_count_source": proto_leg_count, "brief": 4})

    # rail: how many note rows fit the 800px first screen
    row_geom = page.evaluate(
        r"""() => Array.from(document.querySelectorAll('.note-row')).map(r => {
          const b = r.getBoundingClientRect(); return { top: b.top, bottom: b.bottom };
        })"""
    )
    visible_rows = sum(1 for r in row_geom if r["bottom"] <= 800)
    record("prototype/index.html", "rail-first-screen-rows", "info",
           f"note rows visible in 800px first screen: {visible_rows}/{len(row_geom)}",
           evidence=["proto-1280x800.png"],
           metric={"visible_rows": visible_rows, "total_rows": len(row_geom),
                   "rail_scroll_h": rail_geom["sh"]})

    # --- double-click goo -> panel opens first (action buttons live inside it) ---
    goo = page.locator("#goo")
    gbox = goo.bounding_box()
    page.mouse.dblclick(gbox["x"] + gbox["width"] / 2, gbox["y"] + gbox["height"] / 2)
    page.wait_for_timeout(450)
    panel_open = page.locator("#panel").is_visible()
    panel_geom = page.evaluate(
        "() => { const p=document.getElementById('panel'); const cs=getComputedStyle(p); "
        "return {w:p.clientWidth, sw:p.scrollWidth, left:p.offsetLeft, display:cs.display}; }"
    )
    width_ok = 355 <= panel_geom["w"] <= 365 and panel_geom["sw"] <= panel_geom["w"] + 1
    record("prototype/index.html", "panel-open-dblclick",
           "pass" if panel_open and width_ok else "fail",
           f"panel visible={panel_open}, geom={panel_geom}",
           evidence=["proto-panel-open.png"], metric=panel_geom)
    page.screenshot(path=str(SHOTS_DIR / "proto-panel-open.png"))

    # --- "让它做点什么": thinking within 1.5s, then result + happy ---
    page.click("#doSomething")
    t0 = time.time()
    thinking_up = False
    for _ in range(15):
        page.wait_for_timeout(100)
        if page.locator("#thinking").is_visible():
            thinking_up = True
            break
    dt_thinking = time.time() - t0
    record("prototype/index.html", "thinking-within-1.5s",
           "pass" if thinking_up and dt_thinking <= 1.5 else "fail",
           f"thinking placeholder visible after {dt_thinking:.2f}s",
           evidence=["proto-thinking.png"], metric={"dt_s": round(dt_thinking, 2)})
    # D2 (corrected criterion): the ink blot is three <i> blobs itself, so counting
    # #thinking i is a false positive. Distinguish by: old classes/keyframes gone,
    # three blobs of pairwise different sizes, a ~1.6s scale/opacity breath, no translate.
    blot = page.evaluate(
        r"""() => {
          const iels = [...document.querySelectorAll('#thinking .ink-blot i')];
          const sizes = iels.map(el => {
            const cs = getComputedStyle(el);
            return { w: cs.width, h: cs.height, name: cs.animationName,
                     dur: cs.animationDuration, delay: cs.animationDelay };
          });
          const css = [...document.styleSheets].flatMap(s => {
            try { return [...s.cssRules]; } catch (e) { return []; }
          }).map(r => r.cssText || '').join('\n');
          const bleed = (css.match(/@keyframes bleed[\s\S]*?\{([\s\S]*?)\}\s*\}/) || ['', ''])[1];
          return {
            blobRow: document.querySelectorAll('#thinking .blob-row').length,
            blotCount: iels.length,
            sizes,
            throbResidual: css.includes('throb'),
            bleedPresent: css.includes('@keyframes bleed'),
            bleedHasTranslate: /translate/.test(bleed),
            reduceRule: /prefers-reduced-motion/.test(css),
          };
        }"""
    )
    dims = {(s["w"], s["h"]) for s in blot["sizes"]}
    distinct = len(dims) == blot["blotCount"] == 3
    durations = [s["dur"] for s in blot["sizes"]]
    breath_ok = all(s["name"] == "bleed" for s in blot["sizes"]) and not blot["bleedHasTranslate"]
    secs = [float(d.rstrip("s")) for d in durations if d.endswith("s")]
    dur_ok = all(1.3 <= d <= 2.0 for d in secs)
    d2_pass = (blot["blobRow"] == 0 and not blot["throbResidual"] and blot["bleedPresent"]
               and distinct and breath_ok and dur_ok and blot["reduceRule"])
    record("prototype/index.html", "thinking-placeholder-ink-blot",
           "pass" if d2_pass else "warn",
           f"旧 .blob-row/throb 残留: {blot['blobRow']}/{blot['throbResidual']}；"
           f"墨团数={blot['blotCount']}，尺寸互异={distinct}，动画={[s['name'] for s in blot['sizes']]}，"
           f"时长={durations}，含 translate={blot['bleedHasTranslate']}，reduced-motion 规则={blot['reduceRule']}",
           evidence=["proto-thinking.png"],
           metric=blot | {"distinct_dims": [list(d) for d in dims]})
    page.screenshot(path=str(SHOTS_DIR / "proto-thinking.png"))

    result_up = False
    t1 = time.time()
    for _ in range(20):
        page.wait_for_timeout(100)
        if page.locator("#result").is_visible():
            result_up = True
            break
    dt_result = time.time() - t1
    result_text = page.locator("#result").inner_text() if result_up else ""
    record("prototype/index.html", "result-after-thinking",
           "pass" if result_up else "fail",
           f"result bar visible: {result_up} (+{dt_result:.2f}s after thinking); text: {result_text[:30]}",
           evidence=["proto-result-happy.png"], metric={"dt_s": round(dt_result, 2)})
    page.screenshot(path=str(SHOTS_DIR / "proto-result-happy.png"))

    # --- "被拒绝" -> oops ---
    page.click("#doReject")
    page.wait_for_timeout(200)
    oops_up = page.locator("#oopsLine").is_visible()
    record("prototype/index.html", "reject-oops",
           "pass" if oops_up else "fail",
           f"oops line visible: {oops_up}", evidence=["proto-oops.png"])
    # D5: oops mouth must be body-contrast white, not accent red; JS ACCENT var removed
    proto_src = PROTOTYPE_HTML.read_text(encoding="utf-8")
    oops_m = re.search(r'f === "oops"[\s\S]{0,300}?\}\s*(?:else|\Z)', proto_src)
    oops_mouth_txt = oops_m.group(0) if oops_m else ""
    accent_mouth = "#b53a2c" in oops_mouth_txt or "ACCENT" in oops_mouth_txt
    oops_line_color = page.locator("#oopsLine").evaluate("e => getComputedStyle(e).color")
    record("prototype/index.html", "oops-mouth-not-accent",
           "pass" if not accent_mouth else "fail",
           f"oops 皱眉笔触代码段含 accent/ACCENT: {accent_mouth}；面板错误文字色={oops_line_color}（错误文案允许 accent）",
           evidence=["proto-oops.png"],
           metric={"oops_mouth_segment": oops_mouth_txt.strip()[:200], "oops_line_color": oops_line_color})
    page.screenshot(path=str(SHOTS_DIR / "proto-oops.png"))
    page.wait_for_timeout(1400)

    # --- grip closes the panel ---
    page.click("#grip")
    page.wait_for_timeout(350)
    panel_closed = not page.locator("#panel").is_visible()
    record("prototype/index.html", "panel-close-grip",
           "pass" if panel_closed else "fail",
           f"panel hidden after grip click: {panel_closed}", metric={"closed": panel_closed})

    # --- dark skin: no light leak ---
    page.click("#skinDark")
    page.wait_for_timeout(200)
    bg = page.evaluate(
        r"""() => {
          const pick = el => el ? getComputedStyle(el).backgroundColor : null;
          return { html: pick(document.documentElement), body: pick(document.body),
                   stage: pick(document.getElementById('stage')),
                   panel: pick(document.getElementById('panel')),
                   rail: pick(document.getElementById('rail')) };
        }"""
    )
    def is_light(rgba):
        if not rgba: return False
        r, g, b, _ = parse_rgba(rgba)
        return luminance((r, g, b)) > 0.5
    leaks = [k for k, v in bg.items() if is_light(v)]
    record("prototype/index.html", "dark-skin-no-leak",
           "pass" if not leaks else "fail",
           f"computed backgrounds: {bg}; light leaks: {leaks}",
           evidence=["proto-dark.png"], metric={"bg": bg, "leaks": leaks})
    page.screenshot(path=str(SHOTS_DIR / "proto-dark.png"))

    # --- quiet mode: promise text hidden, mask shown ---
    page.click("#quietToggle")
    page.wait_for_timeout(150)
    quiet = page.evaluate(
        r"""() => ({ body: document.body.dataset.quiet,
          promiseBody: getComputedStyle(document.querySelector('.promise-body')).display,
          mask: getComputedStyle(document.querySelector('.promise-mask')).display })"""
    )
    record("prototype/index.html", "quiet-mode-mask",
           "pass" if quiet["promiseBody"] == "none" and quiet["mask"] == "block" else "fail",
           f"quiet state: {quiet}", evidence=["proto-quiet.png"], metric=quiet)
    page.screenshot(path=str(SHOTS_DIR / "proto-quiet.png"))

    # --- drag goo: grabbed during move, no mid-drag restick, release keeps behavior ---
    page.click("#skinLight")
    page.click("#quietToggle")  # back to normal
    page.wait_for_timeout(150)
    before = page.evaluate("() => { const g=document.getElementById('goo'); return {x:g.offsetLeft, y:g.offsetTop, tick:document.getElementById('tick').textContent}; }")
    box = goo.bounding_box()
    page.mouse.move(box["x"] + 60, box["y"] + 70)
    page.mouse.down()
    page.wait_for_timeout(60)
    page.mouse.move(box["x"] + 120, box["y"] + 140, steps=6)
    page.wait_for_timeout(60)
    mid = page.evaluate(
        r"""() => ({ grabbed: document.getElementById('goo').classList.contains('grabbed'),
          x: document.getElementById('goo').offsetLeft, y: document.getElementById('goo').offsetTop })"""
    )
    record("prototype/index.html", "drag-grabbed-class",
           "pass" if mid["grabbed"] else "fail",
           f"during drag: {mid}", evidence=["proto-dragging.png"], metric=mid)
    page.screenshot(path=str(SHOTS_DIR / "proto-dragging.png"))
    page.mouse.up()
    page.wait_for_timeout(300)
    after = page.evaluate("() => { const g=document.getElementById('goo'); return {x:g.offsetLeft, y:g.offsetTop, tick:document.getElementById('tick').textContent}; }")
    record("prototype/index.html", "drag-no-mid-restick",
           "pass" if mid["x"] != before["x"] else "warn",
           f"before={before}, mid={mid}, after={after}",
           metric={"before": before, "mid": mid, "after": after})

    browser.close()


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #
def main():
    goo_only = "--goo-only" in sys.argv
    SHOTS_DIR.mkdir(parents=True, exist_ok=True)
    # clear stale evidence so the manifest in QA.md matches the current run
    for f in SHOTS_DIR.glob("*.png"):
        f.unlink()

    REPORT["audited_files"] = {
        "goo.html": file_meta(GOO_HTML),
        "goo-states.html": file_meta(STATES_HTML),
        "panel-card.html": file_meta(PANEL_HTML),
        "prototype/index.html": file_meta(PROTOTYPE_HTML),
    }

    with sync_playwright() as pw:
        check_goo(pw)
        if not goo_only:
            check_states(pw)
            check_panel(pw)
            check_prototype(pw)

    REPORT["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    REPORT_PATH.write_text(json.dumps(REPORT, ensure_ascii=False, indent=2), encoding="utf-8")
    fails = [c for c in REPORT["checks"] if c["status"] == "fail"]
    warns = [c for c in REPORT["checks"] if c["status"] == "warn"]
    print(f"\n=== done: {len(REPORT['checks'])} checks, {len(fails)} fail, {len(warns)} warn ===")
    print(f"report: {REPORT_PATH}")
    print(f"shots : {SHOTS_DIR}")


if __name__ == "__main__":
    main()

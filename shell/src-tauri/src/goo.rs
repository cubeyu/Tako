//! The goo: the body itself, in a window of its own.
//!
//! On the Mac it is a CALayer drawing (`Sources/native/Goo.swift`, `GooDrawing.swift`, `GooPhysics.swift`) inside a
//! borderless panel that clings to another window. On Windows it is a small transparent always-on-top window holding
//! `assets/goo.html`, and this module decides where that window is: on its own, or holding the right edge of the window
//! it was dropped on.
//!
//! Two plain threads do the watching:
//!
//! - a ~30 ms button thread watches the left mouse button. A press that starts on the goo, then a release, is a drop:
//!   the window under the pointer becomes what the body holds, otherwise it falls back to the desktop.
//! - a 200 ms follow thread, while stuck, reads the held window's frame and parks the goo on its right edge, vertically
//!   centered; if the held window is gone, minimized, hidden, cloaked or zero-size, the body peels off to the desktop.
//!
//! Before `connected` lands the brain's address, sticking and peeling only change the local state; nothing is posted.

use std::ffi::c_void;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::Duration;

use tauri::{AppHandle, Manager, PhysicalPosition, PhysicalSize, WebviewWindow};
use windows::core::{PWSTR, Result as WinResult};
use windows::Win32::Foundation::{CloseHandle, HWND, POINT, RECT};
use windows::Win32::Graphics::Dwm::{
    DwmGetWindowAttribute, DWMWA_CLOAKED, DWMWA_EXTENDED_FRAME_BOUNDS,
};
use windows::Win32::System::Threading::{
    GetCurrentProcessId, OpenProcess, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION,
    QueryFullProcessImageNameW,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_CONTROL, VK_LBUTTON};
use windows::Win32::UI::WindowsAndMessaging::{
    GetAncestor, GetCursorPos, GetWindowRect, GetWindowTextW, GetWindowThreadProcessId,
    IsIconic, IsWindow, IsWindowVisible, GA_ROOT, SPI_GETWORKAREA, SystemParametersInfoW,
    WindowFromPoint,
};

/// The brain answers here, with this token. `None` before `connected`: the body changes local state only.
static BRAIN: Mutex<Option<(String, String)>> = Mutex::new(None);

/// The goo window's own HWND, so a hit on it (or on a panel child) can be skipped.
static SELF_HWND: Mutex<Option<isize>> = Mutex::new(None);

/// Which side of the held window the body hangs on: +1 right, -1 left. Decided by where the drop
/// landed — drop it on the left half of a window and it clings to that window's left edge, and the
/// panel opens on the opposite side. Before this, every drop went to the right edge.
static STUCK_SIDE: Mutex<i32> = Mutex::new(1);

/// A press is dragging the body right now. `mouse_loop` owns its position for the length of the drag and the
/// follow thread reads this and stands down: at 200 ms that thread kept parking the body back on the edge of
/// the window it last held, mid-drag, so a drop could settle on the window the body was dragged *off* instead
/// of the one it was let go over. Seen once on the real desktop before this flag existed.
static DRAGGING: AtomicBool = AtomicBool::new(false);

/// How long the two watch threads wait between ticks.
const MOUSE_TICK: Duration = Duration::from_millis(30);
const FOLLOW_TICK: Duration = Duration::from_millis(200);
const EDGE: i32 = 12;
const GOO_SIZE: i32 = 180;

/// Takes over the `goo` window from `tauri.conf.json` once the app is up.
pub fn start(app: AppHandle) {
    let Some(window) = app.get_webview_window("goo") else {
        return;
    };

    if let Ok(hwnd) = window.hwnd() {
        if let Ok(mut slot) = SELF_HWND.lock() {
            *slot = Some(hwnd.0 as isize);
        }
    }

    // Transparent pixels still swallow the mouse. Without this the body sits over whatever is behind it
    // and nothing underneath can be clicked — the reason "once it shows up, I can't click anything else".
    // It is switched back on only while the pointer is actually over the body (`mouse_loop`).
    let _ = window.set_ignore_cursor_events(true);

    park_in_workarea(&window);
    let _ = window.show();

    // Button thread: press → release on the goo decides where it lands.
    let mouse_app = app.clone();
    std::thread::spawn(move || mouse_loop(mouse_app));

    // Follow thread: while stuck, keep the goo on the held window's right edge.
    let follow_app = app.clone();
    std::thread::spawn(move || follow_loop(follow_app));
}

/// The brain answers at this base with this token: what the body tells it about where it is stuck (`/stuck`, `/desktop`).
pub fn connected(base: String, token: String) {
    if let Ok(mut slot) = BRAIN.lock() {
        *slot = Some((base, token));
    }
}

/// The primary monitor's work area: (left, top, right, bottom), excluding the taskbar.
pub(crate) fn work_area() -> (i32, i32, i32, i32) {
    let mut rect = RECT::default();
    let area = unsafe {
        SystemParametersInfoW(
            SPI_GETWORKAREA,
            0,
            Some(&mut rect as *mut RECT as *mut c_void),
            Default::default(),
        )
    };
    match area {
        Ok(_) => (rect.left, rect.top, rect.right, rect.bottom),
        Err(_) => (0, 0, 1920, 1080),
    }
}

/// The body's window is 180 *points*, which is 270 physical px on a 150% screen. Everything this
/// module measures — `work_area`, `outer_position`, a stuck window's frame — comes back in physical
/// px, so a clamp has to use the body's physical size. It used the raw 180, which let the last 90 px
/// hang off the edge of a scaled display and made "the goo is half off-screen" look like a capture
/// artefact. Asking the window is exact, the DPI factor is only the fallback.
fn goo_box(window: &WebviewWindow) -> (i32, i32) {
    match window.outer_size() {
        Ok(size) => ((size.width as i32).max(1), (size.height as i32).max(1)),
        Err(_) => {
            let scaled = (GOO_SIZE as f64 * crate::bridge::ui_scale(window)).round() as i32;
            (scaled.max(1), scaled.max(1))
        }
    }
}

/// Put the goo in the lower part of the primary monitor's work area, 12 px off the right edge.
fn park_in_workarea(window: &WebviewWindow) {
    let (left, top, right, bottom) = work_area();
    let scale = crate::bridge::ui_scale(window);
    let (w, h) = goo_box(window);
    let edge = (EDGE as f64 * scale).round() as i32;
    let lift = (30.0 * scale).round() as i32;
    let x = (right - edge - w).clamp(left, (right - w).max(left));
    let y = (bottom - edge - h - lift).clamp(top, (bottom - h).max(top));
    let _ = window.set_position(PhysicalPosition::new(x, y));
}

/// Where the goo window is on screen, in physical pixels. Read fresh each tick, because it moves.
fn self_rect(app: &AppHandle) -> Option<(i32, i32, i32, i32)> {
    let window = app.get_webview_window("goo")?;
    let at = window.outer_position().ok()?;
    let size = window.outer_size().ok()?;
    Some((at.x, at.y, size.width as i32, size.height as i32))
}

/// Is the pointer over the body right now? Answered from the window's own rectangle, not from
/// `WindowFromPoint`: once the window passes clicks through, the hit test no longer finds it.
fn cursor_in_self(app: &AppHandle) -> bool {
    let mut point = POINT::default();
    if unsafe { GetCursorPos(&mut point) }.is_err() {
        return false;
    }
    let Some((x, y, w, h)) = self_rect(app) else {
        return false;
    };
    point.x >= x && point.x < x + w && point.y >= y && point.y < y + h
}

/// Press → release detection. Only a press that began on the goo counts as a drag; a press elsewhere is left alone.
fn drag_log(line: &str) {
    use std::io::Write;
    let path = std::env::temp_dir().join("tako-drag.log");
    if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(path) {
        let _ = writeln!(f, "{}", line);
    }
}

fn mouse_loop(app: AppHandle) {
    // The goo is air to everything underneath it, and dragging is read from the button and the pointer rather
    // than from window messages: a window that never takes the mouse would never be handed a press, so the
    // square has to stay click-through for the desktop to work and the drag has to come from the global
    // pointer state. Any press that begins inside the square picks it up; nothing else does.
    let mut was_down = false;
    let mut dragging = false;
    let mut grab_dx = 0;
    let mut grab_dy = 0;
    let mut last_note = std::time::Instant::now();

    loop {
        let mut point = POINT::default();
        let has_point = unsafe { GetCursorPos(&mut point) }.is_ok();
        let inside = has_point && cursor_in_self(&app);
        let control = (unsafe { GetAsyncKeyState(VK_CONTROL.0 as i32) } as u16) & 0x8000 != 0;
        let down = (unsafe { GetAsyncKeyState(VK_LBUTTON.0 as i32) } as u16) & 0x8000 != 0;

        // The window never takes the mouse: it stays click-through for its whole life, so a click on the
        // square reaches the app behind it and the goo never steals focus. The drag therefore cannot come
        // from window messages at all — it is read from the global button state above, which is why this
        // works while the square is air. Handing the square the mouse instead (an earlier attempt) broke
        // both of the things that matter: the drop test then hit the goo itself and resolved to "no window",
        // so it never stuck, and taking the mouse cost the window its no-activate style.
        if last_note.elapsed().as_secs() >= 5 {
            last_note = std::time::Instant::now();
            let rect = self_rect(&app)
                .map(|(x, y, w, h)| format!("{},{} {}x{}", x, y, w, h))
                .unwrap_or_else(|| "none".to_string());
            drag_log(&format!(
                "tick inside={} control={} down={} dragging={} rect={}",
                inside, control, down, dragging, rect
            ));
        }

        if down && !was_down && inside {
            if let Some(window) = app.get_webview_window("goo") {
                if let Ok(pos) = window.outer_position() {
                    grab_dx = point.x - pos.x;
                    grab_dy = point.y - pos.y;
                    dragging = true;
                    DRAGGING.store(true, Ordering::Relaxed);
                }
            }
        } else if !down && was_down && dragging {
            // Released: whatever is under the pointer now is the window to hold. The pointer may sit on
            // the body itself, and it still resolves correctly because the body is not there for hit
            // testing — `WindowFromPoint` looks straight past it.
            dragging = false;
            resolve_landing(&app);
            // Cleared only after the landing is decided: until `stuck_to` holds the new window, the follow
            // thread still knows the old one and would park the panel against it.
            DRAGGING.store(false, Ordering::Relaxed);
        }

        if dragging && down {
            if let Some(window) = app.get_webview_window("goo") {
                let _ = window.set_position(PhysicalPosition::new(point.x - grab_dx, point.y - grab_dy));
            }
        }

        was_down = down;
        std::thread::sleep(MOUSE_TICK);
    }
}

/// On release, take the window under the pointer as the new hold; anything else drops the body to the desktop.
fn resolve_landing(app: &AppHandle) {
    // The drop is decided by where the body is, not by where the pointer is. The body is a 270 px square on
    // a 150% screen: grab it by a corner and the pointer sits outside it on release, so asking the pointer
    // picks whatever happens to be under the pointer — the body then hangs on a window it was never dropped
    // on, while the one it was dropped on keeps nothing. The body's own centre is always inside the body, so
    // it names the window actually underneath. (Same rule as the Mac's `PointToScreen(Width/2, Height/2)`.)
    let Some((bx, by, bw, bh)) = self_rect(app) else {
        return;
    };
    let point = POINT {
        x: bx + bw / 2,
        y: by + bh / 2,
    };
    // WindowFromPoint can hand back a child control; ascend to the top-level window the body will hold.
    let hit = unsafe { GetAncestor(WindowFromPoint(point), GA_ROOT) };
    // What the drop actually resolved to, in the same log the drag already writes: the body's centre, the window
    // it found, that window's frame, and the work area. Guessing at this from the outside is how a wrong window
    // stayed invisible for two rounds of testing — the body hung on something that was never under it.
    {
        let mut pid = 0u32;
        unsafe { GetWindowThreadProcessId(hit, Some(&mut pid)) };
        let (wa_l, wa_t, wa_r, wa_b) = work_area();
        let goo = self_rect(app)
            .map(|(x, y, w, h)| format!("{},{} {}x{}", x, y, w, h))
            .unwrap_or_else(|| "none".to_string());
        let (frame, fills) = match frame_rect(hit) {
            Ok(r) => (
                format!("{},{} {}x{}", r.left, r.top, r.right - r.left, r.bottom - r.top),
                fills_workarea(&r),
            ),
            Err(_) => ("none".to_string(), false),
        };
        drag_log(&format!(
            "drop center={},{} hit={} pid={} rect={} workarea={},{} {}x{} goo={} fills={} eligible={}",
            point.x,
            point.y,
            hit.0 as isize,
            pid,
            frame,
            wa_l,
            wa_t,
            wa_r - wa_l,
            wa_b - wa_t,
            goo,
            fills,
            eligible(hit)
        ));
    }
    if eligible(hit) {
        let Ok(rect) = frame_rect(hit) else {
            peel(app);
            return;
        };
        // A window that fills the work area has no free edge to hang on: clinging to it would park the body
        // on the app's own content — a sidebar, a toolbar, the first column of a sheet. Such a landing counts
        // as the desktop, and the body stays exactly where it was let go.
        if fills_workarea(&rect) {
            peel(app);
            return;
        }
        // Which half of the window it was dropped on decides which edge it clings to.
        let side = if point.x < (rect.left + rect.right) / 2 { -1 } else { 1 };
        stick(app, hit, side);
    } else {
        peel(app);
    }
}

/// Does this window cover essentially the whole work area? A maximised app, a full-screen video, a game.
/// Asked by coverage rather than by comparing edges: a window snapped to one side still leaves a free edge
/// worth holding, while one that covers the screen leaves none.
fn fills_workarea(rect: &RECT) -> bool {
    let (left, top, right, bottom) = work_area();
    let area_w = (right - left).max(1) as i64;
    let area_h = (bottom - top).max(1) as i64;
    let w = (rect.right - rect.left).max(0) as i64;
    let h = (rect.bottom - rect.top).max(0) as i64;
    w * 100 >= area_w * 96 && h * 100 >= area_h * 96
}

fn hwnd_is_self(hwnd: HWND) -> bool {
    let Ok(slot) = SELF_HWND.lock() else {
        return false;
    };
    let Some(self_hwnd) = *slot else {
        return false;
    };
    hwnd.0 as isize == self_hwnd
}

/// A window the body may hold: alive, visible, not minimized, not cloaked, non-empty, and not one of our own windows.
fn eligible(hwnd: HWND) -> bool {
    if hwnd.is_invalid() || hwnd_is_self(hwnd) {
        return false;
    }
    if !unsafe { IsWindow(hwnd) }.as_bool() {
        return false;
    }
    if !unsafe { IsWindowVisible(hwnd) }.as_bool() {
        return false;
    }
    if unsafe { IsIconic(hwnd) }.as_bool() {
        return false;
    }
    if cloaked(hwnd) {
        return false;
    }

    let Ok(rect) = frame_rect(hwnd) else {
        return false;
    };
    if rect.right - rect.left <= 0 || rect.bottom - rect.top <= 0 {
        return false;
    }

    // WindowFromPoint can hand back the goo itself or a panel child; both run in our own process.
    let mut pid = 0u32;
    unsafe { GetWindowThreadProcessId(hwnd, Some(&mut pid)) };
    pid != unsafe { GetCurrentProcessId() }
}

/// A DWM-cloaked window is hidden behind another surface (a start-menu, a store overlay); it is not a real hold.
fn cloaked(hwnd: HWND) -> bool {
    let mut value: i32 = 0;
    let result = unsafe {
        DwmGetWindowAttribute(
            hwnd,
            DWMWA_CLOAKED,
            &mut value as *mut i32 as *mut c_void,
            std::mem::size_of::<i32>() as u32,
        )
    };
    result.is_ok() && value != 0
}

/// The window's frame: DWM extended frame bounds first, `GetWindowRect` as the fallback.
fn frame_rect(hwnd: HWND) -> WinResult<RECT> {
    let mut rect = RECT::default();
    let result = unsafe {
        DwmGetWindowAttribute(
            hwnd,
            DWMWA_EXTENDED_FRAME_BOUNDS,
            &mut rect as *mut RECT as *mut c_void,
            std::mem::size_of::<RECT>() as u32,
        )
    };
    if result.is_ok() {
        return Ok(rect);
    }
    unsafe { GetWindowRect(hwnd, &mut rect) }.map(|_| rect)
}

/// Stick to the held window: record it locally, tell the brain, and let the page play the landing bounce.
fn stick(app: &AppHandle, hwnd: HWND, side: i32) {
    if let Ok(mut slot) = STUCK_SIDE.lock() {
        *slot = side;
    }
    open_beside(app, hwnd, side);
    let (app_name, bundle, title) = window_info(hwnd);
    let id = (hwnd.0 as isize).to_string();

    crate::bridge::stuck_to(Some(hwnd.0 as isize));
    post(
        "/stuck",
        &serde_json::json!({
            "app": app_name,
            "bundle": bundle,
            "title": title,
            "id": id,
        })
        .to_string(),
    );
    notify_landed(app, true);
    attach_dir(app, side);
}

/// Tell the page which side the held window lies on. `side > 0` means the drop landed on the right
/// half, so the goo parks at `rect.right` and the window is behind its left shoulder; `side < 0` is the
/// mirror. The pressed toes have to face the window, or they read as limbs waving at nothing.
fn attach_dir(app: &AppHandle, side: i32) {
    if let Some(window) = app.get_webview_window("goo") {
        let dir = if side > 0 { -1 } else { 1 };
        let _ = window.eval(format!("window.tako && window.tako.attach({dir})"));
    }
}

/// The panel sits on the window's other side, as tall as the window: the body holds one edge, the
/// panel answers beside it. Shown without taking focus — hanging on a window happens while the owner
/// is working in that window, and it must not pull the keyboard away from them.
fn open_beside(app: &AppHandle, hwnd: HWND, side: i32) {
    let Ok(rect) = frame_rect(hwnd) else {
        return;
    };
    let Some(panel) = app.get_webview_window("panel") else {
        return;
    };
    place_panel(&panel, rect, side);
    let _ = panel.show();
}

/// Park the panel beside the held window: as wide as the page says, as tall as the window but never taller than
/// the work area, flush with its top, on a free edge — the one the body is not holding when that edge has room.
///
/// 420 is the page's own width in CSS pixels (the card plus the grip), so the window has to be that many
/// points and not that many pixels: at 125% scaling a 420-pixel window is 336 CSS pixels wide, the card is
/// 360, and its right edge — the tail of every sentence — was cut off.
fn place_panel(panel: &WebviewWindow, rect: RECT, side: i32) {
    // The width the page itself starts from (360 in `side.html`) plus half its 10px grip. The page re-measures itself
    // and sends the real number as soon as it lays out (`panel_width` follows it), but the window must be born at the
    // page's own width: born wider, the card sits in a strip of empty paper, and nothing ever asks it to shrink.
    const PANEL_W: f64 = 365.0;
    let scale = crate::bridge::ui_scale(panel);
    let panel_w = ((PANEL_W * scale).round() as i32).max(280);
    let want_h = panel_height(panel, rect);
    let _ = panel.set_size(PhysicalSize::new(panel_w as u32, want_h as u32));
    let (x, y) = panel_origin(rect, side, panel_w, want_h, panel_gap(panel, scale));
    let _ = panel.set_position(PhysicalPosition::new(x, y));
}

/// The gap the panel leaves between itself and the window it stands beside (6 points on the Mac), and the body's
/// own physical width, which the panel has to clear when it ends up on the body's side. Both physical px.
fn panel_gap(panel: &WebviewWindow, scale: f64) -> (i32, i32) {
    let goo_w = panel
        .app_handle()
        .get_webview_window("goo")
        .map(|goo| goo_box(&goo).0)
        .unwrap_or_else(|| (GOO_SIZE as f64 * scale).round() as i32);
    ((6.0 * scale).round() as i32, goo_w)
}

/// The page says how wide it is (or the person drags its grip): the window has already followed that width, and
/// the panel goes back against the held window's edge with it — otherwise it keeps the left edge it was parked
/// with and opens a gap between itself and the window it is standing beside.
pub(crate) fn refit_panel(panel: &WebviewWindow, width: i32) {
    let Some(stuck) = crate::bridge::stuck_window() else {
        return;
    };
    let side = STUCK_SIDE.lock().map(|g| *g).unwrap_or(1);
    let Ok(rect) = frame_rect(HWND(stuck as *mut c_void)) else {
        return;
    };
    let want_h = panel_height(panel, rect);
    let (x, y) = panel_origin(rect, side, width.max(280), want_h, panel_gap(panel, crate::bridge::ui_scale(panel)));
    let _ = panel.set_position(PhysicalPosition::new(x, y));
}

/// As tall as the held window, but never taller than the work area, and never shorter than the 360 points
/// the page needs — converted, because the frame and the work area are physical.
fn panel_height(panel: &WebviewWindow, rect: RECT) -> i32 {
    let (_, top, _, bottom) = work_area();
    let floor = (360.0 * crate::bridge::ui_scale(panel)).round() as i32;
    (rect.bottom - rect.top).clamp(floor.max(1), (bottom - top).max(floor.max(1)))
}

/// Where a `width`-wide panel goes: outside `rect`, inside the work area, and never on top of the window it is
/// standing beside.
///
/// The order is the Mac's `FollowSide`: the edge the body is not holding first, the other edge — past the body,
/// so the panel clears it — when that one has no room, and only then a clamp. Clamping the first choice straight
/// away is what put the panel over a left-edge window's own sidebar: at `rect.left = 0` the wanted x was
/// `-panel_w`, the clamp answered 0, and the panel sat on the window's first 420 px instead of beside it.
fn panel_origin(rect: RECT, side: i32, width: i32, height: i32, gap: (i32, i32)) -> (i32, i32) {
    let (left, top, right, bottom) = work_area();
    let (edge, goo_w) = gap;
    // `side > 0`: the body holds the window's right edge, so the panel's first choice is the window's left.
    let far = if side > 0 { rect.left - width - edge } else { rect.right + edge };
    // No room there: the other edge, shifted past the body itself so the panel does not sit on the goo.
    let near = if side > 0 { rect.right + goo_w + edge } else { rect.left - goo_w - width - edge };
    let fits = |x: i32| x >= left && x + width <= right;
    let x = if fits(far) {
        far
    } else if fits(near) {
        near
    } else {
        // Neither edge has room. Clamping `far` alone is what laid the panel right across the window: on a
        // left-edge window in a negative-origin work area the clamp answers 0, which is inside the window.
        // Both candidates clamped, whichever covers the window less — overlap is the last resort, not the first.
        let settled = |x: i32| x.clamp(left, (right - width).max(left));
        let cover = |x: i32| (x + width).min(rect.right).saturating_sub(x.max(rect.left)).max(0);
        let (a, b) = (settled(far), settled(near));
        if cover(b) < cover(a) {
            b
        } else {
            a
        }
    };
    let y = rect.top.clamp(top, (bottom - height).max(top));
    (x, y)
}

/// Peel off: free the local hold, tell the brain the body is on the desktop, play the landing bounce.
fn peel(app: &AppHandle) {
    crate::bridge::stuck_to(None);
    post("/desktop", "{}");
    notify_landed(app, false);
    // Off the window, the panel folds back into the body: it was only ever there because the body
    // was hanging on something.
    if let Some(panel) = app.get_webview_window("panel") {
        let _ = panel.hide();
    }
}

/// `app` = executable name without `.exe`; `bundle` = full executable path, lowercased; `title` = window title.
pub(crate) fn window_info(hwnd: HWND) -> (String, String, String) {
    let mut title_buf = [0u16; 512];
    let title_len = unsafe { GetWindowTextW(hwnd, &mut title_buf) };
    let title = String::from_utf16_lossy(&title_buf[..title_len.max(0) as usize]);

    let mut pid = 0u32;
    unsafe { GetWindowThreadProcessId(hwnd, Some(&mut pid)) };

    let mut bundle = String::new();
    let mut app_name = String::new();

    if let Ok(handle) = unsafe { OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid) } {
        let mut path_buf = [0u16; 1024];
        let mut size = path_buf.len() as u32;
        let got = unsafe {
            QueryFullProcessImageNameW(
                handle,
                PROCESS_NAME_WIN32,
                PWSTR(path_buf.as_mut_ptr()),
                &mut size,
            )
        };
        if got.is_ok() {
            let path = String::from_utf16_lossy(&path_buf[..size as usize]);
            bundle = path.to_lowercase();
            let file = bundle.rsplit(['\\', '/']).next().unwrap_or_default();
            app_name = match file.strip_suffix(".exe") {
                Some(stem) => stem.to_string(),
                None => file.to_string(),
            };
        }
        let _ = unsafe { CloseHandle(handle) };
    }

    (app_name, bundle, title)
}

/// Which edge the body can actually hold, and the x it sits at: the edge it was dropped on when that edge has room
/// on screen, otherwise the opposite edge.
///
/// A window whose left edge is at x=0 has nowhere to put a 270 px body to its left. Parking it at `-270` and
/// clamping to 0 is what lay the body across that window's own sidebar — the whole body, on top of somebody's
/// text. Turning round is the only placement that is both beside the window and on screen; the caller flips the
/// recorded side and tells the page, so the toes still face the window.
fn hold_edge(side: i32, rect: RECT, goo_w: i32, area: (i32, i32, i32, i32)) -> (i32, i32) {
    let (left, _, right, _) = area;
    let room = |x: i32| x >= left && x + goo_w <= right;
    let want = if side > 0 { rect.right } else { rect.left - goo_w };
    if room(want) {
        return (side, want);
    }
    let other = if side > 0 { rect.left - goo_w } else { rect.right };
    if room(other) {
        return (-side, other);
    }
    // Neither edge is free (the window is nearly as wide as the screen): keep the drop side and clamp.
    (side, want.clamp(left, (right - goo_w).max(left)))
}

/// While stuck, keep the goo on the held window's right edge, vertically centered; fall off if the hold dies.
fn follow_loop(app: AppHandle) {
    loop {
        // A drag owns the body's position: the pointer is putting it somewhere, and a follow pass here would
        // pull it back to the edge it is being taken off. Sleep and skip rather than race at 200 ms.
        if DRAGGING.load(Ordering::Relaxed) {
            std::thread::sleep(FOLLOW_TICK);
            continue;
        }
        if let Some(stuck) = crate::bridge::stuck_window() {
            let hwnd = HWND(stuck as *mut c_void);
            if !eligible(hwnd) {
                peel(&app);
            } else if matches!(frame_rect(hwnd), Ok(r) if fills_workarea(&r)) {
                // The app was maximised while the body was holding it: the edge it hung on is now covered
                // by the app itself, so the body lets go instead of hanging over somebody's sidebar.
                peel(&app);
            } else if let Ok(rect) = frame_rect(hwnd) {
                // Clamped to the work area: a window whose left edge is under 180 px from the screen
                // edge used to park the body at a negative x, so half of it sat off-screen and only a
                // sliver was drawn. Now it stops at the screen edge and stays whole.
                let (wl, wt, wr, wb) = work_area();
                let mut side = STUCK_SIDE.lock().map(|g| *g).unwrap_or(1);
                if let Some(window) = app.get_webview_window("goo") {
                    // Physical end to end: the frame came back in physical px, so the body's own box
                    // has to be physical too, or the clamp stops short and leaves it hanging over
                    // the edge on a 125%/150% display.
                    let (w, h) = goo_box(&window);
                    let (held, x) = hold_edge(side, rect, w, (wl, wt, wr, wb));
                    // The body turned round because the edge it was dropped on has no room on screen. The page
                    // and the panel have to be told, or the pressed toes face away from the window and the panel
                    // opens on the edge the body has just taken.
                    if held != side {
                        side = held;
                        if let Ok(mut slot) = STUCK_SIDE.lock() {
                            *slot = side;
                        }
                        attach_dir(&app, side);
                    }
                    let y = (((rect.top + rect.bottom) / 2) - h / 2)
                        .clamp(wt, (wb - h).max(wt));
                    let _ = window.set_position(PhysicalPosition::new(x, y));
                }
                // The panel travels with the window too: drag the window and both follow it.
                if let Some(panel) = app.get_webview_window("panel") {
                    if panel.is_visible().unwrap_or(false) {
                        place_panel(&panel, rect, side);
                    }
                }
            } else {
                peel(&app);
            }
        }
        std::thread::sleep(FOLLOW_TICK);
    }
}

/// POST to the brain. Before `connected` there is nowhere to post: the body keeps its local state and moves on.
fn post(route: &str, body: &str) {
    let Ok(slot) = BRAIN.lock() else {
        return;
    };
    let Some((base, token)) = slot.as_ref() else {
        return;
    };
    let url = format!("{}{}?t={}", base, route, token);
    let _ = ureq::post(&url)
        .set("Content-Type", "application/json")
        .send_string(body);
}

/// Tell the page how the landing went: `window.tako.landed(true)` held a window, `false` came down on the desktop.
fn notify_landed(app: &AppHandle, stuck: bool) {
    if let Some(window) = app.get_webview_window("goo") {
        let flag = if stuck { "true" } else { "false" };
        let _ = window.eval(format!("window.tako && window.tako.landed({flag})"));
    }
}

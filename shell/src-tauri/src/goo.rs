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
//!
//! The drop is the delicate part: at the moment the button comes up the body's own window is topmost and the pointer is
//! still over it, so one `WindowFromPoint` answers "ourselves". `window_under` walks down the Z-order from there instead
//! of taking the first answer. Set `TAKO_DEBUG=1` in the shell's environment to get `%LOCALAPPDATA%\Tako\goo.log`.

use std::ffi::c_void;
use std::io::Write;
use std::sync::Mutex;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use tauri::{AppHandle, Manager, PhysicalPosition, WebviewWindow};
use windows::core::{PWSTR, Result as WinResult};
use windows::Win32::Foundation::{CloseHandle, HWND, POINT, RECT};
use windows::Win32::Graphics::Dwm::{
    DwmGetWindowAttribute, DWMWA_CLOAKED, DWMWA_EXTENDED_FRAME_BOUNDS,
};
use windows::Win32::System::Threading::{
    GetCurrentProcessId, OpenProcess, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION,
    QueryFullProcessImageNameW,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_LBUTTON};
use windows::Win32::UI::WindowsAndMessaging::{
    GetAncestor, GetClassNameW, GetCursorPos, GetWindow, GetWindowRect, GetWindowTextW,
    GetWindowThreadProcessId, IsIconic, IsWindow, IsWindowVisible, GA_ROOT, GW_HWNDNEXT,
    SPI_GETWORKAREA, SystemParametersInfoW, WindowFromPoint,
};

/// The brain answers here, with this token. `None` before `connected`: the body changes local state only.
static BRAIN: Mutex<Option<(String, String)>> = Mutex::new(None);

/// The goo window's own HWND, so a hit on it (or on a panel child) can be skipped.
static SELF_HWND: Mutex<Option<isize>> = Mutex::new(None);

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
        debug(format_args!("start self={}", hwnd.0 as isize));
    }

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

/// The goo's own size in physical pixels. `GOO_SIZE` is the logical size the config asks for; on a 150% screen the
/// window is 270 physical pixels wide, and seating it with the logical number throws the body half its extra height
/// low. Ask the window instead, and keep `GOO_SIZE` only as the answer when it won't say.
fn size_of(window: &WebviewWindow) -> (i32, i32) {
    match window.outer_size() {
        Ok(size) if size.width > 0 && size.height > 0 => (size.width as i32, size.height as i32),
        _ => (GOO_SIZE, GOO_SIZE),
    }
}

/// Put the goo in the lower part of the primary monitor's work area, 12 px off the right edge.
fn park_in_workarea(window: &WebviewWindow) {
    let (left, top, right, bottom) = work_area();
    let (width, height) = size_of(window);
    let x = (right - EDGE - width).clamp(left, (right - width).max(left));
    let y = (bottom - EDGE - height - 30).clamp(top, (bottom - height).max(top));
    let _ = window.set_position(PhysicalPosition::new(x, y));
    debug(format_args!("park {x},{y} size={width}x{height} workarea={left},{top},{right},{bottom}"));
}

/// The primary monitor's work area in physical pixels; the whole screen if Windows won't say.
fn work_area() -> (i32, i32, i32, i32) {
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

/// Sit the goo on the held window's right edge, vertically centred, but never off the work area: a maximized window's
/// right edge is the screen's, and the body would be half outside it.
fn seat(window: &WebviewWindow, rect: RECT) {
    let (left, top, right, bottom) = work_area();
    let (width, height) = size_of(window);
    let x = rect.right.clamp(left, (right - width).max(left));
    let y = (((rect.top + rect.bottom) / 2) - height / 2).clamp(top, (bottom - height).max(top));
    let _ = window.set_position(PhysicalPosition::new(x, y));
    debug(format_args!("seat {x},{y} size={width}x{height} beside {:?}", rect));
}

/// Press → release detection. Only a press that began on the goo counts as a drag; a press elsewhere is left alone.
fn mouse_loop(app: AppHandle) {
    let mut was_down = false;
    let mut pressed_on_self = false;

    loop {
        let down = (unsafe { GetAsyncKeyState(VK_LBUTTON.0 as i32) } as u16) & 0x8000 != 0;

        if down && !was_down {
            pressed_on_self = hit_is_self();
            debug(format_args!("press on_self={pressed_on_self}"));
        } else if !down && was_down && pressed_on_self {
            resolve_landing(&app);
        }

        was_down = down;
        std::thread::sleep(MOUSE_TICK);
    }
}

/// On release, take the window under the pointer as the new hold; anything else drops the body to the desktop.
fn resolve_landing(app: &AppHandle) {
    let mut point = POINT::default();
    if unsafe { GetCursorPos(&mut point) }.is_err() {
        debug(format_args!("release: no cursor position"));
        return;
    }
    match window_under(point) {
        Some(hwnd) => {
            debug(format_args!("release {}x{} -> hold {} {}", point.x, point.y, hwnd.0 as isize, describe(hwnd)));
            stick(app, hwnd);
        }
        None => {
            debug(format_args!("release {}x{} -> nothing to hold, desktop", point.x, point.y));
            peel(app);
        }
    }
}

/// The window the body should come down on, at `point`.
///
/// `WindowFromPoint` answers with whatever is topmost there — and while the body is being dragged that is the body's own
/// window: it is always on top, and it keeps up with the pointer, so the pointer is over it at the moment of the drop.
/// Taking that first answer and rejecting it as "ourselves" (what a single call amounts to) throws away the very window
/// the owner aimed at, so the walk starts at the top and steps down the Z-order until a window that could be held covers
/// the point. The desktop and the taskbar are not windows to hold.
fn window_under(point: POINT) -> Option<HWND> {
    let mut hwnd = unsafe { WindowFromPoint(point) };
    for _ in 0..64 {
        if hwnd.is_invalid() {
            return None;
        }
        let root = unsafe { GetAncestor(hwnd, GA_ROOT) };
        if !root.is_invalid()
            && !hwnd_is_self(root)
            && !is_shell(root)
            && eligible(root)
            && frame_rect(root).map(|rect| holds(rect, point)).unwrap_or(false)
        {
            return Some(root);
        }
        debug(format_args!("  pass over {}", describe(root)));
        let Ok(below) = (unsafe { GetWindow(root, GW_HWNDNEXT) }) else {
            return None;
        };
        if below.is_invalid() || below == root {
            return None;
        }
        hwnd = below;
    }
    None
}

/// Is the point inside the window's frame? Z-order alone doesn't say that; a window can be above another and elsewhere.
fn holds(rect: RECT, point: POINT) -> bool {
    point.x >= rect.left && point.x < rect.right && point.y >= rect.top && point.y < rect.bottom
}

/// The desktop and the taskbar: a drop there is a drop on the desktop, not a hold.
fn is_shell(hwnd: HWND) -> bool {
    let mut buf = [0u16; 128];
    let len = unsafe { GetClassNameW(hwnd, &mut buf) };
    if len <= 0 {
        return false;
    }
    let class = String::from_utf16_lossy(&buf[..len as usize]);
    matches!(
        class.as_str(),
        "Progman" | "WorkerW" | "Shell_TrayWnd" | "Shell_SecondaryTrayWnd"
    )
}

/// One line for the log: the class, the process, the frame. What the Z-order walk decided on, and why.
fn describe(hwnd: HWND) -> String {
    let mut buf = [0u16; 128];
    let len = unsafe { GetClassNameW(hwnd, &mut buf) };
    let class = if len > 0 {
        String::from_utf16_lossy(&buf[..len as usize])
    } else {
        String::from("?")
    };
    let mut pid = 0u32;
    unsafe { GetWindowThreadProcessId(hwnd, Some(&mut pid)) };
    match frame_rect(hwnd) {
        Ok(rect) => format!(
            "class={class} pid={pid}{} rect={},{},{},{}",
            if pid == unsafe { GetCurrentProcessId() } { " (ours)" } else { "" },
            rect.left,
            rect.top,
            rect.right,
            rect.bottom
        ),
        Err(_) => format!("class={class} pid={pid} rect=?"),
    }
}

/// One line to `%LOCALAPPDATA%\Tako\goo.log`, only when `TAKO_DEBUG` is set: a drop that doesn't hold is otherwise
/// invisible from the outside.
fn debug(args: std::fmt::Arguments) {
    if std::env::var_os("TAKO_DEBUG").is_none() {
        return;
    }
    let dir = std::env::var_os("LOCALAPPDATA")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(std::env::temp_dir)
        .join("Tako");
    let _ = std::fs::create_dir_all(&dir);
    let Ok(mut file) = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .open(dir.join("goo.log"))
    else {
        return;
    };
    let millis = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or_default();
    let _ = writeln!(file, "{millis} {args}");
}

/// Is this press landing on our own goo window?
fn hit_is_self() -> bool {
    let mut point = POINT::default();
    if unsafe { GetCursorPos(&mut point) }.is_err() {
        return false;
    }
    let hit = unsafe { GetAncestor(WindowFromPoint(point), GA_ROOT) };
    hwnd_is_self(hit)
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

/// Stick to the held window: record it locally, tell the brain, sit beside it at once, and let the page play the bounce.
fn stick(app: &AppHandle, hwnd: HWND) {
    let (app_name, bundle, title) = window_info(hwnd);
    let id = (hwnd.0 as isize).to_string();
    debug(format_args!("stick id={id} app={app_name} title={title:?}"));

    crate::bridge::stuck_to(Some(hwnd.0 as isize));
    if let Some(window) = app.get_webview_window("goo") {
        if let Ok(rect) = frame_rect(hwnd) {
            seat(&window, rect);
        }
    }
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
}

/// Peel off: free the local hold, tell the brain the body is on the desktop, play the landing bounce.
fn peel(app: &AppHandle) {
    debug(format_args!("peel"));
    crate::bridge::stuck_to(None);
    post("/desktop", "{}");
    notify_landed(app, false);
    keep_on_screen(app);
}

/// A drop on the desktop leaves the body where it was let go — that is what the owner asked for. But the window has
/// been travelling under the pointer with the grab offset, so a release near an edge leaves it half outside the
/// screen: 45 px of it gone at the left edge in the field test, with no way to drag it back from that side. Only a
/// body that ended up past an edge is pulled in; one the owner dropped inside stays exactly where it landed.
fn keep_on_screen(app: &AppHandle) {
    let Some(window) = app.get_webview_window("goo") else {
        return;
    };
    let Ok(pos) = window.outer_position() else {
        return;
    };
    let (left, top, right, bottom) = work_area();
    let (width, height) = size_of(&window);
    let x = pos.x.clamp(left, (right - width).max(left));
    let y = pos.y.clamp(top, (bottom - height).max(top));
    if (x, y) != (pos.x, pos.y) {
        let _ = window.set_position(PhysicalPosition::new(x, y));
        debug(format_args!(
            "kept on screen: {x},{y} (was {},{})",
            pos.x, pos.y
        ));
    }
}

/// `app` = executable name without `.exe`; `bundle` = full executable path, lowercased; `title` = window title.
fn window_info(hwnd: HWND) -> (String, String, String) {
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

/// While stuck, keep the goo on the held window's right edge, vertically centered; fall off if the hold dies.
fn follow_loop(app: AppHandle) {
    let mut seated_at: Option<(i32, i32, i32, i32)> = None;
    loop {
        if let Some(stuck) = crate::bridge::stuck_window() {
            let hwnd = HWND(stuck as *mut c_void);
            if !eligible(hwnd) {
                debug(format_args!("hold {} went away", stuck));
                peel(&app);
                seated_at = None;
            } else if let Ok(rect) = frame_rect(hwnd) {
                // Only move on a change: an idle 200 ms loop should not keep nudging the window.
                if seated_at != Some((rect.left, rect.top, rect.right, rect.bottom)) {
                    if let Some(window) = app.get_webview_window("goo") {
                        seat(&window, rect);
                    }
                    seated_at = Some((rect.left, rect.top, rect.right, rect.bottom));
                }
            } else {
                peel(&app);
                seated_at = None;
            }
        } else {
            seated_at = None;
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

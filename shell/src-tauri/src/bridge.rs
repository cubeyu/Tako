//! The little door the windows' own pages knock on, and the one fact they share.
//!
//! `side.html` and `goo.html` are pages, and on the Mac they talk to the app through `window.webkit.messageHandlers.goo`.
//! There is no such handler here, and a page can't move a window by itself: these two commands are the whole bridge, and
//! they are app commands, so no capability file is needed for them.
//!
//! `drag_start` — a press held on a window's own body (the panel's header, the goo): the window follows the pointer.
//! `open_panel` — a double click on the goo: the panel comes up.
//!
//! `stuck_window` is the one thing the two halves both need: which window the body is holding on to. The goo puts it
//! there when it is dropped on a window and clears it on the desktop; the hands resolve a request that names no window
//! to it, the way `Operate.swift` falls back to `target`.

use std::sync::atomic::{AtomicI32, Ordering};
use std::sync::Mutex;
use std::time::Duration;

use tauri::{Manager, PhysicalPosition, PhysicalSize};
use windows::Win32::Foundation::{HWND as Hwnd58, POINT};
use windows::Win32::UI::HiDpi::GetDpiForWindow;
use windows::Win32::UI::Input::KeyboardAndMouse::{GetAsyncKeyState, VK_LBUTTON};
use windows::Win32::UI::WindowsAndMessaging::GetCursorPos;

static STUCK: Mutex<Option<isize>> = Mutex::new(None);

/// The window the body is stuck to, if any. `None`: it is on the desktop.
pub fn stuck_window() -> Option<isize> {
    *STUCK.lock().ok()?
}

/// Set by the goo when it lands on a window (`Some`) or is peeled off (`None`).
pub fn stuck_to(window: Option<isize>) {
    if let Ok(mut slot) = STUCK.lock() {
        *slot = window;
    }
}

fn cursor() -> Option<(i32, i32)> {
    let mut point = POINT::default();
    unsafe { GetCursorPos(&mut point) }.ok()?;
    Some((point.x, point.y))
}

fn left_button_down() -> bool {
    (unsafe { GetAsyncKeyState(VK_LBUTTON.0 as i32) } as u16) & 0x8000 != 0
}

/// A press held on the panel's header moves the window.
///
/// `start_dragging` hands this to the native title-bar move loop, which on a borderless, transparent window does not
/// always take the move — the report was simply "the panel won't drag". This follows the pointer itself in a 16 ms
/// loop until the button comes up, so the panel moves on every machine whether or not the native loop engages.
#[tauri::command]
pub fn drag_start(window: tauri::WebviewWindow) -> Result<(), String> {
    let Some(start) = cursor() else {
        return Err("no pointer".into());
    };
    let at = window.outer_position().map_err(|error| error.to_string())?;
    std::thread::spawn(move || {
        while left_button_down() {
            if let Some(now) = cursor() {
                let _ = window.set_position(PhysicalPosition::new(
                    at.x + now.0 - start.0,
                    at.y + now.1 - start.1,
                ));
            }
            std::thread::sleep(Duration::from_millis(16));
        }
    });
    Ok(())
}

/// Fold the panel back into the body. `side.html`'s fold button has no handler of its own, and even with
/// one, hiding the window is something only Rust can do — leaving it up but empty is what makes a
/// transparent window keep eating clicks over whatever is behind it.
#[tauri::command]
pub fn fold_panel(app: tauri::AppHandle) {
    if let Some(panel) = app.get_webview_window("panel") {
        let _ = panel.hide();
    }
}

#[tauri::command]
pub fn open_panel(app: tauri::AppHandle) {
    if let Some(panel) = app.get_webview_window("panel") {
        let _ = panel.show();
        let _ = panel.unminimize();
        let _ = panel.set_focus();
    }
}

/// The page tells us how wide its card wants to be (`{wanted: width}`, in the page's own pixels) and the window
/// follows it: a card the person widened with the grip used to be drawn in a window that stayed 420 pixels, so the
/// right edge was cut off and whole sentences lost their tail. `width` is in CSS pixels and the window is sized in
/// physical ones, so it goes through the window's own scale; 280..712 is the page's own range, and a card that asks
/// for more than the work area has left keeps its right edge on screen.
#[tauri::command]
pub fn panel_width(window: tauri::WebviewWindow, width: f64) {
    if !width.is_finite() || width < 1.0 {
        return;
    }
    let scale = ui_scale(&window);
    let min = (280.0 * scale).round() as i32;
    let max = (712.0 * scale).round() as i32;
    // The card is `width` wide; its grip is a 10px handle straddling the card's right edge, so the window needs 5 more
    // physical pixels or the handle lands outside it and cannot be grabbed.
    let mut want = (((width + GRIP_OVERHANG) * scale).round() as i32).clamp(min, max);
    let Ok(size) = window.outer_size() else {
        return;
    };
    if let Ok(at) = window.outer_position() {
        let (_, _, right, _) = crate::goo::work_area();
        want = want.min((right - at.x).max(min));
    }
    if want > 0 && want as u32 != size.width {
        let _ = window.set_size(PhysicalSize::new(want as u32, size.height));
    }
    // The window followed the page, so the panel goes back against the edge of the window it was parked on:
    // left where it was, it would keep its old left edge and stand a gap away from that window.
    crate::goo::refit_panel(&window, want);
    // And the page is told how much room it has left, which is the other half of the contract it expects: without it
    // the page believes it has unlimited space, keeps its remembered width, and never narrows itself on a monitor that
    // has none to spare. Sent only when the number really changed — `setGeometry` lays the page out again, and that
    // layout posts a new width back here.
    if let Ok(at) = window.outer_position() {
        let (_, _, right, _) = crate::goo::work_area();
        let room = (((right - at.x).max(0) as f64) / scale).floor() as i32;
        if LAST_ROOM.swap(room, Ordering::Relaxed) != room {
            let _ = window.eval(format!(
                "window.setGeometry && window.setGeometry('right', {room});"
            ));
        }
    }
}

/// What the card adds to the right of its own width: half of the 10px grip (`#grip` in `side.html`).
const GRIP_OVERHANG: f64 = 5.0;

/// The last room handed to the page, so a layout that changes nothing does not bounce back and forth forever.
static LAST_ROOM: AtomicI32 = AtomicI32::new(i32::MIN);

/// How many physical pixels one of this window's own pixels is worth (96 dpi = 1.0). The page speaks CSS pixels and
/// the window is sized in physical ones; on a machine at 125% those are not the same number, and a layout sized for
/// one inside a window sized for the other loses its right edge.
pub fn ui_scale(window: &tauri::WebviewWindow) -> f64 {
    let Ok(hwnd) = window.hwnd() else {
        return 1.0;
    };
    // `window.hwnd()` hands back the HWND tauri's own `windows` crate builds; this shell links 0.58, whose newtype
    // is the same raw pointer underneath.
    let dpi = unsafe { GetDpiForWindow(Hwnd58(hwnd.0)) };
    if dpi == 0 {
        1.0
    } else {
        dpi as f64 / 96.0
    }
}

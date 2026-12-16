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

use std::sync::Mutex;
use std::time::Duration;

use tauri::{Manager, PhysicalPosition};
use windows::Win32::Foundation::POINT;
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

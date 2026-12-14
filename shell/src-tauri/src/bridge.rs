//! The little door the windows' own pages knock on, and the one fact they share.
//!
//! `side.html` and `goo.html` are pages, and on the Mac they talk to the app through `window.webkit.messageHandlers.goo`.
//! There is no such handler here, and a page can't move a window by itself: these two commands are the whole bridge, and
//! they are app commands, so no capability file is needed for them.
//!
//! `drag_start` — a press held on a window's own body (the panel's header, the goo): the system moves the window with the
//! pointer from here, and nothing in Rust has to follow it frame by frame.
//! `open_panel` — a double click on the goo: the panel comes up.
//!
//! `stuck_window` is the one thing the two halves both need: which window the body is holding on to. The goo puts it
//! there when it is dropped on a window and clears it on the desktop; the hands resolve a request that names no window
//! to it, the way `Operate.swift` falls back to `target`.

use std::sync::Mutex;

use tauri::Manager;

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

#[tauri::command]
pub fn drag_start(window: tauri::WebviewWindow) -> Result<(), String> {
    window.start_dragging().map_err(|error| error.to_string())
}

#[tauri::command]
pub fn open_panel(app: tauri::AppHandle) {
    if let Some(panel) = app.get_webview_window("panel") {
        let _ = panel.show();
        let _ = panel.unminimize();
        let _ = panel.set_focus();
    }
}

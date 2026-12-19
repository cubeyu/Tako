//! Tako on Windows, in a window of its own.
//!
//! The brain is the same Python the Mac app runs: this shell starts
//! `brain\Tako.exe` beside itself, waits for the line that says where the panel
//! listens, and points its window at it. The panel hides instead of quitting;
//! only the tray "退出" stops the brain and ends the process.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

use tauri::menu::{CheckMenuItem, CheckMenuItemBuilder, MenuBuilder, MenuItem, MenuItemBuilder, PredefinedMenuItem};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::webview::PageLoadEvent;
use tauri::{AppHandle, Manager, RunEvent, Url};

mod agent;
mod bridge;
mod goo;
mod hands;
mod recorder;
mod timeline;

// The recorder's own files still speak of `crate::capture`, `crate::api` and the
// rest, the way they did while this directory sat outside the crate and was not
// compiled at all. `mod recorder;` is live now — the tray reads its state and the
// timeline posts through it — so those names are re-exported here once, at the
// root where `crate::` resolves, instead of rewriting every `use` inside it.
#[allow(unused_imports)]
pub(crate) use crate::recorder::{
    api, capture, device, event, phash, policy, runner, store, text,
};

static BRAIN: Mutex<Option<Child>> = Mutex::new(None);

/// Tray item handles, kept so the labels and the check can be redrawn from the brain's state.
static TRAY_AMBIENT: Mutex<Option<CheckMenuItem<tauri::Wry>>> = Mutex::new(None);
static TRAY_RECORD: Mutex<Option<MenuItem<tauri::Wry>>> = Mutex::new(None);

/// The shim the Mac page expects: `window.webkit.messageHandlers.goo`.
///
/// `side.html` posts `{ moveStart: true }` on a header press; that message is
/// handed to the `drag_start` app command, which lets the system move the window
/// with the pointer. The other messages (open / wanted / dragging / region /
/// pop / act / goo / service) are ignored for now — the bridge can wire them
/// later without touching this page.
const PANEL_SHIM: &str = r##"
(function () {
  if (window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.goo) { return; }
  function invoke(cmd) {
    try {
      if (window.__TAURI_INTERNALS__ && window.__TAURI_INTERNALS__.invoke) {
        window.__TAURI_INTERNALS__.invoke(cmd);
      }
    } catch (e) { /* no bridge yet */ }
  }
  function invokeWith(cmd, args) {
    try {
      if (window.__TAURI_INTERNALS__ && window.__TAURI_INTERNALS__.invoke) {
        window.__TAURI_INTERNALS__.invoke(cmd, args);
      }
    } catch (e) { /* no bridge yet */ }
  }
  function postMessage(msg) {
    try {
      if (msg && msg.moveStart) { invoke("drag_start"); }
      // Folding the panel away is not only a CSS class: the window has to go with it. A transparent
      // window left standing there is exactly what keeps swallowing clicks meant for what's behind it.
      if (msg && msg.open === false) { invoke("fold_panel"); }
      // The page knows how wide its card is and says so in its own pixels; the window follows it, so the
      // card's right edge is never cut off by a window that stayed the width it was born.
      if (msg && typeof msg.wanted === "number") { invokeWith("panel_width", { width: Math.round(msg.wanted) }); }
      // The page re-measures itself on every layout and says how wide its card came out (`{cardWidth}`). This message
      // is the one the Mac side actually sizes the window from, and on Windows it used to be dropped: the window
      // stayed the width it was born with while the card drew itself to a width of its own, so the card either lost
      // its right edge or sat in a strip of empty paper.
      if (msg && typeof msg.cardWidth === "number") { invokeWith("panel_width", { width: Math.round(msg.cardWidth) }); }
    } catch (e) { /* no bridge yet */ }
  }
  window.webkit = window.webkit || {};
  window.webkit.messageHandlers = window.webkit.messageHandlers || {};
  window.webkit.messageHandlers.goo = { postMessage: postMessage };
  // The fold button in the header has no press handler of its own, so give it one: fold the page, then
  // fold the window. Capture phase, so it runs before anything in the page can stop it.
  document.addEventListener("click", function (e) {
    try {
      if (e.target && e.target.closest && e.target.closest("#fold")) {
        if (window.setOpen) { window.setOpen(false); }
        invoke("fold_panel");
      }
    } catch (err) { /* no bridge yet */ }
  }, true);
})();
"##;

/// The brain says where it listens; nothing else in its output is a URL.
fn url_in(line: &str) -> Option<&str> {
    let at = line.find("http://127.0.0.1:")?;
    let rest = &line[at..];
    let end = rest.find(char::is_whitespace).unwrap_or(rest.len());
    Some(&rest[..end])
}

/// `http://127.0.0.1:<port>/?t=<token>` splits into the two things every window route wants.
fn split_url(url: &Url) -> Option<(String, String)> {
    let base = format!("{}://{}:{}", url.scheme(), url.host_str()?, url.port_or_known_default()?);
    let token = url.query_pairs().find(|(key, _)| key == "t")?.1.to_string();
    Some((base, token))
}

fn stop_brain() {
    if let Ok(mut slot) = BRAIN.lock() {
        if let Some(mut child) = slot.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

/// Bring the panel forward and put it in the floating, open shape the Mac page
/// starts from. Called from the tray click, the tray menu, and the bridge's
/// `open_panel` command.
fn show_panel(app: &AppHandle) {
    if let Some(panel) = app.get_webview_window("panel") {
        let _ = panel.unminimize();
        let _ = panel.show();
        let _ = panel.set_focus();
        let _ = panel.eval("setFloating(true); setOpen(true);");
    }
}

/// Re-read the tray labels and the goo state from the cached brain reply. The brain's reply is
/// the only source: the shell keeps no second copy of paused/enabled.
fn sync_tray(app: &AppHandle) {
    let Some(state) = timeline::state() else { return };
    let recording = state.enabled && !state.paused;
    if let Ok(slot) = TRAY_AMBIENT.lock() {
        if let Some(item) = slot.as_ref() {
            let _ = item.set_checked(state.enabled);
            let _ = item.set_text(if state.enabled { "屏幕智能捕捉：运行中" } else { "屏幕智能捕捉：已关闭" });
        }
    }
    if let Ok(slot) = TRAY_RECORD.lock() {
        if let Some(item) = slot.as_ref() {
            let _ = item.set_text(if recording { "屏幕记录：停止" } else { "屏幕记录：开始" });
        }
    }
    if let Some(goo) = app.get_webview_window("goo") {
        if let Some(state_name) = timeline::goo_state() {
            let _ = goo.eval(format!("window.tako && window.tako.set({state_name:?})"));
        }
    }
}

/// Dress the goo window: `WS_EX_NOACTIVATE` so a poke never yanks the keyboard
/// away from what the person is doing, and `WS_EX_LAYERED` so the per-pixel
/// alpha the page draws is what the desktop composites.
///
/// The layered bit is not cosmetic. Observed on a real machine: the goo window
/// existed, `IsWindowVisible` was true, DWM did not cloak it, and `PrintWindow`
/// found the body drawn in dark pixels — but the desktop showed only whatever
/// was behind it, and `SetLayeredWindowAttributes` failed. A WebView2 whose
/// page background is transparent paints into a window with no redirection
/// surface of its own; without `WS_EX_LAYERED` there is nothing for DWM to
/// composite and the window reads as empty. With the bit set and the window's
/// own alpha at 255, the page's alpha channel decides what shows.
///
/// A changed ex-style only reaches the compositor after `SWP_FRAMECHANGED`;
/// without it the window keeps being composited the old way.
#[cfg(target_os = "windows")]
fn no_activate(window: &tauri::WebviewWindow) {
    use windows::Win32::Foundation::HWND as Hwnd58;
    use windows::Win32::UI::WindowsAndMessaging::{
        GetWindowLongPtrW, GWL_EXSTYLE, SWP_FRAMECHANGED, SWP_NOACTIVATE, SWP_NOMOVE,
        SWP_NOSIZE, SWP_NOZORDER, SetWindowLongPtrW, SetWindowPos,
        WS_EX_LAYERED, WS_EX_NOACTIVATE,
    };

    if let Ok(hwnd) = window.hwnd() {
        // `window.hwnd()` hands back the windows 0.62 HWND Tauri builds with;
        // both newtypes are a transparent wrapper over `*mut c_void`, so bridge
        // the raw pointer into the 0.58 wrapper this shell links against.
        let hwnd = Hwnd58(hwnd.0);
        unsafe {
            let ex = GetWindowLongPtrW(hwnd, GWL_EXSTYLE) as u32;
            let _ = SetWindowLongPtrW(
                hwnd,
                GWL_EXSTYLE,
                (ex | WS_EX_NOACTIVATE.0 | WS_EX_LAYERED.0) as isize,
            );
            // No `SetLayeredWindowAttributes` here on purpose. Calling it switches the window to one
            // global alpha for the whole surface, which throws away the per-pixel alpha the WebView2
            // writes — that is why the body painted into `PrintWindow` came back on solid black and the
            // desktop read the whole 180x180 as a slab. `WS_EX_LAYERED` alone is what DWM needs.
            let _ = SetWindowPos(
                hwnd,
                Hwnd58::default(),
                0,
                0,
                0,
                0,
                SWP_FRAMECHANGED | SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE,
            );
        }
    }
}

fn main() {
    tauri::Builder::default()
        .invoke_handler(tauri::generate_handler![
            bridge::drag_start,
            bridge::open_panel,
            bridge::fold_panel,
            bridge::panel_width,
            agent::freefall_ask,
            agent::freefall_ready
        ])
        .on_page_load(|webview, payload| {
            if webview.label() != "panel" {
                return;
            }
            match payload.event() {
                // ContentLoading: the document is parsed, its own scripts have not
                // run yet, so install the `messageHandlers.goo` shim first.
                PageLoadEvent::Started => {
                    let _ = webview.eval(PANEL_SHIM);
                }
                // NavigationCompleted: the page is up, drop it into the floating panel.
                PageLoadEvent::Finished => {
                    let _ = webview.eval("setFloating(true); setOpen(true);");
                }
            }
        })
        .on_menu_event(|app, event| match event.id().as_ref() {
            "ambient" => {
                let enabled = timeline::state().map(|s| s.enabled).unwrap_or(false);
                timeline::set_enabled(!enabled);
                sync_tray(app);
            }
            "record" => {
                let paused = timeline::state().map(|s| s.paused || !s.enabled).unwrap_or(true);
                timeline::set_paused(!paused);
                sync_tray(app);
            }
            "show-panel" => show_panel(app),
            "quit" => {
                agent::stop();
                stop_brain();
                app.exit(0);
            }
            _ => {}
        })
        .on_window_event(|window, event| {
            // The panel close button hides the window instead of quitting: the brain
            // keeps running, the tray brings it back. The goo window keeps its own
            // behavior and is left alone here.
            if let tauri::WindowEvent::CloseRequested { api, .. } = event {
                if window.label() == "panel" {
                    api.prevent_close();
                    let _ = window.hide();
                }
            }
        })
        .setup(|app| {
            let handle = app.handle().clone();
            goo::start(handle.clone());

            // The goo does not grab focus when tapped; the panel does, because
            // its input box has to take the keyboard.
            #[cfg(target_os = "windows")]
            {
                if let Some(goo) = app.get_webview_window("goo") {
                    no_activate(&goo);
                }
            }

            // Tray: the ambient switch, the record pause/resume, then the panel and quit.
            // The left click shows the panel; the right click opens this menu.
            let ambient = CheckMenuItemBuilder::with_id("ambient", "屏幕智能捕捉：已关闭").build(app)?;
            let record = MenuItemBuilder::with_id("record", "屏幕记录：开始").build(app)?;
            // Not `show_panel`: that name is the function this tray item calls.
            let panel_item = MenuItemBuilder::with_id("show-panel", "显示面板").build(app)?;
            let quit = MenuItemBuilder::with_id("quit", "退出").build(app)?;
            if let Ok(mut slot) = TRAY_AMBIENT.lock() {
                *slot = Some(ambient.clone());
            }
            if let Ok(mut slot) = TRAY_RECORD.lock() {
                *slot = Some(record.clone());
            }
            let menu = MenuBuilder::new(app)
                .items(&[&ambient, &record, &PredefinedMenuItem::separator(app)?, &panel_item, &quit])
                .build()?;

            let mut tray = TrayIconBuilder::with_id("tako-tray")
                .menu(&menu)
                .show_menu_on_left_click(false)
                .tooltip("Tako-win");
            if let Some(icon) = app.default_window_icon() {
                tray = tray.icon(icon.clone());
            }
            tray.on_tray_icon_event(|tray, event| {
                if let TrayIconEvent::Click {
                    button: MouseButton::Left,
                    button_state: MouseButtonState::Up,
                    ..
                } = event
                {
                    show_panel(tray.app_handle());
                }
            })
            .build(app)?;

            let brain = std::env::current_exe()
                .ok()
                .and_then(|exe| exe.parent().map(|dir| dir.join("brain").join("Tako.exe")));
            let brain = match brain {
                Some(path) if path.is_file() => path,
                _ => return Ok(()), // the page says what is missing
            };

            let mut cmd = Command::new(&brain);
            cmd.args(["--port", "0", "--no-browser"])
                // Empty string, not "1": falsy on the Python side, so the hands come
                // alive. "1" would short-circuit to noHands.
                .env("TAKO_NO_HANDS", "")
                .stdout(Stdio::piped())
                .stderr(Stdio::piped());

            #[cfg(target_os = "windows")]
            {
                use std::os::windows::process::CommandExt;
                // No console black box for the brain child process.
                cmd.creation_flags(windows::Win32::System::Threading::CREATE_NO_WINDOW.0);
            }

            let mut child = cmd.spawn()?;
            let stdout = child.stdout.take();
            let stderr = child.stderr.take();
            if let Ok(mut slot) = BRAIN.lock() {
                *slot = Some(child);
            }

            // The brain's own errors (argparse rejection, traceback) go to stderr; pipe it
            // through and echo one line per message instead of throwing it away, so a brain
            // that dies on the way up leaves a reason instead of the panel hanging on
            // "正在启动 Tako…" with no way to tell why.
            if let Some(stderr) = stderr {
                std::thread::spawn(move || {
                    for line in BufReader::new(stderr).lines().map_while(Result::ok) {
                        eprintln!("Tako brain: {line}");
                    }
                });
            }

            if let (Some(stdout), Some(window)) = (stdout, app.get_webview_window("panel")) {
                std::thread::spawn(move || {
                    let mut got_url = false;
                    for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                        if let Some(url) = url_in(&line).and_then(|url| Url::parse(url).ok()) {
                            got_url = true;
                            let _ = window.navigate(url.clone());
                            if let Some((base, token)) = split_url(&url) {
                                goo::connected(base.clone(), token.clone());
                                timeline::connected(base.clone(), token.clone());
                                hands::serve(handle.clone(), base, token);
                                timeline::refresh();
                                sync_tray(&handle);
                            }
                            break;
                        }
                    }
                    // Stdout hit EOF without ever giving a URL: the child started and then
                    // died before it could listen. Say so aloud with whatever exit status we
                    // can read, instead of leaving the panel stuck on the loading state.
                    if !got_url {
                        let status = BRAIN
                            .lock()
                            .ok()
                            .and_then(|mut slot| slot.as_mut().and_then(|c| c.try_wait().ok()));
                        eprintln!("Tako brain exited before it gave a URL: status={status:?}");
                    }
                });
            }

            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("tako shell")
        .run(|_app, event| {
            if let RunEvent::Exit = event {
                agent::stop();
                stop_brain();
            }
        });
}

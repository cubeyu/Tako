//! freefall: the second executor, in a process of its own. Contract: `docs/FREEFALL.md`.
//!
//! The rules this module is built on:
//! - Nothing under `freefall/` is written. The folder ships as upstream's package laid it out.
//! - No `freefall\bin\freefall-windows.exe` → no session. Silently: the rest of Tako does not
//!   notice (`docs/FREEFALL.md` §13.2).
//! - The only mode asked for is `--mode background --private APP`. `drive` needs a consent flow
//!   the headless client does not have; a request that names no app cannot be honoured at all.
//! - While a session runs, `hands.rs` stands down (`busy()`): two input engines on one desktop
//!   fight over focus, and freefall is the one the person just asked for.
//! - The goo and the panel leave the capture for the length of the session
//!   (`SetWindowDisplayAffinity(± WDA_EXCLUDEFROMCAPTURE)`), and nothing here touches their
//!   extended style — `WS_EX_NOACTIVATE` and the rest of `0x080C0138` stay as `no_activate` set them.
//!
//! What the process boundary actually shows (freefall 0.2.0, `clients/core/src/runner.rs`):
//!
//! ```text
//! stdout  session <id> with <brain>          the session is up
//!         <cmd_id> ok=<true|false> <error>   one per command the brain sent
//!         say: <text>                        every thing the brain said, printed at the end
//!         stopped: Esc pressed twice         the person stopped it
//!         released: <keys>                   held keys let go
//! stderr  the disclosure line, then `error: <why>` on failure
//! exit    0 done (or a bare connection check), 1 the task failed, 2 bad arguments
//! ```
//!
//! `computer.label.updated` never crosses that boundary: `Client` collects labels in
//! `labels` and prints none of them, so Listening / Thinking / Paused cannot be read from a
//! child process. The octopus therefore follows what *is* printed, and every state it is given
//! is one the page already has (`goo-2-body.js` `STATES`; `setState` silently ignores a name it
//! does not know, so a made-up name would simply do nothing).
//!
//! The brain: §6 of the doc says the client starts one itself when nothing listens. The v0.2.0
//! source has no such code on the Windows side (`clients/windows/src` has no `brain.rs`; the
//! launcher lives in the macOS app, `app/Sources/FreefallCore/BrainLaunch.swift`). So this
//! module starts the brain the way the package's own `freefall-brain.cmd` does — but only when
//! nothing is listening on 8765 already, and it dies with the session (its stdin closes). A
//! resident brain is a later decision, not this one.

use std::io::{BufRead, BufReader};
use std::net::{SocketAddr, TcpStream};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::Duration;

use tauri::{AppHandle, Manager};
use windows::Win32::Foundation::HWND;
use windows::Win32::UI::WindowsAndMessaging::{
    SetWindowDisplayAffinity, WDA_EXCLUDEFROMCAPTURE, WDA_NONE,
};

/// The client, beside the shell, exactly where the package puts it.
const CLIENT: [&str; 3] = ["freefall", "bin", "freefall-windows.exe"];
/// Upstream's own launcher, one level above `bin`. Used only when no brain answers.
const LAUNCHER: [&str; 2] = ["freefall", "freefall-brain.cmd"];
/// The port the client's default brain URL points at (`DEFAULT_BRAIN_URL`).
const BRAIN_PORT: u16 = 8765;
/// How long the brain gets to start listening before the request is refused.
const BRAIN_WAIT: Duration = Duration::from_secs(8);

/// A session is running: `hands.rs` reads this and stands down.
static SESSION: AtomicBool = AtomicBool::new(false);
/// The client, so a second request is refused rather than racing, and so quitting Tako can take
/// it down instead of leaving it acting on the desktop with nothing above it.
static CLIENT_CHILD: std::sync::Mutex<Option<Child>> = std::sync::Mutex::new(None);

pub fn busy() -> bool {
    SESSION.load(Ordering::SeqCst)
}

fn mark(running: bool) {
    SESSION.store(running, Ordering::SeqCst);
}

/// The client this build carries, if any. `None` is a normal state: the folder can be absent.
pub fn client() -> Option<PathBuf> {
    client_in(std::env::current_exe().ok()?.parent()?)
}

fn client_in(dir: &Path) -> Option<PathBuf> {
    let path = dir.join(Path::new(CLIENT[0]).join(CLIENT[1]).join(CLIENT[2]));
    path.is_file().then_some(path)
}

fn launcher_for(client: &Path) -> Option<PathBuf> {
    // `<root>\freefall\bin\<exe>` → `<root>\freefall\freefall-brain.cmd`
    let dir = client.parent()?.parent()?;
    let path = dir.join(LAUNCHER[1]);
    path.is_file().then_some(path)
}

/// The arguments for one request: always `background`, always with the app it may touch, never
/// anything else. Split out so a test can hold it to that.
fn args_for(text: &str, private: &str) -> Vec<String> {
    vec![
        "--mode".into(),
        "background".into(),
        "--private".into(),
        private.into(),
        "--text".into(),
        text.into(),
    ]
}

/// One printed line → the octopus state it means. `None` when the line changes nothing.
fn state_of_line(line: &str) -> Option<&'static str> {
    let line = line.trim();
    if line.is_empty() {
        return None;
    }
    if line.starts_with("session ") {
        return Some("thinking");
    }
    if line.starts_with("say: ") {
        return Some("speaking");
    }
    if line.starts_with("stopped: ") {
        return Some("idle");
    }
    if line.starts_with("released: ") {
        return None;
    }
    if line.starts_with("error: ") {
        return Some("oops");
    }
    // `<cmd_id> ok=<bool> [error]` — the client's own result line.
    let mut parts = line.split_whitespace();
    let id = parts.next()?;
    let ok = parts.next()?;
    if !id.is_empty() && ok.starts_with("ok=") {
        return Some("working");
    }
    None
}

/// Exit code → the state the octopus is left in.
fn state_of_exit(code: i32) -> &'static str {
    if code == 0 {
        "idle"
    } else {
        "oops"
    }
}

fn port_open(port: u16) -> bool {
    let addr = SocketAddr::from(([127, 0, 0, 1], port));
    TcpStream::connect_timeout(&addr, Duration::from_millis(200)).is_ok()
}

fn hidden(cmd: &mut Command) -> &mut Command {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    cmd.creation_flags(CREATE_NO_WINDOW)
}

/// The one window freefall may act on: the app whose window the body is holding. `--private`
/// matches the executable's stem, case-insensitively, `.exe` optional (`winlist::exe_matches`).
fn held_app() -> Option<String> {
    let hwnd = HWND(crate::bridge::stuck_window()? as *mut core::ffi::c_void);
    let (app, _, _) = crate::goo::window_info(hwnd);
    (!app.is_empty()).then_some(app)
}

fn set_state(app: &AppHandle, state: &str) {
    if let Some(goo) = app.get_webview_window("goo") {
        let _ = goo.eval(format!("window.tako && window.tako.set({state:?})"));
    }
}

/// Read one of the client's pipes to its end, repainting the octopus as it goes. A line that
/// arrives after the session ended is dropped: the body must not wake up for a stale `say`.
fn follow<R: std::io::Read + Send + 'static>(app: AppHandle, pipe: R) {
    std::thread::spawn(move || {
        for line in BufReader::new(pipe).lines().map_while(Result::ok) {
            if !busy() {
                break;
            }
            if let Some(state) = state_of_line(&line) {
                set_state(&app, state);
            }
        }
    });
}

/// Take the goo and the panel out of what a screen recorder or a capture API can see, for the
/// length of the session. Best effort: a failure here changes what gets captured, nothing else,
/// and the window's extended style is never rewritten (the value `no_activate` left stays).
fn capture_exclusion(app: &AppHandle, on: bool) {
    let affinity = if on {
        WDA_EXCLUDEFROMCAPTURE
    } else {
        WDA_NONE
    };
    for label in ["goo", "panel"] {
        let Some(window) = app.get_webview_window(label) else {
            continue;
        };
        let Ok(hwnd) = window.hwnd() else { continue };
        unsafe {
            let _ = SetWindowDisplayAffinity(HWND(hwnd.0 as *mut core::ffi::c_void), affinity);
        }
    }
}

/// Hand one sentence to freefall, acting on the window the body is holding.
#[tauri::command]
pub fn freefall_ask(app: AppHandle, text: String) -> Result<String, String> {
    start(&app, &text)
}

/// Whether this build carries a client at all, so a page can stay quiet instead of offering a
/// button that always refuses.
#[tauri::command]
pub fn freefall_ready() -> bool {
    client().is_some()
}

pub fn start(app: &AppHandle, text: &str) -> Result<String, String> {
    let text = text.trim();
    if text.is_empty() {
        return Err("freefall 需要一句话：没有文字就没有任务".into());
    }
    let Some(client) = client() else {
        return Err("这个包里没有 freefall（freefall\\bin\\freefall-windows.exe）".into());
    };
    let Some(app_name) = held_app() else {
        return Err("章鱼还没抓住窗口：freefall 只在一个窗口上干活".into());
    };
    if SESSION.swap(true, Ordering::SeqCst) {
        return Err("freefall 已经在干活了".into());
    }
    match launch(app, &client, &app_name, text) {
        Ok(()) => Ok(format!("freefall 接管了 {app_name}")),
        Err(e) => {
            mark(false);
            capture_exclusion(app, false);
            Err(e)
        }
    }
}

fn launch(app: &AppHandle, client: &Path, app_name: &str, text: &str) -> Result<(), String> {
    let brain = ensure_brain(client)?;

    capture_exclusion(app, true);
    set_state(app, "thinking");

    let mut cmd = Command::new(client);
    cmd.args(args_for(text, app_name))
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    hidden(&mut cmd);
    let mut child = match cmd.spawn() {
        Ok(child) => child,
        Err(e) => {
            if let Some(mut brain) = brain {
                let _ = brain.kill();
            }
            return Err(format!("freefall 起不来：{e}"));
        }
    };

    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    if let Ok(mut slot) = CLIENT_CHILD.lock() {
        *slot = Some(child);
    } else {
        return Err("freefall 的句柄拿不到".into());
    }

    if let Some(out) = stdout {
        follow(app.clone(), out);
    }
    if let Some(err) = stderr {
        follow(app.clone(), err);
    }

    let app = app.clone();
    std::thread::spawn(move || {
        let mut brain = brain;
        let code = loop {
            let waited = CLIENT_CHILD
                .lock()
                .ok()
                .and_then(|mut slot| slot.as_mut().and_then(|c| c.try_wait().ok()));
            match waited {
                Some(Some(status)) => {
                    if let Ok(mut slot) = CLIENT_CHILD.lock() {
                        *slot = None;
                    }
                    break status.code().unwrap_or(-1);
                }
                Some(None) => std::thread::sleep(Duration::from_millis(100)),
                None => break -1,
            }
        };
        if let Some(mut brain) = brain.take() {
            let _ = brain.kill();
            let _ = brain.wait();
        }
        mark(false);
        capture_exclusion(&app, false);
        set_state(&app, state_of_exit(code));
        if code != 0 {
            // `oops` is a moment, not a resting face: the body goes back to idle by itself.
            std::thread::sleep(Duration::from_millis(2500));
            if !busy() {
                set_state(&app, "idle");
            }
        }
    });
    Ok(())
}

/// A brain on 8765, started by the package's own launcher when nothing answers there. The child
/// is returned so the caller can end it with the session (its stdin closing is what stops it).
fn ensure_brain(client: &Path) -> Result<Option<Child>, String> {
    if port_open(BRAIN_PORT) {
        return Ok(None);
    }
    let Some(launcher) = launcher_for(client) else {
        return Err(format!(
            "127.0.0.1:{BRAIN_PORT} 上没有 brain，包里也没有 freefall\\freefall-brain.cmd"
        ));
    };
    let mut cmd = Command::new("cmd");
    cmd.arg("/c")
        .arg(&launcher)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null());
    hidden(&mut cmd);
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("freefall brain 起不来：{e}"))?;
    let deadline = std::time::Instant::now() + BRAIN_WAIT;
    while std::time::Instant::now() < deadline {
        if port_open(BRAIN_PORT) {
            return Ok(Some(child));
        }
        std::thread::sleep(Duration::from_millis(100));
    }
    let _ = child.kill();
    Err(format!("freefall brain 在 {BRAIN_WAIT:?} 内没有监听 {BRAIN_PORT}"))
}

/// Take a running session down with the app: a client left behind would keep acting on the
/// desktop with nothing above it.
pub fn stop() {
    if let Ok(mut slot) = CLIENT_CHILD.lock() {
        if let Some(mut child) = slot.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
    mark(false);
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn every_printed_line_maps_to_a_state_the_page_has() {
        // The words the client actually prints (runner.rs, run_with_output).
        let cases = [
            ("session s_01HQ with freefall-windows/0.1", Some("thinking")),
            ("c1 ok=true", Some("working")),
            ("c2 ok=false target window is gone", Some("working")),
            ("say: 我把计算器打开了", Some("speaking")),
            ("stopped: Esc pressed twice", Some("idle")),
            ("released: ctrl+shift", None),
            ("error: brain unreachable", Some("oops")),
            ("note: nothing here", None),
            ("", None),
        ];
        for (line, want) in cases {
            assert_eq!(state_of_line(line), want, "line {line:?}");
        }
    }

    #[test]
    fn mapped_states_are_page_states() {
        // `setState` ignores a name it does not know, so a typo would be silent: hold the set.
        let known = [
            "idle", "glance", "nibble", "grabbed", "landing", "thinking", "speaking", "working",
            "happy", "oops", "sleeping", "dizzy", "puddle", "guilty", "recording",
            "recordingPaused",
        ];
        for state in ["thinking", "speaking", "working", "oops", "idle", state_of_exit(0), state_of_exit(1)] {
            assert!(known.contains(&state), "{state} is not a page state");
        }
    }

    #[test]
    fn exit_code_decides_the_resting_face() {
        assert_eq!(state_of_exit(0), "idle");
        assert_eq!(state_of_exit(1), "oops");
        assert_eq!(state_of_exit(2), "oops");
        assert_eq!(state_of_exit(-1), "oops");
    }

    #[test]
    fn the_request_is_background_on_one_named_app_and_nothing_else() {
        let args = args_for("把计算器打开", "calculator");
        assert_eq!(
            args,
            [
                "--mode", "background", "--private", "calculator", "--text", "把计算器打开"
            ]
        );
        assert!(!args.iter().any(|a| a == "drive"), "drive is refused upstream, never asked for");
        let private = args.iter().position(|a| a == "--private").expect("--private");
        assert!(args.get(private + 1).is_some_and(|a| !a.is_empty()));
    }

    #[test]
    fn no_client_means_no_session() {
        let dir = std::env::temp_dir().join(format!("tako-agent-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        assert_eq!(client_in(&dir), None, "a bare folder carries no freefall");
        let exe = dir.join(Path::new(CLIENT[0]).join(CLIENT[1]).join(CLIENT[2]));
        std::fs::create_dir_all(exe.parent().unwrap()).unwrap();
        std::fs::write(&exe, b"stub").unwrap();
        assert_eq!(client_in(&dir), Some(exe.clone()));
        assert_eq!(launcher_for(&exe), None, "no launcher, no brain, no session");
        let launcher = dir.join(LAUNCHER[0]).join(LAUNCHER[1]);
        std::fs::write(&launcher, b"stub").unwrap();
        assert_eq!(launcher_for(&exe), Some(launcher));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn the_flag_is_what_hands_reads() {
        assert!(!busy());
        mark(true);
        assert!(busy(), "a running session is what hands.rs stands down for");
        mark(false);
        assert!(!busy());
    }
}

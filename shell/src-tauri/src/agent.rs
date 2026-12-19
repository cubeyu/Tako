//! freefall: the second executor, in a process of its own. Contract: `docs/FREEFALL.md`.
//!
//! The rules this module is built on:
//! - Nothing under `freefall/` is written. The folder ships as upstream's package laid it out.
//! - No `freefall\bin\freefall-windows.exe` → no session. Silently: the rest of Tako does not
//!   notice (`docs/FREEFALL.md` §13.2).
//! - The only mode asked for is `--mode background --private APP`. `drive` needs a consent flow
//!   the headless client does not have; a request that names no app cannot be honoured at all.
//! - `--yes`, always: our stdin is null, so a run that still had to ask "may I send your screen
//!   to the model you configured" would read end-of-input and refuse. `--yes` is the answer the
//!   person gave by pressing the button that started this, and it is remembered per recipient
//!   set in `~\.freefall\client-consent.json`.
//! - While a session runs, `hands.rs` stands down (`busy()`): two input engines on one desktop
//!   fight over focus, and freefall is the one the person just asked for.
//! - The goo and the panel leave the capture for the length of the session
//!   (`SetWindowDisplayAffinity(± WDA_EXCLUDEFROMCAPTURE)`), and nothing here touches their
//!   extended style — `WS_EX_NOACTIVATE` and the rest of `0x080C0138` stay as `no_activate` set them.
//!
//! ## What the process boundary shows (freefall 0.3.0, `clients/core/src/runner.rs`)
//!
//! ```text
//! stdout  session <id> with <brain>                  the session is up
//!         brain verified: …                          this run's own brain proved the token
//!         brain not verified: … at <url>             someone else's brain; no token to check
//!         connected, no screen sent (no --text …)    a bare connection check
//!         first capture sent no frame                the first look was refused
//!         <cmd_id> ok=<true|false> <error>           one per command the brain sent
//!         say: <text>                                what the brain said
//!         stopped: Esc pressed twice                 the person stopped it
//!         released: <keys>                           held keys let go
//! stderr  the disclosure line, brain notes, then `error: <why>` on failure
//! exit    0 done (or a bare connection check), 1 the task failed, 2 bad arguments,
//!         3 another Freefall's brain refused the run (`ANOTHER_FREEFALL_EXIT`)
//! ```
//!
//! `computer.label.updated` never crosses that boundary: `Client` collects labels and prints
//! none of them, so Listening / Thinking / Paused cannot be read from a child process. The
//! octopus therefore follows what *is* printed, and every state it is given is one the page
//! already has (`goo-2-body.js` `STATES`; `setState` silently ignores a name it does not know,
//! so a made-up name would simply do nothing).
//!
//! ## The brain is not our business any more
//!
//! 0.2.0 had no Windows-side brain launcher at all, so this module used to spawn
//! `freefall-brain.cmd` itself and probe 8765. 0.3.0 ships `clients/windows/src/brain.rs`:
//! `ensure()` starts the bundled `brain\python\python.exe` (sibling of `bin`, §2) with a fresh
//! owner token when nothing listens, moves to the next free port when a non-Freefall program
//! holds 8765, and stops the brain when the client exits. Doing any of that here would race it
//! and, worse, hand the brain a token it never gave out — so this module only starts the
//! client and reads its pipes.

use std::io::{BufRead, BufReader};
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

/// A session is running: `hands.rs` reads this and stands down.
static SESSION: AtomicBool = AtomicBool::new(false);
/// The client, so a second request is refused rather than racing, and so quitting Tako can take
/// it down instead of leaving it acting on the desktop with nothing above it.
static CLIENT_CHILD: std::sync::Mutex<Option<Child>> = std::sync::Mutex::new(None);
/// Why the last session ended, in words a person can act on. `None` means it ended clean, or
/// nothing has run yet. The page may show it; nothing else depends on it.
static LAST_NOTE: std::sync::Mutex<Option<&'static str>> = std::sync::Mutex::new(None);

/// The sentence that explains the last session's ending, if it needs one.
pub fn last_note() -> Option<&'static str> {
    LAST_NOTE.lock().ok().and_then(|n| *n)
}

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

/// The arguments for one request: always `background`, always with the app it may touch, always
/// `--yes`, and nothing else. Split out so a test can hold it to that.
///
/// `--max-width` is deliberately absent: 0.3.0 only parses it in the Linux client
/// (`clients/linux/src/lib.rs::take_max_width`). Handing it to the Windows binary exits 2.
fn args_for(text: &str, private: &str) -> Vec<String> {
    vec![
        "--mode".into(),
        "background".into(),
        "--private".into(),
        private.into(),
        "--yes".into(),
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
    // The session line comes before anything is looked at.
    if line.starts_with("session ") {
        return Some("thinking");
    }
    // Bookkeeping about which brain answers: no face of its own.
    if line.starts_with("brain verified: ") || line.starts_with("brain not verified: ") {
        return Some("thinking");
    }
    if line.starts_with("connected, no screen sent") {
        return Some("idle");
    }
    // The first look was refused (Private-mode plan or a guard): there is nothing to work on.
    if line.starts_with("first capture sent no frame") {
        return Some("oops");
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

/// The one exit code that needs words of its own: 3 is not "freefall broke", it is "another
/// Freefall already holds the brain". Upstream's own text is in `session.rs::ANOTHER_FREEFALL`.
fn exit_note(code: i32) -> Option<&'static str> {
    match code {
        3 => Some(
            "另一个 Freefall 正开着，它的 brain 只认它自己——这一次什么也没发出去。\
             先关掉那个 Freefall（任务栏上的 Freefall brain 窗口）再试。",
        ),
        1 => Some("freefall 没做完这次任务，原因在它自己的输出里。"),
        2 => Some("freefall 拒绝了这个参数组合——这多半是我们的问题，不是你的。"),
        _ => None,
    }
}

fn hidden(cmd: &mut Command) -> &mut Command {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }
    cmd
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
    if let Ok(mut note) = LAST_NOTE.lock() {
        *note = None;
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
    capture_exclusion(app, true);
    set_state(app, "thinking");

    let mut cmd = Command::new(client);
    cmd.args(args_for(text, app_name))
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    hidden(&mut cmd);
    let mut child = cmd
        .spawn()
        .map_err(|e| format!("freefall 起不来：{e}"))?;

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
        mark(false);
        capture_exclusion(&app, false);
        if let Ok(mut note) = LAST_NOTE.lock() {
            *note = exit_note(code);
        }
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

/// Take a running session down with the app: a client left behind would keep acting on the
/// desktop with nothing above it. The brain it started exits with it (`FREEFALL_EXIT_WITH_APP`).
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
        // The words 0.3.0 actually prints (`runner.rs`, `run_with_output`).
        let cases = [
            ("session s_01HQ with freefall-windows/0.3.0", Some("thinking")),
            ("brain verified: it is the brain this launch started", Some("thinking")),
            (
                "brain not verified: this launch did not start the brain at ws://127.0.0.1:8765/v1/session",
                Some("thinking"),
            ),
            (
                "connected, no screen sent (no --text: connection check only)",
                Some("idle"),
            ),
            ("first capture sent no frame", Some("oops")),
            ("c1 ok=true", Some("working")),
            ("c2 ok=false target window is gone", Some("working")),
            ("say: 我把计算器打开了", Some("speaking")),
            ("stopped: Esc pressed twice", Some("idle")),
            ("released: ctrl+shift", None),
            ("error: brain closed the session: bye", Some("oops")),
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
        for code in [1, 2, 3, -1] {
            assert_eq!(state_of_exit(code), "oops", "exit {code}");
        }
        // 3 is not a crash: it is the other-Freefall refusal and it must be told apart.
        assert!(exit_note(3).is_some_and(|n| n.contains("另一个 Freefall")));
        assert!(exit_note(0).is_none());
        assert!(exit_note(1).is_some());
    }

    #[test]
    fn the_request_is_background_on_one_named_app_with_yes_and_nothing_else() {
        let args = args_for("把计算器打开", "calculator");
        assert_eq!(
            args,
            [
                "--mode", "background", "--private", "calculator", "--yes", "--text",
                "把计算器打开"
            ]
        );
        assert!(!args.iter().any(|a| a == "drive"), "drive is refused upstream, never asked for");
        assert!(args.iter().any(|a| a == "--yes"), "no terminal to ask, and stdin is null");
        assert!(
            !args.iter().any(|a| a == "--max-width"),
            "--max-width is Linux-only in 0.3.0; the Windows client exits 2 on it"
        );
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
        assert_eq!(client_in(&dir), Some(exe));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_failed_session_leaves_a_note_behind() {
        assert_eq!(last_note(), None, "nothing has run in this test binary");
        if let Ok(mut note) = LAST_NOTE.lock() {
            *note = exit_note(3);
        }
        assert!(last_note().is_some_and(|n| n.contains("另一个 Freefall")));
        if let Ok(mut note) = LAST_NOTE.lock() {
            *note = None;
        }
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

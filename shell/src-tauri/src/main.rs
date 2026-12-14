//! Tako on Windows, in a window of its own.
//!
//! The brain is the same Python the Mac app runs: this shell starts
//! `brain\Tako.exe` beside itself, waits for the line that says where the panel
//! listens, and points its window at it. It owns nothing else — no prompt, no
//! records, no state. Closing the shell closes the brain with it.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader};
use std::process::{Child, Command, Stdio};
use std::sync::Mutex;

use tauri::{Manager, RunEvent, Url};

static BRAIN: Mutex<Option<Child>> = Mutex::new(None);

/// The brain says where it listens; nothing else in its output is a URL.
fn url_in(line: &str) -> Option<&str> {
    let at = line.find("http://127.0.0.1:")?;
    let rest = &line[at..];
    let end = rest.find(char::is_whitespace).unwrap_or(rest.len());
    Some(&rest[..end])
}

fn stop_brain() {
    if let Ok(mut slot) = BRAIN.lock() {
        if let Some(mut child) = slot.take() {
            let _ = child.kill();
            let _ = child.wait();
        }
    }
}

fn main() {
    tauri::Builder::default()
        .setup(|app| {
            let window = app.get_webview_window("panel");
            let brain = std::env::current_exe()
                .ok()
                .and_then(|exe| exe.parent().map(|dir| dir.join("brain").join("Tako.exe")));

            let brain = match brain {
                Some(path) if path.is_file() => path,
                _ => return Ok(()), // the page says what is missing
            };

            let mut child = Command::new(&brain)
                .args(["--port", "0", "--no-browser"])
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .spawn()?;

            let stdout = child.stdout.take();
            if let Ok(mut slot) = BRAIN.lock() {
                *slot = Some(child);
            }

            if let (Some(stdout), Some(window)) = (stdout, window) {
                std::thread::spawn(move || {
                    for line in BufReader::new(stdout).lines().map_while(Result::ok) {
                        if let Some(url) = url_in(&line).and_then(|url| Url::parse(url).ok()) {
                            let _ = window.navigate(url);
                            break;
                        }
                    }
                });
            }

            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("tako shell")
        .run(|_app, event| {
            if let RunEvent::Exit = event {
                stop_brain();
            }
        });
}

//! The hands: what this machine does to other windows when the brain asks.
//!
//! The brain already speaks to a native side over HTTP — `GET /native/next`
//! (a 20 second long poll), `POST /native/result`, `POST /native/arrival`,
//! `POST /stuck` — which the Mac app answers in Swift. Nothing in Python has to
//! change for Windows: this module is that answering side.
//!
//! Stub first, so the shell compiles while the commands are written one at a
//! time. `serve` gets the base URL and the token the panel uses.

use tauri::AppHandle;

/// Answer the brain's native side for as long as the app lives.
pub fn serve(_app: AppHandle, _base: String, _token: String) {
    // A worker thread will long-poll /native/next here.
}

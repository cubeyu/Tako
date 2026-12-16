//! The timeline switch in the shell: a thin HTTP client over the brain's `/timeline/*`.
//!
//! The brain is the only source of truth for `enabled` / `paused`. This module caches what the
//! last `GET /timeline/today` (or the refresh after a write) said, so the tray menu and the goo
//! window can redraw without asking twice; it never computes a second state of its own. The
//! indicator mapping lives in `recorder::policy`; this module only relays the goo state name.

use std::sync::Mutex;

use crate::recorder::policy::Indicator;

/// The brain answers here, with this token. `None` before `connected`: nothing to post to.
static BRAIN: Mutex<Option<(String, String)>> = Mutex::new(None);

/// What the brain said this round. `None` until the first successful read.
static STATE: Mutex<Option<State>> = Mutex::new(None);

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) struct State {
    pub enabled: bool,
    pub paused: bool,
}

/// Where the panel and the goo reach the brain, from the stdout URL line — the same call site
/// that hands `goo::connected` its address.
pub fn connected(base: String, token: String) {
    if let Ok(mut slot) = BRAIN.lock() {
        *slot = Some((base, token));
    }
}

/// `GET /timeline/today` body this side cares about; the rest of the reply is ignored.
/// Read through `serde_json::Value` rather than a derive: `serde` is not a direct
/// dependency here, and this crate only needs two booleans out of the reply.
fn today(body: &str) -> Option<State> {
    let value: serde_json::Value = serde_json::from_str(body).ok()?;
    Some(State {
        enabled: value.get("enabled")?.as_bool()?,
        paused: value.get("paused")?.as_bool()?,
    })
}

/// Re-read the state from the brain. The cache updates only from this reply; a failed read
/// leaves the last state standing rather than guessing.
pub fn refresh() -> Option<State> {
    let Some(url) = route("/timeline/today") else {
        return None;
    };
    let body = ureq::get(&url).call().ok()?.into_string().ok()?;
    let state = today(&body)?;
    if let Ok(mut slot) = STATE.lock() {
        *slot = Some(state);
    }
    Some(state)
}

/// `POST /timeline/pause {"paused": bool}`; after the write, refresh so the menu and the goo
/// redraw from the brain's reply, not from the local click.
pub fn set_paused(paused: bool) -> Option<State> {
    post("/timeline/pause", &serde_json::json!({ "paused": paused }))
}

/// `POST /timeline/enable {"enabled": bool, "consent": "explicit"}`; then refresh.
pub fn set_enabled(enabled: bool) -> Option<State> {
    post("/timeline/enable", &serde_json::json!({ "enabled": enabled, "consent": "explicit" }))
}

fn post(path: &str, body: &serde_json::Value) -> Option<State> {
    let Some(url) = route(path) else {
        return None;
    };
    let _ = ureq::post(&url)
        .set("Content-Type", "application/json")
        .send_string(&body.to_string());
    refresh()
}

/// The cached state, if any has been read yet.
pub fn state() -> Option<State> {
    let Ok(guard) = STATE.lock() else { return None };
    *guard
}

/// The goo state name for the cached state, through `Indicator::goo_state()` so the three names
/// match goo.html word for word. `None` before the first read: the UI shows "not recording".
pub fn goo_state() -> Option<&'static str> {
    let state = state()?;
    Some(indicator(state).goo_state())
}

fn indicator(state: State) -> Indicator {
    if !state.enabled {
        Indicator::Off
    } else if state.paused {
        Indicator::Paused
    } else {
        Indicator::Recording
    }
}

fn route(path: &str) -> Option<String> {
    let slot = BRAIN.lock().ok()?;
    let Some((base, token)) = slot.as_ref() else {
        return None;
    };
    Some(format!("{}{}?t={}", base, path, token))
}

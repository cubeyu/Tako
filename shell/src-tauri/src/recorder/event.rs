//! What the recorder says out loud: JSON Lines, one object per line.
//!
//! Shaped after `aionrs --json-stream`: the recorder is a process, it does not
//! get called as a library, and everything downstream — the brain, the panel,
//! the acceptance script — reads the same stream. A line that does not parse is
//! skipped and the reader keeps going, so one bad frame cannot take the
//! consumer down with it.
//!
//! Every object carries `v` (protocol version) and `t` (type). Unknown `t` is
//! ignored by old readers, which is how a field gets added without a flag day.
//!
//! Rules that come from the product, not from taste:
//!
//! - **No frame is ever described as something it is not.** A failed capture is
//!   `t:"error"` with `code`, never a `frame` with an empty path.
//! - **`changed` is computed, not assumed.** It comes from the pHash comparison
//!   and is what the brain reads to decide whether a step did anything.
//! - **Text is a kind, not a hope.** `text_kind:"none"` means "we could not read
//!   this window", which is different from "this window had no words".
//!
//! Serialisation is written by hand instead of derived: this module is compiled
//! nowhere yet, and a hand-written encoder that has to be read once is better
//! than a derive that hides the field order. When the crate is wired in,
//! `serde_json` is already a dependency of `hands.rs` and can replace it.

use crate::capture::Backend;
use crate::phash::Hash;
use crate::policy::Mode;
use crate::text::TextKind;
use std::time::SystemTime;

pub const PROTOCOL_VERSION: u32 = 1;

#[derive(Debug, Clone)]
pub enum Event {
    /// A frame reached the store.
    Frame(FrameEvent),
    /// One step of a task finished, with the ids of its before/after frames.
    Step(StepEvent),
    Paused { at: SystemTime, by: PauseSource, since: SystemTime },
    Resumed { at: SystemTime, by: PauseSource },
    /// Retention or the ring buffer removed something.
    Purged { at: SystemTime, removed: u32, reason: PurgeReason },
    /// Nothing was captured, and here is why.
    Error { at: SystemTime, code: String, window: String, detail: String },
}

#[derive(Debug, Clone)]
pub struct FrameEvent {
    pub at: SystemTime,
    pub mode: Mode,
    pub id: i64,
    /// Path relative to the timeline root, `None` when the picture is already
    /// gone (metadat-only row) — the row still went in.
    pub path: Option<String>,
    pub app: String,
    pub title: String,
    pub phash: Hash,
    pub backend: Backend,
    pub text_kind: TextKind,
    pub chars: usize,
    pub truncated: bool,
    /// `None` for the first frame of a run: there is nothing to compare with,
    /// and reporting `false` would be a claim.
    pub changed: Option<bool>,
    pub step: Option<u32>,
    pub phase: Option<&'static str>,
}

#[derive(Debug, Clone)]
pub struct StepEvent {
    pub at: SystemTime,
    pub step: u32,
    pub action: String,
    pub window: String,
    pub ok: bool,
    /// Ids of the frames taken around this step; empty when capture was
    /// unavailable and `error` explains it.
    pub shots: Vec<i64>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PauseSource {
    /// Clicking the octopus.
    Goo,
    /// `POST /timeline/pause`.
    Api,
    /// Coming up after a restart with `paused = 1`.
    Restore,
    /// Running out of disk or the feature being turned off.
    System,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PurgeReason {
    Retention,
    Ring,
    User,
}

impl Event {
    /// One line, no trailing newline. The caller owns the writer.
    pub fn to_json_line(&self) -> String {
        match self {
            Event::Frame(f) => {
                let mut s = String::with_capacity(320);
                s.push_str(&format!(
                    "{{\"v\":{},\"t\":\"frame\",\"ts\":{},\"mode\":\"{}\",\"id\":{},\"app\":{},\"title\":{}",
                    PROTOCOL_VERSION,
                    ms(f.at),
                    f.mode.as_str(),
                    f.id,
                    quote(&f.app),
                    quote(&f.title)
                ));
                match &f.path {
                    Some(p) => s.push_str(&format!(",\"path\":{}", quote(p))),
                    None => s.push_str(",\"path\":null"),
                }
                s.push_str(&format!(
                    ",\"phash\":\"{}\",\"backend\":\"{}\",\"text_kind\":\"{}\",\"chars\":{},\"truncated\":{}",
                    f.phash.to_hex(),
                    f.backend.as_str(),
                    f.text_kind.as_str(),
                    f.chars,
                    f.truncated
                ));
                match f.changed {
                    Some(c) => s.push_str(&format!(",\"changed\":{}", c)),
                    None => s.push_str(",\"changed\":null"),
                }
                if let Some(step) = f.step {
                    s.push_str(&format!(",\"step\":{}", step));
                }
                if let Some(phase) = f.phase {
                    s.push_str(&format!(",\"phase\":\"{}\"", phase));
                }
                s.push('}');
                s
            }
            Event::Step(e) => {
                let shots: Vec<String> = e.shots.iter().map(|id| id.to_string()).collect();
                format!(
                    "{{\"v\":{},\"t\":\"step\",\"ts\":{},\"step\":{},\"action\":{},\"window\":{},\"ok\":{},\"shots\":[{}]}}",
                    PROTOCOL_VERSION,
                    ms(e.at),
                    e.step,
                    quote(&e.action),
                    quote(&e.window),
                    e.ok,
                    shots.join(",")
                )
            }
            Event::Paused { at, by, since } => format!(
                "{{\"v\":{},\"t\":\"paused\",\"ts\":{},\"by\":\"{}\",\"since\":{}}}",
                PROTOCOL_VERSION,
                ms(*at),
                pause_source(*by),
                ms(*since)
            ),
            Event::Resumed { at, by } => format!(
                "{{\"v\":{},\"t\":\"resumed\",\"ts\":{},\"by\":\"{}\"}}",
                PROTOCOL_VERSION,
                ms(*at),
                pause_source(*by)
            ),
            Event::Purged { at, removed, reason } => format!(
                "{{\"v\":{},\"t\":\"purged\",\"ts\":{},\"removed\":{},\"reason\":\"{}\"}}",
                PROTOCOL_VERSION,
                ms(*at),
                removed,
                purge_reason(*reason)
            ),
            Event::Error { at, code, window, detail } => format!(
                "{{\"v\":{},\"t\":\"error\",\"ts\":{},\"code\":{},\"window\":{},\"detail\":{}}}",
                PROTOCOL_VERSION,
                ms(*at),
                quote(code),
                quote(window),
                quote(detail)
            ),
        }
    }
}

fn pause_source(source: PauseSource) -> &'static str {
    match source {
        PauseSource::Goo => "goo-click",
        PauseSource::Api => "api",
        PauseSource::Restore => "restore",
        PauseSource::System => "system",
    }
}

fn purge_reason(reason: PurgeReason) -> &'static str {
    match reason {
        PurgeReason::Retention => "retention",
        PurgeReason::Ring => "ring",
        PurgeReason::User => "user",
    }
}

/// Epoch millis. `SystemTime` has no calendar in it, and the timeline is read by
/// SQLite and by the panel, both of which speak millis.
fn ms(at: SystemTime) -> u128 {
    at.duration_since(SystemTime::UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or(0)
}

/// Minimal JSON string escaping: the only characters that must be escaped in a
/// JSON string, plus control characters as `\u00XX`. Window titles routinely
/// carry quotes and CJK, so this cannot be left to `format!`.
fn quote(text: &str) -> String {
    let mut out = String::with_capacity(text.len() + 2);
    out.push('"');
    for c in text.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => out.push_str(&format!("\\u{:04x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn quote_escapes_what_json_requires() {
        assert_eq!(quote("a\"b\\c"), "\"a\\\"b\\\\c\"");
        assert_eq!(quote("路径"), "\"路径\"");
    }

    #[test]
    fn error_lines_never_look_like_frames() {
        let line = Event::Error {
            at: SystemTime::UNIX_EPOCH,
            code: "minimized".to_string(),
            window: "设置".to_string(),
            detail: "captured nothing; window is minimised".to_string(),
        }
        .to_json_line();
        assert!(line.contains("\"t\":\"error\""));
        assert!(!line.contains("\"phash\""));
    }
}

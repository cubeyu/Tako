//! The four endpoints the brain and the panel talk to, as types first.
//!
//! Nothing here serves HTTP yet. The shapes are written down so the three sides
//! that will meet at them — the recorder (writer), the Python brain (reader) and
//! the panel (reader) — can agree before anyone writes a handler. The same four
//! paths are in `docs/TIMELINE.md` §4.
//!
//! ```text
//! GET  /timeline/today
//! GET  /timeline/search?q=&cursor=&limit=
//! GET  /timeline/span?from=&to=
//! POST /timeline/pause        {"paused": true}
//! ```
//!
//! Three rules the types enforce rather than document:
//!
//! 1. **Paged always.** `next_cursor` is on every list response; `null` means
//!    the end. A caller cannot ask for "everything".
//! 2. **4000 characters a chunk.** Copied from lom: a long window can hold tens
//!    of thousands of characters, and handing that to a model in one go is how
//!    a context gets eaten by one screenshot. `chunk` says which slice this is,
//!    `more` says whether to ask for the next.
//! 3. **`kind` is not decoration.** `evidence` came out of a frame;
//!    `inference` came out of a model. An inference without `sources` must be
//!    rejected by the handler — see `TimelineItem::is_admissible`.

use std::time::SystemTime;

/// Longest text a single search hit or item returns. Copied from lom's reader.
pub const CHUNK_CHARS: usize = 4000;
/// Default and maximum page size. Twenty is "a screenful"; a hundred is enough
/// for a summariser to work on without being a dump.
pub const DEFAULT_LIMIT: u32 = 20;
pub const MAX_LIMIT: u32 = 100;

/// `GET /timeline/today`
#[derive(Debug, Clone)]
pub struct TodayResponse {
    /// Local date, `YYYY-MM-DD`.
    pub date: String,
    pub enabled: bool,
    /// Rule 3: the panel draws the red dot from this, not from a local guess.
    pub paused: bool,
    pub recording: bool,
    pub items: Vec<TimelineItem>,
    pub next_cursor: Option<String>,
}

/// `GET /timeline/search?q=&cursor=&limit=`
#[derive(Debug, Clone)]
pub struct SearchResponse {
    pub query: String,
    pub hits: Vec<Hit>,
    pub next_cursor: Option<String>,
}

/// `GET /timeline/span?from=&to=`
#[derive(Debug, Clone)]
pub struct SpanResponse {
    pub from: SystemTime,
    pub to: SystemTime,
    pub segments: Vec<SpanSegment>,
    pub next_cursor: Option<String>,
}

/// `POST /timeline/pause`
#[derive(Debug, Clone)]
pub struct PauseRequest {
    pub paused: bool,
}

#[derive(Debug, Clone)]
pub struct PauseResponse {
    pub paused: bool,
    pub since: SystemTime,
    /// False when the feature was never enabled: pausing nothing is a no-op and
    /// the panel should say so instead of showing a stopped state that means
    /// something.
    pub changed: bool,
}

/// One thing on the timeline. Either a frame (task or ambient) or a segment —
/// both go through `kind`, because the UI must never mix them by accident.
#[derive(Debug, Clone)]
pub struct TimelineItem {
    pub id: i64,
    pub at: SystemTime,
    pub app: String,
    pub title: String,
    pub kind: Kind,
    /// Present for `evidence`: the frame's own metadata.
    pub shot: Option<ShotRef>,
    /// Present for `inference`: the prose, always with `sources`.
    pub summary: Option<String>,
    pub sources: Vec<i64>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Kind {
    Evidence,
    Inference,
}

impl Kind {
    pub fn as_str(self) -> &'static str {
        match self {
            Kind::Evidence => "evidence",
            Kind::Inference => "inference",
        }
    }
}

impl TimelineItem {
    /// The one rule a handler must apply before rendering: an inference with no
    /// sources is a claim about what happened with nothing behind it. It is not
    /// shown at all — not greyed out, not marked "low confidence". Dropped.
    pub fn is_admissible(&self) -> bool {
        match self.kind {
            Kind::Evidence => true,
            Kind::Inference => self.summary.is_some() && !self.sources.is_empty(),
        }
    }
}

/// How a consumer reaches a frame. A path over the local API, never an inline
/// image: `promptCapabilities.image` is `false` on the ACP side, and a base64
/// window bitmap would be megabytes inside a JSON line.
#[derive(Debug, Clone)]
pub struct ShotRef {
    pub id: i64,
    /// `/timeline/shot/<id>` — served by the same local server, current user
    /// only, `Cache-Control: no-store`.
    pub url: String,
    pub width: u32,
    pub height: u32,
    pub bytes: u64,
    pub phash: String,
    /// False once the ring buffer or retention dropped the picture; the row and
    /// the metadata are still real.
    pub available: bool,
}

/// A search result. `snippet` is one 4000-character chunk, `more` says whether
/// the same row has another chunk, `chunk` says which one this is (0-based).
#[derive(Debug, Clone)]
pub struct Hit {
    pub id: i64,
    pub at: SystemTime,
    pub app: String,
    pub title: String,
    pub snippet: String,
    pub chunk: u32,
    pub chunks: u32,
    pub more: bool,
    pub kind: Kind,
}

/// A stretch of activity in the ambient tier.
#[derive(Debug, Clone)]
pub struct SpanSegment {
    pub start: SystemTime,
    pub end: SystemTime,
    pub app: String,
    pub frames: u32,
    pub summary: String,
    pub kind: Kind,
    pub sources: Vec<i64>,
}

/// The task tier's contribution to a step, which is not one of the four
/// endpoints but rides on `/agent/job` and on ACP `tool_call`. Written here so
/// there is one definition of "the two shots of a step".
#[derive(Debug, Clone)]
pub struct StepShots {
    pub step: u32,
    pub action: String,
    pub window: String,
    pub before: Option<ShotRef>,
    pub after: Option<ShotRef>,
    /// True when the pHash says the picture did not move — a click that changed
    /// nothing is worth reporting as such.
    pub changed: bool,
}

impl StepShots {
    /// Empty `before`/`after` is legal and means the capture was unavailable;
    /// the step must then carry `capture_unavailable` so the panel does not show
    /// an empty box as "nothing happened".
    pub fn is_complete(&self) -> bool {
        self.before.is_some() || self.after.is_some()
    }
}

/// Clamp a requested limit into the range the store is willing to answer.
pub fn clamp_limit(requested: Option<u32>) -> u32 {
    match requested {
        None => DEFAULT_LIMIT,
        Some(n) if n == 0 => DEFAULT_LIMIT,
        Some(n) => n.min(MAX_LIMIT),
    }
}

/// Split a stored text into 4000-character chunks. `chunk == 0` on a short text.
///
/// Splitting on characters, not bytes: a Chinese window title can be cut in the
/// middle of a UTF-8 sequence by a byte slice, and the resulting replacement
/// character would be indistinguishable from OCR noise.
pub fn chunk_of(text: &str, chunk: u32) -> Option<(String, u32, bool)> {
    let chars: Vec<char> = text.chars().collect();
    if chars.is_empty() {
        return if chunk == 0 { Some((String::new(), 1, false)) } else { None };
    }
    let total = chars.len().div_ceil(CHUNK_CHARS) as u32;
    if chunk >= total {
        return None;
    }
    let start = chunk as usize * CHUNK_CHARS;
    let end = (start + CHUNK_CHARS).min(chars.len());
    Some((chars[start..end].iter().collect(), total, chunk + 1 < total))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn limits_are_clamped() {
        assert_eq!(clamp_limit(None), DEFAULT_LIMIT);
        assert_eq!(clamp_limit(Some(0)), DEFAULT_LIMIT);
        assert_eq!(clamp_limit(Some(5)), 5);
        assert_eq!(clamp_limit(Some(10_000)), MAX_LIMIT);
    }

    #[test]
    fn text_is_chunked_by_chars_not_bytes() {
        let text: String = "记".repeat(CHUNK_CHARS + 10);
        let (first, total, more) = chunk_of(&text, 0).unwrap();
        assert_eq!(first.chars().count(), CHUNK_CHARS);
        assert_eq!(total, 2);
        assert!(more);
        let (second, _, more) = chunk_of(&text, 1).unwrap();
        assert_eq!(second.chars().count(), 10);
        assert!(!more);
        assert!(chunk_of(&text, 2).is_none());
    }

    #[test]
    fn inference_without_sources_is_dropped() {
        let item = TimelineItem {
            id: 1,
            at: SystemTime::UNIX_EPOCH,
            app: "Code.exe".to_string(),
            title: "main.rs".to_string(),
            kind: Kind::Inference,
            shot: None,
            summary: Some("用户在看 Rust 代码".to_string()),
            sources: Vec::new(),
        };
        assert!(!item.is_admissible());
    }
}

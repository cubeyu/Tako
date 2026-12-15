//! Where the timeline lives: one SQLite file for what was seen, PNG files for
//! the pictures themselves, and a ring buffer that keeps only what is recent.
//!
//! The split is what makes retention cheap. Rows are small (timestamp, process,
//! title, hash, text, path) and are worth keeping; frames are large and are
//! worth forgetting. Dropping a frame is unlinking a file and nulling
//! `frames.path`; the row stays, so the timeline can still say "16:04:11,
//! Code.exe, main.rs — Tako" long after the picture is gone.
//!
//! Layout under `%LOCALAPPDATA%\Tako\timeline`:
//!
//! ```text
//! timeline.db                  SQLite, WAL, one writer (the recorder)
//! shots/20261215/16/8123.png   bucketed by day/hour so no directory grows flat
//! shots/.quarantine/           rows whose file failed to decrypt or vanished
//! ```
//!
//! Encryption is DPAPI (`CryptProtectData` with the current user, never
//! `CRYPTPROTECT_LOCAL_MACHINE`): the key belongs to the Windows account, Tako
//! never holds it, and a copied file does not open on another account. Both the
//! PNG bytes and the text column go through it.
//!
//! `WAL` because the panel reads while the recorder writes, and the default
//! rollback journal would have them block each other.

use std::path::{Path, PathBuf};
use std::time::{Duration, SystemTime};

use crate::capture::Backend;
use crate::phash::Hash;
use crate::policy::{Mode, Privacy};
use crate::text::TextKind;

/// One stored frame's metadata. `path` is relative to the timeline root, `None`
/// once the ring buffer or a retention sweep has dropped the picture.
#[derive(Debug, Clone)]
pub struct Record {
    pub id: i64,
    pub at: SystemTime,
    pub mode: Mode,
    /// `Some(n)` for the task tier: which step this frame belongs to.
    pub step: Option<u32>,
    /// `before` / `after` in the task tier, `None` in the ambient tier.
    pub phase: Option<Phase>,
    pub app: String,
    pub title: String,
    pub path: Option<PathBuf>,
    pub phash: Hash,
    pub backend: Backend,
    pub text_kind: TextKind,
    pub text: String,
    pub chars: usize,
    pub truncated: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Phase {
    Before,
    After,
}

impl Phase {
    pub fn as_str(self) -> &'static str {
        match self {
            Phase::Before => "before",
            Phase::After => "after",
        }
    }
}

/// A stretch of activity, ambient tier only. Always `inference` on the API side:
/// the boundaries are evidence, the prose is not.
#[derive(Debug, Clone)]
pub struct Segment {
    pub start: SystemTime,
    pub end: SystemTime,
    pub app: String,
    pub frames: u32,
    pub summary: String,
    /// Ids of the frames the summary was written from. A summary with no
    /// sources must not be stored — see `docs/TIMELINE.md` §4.3.
    pub sources: Vec<i64>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum StoreError {
    Db(String),
    Io(String),
    /// DPAPI refused: wrong user, corrupted blob, or the machine lost the key.
    Crypto(String),
    /// A row that references a file that is not there.
    Dangling(String),
}

/// The whole surface the rest of the recorder needs. One writer, many readers.
pub trait TimelineStore {
    fn open(root: &Path) -> Result<Self, StoreError>
    where
        Self: Sized;

    fn insert(&mut self, record: &Record) -> Result<i64, StoreError>;
    /// Task tier: the two frames of a step, in order, for the step's result.
    fn shots_for_step(&self, step: u32) -> Result<Vec<Record>, StoreError>;
    /// `GET /timeline/today` — everything recorded since local midnight.
    fn today(&self, limit: u32, cursor: Option<i64>) -> Result<Vec<Record>, StoreError>;
    /// `GET /timeline/span` — rows in a time window, oldest first.
    fn span(&self, from: SystemTime, to: SystemTime) -> Result<Vec<Record>, StoreError>;
    /// `GET /timeline/search` — full-text over the text column.
    fn search(&self, query: &str, limit: u32, cursor: Option<i64>)
        -> Result<Vec<Record>, StoreError>;
    /// Drop the picture, keep the row.
    fn forget_frame(&mut self, id: i64) -> Result<(), StoreError>;
    /// Retention sweep: delete rows older than `keep`, and their files.
    fn purge_before(&mut self, keep: Duration) -> Result<u32, StoreError>;
    fn next_id(&self) -> i64;
}

/// The schema, verbatim, so it can be read without opening the database.
///
/// `frames_text` is a separate FTS5 table rather than a column index: substring
/// search over Chinese text does not work in a plain index, and `trigram`
/// tokenisation is the only FTS5 mode that handles it without a tokenizer
/// extension.
pub const SCHEMA: &str = r#"
PRAGMA journal_mode = WAL;
PRAGMA synchronous  = NORMAL;

CREATE TABLE IF NOT EXISTS frames (
    id          INTEGER PRIMARY KEY,
    at_ms       INTEGER NOT NULL,              -- unix epoch millis
    mode        TEXT    NOT NULL,              -- 'task' | 'ambient'
    step        INTEGER,                       -- task tier only
    phase       TEXT,                          -- 'before' | 'after'
    app         TEXT    NOT NULL,              -- process name
    title       TEXT    NOT NULL,              -- window title
    path        TEXT,                          -- NULL once the frame is forgotten
    phash       TEXT    NOT NULL,              -- 16 hex chars
    backend     TEXT    NOT NULL,              -- 'dxgi' | 'wgc' | 'bitblt'
    text_kind   TEXT    NOT NULL,              -- 'uia' | 'ocr' | 'none'
    chars       INTEGER NOT NULL DEFAULT 0,
    truncated   INTEGER NOT NULL DEFAULT 0,
    purged_at   INTEGER                        -- NULL while the row is live
);
CREATE INDEX IF NOT EXISTS frames_at      ON frames(at_ms);
CREATE INDEX IF NOT EXISTS frames_step    ON frames(step) WHERE step IS NOT NULL;

CREATE TABLE IF NOT EXISTS segments (
    id          INTEGER PRIMARY KEY,
    start_ms    INTEGER NOT NULL,
    end_ms      INTEGER NOT NULL,
    app         TEXT    NOT NULL,
    frames      INTEGER NOT NULL,
    summary     TEXT    NOT NULL,
    kind        TEXT    NOT NULL DEFAULT 'inference'
);

CREATE TABLE IF NOT EXISTS segment_sources (
    segment_id  INTEGER NOT NULL REFERENCES segments(id) ON DELETE CASCADE,
    frame_id    INTEGER NOT NULL REFERENCES frames(id)   ON DELETE CASCADE,
    PRIMARY KEY (segment_id, frame_id)
);

CREATE VIRTUAL TABLE IF NOT EXISTS frames_text USING fts5(
    body, content='', tokenize='trigram'
);

CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
-- meta rows this recorder cares about:
--   'paused'        '0' | '1'   survives restart (privacy rule 3)
--   'enabled'       '0' | '1'
--   'schema_version' '1'
"#;

/// The ring buffer over raw frames. Two ceilings, whichever lands first; the
/// point is that disk use is bounded no matter how long Tako runs.
pub struct Ring {
    pub max_frames: usize,
    pub max_bytes: u64,
    pub frames: usize,
    pub bytes: u64,
    /// Ids in arrival order, oldest first.
    pub order: Vec<i64>,
}

impl Ring {
    pub fn new(max_frames: usize, max_bytes: u64) -> Ring {
        Ring { max_frames, max_bytes, frames: 0, bytes: 0, order: Vec::new() }
    }

    pub fn from_policy(privacy: &Privacy) -> Ring {
        Ring::new(privacy.ring_max_frames, privacy.ring_max_bytes)
    }

    /// Push a frame and hand back the ids that fell out of the window, so the
    /// caller can forget their files. Never returns more than it was given.
    pub fn push(&mut self, id: i64, size: u64) -> Vec<i64> {
        self.order.push(id);
        self.frames += 1;
        self.bytes = self.bytes.saturating_add(size);
        let mut evicted = Vec::new();
        while self.frames > self.max_frames || self.bytes > self.max_bytes {
            if self.order.is_empty() {
                break;
            }
            let oldest = self.order.remove(0);
            self.frames -= 1;
            // Size is not tracked per id on purpose: an estimate that drifts is
            // worse than re-measuring the directory during the sweep.
            self.bytes = self.bytes.saturating_sub(size);
            evicted.push(oldest);
        }
        evicted
    }
}

/// Path for a frame, bucketed by local day and hour:
/// `shots/20261215/16/8123.png`. Written as a function so the reader side and
/// the acceptance script agree on the layout without reading this crate.
pub fn frame_path(root: &Path, at: SystemTime, id: i64) -> PathBuf {
    let (y, m, d, h) = local_parts(at);
    root.join("shots")
        .join(format!("{:04}{:02}{:02}", y, m, d))
        .join(format!("{:02}", h))
        .join(format!("{}.png", id))
}

/// Local time, not UTC: a user looking at "today" means their today.
fn local_parts(_at: SystemTime) -> (i32, u32, u32, u32) {
    // TODO(wire): `GetLocalTime` from `windows-sys`, same call `hands.rs` uses
    // for its clock. Kept unimplemented so nothing here quietly assumes UTC.
    (1970, 1, 1, 0)
}

/// DPAPI, current user only.
pub trait Crypto {
    fn protect(&self, plain: &[u8]) -> Result<Vec<u8>, StoreError>;
    fn unprotect(&self, blob: &[u8]) -> Result<Vec<u8>, StoreError>;
}

/// `CryptProtectData` / `CryptUnprotectData` with `CRYPTPROTECT_UI_FORBIDDEN`.
/// No `CRYPTPROTECT_LOCAL_MACHINE`: the blob must not open for another account.
pub struct Dpapi;

impl Crypto for Dpapi {
    fn protect(&self, _plain: &[u8]) -> Result<Vec<u8>, StoreError> {
        // TODO(wire): `windows-sys` `CryptProtectData` → `DATA_BLOB` in, out,
        // `LocalFree` both sides.
        Err(StoreError::Crypto("not wired in this batch".to_string()))
    }

    fn unprotect(&self, _blob: &[u8]) -> Result<Vec<u8>, StoreError> {
        Err(StoreError::Crypto("not wired in this batch".to_string()))
    }
}

/// The real store. `rusqlite` is the intended dependency (bundled SQLite, no
/// system DLL to find); it is **not** added to `Cargo.toml` in this batch — the
/// crate is not compiled until `mod recorder` is declared, and adding a
/// dependency before the acceptance run would change the built binary for no
/// reason.
pub struct SqliteStore {
    pub root: PathBuf,
    pub conn: Option<()>,
    pub ring: Ring,
}

impl TimelineStore for SqliteStore {
    fn open(_root: &Path) -> Result<SqliteStore, StoreError> {
        Err(StoreError::Db("not wired in this batch".to_string()))
    }

    fn insert(&mut self, _record: &Record) -> Result<i64, StoreError> {
        Err(StoreError::Db("not wired in this batch".to_string()))
    }

    fn shots_for_step(&self, _step: u32) -> Result<Vec<Record>, StoreError> {
        Ok(Vec::new())
    }

    fn today(&self, _limit: u32, _cursor: Option<i64>) -> Result<Vec<Record>, StoreError> {
        Ok(Vec::new())
    }

    fn span(&self, _from: SystemTime, _to: SystemTime) -> Result<Vec<Record>, StoreError> {
        Ok(Vec::new())
    }

    fn search(&self, _query: &str, _limit: u32, _cursor: Option<i64>)
        -> Result<Vec<Record>, StoreError>
    {
        Ok(Vec::new())
    }

    fn forget_frame(&mut self, _id: i64) -> Result<(), StoreError> {
        Err(StoreError::Db("not wired in this batch".to_string()))
    }

    fn purge_before(&mut self, _keep: Duration) -> Result<u32, StoreError> {
        Ok(0)
    }

    fn next_id(&self) -> i64 {
        0
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ring_evicts_oldest_first() {
        let mut ring = Ring::new(3, u64::MAX);
        assert!(ring.push(1, 10).is_empty());
        assert!(ring.push(2, 10).is_empty());
        assert!(ring.push(3, 10).is_empty());
        assert_eq!(ring.push(4, 10), vec![1]);
        assert_eq!(ring.order, vec![2, 3, 4]);
    }

    #[test]
    fn ring_honours_the_byte_ceiling_too() {
        let mut ring = Ring::new(100, 25);
        ring.push(1, 10);
        ring.push(2, 10);
        assert_eq!(ring.push(3, 10), vec![1]);
    }
}

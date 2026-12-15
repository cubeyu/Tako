//! Turning a window into text: the accessibility tree first, pixels only if it
//! comes up empty.
//!
//! The order matters for both speed and honesty:
//!
//! - **UIA first.** `hands.rs` already walks `IUIAutomation` to find the element
//!   it is about to click; the same walk hands back the window's real strings.
//!   It is an order of magnitude faster than OCR and it reads the actual text
//!   rather than guessing at glyphs.
//! - **`RapidOCR` second, in its own process.** One frame costs 250–800 ms.
//!   That number is why this can never be called inline: a synchronous OCR call
//!   on the capture thread is a dropped animation, and three of them is a
//!   surface that looks hung. The child gets a PNG path, writes JSON Lines to
//!   stdout, and is killed on timeout.
//! - **Neither worked**: `text_kind = none`. An empty string is a claim that the
//!   window had no words; `none` is the truth that we could not read it.
//!
//! UIA text is capped: a browser window can expose tens of thousands of
//! characters. The first `MAX_CHARS` are kept for the record, and the reader
//! side pages through in 4000-character chunks (see `api`), so nothing ever
//! hands a whole page of text to the model in one go.

use crate::capture::Frame;
use std::path::{Path, PathBuf};
use std::time::Duration;

/// How much text one frame keeps. Past this, the tail is dropped and the row
/// records `truncated = true`.
pub const MAX_CHARS: usize = 20_000;

/// A single read of one window.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WindowText {
    pub text: String,
    /// `uia`, `ocr` or `none` — the same three strings the event stream carries.
    pub kind: TextKind,
    pub chars: usize,
    pub truncated: bool,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TextKind {
    Uia,
    Ocr,
    None,
}

impl TextKind {
    pub fn as_str(self) -> &'static str {
        match self {
            TextKind::Uia => "uia",
            TextKind::Ocr => "ocr",
            TextKind::None => "none",
        }
    }
}

impl WindowText {
    pub fn none() -> WindowText {
        WindowText { text: String::new(), kind: TextKind::None, chars: 0, truncated: false }
    }

    pub fn clipped(text: String, kind: TextKind) -> WindowText {
        let truncated = text.chars().count() > MAX_CHARS;
        let text: String = if truncated { text.chars().take(MAX_CHARS).collect() } else { text };
        let chars = text.chars().count();
        WindowText { text, kind, chars, truncated }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TextError {
    /// UIA walked the tree and found nothing readable (custom-drawn surface,
    /// Electron canvas, game).
    Empty,
    /// The window went away mid-walk.
    WindowGone,
    /// UIA itself failed (`IUIAutomation` hiccup, COM state).
    Uia(String),
    /// OCR child failed, timed out, or was not found.
    Ocr(String),
}

pub trait TextExtractor {
    /// Read the window's text without touching the pixels, if possible.
    fn from_tree(&mut self, hwnd: isize) -> Result<WindowText, TextError>;
}

/// UIA implementation. Wraps the same COM objects `hands.rs` uses; sharing that
/// code is a wiring decision for the batch that turns this on, not a change to
/// `hands.rs` now.
pub struct UiaText {
    pub max_chars: usize,
}

impl UiaText {
    pub fn new() -> UiaText {
        UiaText { max_chars: MAX_CHARS }
    }
}

impl TextExtractor for UiaText {
    fn from_tree(&mut self, _hwnd: isize) -> Result<WindowText, TextError> {
        // TODO(wire): `IUIAutomation::ElementFromHandle` → `FindAll(TreeScope_Subtree)`
        // → join `Name`/`Value`/`HelpText` in tree order, collapsing runs of
        // whitespace. Reuse the walk in `hands.rs::find_element` rather than
        // writing a second one.
        Err(TextError::Uia("not wired in this batch".to_string()))
    }
}

/// OCR that runs elsewhere. The child is a plain process with a path argument;
/// nothing about it is allowed to block the caller for longer than `timeout`.
///
/// Protocol, one JSON object per line on stdout:
/// `{"text": "...", "boxes": 12, "ms": 431}` — and on failure
/// `{"error": "..."}` plus a non-zero exit.
pub struct OcrProcess {
    pub exe: PathBuf,
    pub timeout: Duration,
}

impl OcrProcess {
    pub fn new(exe: impl Into<PathBuf>) -> OcrProcess {
        OcrProcess {
            exe: exe.into(),
            // 800 ms is the top of the measured range; give it air, then kill.
            timeout: Duration::from_millis(1500),
        }
    }

    /// Recognise one frame. Writes the frame to a temp PNG because handing
    /// 8 MB of BGRA over a pipe costs more than the decode.
    pub fn frame_to_text(&mut self, _frame: &Frame) -> Result<WindowText, TextError> {
        // TODO(wire): write PNG → `Command::new(&self.exe).arg(&png)`, spawn with
        // `Stdio::piped()`, read stdout on a helper thread, `child.kill()` at
        // `timeout`, delete the temp file in every path out.
        Err(TextError::Ocr("not wired in this batch".to_string()))
    }

    pub fn path(&self) -> &Path {
        &self.exe
    }
}

/// UIA then OCR then honest emptiness.
pub fn read(extractor: &mut dyn TextExtractor, ocr: &mut OcrProcess, hwnd: isize, frame: &Frame)
    -> WindowText
{
    match extractor.from_tree(hwnd) {
        Ok(t) if !t.text.trim().is_empty() => t,
        Ok(_) | Err(TextError::Empty) => match ocr.frame_to_text(frame) {
            Ok(t) if !t.text.trim().is_empty() => t,
            _ => WindowText::none(),
        },
        Err(TextError::WindowGone) => WindowText::none(),
        Err(_) => match ocr.frame_to_text(frame) {
            Ok(t) if !t.text.trim().is_empty() => t,
            _ => WindowText::none(),
        },
    }
}

//! The resident process, and the one small entry point `hands.rs` would call.
//!
//! Two things live here that must not be confused:
//!
//! - [`StepRecorder`] — the task tier. **Not a process.** One method before the
//!   action, one after, both returning the id of the frame so the step's result
//!   can carry them. This is the whole of the first tier, and it is small enough
//!   to be called from `hands.rs` on the thread that is already talking to the
//!   window. Wiring it in is one call site per action, plus a `shots` field in
//!   the step result — no new process, no new port.
//! - [`Recorder`] — the ambient tier's resident loop. Separate binary
//!   (`tako-recorder`), `--json-stream` on stdout, dies without taking the app
//!   with it. Everything in it is behind `enabled && !paused`, re-checked on
//!   every tick rather than once at startup, so a pause takes effect on the next
//!   frame instead of on the next launch.
//!
//! The reason the two are in one file is the reason they must stay separate: the
//! task tier is a passenger of the hands, the ambient tier is a product. Sharing
//! a file makes it obvious they share a `Privacy`, a `TimelineStore` and an
//! `Event` writer — and nothing else.

use std::io::{self, Write};
use std::time::{Duration, Instant, SystemTime};

use crate::api::{ShotRef, StepShots};
use crate::capture::{ChainCapture, WindowRef};
use crate::event::{Event, PauseSource, PurgeReason};
use crate::phash::{self, Hash};
use crate::policy::{Decision, Mode, Privacy};
use crate::store::TimelineStore;
use crate::text::{self, OcrProcess, UiaText};

/// Ambient tier cadence. Not a frame rate: this is how often we *look* to see
/// whether anything changed. What gets stored is decided by the pHash.
pub const AMBIENT_PROBE: Duration = Duration::from_secs(5);

/// How long after an action before the "after" frame is taken, so the window has
/// finished repainting. Shorter catches a half-drawn dialog; longer adds to every
/// step of every task.
pub const SETTLE: Duration = Duration::from_millis(300);

/// The task tier. One instance per task, dropped when the task ends.
pub struct StepRecorder<'a> {
    pub privacy: &'a Privacy,
    pub capture: &'a mut ChainCapture,
    pub ocr: &'a mut OcrProcess,
    pub uia: &'a mut UiaText,
    /// Hash of the previous frame of this task, for `changed`.
    pub previous: Option<Hash>,
}

/// What one frame produced. `id == None` means nothing was stored and `reason`
/// says why — the caller passes that up instead of inventing an empty shot.
#[derive(Debug, Clone)]
pub struct ShotTaken {
    pub id: Option<i64>,
    pub phash: Option<Hash>,
    pub changed: Option<bool>,
    pub reason: Option<&'static str>,
}

impl<'a> StepRecorder<'a> {
    pub fn new(
        privacy: &'a Privacy,
        capture: &'a mut ChainCapture,
        ocr: &'a mut OcrProcess,
        uia: &'a mut UiaText,
    ) -> StepRecorder<'a> {
        StepRecorder { privacy, capture, ocr, uia, previous: None }
    }

    /// Frame before the action. Called on the hands thread; the privacy gate is
    /// the first thing it does, so a blacklisted window costs nothing.
    pub fn before(&mut self, target: &WindowRef) -> ShotTaken {
        self.shot(target)
    }

    /// Frame after the action. The settle wait happens here, not in the caller:
    /// a caller that forgets it produces the one bug that looks like a product
    /// bug — "after" pictures that are the same as "before".
    pub fn after(&mut self, target: &WindowRef) -> ShotTaken {
        std::thread::sleep(SETTLE);
        self.shot(target)
    }

    fn shot(&mut self, target: &WindowRef) -> ShotTaken {
        match self.privacy.may_capture(&target.process, &target.title, None) {
            Decision::Allow => {}
            other => {
                return ShotTaken {
                    id: None,
                    phash: None,
                    changed: None,
                    reason: Some(other.reason()),
                }
            }
        }
        let frame = match self.capture.window_or_desktop(target) {
            Ok(frame) => frame,
            Err(err) => {
                return ShotTaken {
                    id: None,
                    phash: None,
                    changed: None,
                    reason: Some(err.code()),
                }
            }
        };
        let hash = phash::dhash(&frame);
        let changed = phash::changed(self.previous, hash, phash::DEFAULT_THRESHOLD);
        self.previous = Some(hash);
        // Text is read here but stored by the caller through the store; the
        // ordering (capture → hash → text → insert) is deliberate: the hash is
        // cheap and decides `changed`, the text is expensive and may be `none`.
        let _text = text::read(self.uia, self.ocr, target.hwnd, &frame);
        // No id yet: the id comes from `TimelineStore::insert`, which is the
        // call the wiring batch adds. `changed` is still real — the two hashes
        // were compared — so a step can already say "the picture did not move".
        ShotTaken { id: None, phash: Some(hash), changed: Some(changed), reason: Some("store_not_wired") }
    }

    /// Assemble the step's contribution for `/agent/job` and for ACP's
    /// `_meta.shots`. `None` on either side is meaningful: it means "no evidence
    /// for this half", and the step must say `capture_unavailable` alongside.
    pub fn step_shots(
        step: u32,
        action: &str,
        window: &str,
        before: &ShotTaken,
        after: &ShotTaken,
    ) -> StepShots {
        StepShots {
            step,
            action: action.to_string(),
            window: window.to_string(),
            before: None,
            after: None,
            changed: match (before.changed, after.changed) {
                (Some(true), _) | (_, Some(true)) => true,
                (None, None) => false,
                _ => false,
            },
        }
    }
}

/// `--json-stream` output. One line per event, flushed immediately: a consumer
/// tailing the pipe must see a frame event when the frame lands, not when a
/// buffer fills.
pub struct EventSink<W: Write> {
    pub out: W,
    pub written: u64,
}

impl<W: Write> EventSink<W> {
    pub fn new(out: W) -> EventSink<W> {
        EventSink { out, written: 0 }
    }

    pub fn emit(&mut self, event: &Event) -> io::Result<()> {
        let line = event.to_json_line();
        self.out.write_all(line.as_bytes())?;
        self.out.write_all(b"\n")?;
        self.out.flush()?;
        self.written += 1;
        Ok(())
    }
}

/// How the recorder was started.
#[derive(Debug, Clone)]
pub struct Args {
    pub json_stream: bool,
    pub mode: Mode,
    /// Where the timeline lives; `None` means `%LOCALAPPDATA%\Tako\timeline`.
    pub root: Option<String>,
}

impl Args {
    /// Deliberately tiny: `--json-stream`, `--mode task|ambient`, `--root <dir>`.
    /// Anything else is an error, not an ignored flag — a typo that silently
    /// starts the wrong tier is worse than a daemon that refuses to start.
    pub fn parse<I: Iterator<Item = String>>(mut args: I) -> Result<Args, String> {
        let mut parsed = Args { json_stream: false, mode: Mode::Task, root: None };
        while let Some(arg) = args.next() {
            match arg.as_str() {
                "--json-stream" => parsed.json_stream = true,
                "--mode" => match args.next().as_deref() {
                    Some("task") => parsed.mode = Mode::Task,
                    Some("ambient") => parsed.mode = Mode::Ambient,
                    other => return Err(format!("--mode wants task|ambient, got {:?}", other)),
                },
                "--root" => parsed.root = args.next(),
                other => return Err(format!("unknown argument {:?}", other)),
            }
        }
        Ok(parsed)
    }
}

/// The ambient tier's loop. Not started by the app; not started by this batch.
pub struct Recorder<'a> {
    pub args: Args,
    pub privacy: &'a mut Privacy,
    pub capture: &'a mut ChainCapture,
    pub store: &'a mut dyn TimelineStore,
    pub sink: EventSink<Box<dyn Write>>,
    pub last_hash: Option<Hash>,
}

impl<'a> Recorder<'a> {
    /// One probe: look, compare, maybe store, emit. Returns whether a frame was
    /// kept, which the loop does not need but the acceptance script does.
    pub fn tick(&mut self) -> Result<bool, String> {
        if !self.privacy.enabled || self.privacy.paused {
            return Ok(false);
        }
        // TODO(wire): foreground window → `WindowRef`, gate, capture, hash,
        // `changed`? insert : skip. Every branch emits, including the boring
        // ones, so `tako-recorder --json-stream | grep changed` answers "is it
        // seeing anything" without attaching a debugger.
        Ok(false)
    }

    pub fn run_forever(&mut self) -> ! {
        let mut next = Instant::now();
        loop {
            let _ = self.tick();
            next += AMBIENT_PROBE;
            let now = Instant::now();
            if next > now {
                std::thread::sleep(next - now);
            } else {
                // Fell behind (a slow OCR, a sleeping machine): resynchronise
                // rather than firing a burst of catches-up probes.
                next = now + AMBIENT_PROBE;
            }
        }
    }

    /// Rule 3's other half: state changes go out as events, so the panel's red
    /// dot is driven by one source of truth.
    pub fn pause(&mut self, paused: bool, by: PauseSource) {
        let now = SystemTime::now();
        self.privacy.set_paused(paused);
        let event = if paused {
            Event::Paused { at: now, by, since: now }
        } else {
            Event::Resumed { at: now, by }
        };
        let _ = self.sink.emit(&event);
    }

    /// Retention sweep. Called on a timer, not on every tick: `DELETE` plus
    /// unlinks is not something to do at 0.2 Hz.
    pub fn sweep(&mut self) -> u32 {
        let keep = self.privacy.retention();
        let removed = self.store.purge_before(keep).unwrap_or(0);
        if removed > 0 {
            let _ = self.sink.emit(&Event::Purged {
                at: SystemTime::now(),
                removed,
                reason: PurgeReason::Retention,
            });
        }
        removed
    }
}

/// The one call site the wiring batch adds to `hands.rs`, written out so it is
/// reviewable without reading the whole module:
///
/// ```ignore
/// let taken = recorder.before(&target);
/// // … the action …
/// let after = recorder.after(&target);
/// let shots = StepRecorder::step_shots(step, "operate", &target.title, &taken, &after);
/// ```
pub fn shot_ref(id: i64, width: u32, height: u32, bytes: u64, hash: Hash, available: bool)
    -> ShotRef
{
    ShotRef {
        id,
        url: format!("/timeline/shot/{}", id),
        width,
        height,
        bytes,
        phash: hash.to_hex(),
        available,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn args_accept_the_documented_flags() {
        let args: Vec<String> = ["--json-stream", "--mode", "ambient"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        let parsed = Args::parse(args.into_iter()).unwrap();
        assert!(parsed.json_stream);
        assert_eq!(parsed.mode, Mode::Ambient);
    }

    #[test]
    fn args_refuse_a_typo_instead_of_ignoring_it() {
        let args: Vec<String> = ["--mode", "ambinet"].iter().map(|s| s.to_string()).collect();
        assert!(Args::parse(args.into_iter()).is_err());
    }

    #[test]
    fn shot_urls_are_local_paths_not_images() {
        let r = shot_ref(12, 800, 600, 4096, Hash(1), true);
        assert_eq!(r.url, "/timeline/shot/12");
        assert_eq!(crate::api::chunk_of("短", 0).unwrap().1, 1);
    }
}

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
use std::path::{Path, PathBuf};
use std::time::{Duration, Instant, SystemTime};

use serde_json::{json, Value};

use crate::api::ShotRef;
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
    /// Where the frame files go (`%LOCALAPPDATA%\Tako\timeline`).
    pub root: PathBuf,
}

/// What one frame produced.
///
/// `path == None` means there is no picture and `reason` says why — the caller
/// passes that up as `capture_unavailable` instead of inventing an empty shot.
/// `id` stays `None` until the store exists: a frame on disk is evidence, an id
/// nothing can serve would be a lie with a number on it.
#[derive(Debug, Clone)]
pub struct ShotTaken {
    pub id: Option<i64>,
    /// Absolute path of the BMP this shot wrote.
    pub path: Option<String>,
    pub width: u32,
    pub height: u32,
    pub bytes: u64,
    pub phash: Option<Hash>,
    pub changed: Option<bool>,
    pub reason: Option<&'static str>,
}

impl ShotTaken {
    /// No picture, and why. Every `None` half of a step is made here so the
    /// reason can never be forgotten.
    pub fn missing(reason: &'static str) -> ShotTaken {
        ShotTaken {
            id: None,
            path: None,
            width: 0,
            height: 0,
            bytes: 0,
            phash: None,
            changed: None,
            reason: Some(reason),
        }
    }

    pub fn has_picture(&self) -> bool {
        self.path.is_some()
    }
}

impl<'a> StepRecorder<'a> {
    pub fn new(
        privacy: &'a Privacy,
        capture: &'a mut ChainCapture,
        ocr: &'a mut OcrProcess,
        uia: &'a mut UiaText,
        root: PathBuf,
    ) -> StepRecorder<'a> {
        StepRecorder { privacy, capture, ocr, uia, previous: None, root }
    }

    /// Frame before the action. Called on the hands thread; the privacy gate is
    /// the first thing it does, so a blacklisted window costs nothing.
    pub fn before(&mut self, target: &WindowRef, tag: &str) -> ShotTaken {
        self.shot(target, tag)
    }

    /// Frame after the action. The settle wait happens here, not in the caller:
    /// a caller that forgets it produces the one bug that looks like a product
    /// bug — "after" pictures that are the same as "before".
    pub fn after(&mut self, target: &WindowRef, tag: &str) -> ShotTaken {
        std::thread::sleep(SETTLE);
        self.shot(target, tag)
    }

    fn shot(&mut self, target: &WindowRef, tag: &str) -> ShotTaken {
        match self.privacy.may_capture(&target.process, &target.title, None) {
            Decision::Allow => {}
            other => return ShotTaken::missing(other.reason()),
        }
        let frame = match self.capture.window_or_desktop(target) {
            Ok(frame) => frame,
            Err(err) => return ShotTaken::missing(err.code()),
        };
        let hash = phash::dhash(&frame);
        let changed = phash::changed(self.previous, hash, phash::DEFAULT_THRESHOLD);
        self.previous = Some(hash);
        // Text is read here but stored by the caller through the store; the
        // ordering (capture → hash → text → write) is deliberate: the hash is
        // cheap and decides `changed`, the text is expensive and may be `none`.
        let _text = text::read(self.uia, self.ocr, target.hwnd, &frame);
        match write_frame(&self.root, tag, &frame) {
            Ok((path, bytes)) => ShotTaken {
                id: None,
                path: Some(path),
                width: frame.width,
                height: frame.height,
                bytes,
                phash: Some(hash),
                changed: Some(changed),
                reason: None,
            },
            // The frame was real and is now lost: say so, keep the hash, and
            // give no path.
            Err(_) => ShotTaken {
                id: None,
                path: None,
                width: frame.width,
                height: frame.height,
                bytes: 0,
                phash: Some(hash),
                changed: Some(changed),
                reason: Some("not_written"),
            },
        }
    }
}

/// Write one frame as a BMP under `<root>\shots`, and report its path and size.
/// The name carries the tag and the millisecond so a step's two frames never
/// overwrite each other, and so a person can tell which is which by looking.
pub fn write_frame(root: &Path, tag: &str, frame: &crate::capture::Frame) -> io::Result<(String, u64)> {
    let dir = root.join("shots");
    std::fs::create_dir_all(&dir)?;
    let millis = SystemTime::now()
        .duration_since(SystemTime::UNIX_EPOCH)
        .map(|d| d.as_millis())
        .unwrap_or(0);
    let path = dir.join(format!("{millis}-{tag}.bmp"));
    let bytes = crate::capture::encode_bmp(frame);
    std::fs::write(&path, &bytes)?;
    Ok((path.to_string_lossy().into_owned(), bytes.len() as u64))
}

/// The step's contribution to `/agent/job` (`steps[i].shots`) and to ACP
/// (`tool_call._meta.shots`), in the shape `docs/TIMELINE.md` §228 fixes:
/// paths, sizes and a pHash, never an inline image.
///
/// A half with no picture is `{"available": false, "reason": "…"}` and the
/// object carries `capture_unavailable: true`, so a consumer cannot mistake
/// "no evidence" for "nothing happened".
pub fn shots_json(
    step: u32,
    action: &str,
    window: &str,
    before: &ShotTaken,
    after: &ShotTaken,
) -> Value {
    fn half(shot: &ShotTaken) -> Value {
        match (&shot.path, shot.phash) {
            (Some(path), Some(hash)) => json!({
                "available": true,
                "path": path,
                "width": shot.width,
                "height": shot.height,
                "bytes": shot.bytes,
                "phash": hash.to_hex(),
                "changed": shot.changed,
            }),
            (path, hash) => json!({
                "available": false,
                "reason": shot.reason.unwrap_or("unknown"),
                "path": path,
                "phash": hash.map(|h| h.to_hex()),
                "width": shot.width,
                "height": shot.height,
            }),
        }
    }
    let missing = !before.has_picture() || !after.has_picture();
    let mut out = json!({
        "step": step,
        "action": action,
        "window": window,
        "before": half(before),
        "after": half(after),
        // True only when both pictures exist and the pHash says the window did
        // not move. One side missing is "unknown", not "changed".
        "changed": match (before.path.is_some() && after.path.is_some(), before.changed, after.changed) {
            (true, Some(b), Some(a)) => b || a,
            _ => false,
        },
    });
    if missing {
        out["capture_unavailable"] = json!(true);
        let mut reasons: Vec<&str> = Vec::new();
        for shot in [before, after] {
            if !shot.has_picture() {
                if let Some(reason) = shot.reason {
                    if !reasons.contains(&reason) {
                        reasons.push(reason);
                    }
                }
            }
        }
        out["reasons"] = json!(reasons);
    }
    out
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

/// The store-era shape of a shot (`/timeline/shot/<id>`). Not what the task tier
/// emits today: there is no store, so `shots_json` above carries the file path
/// instead. Kept because [`crate::api`] is the contract the store must satisfy.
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

    // ---- the task tier, driven by a fake capture -------------------------

    use crate::capture::{Capture, CaptureError, Frame, WindowRef};
    use std::cell::RefCell;
    use std::rc::Rc;
    use std::time::Instant;

    /// Records every call, so a test can hold the order of operations, and
    /// hands back a 2×2 picture or the error it was told to produce.
    struct FakeCapture {
        calls: Rc<RefCell<Vec<&'static str>>>,
        error: Option<CaptureError>,
    }

    impl FakeCapture {
        fn frame(&self) -> Frame {
            Frame {
                width: 2,
                height: 2,
                bgra: vec![9u8; 16],
                dpi_scale: 1.0,
                taken_at: Instant::now(),
                backend: crate::capture::Backend::BitBlt,
                title: "设置".to_string(),
                process: "SystemSettings.exe".to_string(),
            }
        }
    }

    impl Capture for FakeCapture {
        fn window(&mut self, _target: &WindowRef) -> Result<Frame, CaptureError> {
            self.calls.borrow_mut().push("window");
            match &self.error {
                Some(err) => Err(err.clone()),
                None => Ok(self.frame()),
            }
        }
        fn desktop(&mut self) -> Result<Frame, CaptureError> {
            self.calls.borrow_mut().push("desktop");
            match &self.error {
                Some(err) => Err(err.clone()),
                None => Ok(self.frame()),
            }
        }
    }

    fn target() -> WindowRef {
        WindowRef {
            hwnd: 1234,
            title: "设置".to_string(),
            process: "SystemSettings.exe".to_string(),
            minimized: false,
        }
    }

    fn root(tag: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("tako-shots-{tag}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        dir
    }

    fn task_privacy() -> Privacy {
        let mut privacy = Privacy::default();
        privacy.enabled = true;
        privacy.paused = false;
        privacy
    }

    fn recorder<'a>(
        privacy: &'a Privacy,
        capture: &'a mut ChainCapture,
        ocr: &'a mut OcrProcess,
        uia: &'a mut UiaText,
        dir: &std::path::Path,
    ) -> StepRecorder<'a> {
        StepRecorder::new(privacy, capture, ocr, uia, dir.to_path_buf())
    }

    #[test]
    fn one_action_takes_exactly_two_frames_in_order_and_writes_both() {
        let calls = Rc::new(RefCell::new(Vec::new()));
        let mut capture = ChainCapture {
            desktop: Box::new(FakeCapture { calls: calls.clone(), error: None }),
            window: Box::new(FakeCapture { calls: calls.clone(), error: None }),
            last_backend: None,
        };
        let privacy = task_privacy();
        let mut ocr = OcrProcess::new(std::path::PathBuf::from("no-ocr-in-this-test"));
        let mut uia = UiaText::new();
        let dir = root("order");
        let mut rec = recorder(&privacy, &mut capture, &mut ocr, &mut uia, &dir);

        let before = rec.before(&target(), "before");
        // What the action would do lives between these two calls; the fake does
        // not care, which is the point: the recorder must not need to know.
        let after = rec.after(&target(), "after");

        assert_eq!(*calls.borrow(), vec!["window", "window"], "a shot is not two shots");
        assert!(before.has_picture() && after.has_picture());
        assert_eq!((before.width, before.height), (2, 2));
        assert!(std::path::Path::new(before.path.as_deref().unwrap()).is_file());
        assert!(std::path::Path::new(after.path.as_deref().unwrap()).is_file());
        assert_ne!(before.path, after.path, "before and after never share a file");

        let shots = shots_json(1, "mark", "设置", &before, &after);
        assert_eq!(shots["step"], 1);
        assert_eq!(shots["action"], "mark");
        assert_eq!(shots["window"], "设置");
        assert_eq!(shots["before"]["available"], true);
        assert_eq!(shots["after"]["available"], true);
        assert!(shots["before"]["bytes"].as_u64().unwrap() > 0);
        assert!(shots["before"]["phash"].as_str().unwrap().len() > 4);
        assert!(shots.get("capture_unavailable").is_none());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_refused_capture_becomes_capture_unavailable_with_the_reason() {
        let calls = Rc::new(RefCell::new(Vec::new()));
        let mut capture = ChainCapture {
            desktop: Box::new(FakeCapture { calls: calls.clone(), error: Some(CaptureError::Minimized) }),
            window: Box::new(FakeCapture { calls: calls.clone(), error: Some(CaptureError::Minimized) }),
            last_backend: None,
        };
        let privacy = task_privacy();
        let mut ocr = OcrProcess::new(std::path::PathBuf::from("no-ocr-in-this-test"));
        let mut uia = UiaText::new();
        let dir = root("minimized");
        let mut rec = recorder(&privacy, &mut capture, &mut ocr, &mut uia, &dir);

        let before = rec.before(&target(), "before");
        let after = rec.after(&target(), "after");
        assert!(!before.has_picture(), "no picture, and no file claiming one");
        assert_eq!(before.reason, Some("minimized"));

        let shots = shots_json(2, "mark", "设置", &before, &after);
        assert_eq!(shots["before"]["available"], false);
        assert_eq!(shots["before"]["reason"], "minimized");
        assert_eq!(shots["after"]["available"], false);
        assert_eq!(shots["capture_unavailable"], true);
        assert_eq!(shots["reasons"][0], "minimized");
        assert_eq!(shots["changed"], false, "unknown is not changed");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn privacy_off_costs_nothing_and_says_so() {
        let calls = Rc::new(RefCell::new(Vec::new()));
        let mut capture = ChainCapture {
            desktop: Box::new(FakeCapture { calls: calls.clone(), error: None }),
            window: Box::new(FakeCapture { calls: calls.clone(), error: None }),
            last_backend: None,
        };
        let privacy = Privacy::default(); // enabled: false
        let mut ocr = OcrProcess::new(std::path::PathBuf::from("no-ocr-in-this-test"));
        let mut uia = UiaText::new();
        let dir = root("off");
        let mut rec = recorder(&privacy, &mut capture, &mut ocr, &mut uia, &dir);

        let before = rec.before(&target(), "before");
        assert_eq!(before.reason, Some("off"));
        assert!(calls.borrow().is_empty(), "the gate runs before the capture, so nothing is grabbed");
        let shots = shots_json(3, "mark", "设置", &before, &before);
        assert_eq!(shots["capture_unavailable"], true);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_blacklisted_window_is_not_looked_at() {
        let mut privacy = task_privacy();
        privacy.blacklist.push(crate::policy::BlacklistEntry::title("密码"));
        let calls = Rc::new(RefCell::new(Vec::new()));
        let mut capture = ChainCapture {
            desktop: Box::new(FakeCapture { calls: calls.clone(), error: None }),
            window: Box::new(FakeCapture { calls: calls.clone(), error: None }),
            last_backend: None,
        };
        let mut ocr = OcrProcess::new(std::path::PathBuf::from("no-ocr-in-this-test"));
        let mut uia = UiaText::new();
        let dir = root("blacklist");
        let mut rec = recorder(&privacy, &mut capture, &mut ocr, &mut uia, &dir);
        let mut t = target();
        t.title = "密码 - 设置".to_string();
        let taken = rec.before(&t, "before");
        assert_eq!(taken.reason, Some("blacklist"));
        assert!(calls.borrow().is_empty());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn a_frame_that_cannot_be_written_is_not_reported_as_evidence() {
        let calls = Rc::new(RefCell::new(Vec::new()));
        let mut capture = ChainCapture {
            desktop: Box::new(FakeCapture { calls: calls.clone(), error: None }),
            window: Box::new(FakeCapture { calls: calls.clone(), error: None }),
            last_backend: None,
        };
        let privacy = task_privacy();
        let mut ocr = OcrProcess::new(std::path::PathBuf::from("no-ocr-in-this-test"));
        let mut uia = UiaText::new();
        // A file where the directory should be: create_dir_all fails.
        let dir = root("nowrite");
        std::fs::write(&dir, b"not a directory").unwrap();
        let mut rec = recorder(&privacy, &mut capture, &mut ocr, &mut uia, &dir);
        let taken = rec.before(&target(), "before");
        assert!(!taken.has_picture());
        assert_eq!(taken.reason, Some("not_written"));
        assert!(taken.phash.is_some(), "the frame was real; only the file is missing");
        let shots = shots_json(4, "mark", "设置", &taken, &taken);
        assert_eq!(shots["capture_unavailable"], true);
        assert_eq!(shots["reasons"][0], "not_written");
        let _ = std::fs::remove_file(&dir);
    }
}

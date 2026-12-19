//! The timeline: what Tako saw while it was working.
//!
//! Two tiers, deliberately kept apart (see `docs/TIMELINE.md`):
//!
//! - **Task tier** (first, default): while the hands are acting on a window,
//!   take one frame before the action and one after, and hang both off the step
//!   that is already being reported to the brain (`/agent/job` → `steps[i].shots`)
//!   and to ACP (`tool_call` → `_meta.shots`). Cost is nearly zero because the
//!   window handle and the element rect are already in hand.
//! - **Ambient tier** (later, opt-in only): resident, low-frequency capture,
//!   segmented into stretches, summarised per day. Separate process, separate
//!   storage budget, separate privacy work.
//!
//! Why this directory is not declared in `main.rs`: this batch is the shape, not
//! the wiring. Nothing here is compiled or reachable from the app until
//! `mod recorder;` is added to `main.rs` — which happens only after the tier
//! passes the on-machine acceptance run. `hands.rs`, `goo.rs` and `main.rs` are
//! untouched by this batch on purpose, so the current build keeps working.
//!
//! Layout:
//!
//! | module | what lives there |
//! | --- | --- |
//! | `capture` | the three backends and the fallback chain (DXGI → WGC → BitBlt) |
//! | `text` | UIA-first text, RapidOCR in its own process as the fallback |
//! | `phash` | dHash, the thing that decides whether a frame is worth keeping |
//! | `policy` | tier switch, app blacklist, pause state — the four privacy rules |
//! | `store` | SQLite (WAL) metadata + bucketed PNG files + the ring buffer |
//! | `event` | the JSON Lines the recorder emits (`--json-stream`) |
//! | `api` | the four `/timeline/*` request/response shapes |
//! | `runner` | the resident process that ties the above together |
//! | `win_capture` | the GDI half of `capture`: `PrintWindow`, `BitBlt`, the DIB dance |
//! | `device` | future: Device/Runner split, E2E only. Not implemented. |
//!
//! Nothing here reads the clock the wall-clock way or touches a global: every
//! module takes what it needs, so the tier can be tested without the app.

pub mod api;
pub mod capture;
pub mod device;
pub mod event;
pub mod phash;
pub mod policy;
pub mod runner;
pub mod store;
pub mod text;
pub mod win_capture;

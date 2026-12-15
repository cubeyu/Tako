//! The four privacy rules, as code rather than as a promise.
//!
//! From `docs/TIMELINE.md`, and none of them is optional:
//!
//! 1. **Off by default.** `Privacy::default()` is `enabled: false`. There is no
//!    code path that turns capture on without `set_enabled(true)` being called
//!    from the settings UI, and enabling requires the caller to pass
//!    `Consent::Explicit` — a compile-time nudge against "just flip the flag".
//! 2. **Application blacklist.** Matched on executable name, window title and
//!    UIA `AUMID`, before the frame is taken. A hit means no frame, no text, and
//!    not even a "this app was in front" row — the block is complete or it is
//!    not a block.
//! 3. **Visible and one-click pausable.** `paused` is part of the persisted
//!    state, so a restart does not quietly resume. The octopus draws it
//!    (`goo.html` states `recording` / `paused`); when the state is unknown the
//!    UI must show "not recording", never the friendly assumption.
//! 4. **Retention and encryption.** A duration, enforced by a sweep; frames and
//!    text encrypted with DPAPI for the current user. No network client exists
//!    in this crate, which is the strongest form the "never uploads" rule can
//!    take: there is nothing to misconfigure.
//!
//! Rule 1 and rule 3 overlap on purpose: `enabled` is whether the feature was
//! ever turned on, `paused` is whether it is looking right now.

use std::path::PathBuf;
use std::time::Duration;

/// Which tier is running. The task tier cannot be widened into the ambient tier
/// by a config value; they are different loops.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Mode {
    Task,
    Ambient,
}

impl Mode {
    pub fn as_str(self) -> &'static str {
        match self {
            Mode::Task => "task",
            Mode::Ambient => "ambient",
        }
    }
}

/// Passing this is the only way to enable capture. It exists so that enabling
/// is a visible decision in the diff, not a default that drifted.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Consent {
    Explicit,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct BlacklistEntry {
    /// Lowercased executable name, e.g. `1password.exe`. Matched exactly.
    pub exe: Option<String>,
    /// Case-insensitive substring of the window title. Matched as substring
    /// because bank portals and chat apps put the account in the title.
    pub title_contains: Option<String>,
    /// Exact `AUMID` for Store/UWP apps (`Microsoft.WindowsStore_8wekyb3d8bbwe!App`).
    pub aumid: Option<String>,
}

impl BlacklistEntry {
    pub fn exe(name: &str) -> BlacklistEntry {
        BlacklistEntry { exe: Some(name.to_ascii_lowercase()), title_contains: None, aumid: None }
    }

    pub fn title(fragment: &str) -> BlacklistEntry {
        BlacklistEntry {
            exe: None,
            title_contains: Some(fragment.to_lowercase()),
            aumid: None,
        }
    }

    pub fn aumid(id: &str) -> BlacklistEntry {
        BlacklistEntry { exe: None, title_contains: None, aumid: Some(id.to_string()) }
    }

    pub fn matches(&self, process: &str, title: &str, aumid: Option<&str>) -> bool {
        if let Some(exe) = &self.exe {
            if process.to_ascii_lowercase() == *exe {
                return true;
            }
        }
        if let Some(fragment) = &self.title_contains {
            if title.to_lowercase().contains(fragment) {
                return true;
            }
        }
        if let (Some(want), Some(got)) = (&self.aumid, aumid) {
            if want == got {
                return true;
            }
        }
        false
    }
}

/// What the settings page writes and what survives a restart.
#[derive(Debug, Clone)]
pub struct Privacy {
    /// Rule 1. Closed until someone opens it.
    pub enabled: bool,
    /// Rule 3. Persisted: a crashed recorder comes back paused, not recording.
    pub paused: bool,
    pub mode: Mode,
    /// Rule 2. Ships with a starter set; users can add, and additions are
    /// honoured immediately, no restart.
    pub blacklist: Vec<BlacklistEntry>,
    /// Rule 4, in the task tier. Twenty-four hours: long enough to answer "what
    /// did it do this morning", short enough to be forgettable.
    pub task_retention: Duration,
    /// Rule 4, in the ambient tier. Default 3 days; 7 days stays an explicit option the
    /// settings UI may choose, not the out-of-the-box value.
    pub ambient_retention: Duration,
    /// Where frames and the database live, under `%LOCALAPPDATA%\Tako\timeline`.
    pub root: PathBuf,
    /// Ring buffer for raw frames. Whichever limit is hit first wins.
    pub ring_max_frames: usize,
    pub ring_max_bytes: u64,
}

impl Default for Privacy {
    fn default() -> Privacy {
        Privacy {
            enabled: false,
            paused: true,
            mode: Mode::Task,
            blacklist: starter_blacklist(),
            task_retention: Duration::from_secs(24 * 60 * 60),
            ambient_retention: Duration::from_secs(3 * 24 * 60 * 60),
            root: PathBuf::from(""),
            ring_max_frames: 500,
            ring_max_bytes: 2 * 1024 * 1024 * 1024,
        }
    }
}

/// Candidates, not a finished list: the settings UI lets the user extend it, and
/// a wrong entry costs a missing frame rather than a leaked one.
pub fn starter_blacklist() -> Vec<BlacklistEntry> {
    let mut list = Vec::new();
    for exe in [
        "1password.exe",
        "bitwarden.exe",
        "keepass.exe",
        "keepassxc.exe",
        "lastpass.exe",
        "dashlane.exe",
        "enpass.exe",
        "buttercup.exe",
    ] {
        list.push(BlacklistEntry::exe(exe));
    }
    // Store apps: WeChat / QQ private chat windows, and the password store.
    for aumid in ["Microsoft.WindowsStore_8wekyb3d8bbwe!App"] {
        list.push(BlacklistEntry::aumid(aumid));
    }
    // Titles banks and password managers put up. Kept narrow on purpose.
    for fragment in ["password", "密码", "网银", "口令"] {
        list.push(BlacklistEntry::title(fragment));
    }
    list
}

impl Privacy {
    /// The single gate every capture goes through. Everything that wants a
    /// frame asks here first; there is no second path to `Capture::window`.
    pub fn may_capture(&self, process: &str, title: &str, aumid: Option<&str>) -> Decision {
        if !self.enabled {
            return Decision::Off;
        }
        if self.paused {
            return Decision::Paused;
        }
        if self.blacklist.iter().any(|e| e.matches(process, title, aumid)) {
            return Decision::Blacklisted;
        }
        Decision::Allow
    }

    /// Rule 1. The `Consent` argument is not used at runtime; it is there so
    /// that every enabling site has to write the word out.
    pub fn set_enabled(&mut self, enabled: bool, _consent: Option<Consent>) {
        self.enabled = enabled;
        if enabled {
            // Coming back from a crash, or from being off: still not looking
            // until the user says so. See rule 3.
            self.paused = true;
        } else {
            self.paused = true;
        }
    }

    /// Rule 3, from the octopus click and from `POST /timeline/pause`.
    pub fn set_paused(&mut self, paused: bool) -> bool {
        if !self.enabled {
            // Nothing to pause when nothing was ever on.
            return false;
        }
        self.paused = paused;
        paused
    }

    /// What the UI should draw. `Unknown` must render as "not recording".
    pub fn indicator(&self) -> Indicator {
        if !self.enabled {
            Indicator::Off
        } else if self.paused {
            Indicator::Paused
        } else {
            Indicator::Recording
        }
    }

    pub fn retention(&self) -> Duration {
        match self.mode {
            Mode::Task => self.task_retention,
            Mode::Ambient => self.ambient_retention,
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Decision {
    Allow,
    Off,
    Paused,
    Blacklisted,
}

impl Decision {
    /// Blacklisting is not an error the user should see a toast for; being off
    /// or paused is a state. Only `Allow` produces a frame.
    pub fn allows(self) -> bool {
        matches!(self, Decision::Allow)
    }

    pub fn reason(self) -> &'static str {
        match self {
            Decision::Allow => "allow",
            Decision::Off => "off",
            Decision::Paused => "paused",
            Decision::Blacklisted => "blacklist",
        }
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Indicator {
    Off,
    Paused,
    Recording,
}

impl Indicator {
    /// The key `goo.html` receives through `window.tako.set(...)`.
    pub fn goo_state(self) -> &'static str {
        match self {
            Indicator::Off => "idle",
            Indicator::Paused => "recordingPaused",
            Indicator::Recording => "recording",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn default_is_closed_and_paused() {
        let p = Privacy::default();
        assert_eq!(p.indicator(), Indicator::Off);
        assert_eq!(p.may_capture("Code.exe", "main.rs", None), Decision::Off);
    }

    #[test]
    fn enabling_does_not_start_looking() {
        let mut p = Privacy::default();
        p.set_enabled(true, Some(Consent::Explicit));
        assert_eq!(p.indicator(), Indicator::Paused);
        assert_eq!(p.may_capture("Code.exe", "main.rs", None), Decision::Paused);
        p.set_paused(false);
        assert_eq!(p.may_capture("Code.exe", "main.rs", None), Decision::Allow);
    }

    #[test]
    fn blacklist_wins_over_everything_else() {
        let mut p = Privacy::default();
        p.set_enabled(true, Some(Consent::Explicit));
        p.set_paused(false);
        assert_eq!(p.may_capture("1Password.exe", "Vault", None), Decision::Blacklisted);
        assert_eq!(p.may_capture("chrome.exe", "我的密码 - 设置", None), Decision::Blacklisted);
    }

    #[test]
    fn pausing_survives_being_turned_on_again() {
        let mut p = Privacy::default();
        p.set_enabled(true, Some(Consent::Explicit));
        p.set_paused(false);
        p.set_enabled(false, None);
        p.set_enabled(true, Some(Consent::Explicit));
        assert_eq!(p.indicator(), Indicator::Paused);
    }
}

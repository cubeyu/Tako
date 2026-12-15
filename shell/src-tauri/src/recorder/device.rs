//! Reserved: the Device side, which does not exist yet and is not implemented.
//!
//! The shape comes from lorca: **Runner** and **Device** are different things.
//!
//! - **Runner** is this machine. It captures, reads text, hashes, stores. All of
//!   the permissions and all of the risk live here.
//! - **Device** is any other endpoint — a phone, a second laptop. It only reads
//!   what the Runner already decided to keep. It never captures, never enables
//!   anything, never lifts a pause.
//!
//! The rule that must not be traded away later: **if a timeline ever leaves this
//! machine, it leaves encrypted end to end.** X25519 to agree a key,
//! XChaCha20-Poly1305 to seal the payload, a relay that only ever holds
//! ciphertext. A server that can read the frames is the same product decision as
//! uploading them, whatever the privacy page says.
//!
//! Why the file exists at all, given nothing here runs: writing the boundary down
//! before the code is what stops "let's just sync it through the account" from
//! looking like a small feature later. The traits below are the boundary. Today
//! the only implementation is [`LocalOnly`].

use std::time::SystemTime;

use crate::api::{SpanResponse, TodayResponse};

/// A read-only view of the timeline, as a remote endpoint would see it.
pub trait TimelineDevice {
    /// Same answer as `GET /timeline/today`, scoped to whatever the pairing
    /// allows. May be narrower than the local view; never wider.
    fn today(&self) -> Result<TodayResponse, DeviceError>;

    /// Same as `GET /timeline/span`, paged the same way.
    fn span(&self, from: SystemTime, to: SystemTime) -> Result<SpanResponse, DeviceError>;

    /// A frame's bytes. On the local side this is the file; on the remote side it
    /// is a decrypted payload — and it must be decrypted on the Device, from a
    /// key the Runner never sends in the clear.
    fn shot(&self, id: i64) -> Result<Vec<u8>, DeviceError>;
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum DeviceError {
    /// Nothing to pair with, and no intention of inventing one yet.
    NotImplemented,
    NotPaired,
    /// The payload arrived but did not authenticate. Never degrade to "read it
    /// anyway".
    BadCiphertext,
}

/// The only implementation for now: there is no Device. Everything answers
/// `NotImplemented`, which is the honest answer and also the one that keeps a
/// caller from half-working.
pub struct LocalOnly;

impl TimelineDevice for LocalOnly {
    fn today(&self) -> Result<TodayResponse, DeviceError> {
        Err(DeviceError::NotImplemented)
    }

    fn span(&self, _from: SystemTime, _to: SystemTime) -> Result<SpanResponse, DeviceError> {
        Err(DeviceError::NotImplemented)
    }

    fn shot(&self, _id: i64) -> Result<Vec<u8>, DeviceError> {
        Err(DeviceError::NotImplemented)
    }
}

/// The handshake that a future pairing would use, spelled out so the parameters
/// are decided now rather than at 2 a.m. during the implementation.
pub struct E2ePlan {
    /// X25519: ephemeral on both sides, one long-term identity key on the Runner.
    pub key_exchange: &'static str,
    /// XChaCha20-Poly1305: 24-byte nonce is what makes random nonces safe, which
    /// is what makes a stateless relay possible.
    pub cipher: &'static str,
    /// The relay forwards opaque blobs. It holds no key and sees no metadata
    /// beyond routing.
    pub relay_sees: &'static str,
}

pub const E2E: E2ePlan = E2ePlan {
    key_exchange: "X25519 (ephemeral-ephemeral, authenticated by the Runner identity key)",
    cipher: "XChaCha20-Poly1305",
    relay_sees: "ciphertext length and routing tag only",
};

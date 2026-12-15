//! dHash: the cheap question "is this the same picture as last time?".
//!
//! 64 bits, computed by comparing neighbouring pixels of a 9×8 grayscale
//! downsample. It is not meant to recognise content — only to notice that
//! nothing moved, which is the difference between a timeline and a screenshot
//! dump.
//!
//! Two places it earns its keep:
//!
//! - **Ambient tier**: a 1-in-5s probe is worthless if every probe is written.
//!   Only a frame whose distance from the previous one exceeds the threshold
//!   reaches the disk.
//! - **Task tier**: if `before` and `after` of a step hash the same, the action
//!   changed nothing on screen. That is a finding, not a gap: a click that
//!   "worked" without the picture moving is worth saying out loud.
//!
//! The threshold is a starting value, not a truth: 6 on 64 bits tolerates
//! antialiasing and cursor drift, and still catches a dialog opening. Where it
//! turns out wrong on the machine, change `DEFAULT_THRESHOLD` and record the
//! number in the acceptance run.

use crate::capture::Frame;

/// 64 bits, kept opaque. `Display` prints lowercase hex, which is what the
/// database column and the event stream carry.
#[derive(Debug, Clone, Copy, PartialEq, Eq, Hash)]
pub struct Hash(pub u64);

impl Hash {
    pub fn to_hex(self) -> String {
        format!("{:016x}", self.0)
    }

    pub fn from_hex(text: &str) -> Option<Hash> {
        u64::from_str_radix(text.trim(), 16).ok().map(Hash)
    }
}

/// Starting value. See the module docs before touching it.
pub const DEFAULT_THRESHOLD: u32 = 6;

/// The grid: 9 columns so there are 8 neighbour comparisons per row, 8 rows.
const GRID_W: u32 = 9;
const GRID_H: u32 = 8;

pub fn dhash(frame: &Frame) -> Hash {
    let mut bits = 0u64;
    let mut bit = 0u32;
    for y in 0..GRID_H {
        for x in 0..GRID_W - 1 {
            let left = luma_at(frame, x, y);
            let right = luma_at(frame, x + 1, y);
            if left > right {
                bits |= 1u64 << bit;
            }
            bit += 1;
        }
    }
    Hash(bits)
}

/// Nearest-neighbour sample of the frame at grid position (gx, gy), turned into
/// luma. Nearest neighbour on purpose: interpolation would smooth away exactly
/// the small local differences the hash is looking for, and it costs more.
fn luma_at(frame: &Frame, gx: u32, gy: u32) -> u8 {
    if frame.width == 0 || frame.height == 0 {
        return 0;
    }
    let px = (gx * frame.width / GRID_W).min(frame.width - 1);
    let py = (gy * frame.height / GRID_H).min(frame.height - 1);
    match frame.pixel(px, py) {
        // BT.601 weights on integer maths: no float, no library, same answer
        // on every machine.
        Some([b, g, r, _]) => ((r as u32 * 77 + g as u32 * 151 + b as u32 * 28) >> 8) as u8,
        None => 0,
    }
}

/// Hamming distance between two hashes.
pub fn distance(a: Hash, b: Hash) -> u32 {
    (a.0 ^ b.0).count_ones()
}

/// Did the picture change enough to be a different picture?
///
/// `previous == None` is always a change: the first frame of a run is the
/// baseline, and the baseline gets stored.
pub fn changed(previous: Option<Hash>, now: Hash, threshold: u32) -> bool {
    match previous {
        None => true,
        Some(prev) => distance(prev, now) > threshold,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::capture::{Backend, Frame};
    use std::time::Instant;

    fn solid(w: u32, h: u32, luma: u8) -> Frame {
        Frame {
            width: w,
            height: h,
            bgra: vec![luma; (w * h * 4) as usize],
            dpi_scale: 1.0,
            taken_at: Instant::now(),
            backend: Backend::BitBlt,
            title: String::new(),
            process: String::new(),
        }
    }

    #[test]
    fn flat_frames_hash_the_same() {
        let a = dhash(&solid(90, 80, 30));
        let b = dhash(&solid(180, 160, 30));
        assert_eq!(distance(a, b), 0);
        assert!(!changed(Some(a), b, DEFAULT_THRESHOLD));
    }

    #[test]
    fn first_frame_always_counts() {
        let a = dhash(&solid(90, 80, 200));
        assert!(changed(None, a, DEFAULT_THRESHOLD));
    }

    #[test]
    fn hex_round_trips() {
        let h = Hash(0x9f3c2a1b0c0d0e0f);
        assert_eq!(Hash::from_hex(&h.to_hex()), Some(h));
    }
}

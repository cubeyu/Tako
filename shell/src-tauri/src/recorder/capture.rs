//! Getting a picture of one window, with three ways down.
//!
//! The order is fixed and is not a tuning knob:
//!
//! 1. `DXGI Desktop Duplication` — desktop level, hardware-composited, fast.
//!    Grabs the whole desktop; the window rect is cropped out of it.
//! 2. `Windows.Graphics.Capture` — window level. Only when (1) is unavailable
//!    for the adapter. It draws a system toast / yellow border on Windows 10,
//!    which is exactly why it is not first.
//! 3. `BitBlt` — last resort. Slow, and may hand back a black frame for windows
//!    that composite on the GPU; a black frame is an error here, not a picture.
//!
//! Two facts already paid for on the machine, written down so nobody retries
//! them:
//!
//! - **A minimised window cannot be captured by any of the three.** Not with
//!   `PrintWindow`, not with `DWM` thumbnails, not by restoring it for a frame
//!   and putting it back (that steals focus and flickers). The answer is
//!   `CaptureError::Minimized`, and upstream must render that as "no evidence
//!   for this step" — never as a blank picture.
//! - A full-screen exclusive D3D app takes the desktop duplication away from us
//!   while it runs; the chain falls to (3) and usually returns black. Same rule:
//!   report, do not fake.
//!
//! Frames are handed back as 32-bit BGRA, top-down, no row padding, so every
//! consumer below (hash, crop, encode) can index it with plain arithmetic.

use std::time::Instant;

/// Which way down the chain produced this frame.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Backend {
    DxgiDuplication,
    WgcWindow,
    BitBlt,
}

impl Backend {
    /// The label that goes into the event stream and the `frames` row.
    pub fn as_str(self) -> &'static str {
        match self {
            Backend::DxgiDuplication => "dxgi",
            Backend::WgcWindow => "wgc",
            Backend::BitBlt => "bitblt",
        }
    }
}

/// One frame, ready for hashing, reading and storing.
#[derive(Debug, Clone)]
pub struct Frame {
    pub width: u32,
    pub height: u32,
    /// BGRA, row-major, top-down, stride == width * 4.
    pub bgra: Vec<u8>,
    /// The window's DPI scale (1.0 = 96 dpi). Kept so a 150% screen does not
    /// silently produce a blurry thumbnail that looks like a bug.
    pub dpi_scale: f32,
    pub taken_at: Instant,
    pub backend: Backend,
    /// Window identity at capture time; the row keeps this even after the
    /// window is gone.
    pub title: String,
    pub process: String,
}

impl Frame {
    pub fn pixel(&self, x: u32, y: u32) -> Option<[u8; 4]> {
        if x >= self.width || y >= self.height {
            return None;
        }
        let i = ((y * self.width + x) * 4) as usize;
        self.bgra.get(i..i + 4).map(|p| [p[0], p[1], p[2], p[3]])
    }

    /// True when every sampled pixel is black — the symptom of a `BitBlt` fall
    /// back onto a GPU-composited window. Sampled, not scanned: a 4K frame has
    /// 8 M pixels and this runs on the capture thread.
    pub fn looks_black(&self) -> bool {
        let step = (self.width * self.height / 4096).max(1);
        let mut i = 0u32;
        while i < self.width * self.height {
            let x = i % self.width;
            let y = i / self.width;
            if let Some([b, g, r, _]) = self.pixel(x, y) {
                if b > 8 || g > 8 || r > 8 {
                    return false;
                }
            }
            i += step;
        }
        true
    }
}

/// One frame as a 32-bit BMP file image, bottom-up, no row padding (32 bpp is
/// already 4-byte aligned). BMP rather than PNG on purpose: encoding PNG needs a
/// compressor, and the task tier's job is to leave a file a person can open, not
/// to be small. A 1280x800 frame is ~4 MB, which is why the retention sweep owns
/// these files and not the ring buffer.
pub fn encode_bmp(frame: &Frame) -> Vec<u8> {
    let row = frame.width as usize * 4;
    let image = row * frame.height as usize;
    let mut out = Vec::with_capacity(54 + image);
    out.extend_from_slice(b"BM");
    out.extend_from_slice(&((54 + image) as u32).to_le_bytes());
    out.extend_from_slice(&0u32.to_le_bytes()); // two reserved words
    out.extend_from_slice(&54u32.to_le_bytes()); // pixel data starts right after the headers
    // BITMAPINFOHEADER
    out.extend_from_slice(&40u32.to_le_bytes());
    out.extend_from_slice(&(frame.width as i32).to_le_bytes());
    // Positive height: bottom-up, which is what every BMP reader expects.
    out.extend_from_slice(&(frame.height as i32).to_le_bytes());
    out.extend_from_slice(&1u16.to_le_bytes()); // planes
    out.extend_from_slice(&32u16.to_le_bytes()); // bits per pixel
    out.extend_from_slice(&0u32.to_le_bytes()); // BI_RGB
    out.extend_from_slice(&(image as u32).to_le_bytes());
    out.extend_from_slice(&2835i32.to_le_bytes()); // 72 dpi, both axes
    out.extend_from_slice(&2835i32.to_le_bytes());
    out.extend_from_slice(&0u32.to_le_bytes()); // palette
    out.extend_from_slice(&0u32.to_le_bytes()); // important colours
    if row > 0 {
        for y in (0..frame.height).rev() {
            let start = y as usize * row;
            out.extend_from_slice(&frame.bgra[start..start + row]);
        }
    }
    out
}

/// A window to look at. `hwnd` is the only thing the OS needs; the labels ride
/// along so a frame is still identifiable after the window dies.
#[derive(Debug, Clone)]
pub struct WindowRef {
    pub hwnd: isize,
    pub title: String,
    pub process: String,
    pub minimized: bool,
}

/// Why there is no picture. Every variant becomes a `t:"error"` event with
/// `capture_unavailable` — the caller is expected to say so, not to paper over
/// it with a blank frame.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CaptureError {
    /// The one case nothing can fix. See the module docs.
    Minimized,
    WindowGone,
    /// `BitBlt` returned an all-black surface.
    BlackFrame,
    /// The window is layered / protected (DRM, some secure desktops).
    Unsupported(String),
    Backend(String),
}

impl CaptureError {
    pub fn code(&self) -> &'static str {
        match self {
            CaptureError::Minimized => "minimized",
            CaptureError::WindowGone => "window_gone",
            CaptureError::BlackFrame => "black_frame",
            CaptureError::Unsupported(_) => "unsupported",
            CaptureError::Backend(_) => "backend_error",
        }
    }

    /// Whether walking further down the chain could still produce a frame.
    pub fn worth_retrying(&self) -> bool {
        matches!(self, CaptureError::Backend(_) | CaptureError::BlackFrame)
    }
}

pub trait Capture {
    /// The client area of one window — what the task tier always wants.
    fn window(&mut self, target: &WindowRef) -> Result<Frame, CaptureError>;
    /// The whole desktop — only the ambient tier and DXGI's own first step.
    fn desktop(&mut self) -> Result<Frame, CaptureError>;
}

/// The chain, in the order written at the top of this file.
///
/// `crop_to` is where the window rect gets cut out of a desktop-sized frame;
/// keeping it separate means the crop can be tested with a synthetic buffer and
/// no display at all.
pub struct ChainCapture {
    pub desktop: Box<dyn Capture>,
    pub window: Box<dyn Capture>,
    pub last_backend: Option<Backend>,
}

impl ChainCapture {
    pub fn window_or_desktop(&mut self, target: &WindowRef) -> Result<Frame, CaptureError> {
        if target.minimized {
            return Err(CaptureError::Minimized);
        }
        let attempt = self.window.window(target);
        match attempt {
            Ok(frame) => {
                self.last_backend = Some(frame.backend);
                Ok(frame)
            }
            Err(err) if err.worth_retrying() => {
                let attempt = self.desktop.desktop();
                match attempt {
                    Ok(frame) => {
                        self.last_backend = Some(frame.backend);
                        Ok(frame)
                    }
                    Err(next) => Err(next),
                }
            }
            Err(err) => Err(err),
        }
    }
}

/// Crop a desktop frame down to a client rect given in physical pixels.
/// Kept free of `HWND` so it is testable off-machine.
pub fn crop(frame: &Frame, x: u32, y: u32, w: u32, h: u32) -> Result<Frame, CaptureError> {
    if x + w > frame.width || y + h > frame.height {
        return Err(CaptureError::Backend(format!(
            "crop {}x{}+{}+{} outside {}x{}",
            w, h, x, y, frame.width, frame.height
        )));
    }
    let mut bgra = Vec::with_capacity((w * h * 4) as usize);
    for row in y..y + h {
        let start = ((row * frame.width + x) * 4) as usize;
        bgra.extend_from_slice(&frame.bgra[start..start + (w * 4) as usize]);
    }
    Ok(Frame {
        width: w,
        height: h,
        bgra,
        dpi_scale: frame.dpi_scale,
        taken_at: frame.taken_at,
        backend: frame.backend,
        title: frame.title.clone(),
        process: frame.process.clone(),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::time::Instant;

    fn frame(width: u32, height: u32) -> Frame {
        let mut bgra = Vec::with_capacity((width * height * 4) as usize);
        // Row 0 is red, row 1 is green: enough to tell bottom-up from top-down.
        for y in 0..height {
            for _ in 0..width {
                if y == 0 {
                    bgra.extend_from_slice(&[0, 0, 255, 255]);
                } else {
                    bgra.extend_from_slice(&[0, 255, 0, 255]);
                }
            }
        }
        Frame {
            width,
            height,
            bgra,
            dpi_scale: 1.5,
            taken_at: Instant::now(),
            backend: Backend::BitBlt,
            title: "设置".to_string(),
            process: "SystemSettings.exe".to_string(),
        }
    }

    #[test]
    fn the_bmp_header_describes_the_frame() {
        let f = frame(3, 2);
        let bmp = encode_bmp(&f);
        assert_eq!(&bmp[0..2], b"BM");
        let total = u32::from_le_bytes(bmp[2..6].try_into().unwrap()) as usize;
        assert_eq!(total, bmp.len(), "the header's size is the file's size");
        assert_eq!(u32::from_le_bytes(bmp[10..14].try_into().unwrap()), 54);
        assert_eq!(i32::from_le_bytes(bmp[18..22].try_into().unwrap()), 3);
        assert_eq!(i32::from_le_bytes(bmp[22..26].try_into().unwrap()), 2);
        assert_eq!(u16::from_le_bytes(bmp[28..30].try_into().unwrap()), 32);
        assert_eq!(u32::from_le_bytes(bmp[34..38].try_into().unwrap()), 3 * 2 * 4);
    }

    #[test]
    fn the_pixels_are_written_bottom_up() {
        let f = frame(1, 2);
        let bmp = encode_bmp(&f);
        // First stored row is the frame's last row: green, not red.
        assert_eq!(&bmp[54..58], &[0, 255, 0, 255]);
        assert_eq!(&bmp[58..62], &[0, 0, 255, 255]);
    }

    #[test]
    fn a_zero_sized_frame_still_makes_a_valid_file() {
        let f = frame(0, 0);
        let bmp = encode_bmp(&f);
        assert_eq!(bmp.len(), 54);
        assert_eq!(u32::from_le_bytes(bmp[2..6].try_into().unwrap()) as usize, 54);
    }

    #[test]
    fn crop_keeps_the_asked_window_and_the_labels() {
        let f = frame(2, 2);
        let cut = crop(&f, 1, 1, 1, 1).unwrap();
        assert_eq!((cut.width, cut.height), (1, 1));
        assert_eq!(cut.title, "设置");
        assert!(crop(&f, 1, 1, 2, 1).is_err(), "outside the frame is an error, not a pad");
    }
}

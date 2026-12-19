//! The one capture backend this build carries: GDI.
//!
//! `capture.rs` owns the chain and the types; this file owns the calls into
//! Windows. The order inside a window shot is fixed:
//!
//! 1. `PrintWindow(PW_CLIENTONLY | PW_RENDERFULLCONTENT)` — works for most
//!    windows whether or not they are in front, does not flicker, does not
//!    steal focus.
//! 2. `BitBlt` from the window's own DC — the older path, still the only one
//!    that works for a few controls (and the only one for the desktop).
//!
//! What this file does **not** do: DXGI Desktop Duplication and
//! `Windows.Graphics.Capture`. Both need a session-level object and, in the
//! second case, paint the system's yellow capture border on Windows 10. They
//! are the next step down the chain, not this one, and nothing above cares:
//! `ChainCapture` asks `Capture::window` and gets either a frame or an error.
//!
//! A frame comes back 32-bit BGRA, top-down, `stride == width * 4`, which is
//! exactly what `capture::Frame` documents. The DIB is created bottom-up
//! (`biHeight > 0`) because that is what GDI fills; the rows are flipped on the
//! way out so nobody downstream has to know.
//!
//! Real-desktop behaviour (a black `BitBlt` on GPU-composited windows, a
//! minimised window, a 150% screen) is what `Frame::looks_black` and
//! `CaptureError` exist for; none of it can be exercised from a unit test.

use std::time::Instant;

use windows::Win32::Foundation::{HWND, RECT};
use windows::Win32::Graphics::Gdi::{
    BitBlt, CreateCompatibleDC, CreateDIBSection, DeleteDC, DeleteObject, GetDC, ReleaseDC,
    SelectObject, BITMAPINFO, BITMAPINFOHEADER, BI_RGB, DIB_RGB_COLORS, HDC, SRCCOPY,
};
use windows::Win32::UI::HiDpi::GetDpiForWindow;
use windows::Win32::Foundation::BOOL;
use windows::Win32::UI::WindowsAndMessaging::GetClientRect;

// `PrintWindow` is declared here rather than imported: the `windows` crate has
// moved it between modules across releases, and a re-export that vanished would
// break the build for a function whose signature has never changed.
#[link(name = "user32")]
extern "system" {
    fn PrintWindow(hwnd: HWND, hdcblt: HDC, nflags: u32) -> BOOL;
}

use crate::capture::{Backend, Capture, CaptureError, Frame, WindowRef};

/// `PW_CLIENTONLY`
const PW_CLIENT_ONLY: u32 = 0x0000_0001;
/// `PW_RENDERFULLCONTENT`: ask for DirectComposition content too, not just GDI.
const PW_RENDER_FULL_CONTENT: u32 = 0x0000_0002;

/// The GDI capture drawn from the live screen. One type for both halves of the
/// chain: `window()` and `desktop()` differ only in the handle they are handed.
#[derive(Debug, Clone, Copy, Default)]
pub struct GdiCapture;

impl GdiCapture {
    pub fn window() -> GdiCapture {
        GdiCapture
    }

    pub fn desktop() -> GdiCapture {
        GdiCapture
    }

    /// Copy `hwnd`'s client area (or the screen, when `hwnd` is null) into a
    /// top-down BGRA buffer. `use_print` selects `PrintWindow`; it is ignored
    /// for the desktop, which has no window to print.
    fn grab(&mut self, hwnd: HWND, use_print: bool, title: String, process: String)
        -> Result<Frame, CaptureError>
    {
        unsafe {
            let mut client = RECT::default();
            let screen = hwnd.0.is_null();
            if screen {
                // The desktop's own DC; its size comes from the screen rect.
                let dc = GetDC(HWND::default());
                if dc.0.is_null() {
                    return Err(CaptureError::Backend("GetDC(screen) returned null".into()));
                }
                let width = windows::Win32::UI::WindowsAndMessaging::GetSystemMetrics(
                    windows::Win32::UI::WindowsAndMessaging::SM_CXSCREEN,
                );
                let height = windows::Win32::UI::WindowsAndMessaging::GetSystemMetrics(
                    windows::Win32::UI::WindowsAndMessaging::SM_CYSCREEN,
                );
                let out = Self::blit(dc, 0, 0, width as u32, height as u32, title, process);
                let _ = ReleaseDC(HWND::default(), dc);
                return out;
            }
            if GetClientRect(hwnd, &mut client).is_err() {
                return Err(CaptureError::WindowGone);
            }
            let width = (client.right - client.left).max(0) as u32;
            let height = (client.bottom - client.top).max(0) as u32;
            if width == 0 || height == 0 {
                return Err(CaptureError::Minimized);
            }
            // The window's own DC: this is where BitBlt reads from and what
            // PrintWindow draws into.
            let dc = GetDC(hwnd);
            if dc.0.is_null() {
                return Err(CaptureError::Backend("GetDC(window) returned null".into()));
            }
            let result = if use_print {
                Self::print(hwnd, dc, width, height, title.clone(), process.clone())
                    .or_else(|_| Self::blit(dc, 0, 0, width, height, title, process))
            } else {
                Self::blit(dc, 0, 0, width, height, title, process)
            };
            let _ = ReleaseDC(hwnd, dc);
            result
        }
    }

    /// `PrintWindow` into a fresh DIB, then copy the DIB out.
    unsafe fn print(hwnd: HWND, dc: HDC, width: u32, height: u32, title: String, process: String)
        -> Result<Frame, CaptureError>
    {
        let (mem, dib, bits) = Self::dib(dc, width, height)?;
        let printed = PrintWindow(hwnd, mem, PW_CLIENT_ONLY | PW_RENDER_FULL_CONTENT);
        let out = if printed.0 == 0 {
            Err(CaptureError::Unsupported("PrintWindow refused".into()))
        } else {
            Ok(Self::collect(bits, width, height, hwnd, title, process))
        };
        let _ = DeleteObject(dib);
        let _ = DeleteDC(mem);
        out
    }

    /// `BitBlt` from `src` into a fresh DIB, then copy the DIB out.
    unsafe fn blit(src: HDC, x: i32, y: i32, width: u32, height: u32, title: String, process: String)
        -> Result<Frame, CaptureError>
    {
        let (mem, dib, bits) = Self::dib(src, width, height)?;
        let copied = BitBlt(mem, 0, 0, width as i32, height as i32, src, x, y, SRCCOPY);
        let out = match copied {
            Ok(()) => Ok(Self::collect(bits, width, height, HWND::default(), title, process)),
            Err(_) => Err(CaptureError::Backend("BitBlt failed".into())),
        };
        let _ = DeleteObject(dib);
        let _ = DeleteDC(mem);
        out
    }

    /// A top-down DIB of `width`×`height` and the memory DC that selected it.
    unsafe fn dib(src: HDC, width: u32, height: u32) -> Result<(HDC, windows::Win32::Graphics::Gdi::HBITMAP, *mut core::ffi::c_void), CaptureError> {
        if width == 0 || height == 0 {
            return Err(CaptureError::Minimized);
        }
        let mem = CreateCompatibleDC(src);
        if mem.0.is_null() {
            return Err(CaptureError::Backend("CreateCompatibleDC failed".into()));
        }
        let mut bmi = BITMAPINFO::default();
        bmi.bmiHeader.biSize = std::mem::size_of::<BITMAPINFOHEADER>() as u32;
        bmi.bmiHeader.biWidth = width as i32;
        // Positive: bottom-up, the way GDI fills it. `collect` flips the rows.
        bmi.bmiHeader.biHeight = height as i32;
        bmi.bmiHeader.biPlanes = 1;
        bmi.bmiHeader.biBitCount = 32;
        bmi.bmiHeader.biCompression = BI_RGB.0;
        let mut bits: *mut core::ffi::c_void = std::ptr::null_mut();
        let dib = match CreateDIBSection(src, &bmi, DIB_RGB_COLORS, &mut bits, None, 0) {
            Ok(dib) if !bits.is_null() => dib,
            _ => {
                let _ = DeleteDC(mem);
                return Err(CaptureError::Backend("CreateDIBSection failed".into()));
            }
        };
        SelectObject(mem, dib);
        Ok((mem, dib, bits))
    }

    /// DIB bits → `Frame`. The DIB is bottom-up; `Frame` is top-down.
    unsafe fn collect(
        bits: *mut core::ffi::c_void,
        width: u32,
        height: u32,
        hwnd: HWND,
        title: String,
        process: String,
    ) -> Frame {
        let stride = (width * 4) as usize;
        let mut bgra = vec![0u8; stride * height as usize];
        for row in 0..height as usize {
            // Source row 0 of the DIB is the bottom of the picture.
            let src = bits as *const u8;
            let from = src.add((height as usize - 1 - row) * stride);
            let to = bgra.as_mut_ptr().add(row * stride);
            std::ptr::copy_nonoverlapping(from, to, stride);
            // GDI leaves the alpha byte at 0 (BI_RGB has no alpha channel).
            // Opaque is the truth here: the desktop underneath was not blitted.
            for px in 0..width as usize {
                *to.add(px * 4 + 3) = 255;
            }
        }
        let dpi_scale = if hwnd.0.is_null() {
            1.0
        } else {
            let dpi = GetDpiForWindow(hwnd);
            if dpi == 0 { 1.0 } else { dpi as f32 / 96.0 }
        };
        Frame {
            width,
            height,
            bgra,
            dpi_scale,
            taken_at: Instant::now(),
            backend: Backend::BitBlt,
            title,
            process,
        }
    }
}

impl Capture for GdiCapture {
    fn window(&mut self, target: &WindowRef) -> Result<Frame, CaptureError> {
        if target.minimized {
            return Err(CaptureError::Minimized);
        }
        let hwnd = HWND(target.hwnd as *mut core::ffi::c_void);
        if hwnd.0.is_null() {
            return Err(CaptureError::WindowGone);
        }
        let frame = self.grab(hwnd, true, target.title.clone(), target.process.clone())?;
        if frame.looks_black() {
            // A black surface is a symptom, not a picture: the caller must say
            // "no evidence" rather than attach an empty rectangle.
            return Err(CaptureError::BlackFrame);
        }
        Ok(frame)
    }

    fn desktop(&mut self) -> Result<Frame, CaptureError> {
        let frame = self.grab(HWND::default(), false, String::new(), String::new())?;
        if frame.looks_black() {
            return Err(CaptureError::BlackFrame);
        }
        Ok(frame)
    }
}

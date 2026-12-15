//! The hands: what this machine does to other windows when the brain asks.
//!
//! The brain already speaks to a native side over HTTP — `GET /native/next`
//! (a 20 second long poll), `POST /native/result` — which the Mac app answers
//! in Swift (`Sources/native/Operate.swift`, `Hands.swift`). Nothing in Python
//! has to change for Windows: this module is that answering side.
//!
//! One worker thread long-polls `/native/next`, runs the handful of commands
//! this batch implements, and posts the result back. Every fallible call is
//! wrapped so a bad window, a dead app or a COM hiccup answers `ok:false`
//! instead of killing the thread.
//!
//! Boundaries for the click/input side (step/fill not ported yet, but the line
//! is written here so it isn't lost):
//! - First path: `PostMessage` (`WM_LBUTTONDOWN`/`WM_LBUTTONUP` with client
//!   coordinates, `WM_CHAR`, `WM_KEYDOWN`/`WM_KEYUP`) — the target need not be
//!   in front, the real pointer is never touched, and the owner typing elsewhere
//!   is unaffected.
//! - Only if `PostMessage` fails (returns 0, or the window does nothing) fall
//!   back to `SendInput`; before that fallback the answer must carry the
//!   "needs real pointer/keyboard" marker back to the panel (`needsFront`, the
//!   key `hands.py`'s `_unless_needs_front` reads). See `needs_front(..)`, kept
//!   here reserved for that future step/fill fallback — it is not called yet.
//! - Where the two paths work: classic Win32 controls (Notepad, Explorer, most
//!   WinForms/WPF) take background `PostMessage`; WeChat, Electron, Chromium
//!   self-drawn surfaces and games do not — there PostMessage is a no-op and
//!   only a screenshot plus real input can act.
//! - `point` already draws the ring: a small click-through layered overlay
//!   window around the found element, raised without activation and destroyed
//!   after 900 ms. It marks the spot on screen; it does not click or type.
//!   `fill`/`step` and the other real click/keyboard input paths are still not
//!   ported.

use std::ffi::OsString;
use std::os::windows::ffi::OsStringExt;
use std::time::{Duration, Instant};

use serde_json::{json, Value};
use tauri::AppHandle;

use windows::core::{BSTR, PCWSTR, PWSTR, VARIANT};
use windows::Win32::Foundation::{
    BOOL, CloseHandle, COLORREF, HWND, HINSTANCE, LPARAM, LRESULT, POINT, RECT, SIZE, WPARAM,
};
use windows::Win32::Graphics::Dwm::{DwmGetWindowAttribute, DWMWA_CLOAKED};
use windows::Win32::Graphics::Gdi::{
    AC_SRC_ALPHA, BI_RGB, BITMAPINFO, BITMAPINFOHEADER, BLENDFUNCTION, CreateCompatibleDC,
    CreateDIBSection, DIB_RGB_COLORS, DeleteDC, DeleteObject, GetDC, HBRUSH,
    ReleaseDC, SelectObject,
};
use windows::Win32::System::Com::{CoCreateInstance, CoInitializeEx, CLSCTX_ALL, COINIT_MULTITHREADED};
use windows::Win32::System::LibraryLoader::GetModuleHandleW;
use windows::Win32::System::Threading::{
    GetCurrentProcessId, OpenProcess, PROCESS_NAME_WIN32, PROCESS_QUERY_LIMITED_INFORMATION,
    QueryFullProcessImageNameW,
};
use windows::Win32::UI::Accessibility::{
    CUIAutomation, IScrollItemProvider, IUIAutomation, IUIAutomationElement, IUIAutomationTreeWalker,
    UIA_ButtonControlTypeId, UIA_CheckBoxControlTypeId, UIA_ComboBoxControlTypeId, UIA_DataItemControlTypeId,
    UIA_DocumentControlTypeId, UIA_EditControlTypeId, UIA_HyperlinkControlTypeId, UIA_ImageControlTypeId,
    UIA_ListItemControlTypeId, UIA_MenuItemControlTypeId, UIA_PaneControlTypeId, UIA_RadioButtonControlTypeId,
    UIA_ScrollItemPatternId, UIA_SliderControlTypeId, UIA_SplitButtonControlTypeId, UIA_TabItemControlTypeId,
    UIA_TextControlTypeId, UIA_ValueValuePropertyId,
};
use windows::Win32::UI::Input::KeyboardAndMouse::{GetLastInputInfo, LASTINPUTINFO};
use windows::Win32::UI::WindowsAndMessaging::{
    CreateWindowExW, DefWindowProcW, DestroyWindow, EnumWindows, GetForegroundWindow, GetWindowLongPtrW,
    GetWindowRect, GetWindowTextLengthW, GetWindowTextW, GetWindowThreadProcessId, HCURSOR, HICON, HMENU,
    IsIconic, IsWindowVisible, RegisterClassW, SetWindowPos, ShowWindow, SWP_NOMOVE, SWP_NOSIZE,
    SWP_NOACTIVATE, SWP_SHOWWINDOW, SW_RESTORE, SW_SHOWNOACTIVATE, ULW_ALPHA, UpdateLayeredWindow,
    WNDCLASS_STYLES, WS_EX_LAYERED, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW, WS_EX_TRANSPARENT, WS_POPUP,
    WNDCLASSW, GWL_EXSTYLE, HWND_TOP,
};
use windows::Win32::System::SystemInformation::GetTickCount64;

/// Answer the brain's native side for as long as the app lives.
///
/// The `app` handle is kept in the signature (the Mac side keeps it too) but
/// this thread never touches a Tauri window: no cross-thread UI calls here.
pub fn serve(_app: AppHandle, base: String, token: String) {
    std::thread::spawn(move || {
        // UIA talks COM; initializing once for the worker thread keeps every
        // later Automation call off the COM init dance. RPC_E_CHANGED_MODE is
        // tolerated: the thread was already in another apartment. The thread
        // lives for the app's lifetime, so COM is never uninitialized here.
        let _ = unsafe { CoInitializeEx(None, COINIT_MULTITHREADED) };

        let next_url = format!("{base}/native/next?t={token}");
        let result_url = format!("{base}/native/result?t={token}");

        loop {
            match poll_command(&next_url) {
                Poll::None => continue,
                Poll::Failed => std::thread::sleep(Duration::from_secs(1)),
                Poll::Command(command) => {
                    let id = command.get("id").and_then(|v| v.as_str()).unwrap_or("").to_string();
                    let result = run(&command);
                    post_result(&result_url, &id, &result);
                }
            }
        }
    });
}

// ---------------------------------------------------------------------------
// Long polling
// ---------------------------------------------------------------------------

enum Poll {
    /// 20 seconds without a command: the server answered `{}`. Poll again at once.
    None,
    /// Connection failed / reset / bad JSON: back off a second so we don't spin.
    Failed,
    /// A real command envelope.
    Command(Value),
}

fn poll_command(url: &str) -> Poll {
    let resp = match ureq::get(url).timeout(Duration::from_secs(40)).call() {
        Ok(resp) => resp,
        Err(_) => return Poll::Failed,
    };
    let body = match resp.into_string() {
        Ok(text) => text,
        Err(_) => return Poll::Failed,
    };
    let value: Value = match serde_json::from_str(&body) {
        Ok(value) => value,
        Err(_) => return Poll::Failed,
    };
    let is_command = value
        .get("id")
        .and_then(|v| v.as_str())
        .is_some_and(|id| !id.is_empty())
        && value.get("command").is_some();
    if is_command {
        Poll::Command(value)
    } else {
        Poll::None
    }
}

fn post_result(url: &str, id: &str, result: &Value) {
    let body = json!({ "id": id, "result": result });
    let text = match serde_json::to_string(&body) {
        Ok(text) => text,
        Err(_) => return,
    };
    let _ = ureq::post(url)
        .set("Content-Type", "application/json")
        .send_string(&text);
}

// ---------------------------------------------------------------------------
// Window model
// ---------------------------------------------------------------------------

#[derive(Clone)]
struct Win {
    hwnd: HWND,
    #[allow(dead_code)]
    pid: u32,
    /// Executable full path, lowercased. Windows has no bundle id.
    bundle: String,
    /// Executable file name without `.exe`.
    app: String,
    title: String,
    rect: RECT,
    stuck: bool,
}

impl Win {
    fn id(&self) -> i64 {
        self.hwnd.0 as isize as i64
    }

    fn frame(&self) -> Value {
        json!({
            "x": self.rect.left,
            "y": self.rect.top,
            "w": self.rect.right - self.rect.left,
            "h": self.rect.bottom - self.rect.top,
        })
    }
}

fn hwnd_isize(hwnd: HWND) -> isize {
    hwnd.0 as isize
}

fn wide_to_string(buf: &[u16]) -> String {
    let len = buf.iter().position(|&c| c == 0).unwrap_or(buf.len());
    OsString::from_wide(&buf[..len]).to_string_lossy().into_owned()
}

fn window_title(hwnd: HWND) -> String {
    let len = unsafe { GetWindowTextLengthW(hwnd) };
    if len <= 0 {
        return String::new();
    }
    let mut buf = vec![0u16; (len as usize) + 1];
    let copied = unsafe { GetWindowTextW(hwnd, &mut buf) };
    if copied <= 0 {
        return String::new();
    }
    wide_to_string(&buf)
}

fn exe_info(pid: u32) -> (String, String) {
    let handle = match unsafe { OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, BOOL(0), pid) } {
        Ok(handle) => handle,
        Err(_) => return (String::new(), String::new()),
    };
    let mut buf = vec![0u16; 260];
    let mut size = buf.len() as u32;
    let path = match unsafe { QueryFullProcessImageNameW(handle, PROCESS_NAME_WIN32, PWSTR(buf.as_mut_ptr()), &mut size) } {
        Ok(_) => wide_to_string(&buf),
        Err(_) => String::new(),
    };
    let _ = unsafe { CloseHandle(handle) };

    let bundle = path.to_lowercase();
    let app = path
        .rsplit('\\')
        .next()
        .map(|name| name.strip_suffix(".exe").unwrap_or(name).to_string())
        .unwrap_or_default();
    (bundle, app)
}

/// Whether DWM has cloaked the window (another desktop, hidden, etc.).
fn is_cloaked(hwnd: HWND) -> bool {
    let mut attr: i32 = 0;
    unsafe {
        DwmGetWindowAttribute(
            hwnd,
            DWMWA_CLOAKED,
            &mut attr as *mut _ as *mut core::ffi::c_void,
            4,
        )
    }
    .is_ok()
        && attr != 0
}

fn stuck_hwnd() -> Option<HWND> {
    crate::bridge::stuck_window().map(|raw| HWND(raw as *mut core::ffi::c_void))
}

/// Build the window record best-effort. `on_screen_only` mirrors the Mac's
/// `optionOnScreenOnly` pass: hide tool windows, cloaked, tiny and our own.
fn from_hwnd(hwnd: HWND, on_screen_only: bool) -> Option<Win> {
    if hwnd.0.is_null() {
        return None;
    }

    let mut rect = RECT::default();
    unsafe { GetWindowRect(hwnd, &mut rect) }.ok()?;
    let width = rect.right - rect.left;
    let height = rect.bottom - rect.top;

    let mut pid: u32 = 0;
    unsafe { GetWindowThreadProcessId(hwnd, Some(&mut pid)) };

    if on_screen_only {
        if unsafe { IsWindowVisible(hwnd) }.0 == 0 {
            return None;
        }
        let exstyle = unsafe { GetWindowLongPtrW(hwnd, GWL_EXSTYLE) };
        if (exstyle & (WS_EX_TOOLWINDOW.0 as isize)) != 0 {
            return None;
        }
        if is_cloaked(hwnd) {
            return None;
        }
        if width < 120 || height < 60 {
            return None;
        }
    }

    if pid == unsafe { GetCurrentProcessId() } {
        return None;
    }

    let title = window_title(hwnd);
    let (bundle, app) = exe_info(pid);
    let stuck = matches!(stuck_hwnd(), Some(stuck) if hwnd_isize(stuck) == hwnd_isize(hwnd));

    Some(Win {
        hwnd,
        pid,
        bundle,
        app,
        title,
        rect,
        stuck,
    })
}

/// Top-level windows. `on_screen_only` = the first pass; the second pass keeps
/// hidden/cloaked windows but drops empty titles later, like `Operate.swift`.
fn enumerate(on_screen_only: bool) -> Vec<Win> {
    struct EnumCtx {
        list: Vec<Win>,
        on_screen: bool,
    }

    unsafe extern "system" fn callback(hwnd: HWND, lparam: LPARAM) -> BOOL {
        let ctx = &mut *(lparam.0 as *mut EnumCtx);
        if let Some(win) = from_hwnd(hwnd, ctx.on_screen) {
            ctx.list.push(win);
        }
        BOOL(1)
    }

    let mut ctx = EnumCtx {
        list: Vec::new(),
        on_screen: on_screen_only,
    };
    let lparam = std::ptr::addr_of_mut!(ctx) as isize;
    unsafe {
        let _ = EnumWindows(Some(callback), LPARAM(lparam));
    }
    ctx.list
}

// ---------------------------------------------------------------------------
// Resolve: which window a request means
// ---------------------------------------------------------------------------

/// The window a request means: by id, app/bundle/title, or the stuck one.
/// Mirrors `Operate.swift resolve(_:)`.
fn resolve(command: &Value) -> Result<Win, Value> {
    let spec = command
        .get("window")
        .and_then(|v| v.as_str())
        .unwrap_or("")
        .trim()
        .to_string();

    if spec.is_empty() {
        let stuck = stuck_hwnd().ok_or_else(|| {
            json!({ "ok": false, "error": "TAKO 现在没有粘在窗口上" })
        })?;
        return from_hwnd(stuck, false).ok_or_else(|| {
            json!({ "ok": false, "error": "TAKO 现在没有粘在窗口上" })
        });
    }

    // A task is tied to its window by id; the owner may have moved it off screen.
    if let Ok(id) = spec.parse::<i64>() {
        let all = enumerate(false);
        if let Some(win) = all.into_iter().find(|w| w.id() == id) {
            return Ok(win);
        }
        return Err(json!({ "ok": false, "error": format!("没找到窗口“{spec}”，它可能没打开") }));
    }

    let key = spec.to_lowercase();
    fn hits<'a>(list: &'a [Win], key: &str) -> Vec<&'a Win> {
        list.iter()
            .filter(|w| {
                w.app.to_lowercase().contains(key)
                    || w.bundle.to_lowercase().contains(key)
                    || w.title.to_lowercase().contains(key)
            })
            .collect()
    }
    let area = |w: &&Win| (w.rect.right - w.rect.left) * (w.rect.bottom - w.rect.top);

    let on_screen = enumerate(true);
    if let Some(win) = hits(&on_screen, &key).into_iter().max_by_key(area) {
        return Ok(win.clone());
    }
    let all: Vec<Win> = enumerate(false)
        .into_iter()
        .filter(|w| !w.title.is_empty())
        .collect();
    if let Some(win) = hits(&all, &key).into_iter().max_by_key(area) {
        return Ok(win.clone());
    }
    Err(json!({ "ok": false, "error": format!("没找到窗口“{spec}”，它可能没打开") }))
}

/// The "this step needs the real pointer/keyboard" answer shape, mirrored from
/// the Mac's `waitForFront`. `why`: `not_front` | `covered` | `hand_moving`.
/// Reserved for the step/fill fallback: when background `PostMessage` cannot
/// act and the only remaining way is real input, this goes back to the panel.
#[allow(dead_code)]
fn needs_front(win: &Win, why: &str) -> Value {
    let error = match why {
        "not_front" => format!("这一步后台做不了：要真键鼠，{} 不在前台", win.app),
        "covered" => format!("这一步后台做不了：{} 自己的另一个窗口盖着它", win.app),
        _ => format!("这一步后台做不了：要真键鼠，{} 在前台但用户的手一直在动", win.app),
    };
    json!({
        "ok": false,
        "needsFront": true,
        "why": why,
        "id": win.id(),
        "app": win.app,
        "bundle": win.bundle,
        "error": error,
    })
}

// ---------------------------------------------------------------------------
// Command dispatch
// ---------------------------------------------------------------------------

fn run(command: &Value) -> Value {
    let name = command.get("command").and_then(|v| v.as_str()).unwrap_or("");
    match name {
        "windows" => cmd_windows(),
        "resolve" => cmd_resolve(command),
        "titles" => json!({ "ok": false, "lines": [], "others": [] }),
        "look" => cmd_look(command),
        "point" => cmd_point(command),
        "bringForward" => cmd_bring_forward(command),
        "isBack" => cmd_is_back(command),
        // followTo / followDone / script / openDocument / closeDocument /
        // closeFileChooser / entrustedSync / filePermission / endSteps /
        // listenStart / listenStop / about / step / fill / chatMessages /
        // openChat / arrivalWatching / entrustedWake / refreshSystemSources …
        // none of these have been ported to Windows yet.
        _ => json!({ "ok": false, "error": "Windows 上还没有这条命令" }),
    }
}

fn cmd_windows() -> Value {
    let windows: Vec<Value> = enumerate(true)
        .into_iter()
        .map(|w| {
            json!({
                "id": w.id(),
                "app": w.app,
                "title": w.title,
                "stuck": w.stuck,
            })
        })
        .collect();
    json!({ "ok": true, "windows": windows })
}

fn cmd_resolve(command: &Value) -> Value {
    match resolve(command) {
        Ok(w) => json!({
            "ok": true,
            "id": w.id(),
            "app": w.app,
            "bundle": w.bundle,
            "title": w.title,
            "frame": w.frame(),
            "stuck": w.stuck,
        }),
        Err(error) => error,
    }
}

// ---------------------------------------------------------------------------
// UI Automation: look / point
// ---------------------------------------------------------------------------

struct UiaNode {
    name: String,
    value: String,
    role: i32,
    rect: Option<RECT>,
    element: IUIAutomationElement,
}

fn bstr_string(b: BSTR) -> String {
    String::try_from(&b).unwrap_or_default()
}

fn variant_text(v: &VARIANT) -> String {
    BSTR::try_from(v)
        .map(|b| bstr_string(b))
        .unwrap_or_default()
}

fn role_name(role: i32) -> &'static str {
    match role {
        x if x == UIA_ButtonControlTypeId.0 => "Button",
        x if x == UIA_CheckBoxControlTypeId.0 => "CheckBox",
        x if x == UIA_ComboBoxControlTypeId.0 => "ComboBox",
        x if x == UIA_EditControlTypeId.0 => "Edit",
        x if x == UIA_HyperlinkControlTypeId.0 => "Hyperlink",
        x if x == UIA_ListItemControlTypeId.0 => "ListItem",
        x if x == UIA_MenuItemControlTypeId.0 => "MenuItem",
        x if x == UIA_RadioButtonControlTypeId.0 => "RadioButton",
        x if x == UIA_SliderControlTypeId.0 => "Slider",
        x if x == UIA_TabItemControlTypeId.0 => "TabItem",
        x if x == UIA_TextControlTypeId.0 => "Text",
        x if x == UIA_DataItemControlTypeId.0 => "DataItem",
        x if x == UIA_DocumentControlTypeId.0 => "Document",
        x if x == UIA_SplitButtonControlTypeId.0 => "SplitButton",
        x if x == UIA_PaneControlTypeId.0 => "Pane",
        x if x == UIA_ImageControlTypeId.0 => "Image",
        _ => "Custom",
    }
}

/// Roles the Mac lists as pressable; the Windows equivalents below.
fn is_pressable(role: i32) -> bool {
    matches!(
        role,
        x if [
            UIA_ButtonControlTypeId.0,
            UIA_CheckBoxControlTypeId.0,
            UIA_ComboBoxControlTypeId.0,
            UIA_EditControlTypeId.0,
            UIA_HyperlinkControlTypeId.0,
            UIA_ListItemControlTypeId.0,
            UIA_MenuItemControlTypeId.0,
            UIA_RadioButtonControlTypeId.0,
            UIA_SliderControlTypeId.0,
            UIA_TabItemControlTypeId.0,
            UIA_DataItemControlTypeId.0,
            UIA_SplitButtonControlTypeId.0,
        ]
        .contains(&x)
    )
}

fn uia_node(el: &IUIAutomationElement) -> Option<UiaNode> {
    unsafe {
        let name = el.CurrentName().map(bstr_string).unwrap_or_default();
        let value = el
            .GetCurrentPropertyValue(UIA_ValueValuePropertyId)
            .map(|v| variant_text(&v))
            .unwrap_or_default();
        let role = el.CurrentControlType().map(|r| r.0).unwrap_or(0);
        let rect = el.CurrentBoundingRectangle().ok();
        Some(UiaNode {
            name,
            value,
            role,
            rect,
            element: el.clone(),
        })
    }
}

/// Walk the subtree with depth / node / time caps, like `Controller.survey`.
fn walk_tree(
    walker: &IUIAutomationTreeWalker,
    element: &IUIAutomationElement,
    depth: i32,
    visited: &mut i32,
    began: Instant,
    nodes: &mut Vec<UiaNode>,
) {
    if depth >= 40 || *visited >= 6000 || began.elapsed() > Duration::from_millis(2500) {
        return;
    }
    *visited += 1;
    if let Some(node) = uia_node(element) {
        nodes.push(node);
    }

    let mut child = match unsafe { walker.GetFirstChildElement(element) } {
        Ok(child) => Some(child),
        Err(_) => None,
    };
    while let Some(current) = child {
        walk_tree(walker, &current, depth + 1, visited, began, nodes);
        child = match unsafe { walker.GetNextSiblingElement(&current) } {
            Ok(next) => Some(next),
            Err(_) => None,
        };
    }
}

fn uia_root(hwnd: HWND) -> Result<(IUIAutomation, IUIAutomationElement), String> {
    let automation: IUIAutomation = unsafe { CoCreateInstance(&CUIAutomation, None, CLSCTX_ALL) }
        .map_err(|_| "没有界面自动化权限，看不到窗口里的东西".to_string())?;
    let root = unsafe { automation.ElementFromHandle(hwnd) }
        .map_err(|_| "没有界面自动化权限，看不到窗口里的东西".to_string())?;
    Ok((automation, root))
}

/// Normalize whitespace and case for matching, the way the Mac's `Hands.normalize` does.
fn normalize(text: &str) -> String {
    text.split_whitespace().collect::<Vec<_>>().join(" ").to_lowercase()
}

fn cmd_look(command: &Value) -> Value {
    let win = match resolve(command) {
        Ok(win) => win,
        Err(error) => return error,
    };

    // A minimized / hidden window gives UIA nothing real to read.
    if unsafe { IsWindowVisible(win.hwnd) }.0 == 0
        || (win.rect.right - win.rect.left) <= 0
        || (win.rect.bottom - win.rect.top) <= 0
    {
        return json!({ "ok": false, "error": "这个窗口现在看不到（可能最小化了、应用被隐藏，或不在当前桌面）" });
    }

    let (automation, root) = match uia_root(win.hwnd) {
        Ok(pair) => pair,
        Err(error) => return json!({ "ok": false, "error": error }),
    };
    let walker = match unsafe { automation.RawViewWalker() } {
        Ok(walker) => walker,
        Err(_) => return json!({ "ok": false, "error": "没有界面自动化权限，看不到窗口里的东西" }),
    };

    let mut nodes: Vec<UiaNode> = Vec::new();
    let mut visited = 0i32;
    walk_tree(&walker, &root, 0, &mut visited, Instant::now(), &mut nodes);

    let mut lines: Vec<String> = Vec::new();
    let mut elements: Vec<String> = Vec::new();
    let origin = win.rect;

    for node in &nodes {
        let label = if !node.name.is_empty() { node.name.clone() } else { node.value.clone() };
        if label.chars().count() > 1 && lines.join("\n").chars().count() < 9000 {
            lines.push(label);
        }

        if !is_pressable(node.role) || elements.len() >= 300 {
            continue;
        }
        let Some(rect) = node.rect else { continue };
        let w = rect.right - rect.left;
        let h = rect.bottom - rect.top;
        if w <= 2 || h <= 2 {
            continue;
        }
        let x = rect.left - origin.left;
        let y = rect.top - origin.top;
        if x + w < 0 || y + h < 0 || x > (origin.right - origin.left) || y > (origin.bottom - origin.top) {
            continue;
        }
        let shown = if node.value.is_empty() || node.value == node.name {
            String::new()
        } else {
            format!(" = \"{}\"", node.value)
        };
        elements.push(format!(
            "[{}] {} \"{}\"{} ({},{},{},{})",
            elements.len(),
            role_name(node.role),
            node.name,
            shown,
            x,
            y,
            w,
            h
        ));
    }

    json!({
        "ok": true,
        "id": win.id(),
        "app": win.app,
        "title": win.title,
        "text": lines.join("\n"),
        "elements": elements.join("\n"),
    })
}

// ---------------------------------------------------------------------------
// Overlay ring: the mark a `point` asks for, drawn without taking the foreground
// ---------------------------------------------------------------------------

const MARKER_CLASS: &str = "TakoMarkerRing";

unsafe extern "system" fn marker_proc(hwnd: HWND, msg: u32, w: WPARAM, l: LPARAM) -> LRESULT {
    DefWindowProcW(hwnd, msg, w, l)
}

/// Signed distance to a rounded rectangle (center-based), used to lay the outline.
fn rounded_rect_sdf(px: f32, py: f32, rect: &RECT, radius: f32) -> f32 {
    let hw = (rect.right - rect.left) as f32 / 2.0;
    let hh = (rect.bottom - rect.top) as f32 / 2.0;
    let cx = (rect.left + rect.right) as f32 / 2.0;
    let cy = (rect.top + rect.bottom) as f32 / 2.0;
    let qx = (px - cx).abs() - (hw - radius);
    let qy = (py - cy).abs() - (hh - radius);
    let outside = (qx.max(0.0) * qx.max(0.0) + qy.max(0.0) * qy.max(0.0)).sqrt();
    let inside = qx.max(qy).min(0.0);
    outside + inside - radius
}

/// Draw the ink ring over `screen` (physical pixels) and destroy it after
/// 900 ms. Returns false if the overlay or its bitmap could not be made; every
/// window that did get created is destroyed on the failure path too.
///
/// The window is `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE |
/// WS_EX_TOOLWINDOW` over a `WS_POPUP`, sized just to the element plus a small
/// pad. No `SetForegroundWindow`, no focus, no real pointer move.
fn show_marker(screen: RECT) -> bool {
    const PAD: i32 = 6;
    const STROKE: f32 = 2.5;
    const INK: (u8, u8, u8) = (0x0E, 0x0E, 0x0F);

    let x = screen.left - PAD;
    let y = screen.top - PAD;
    let w = (screen.right - screen.left) + PAD * 2;
    let h = (screen.bottom - screen.top) + PAD * 2;
    if w <= 4 || h <= 4 {
        return false;
    }

    unsafe {
        let class: Vec<u16> = MARKER_CLASS.encode_utf16().chain([0u16]).collect();
        let hinstance = GetModuleHandleW(None).unwrap_or_default();
        let wc = WNDCLASSW {
            style: WNDCLASS_STYLES(0),
            lpfnWndProc: Some(marker_proc),
            cbClsExtra: 0,
            cbWndExtra: 0,
            hInstance: HINSTANCE(hinstance.0),
            hIcon: HICON::default(),
            hCursor: HCURSOR::default(),
            hbrBackground: HBRUSH::default(),
            lpszMenuName: PCWSTR::null(),
            lpszClassName: PCWSTR(class.as_ptr()),
        };
        // Registering twice returns 0 with CLASS_ALREADY_EXISTS; that is fine.
        let _ = RegisterClassW(&wc);

        let ex = WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW;
        let hwnd = match CreateWindowExW(
            ex,
            PCWSTR(class.as_ptr()),
            PCWSTR::null(),
            WS_POPUP,
            x,
            y,
            w,
            h,
            HWND::default(),
            HMENU::default(),
            HINSTANCE(hinstance.0),
            None,
        ) {
            Ok(hwnd) => hwnd,
            Err(_) => return false,
        };

        let mut bmi = BITMAPINFO::default();
        bmi.bmiHeader.biSize = std::mem::size_of::<BITMAPINFOHEADER>() as u32;
        bmi.bmiHeader.biWidth = w;
        bmi.bmiHeader.biHeight = -h; // top-down DIB
        bmi.bmiHeader.biPlanes = 1;
        bmi.bmiHeader.biBitCount = 32;
        bmi.bmiHeader.biCompression = BI_RGB.0;

        let screen_dc = GetDC(HWND::default());
        let mut bits: *mut core::ffi::c_void = std::ptr::null_mut();
        let dib = match CreateDIBSection(screen_dc, &bmi, DIB_RGB_COLORS, &mut bits, None, 0) {
            Ok(dib) => dib,
            Err(_) => {
                let _ = ReleaseDC(HWND::default(), screen_dc);
                let _ = DestroyWindow(hwnd);
                return false;
            }
        };
        let mem_dc = CreateCompatibleDC(screen_dc);
        if mem_dc.0.is_null() {
            let _ = DeleteObject(dib);
            let _ = ReleaseDC(HWND::default(), screen_dc);
            let _ = DestroyWindow(hwnd);
            return false;
        }
        let old = SelectObject(mem_dc, dib);

        // Paint the rounded-rect outline into the DIB, one pixel at a time:
        // alpha from the SDF band with a half-pixel smoothstep, premultiplied.
        let inner = RECT {
            left: PAD,
            top: PAD,
            right: PAD + (screen.right - screen.left),
            bottom: PAD + (screen.bottom - screen.top),
        };
        let radius = ((w.min(h)) as f32 * 0.18).clamp(6.0, 14.0);
        let bits = bits as *mut u32;
        for py in 0..h {
            for px in 0..w {
                let d = rounded_rect_sdf(px as f32 + 0.5, py as f32 + 0.5, &inner, radius);
                let band = STROKE / 2.0 - d.abs();
                let alpha = (band + 0.5).clamp(0.0, 1.0);
                let a = (alpha * 255.0).round() as u32;
                let r = INK.0 as u32 * a / 255;
                let g = INK.1 as u32 * a / 255;
                let b = INK.2 as u32 * a / 255;
                let pixel = b | (g << 8) | (r << 16) | (a << 24);
                *bits.add((py as usize) * (w as usize) + px as usize) = pixel;
            }
        }

        let size = SIZE { cx: w, cy: h };
        let origin = POINT { x: 0, y: 0 };
        let blend = BLENDFUNCTION {
            BlendOp: 0,
            BlendFlags: 0,
            SourceConstantAlpha: 255,
            AlphaFormat: AC_SRC_ALPHA as u8,
        };
        let updated = UpdateLayeredWindow(
            hwnd,
            screen_dc,
            Some(&POINT { x, y }),
            Some(&size),
            mem_dc,
            Some(&origin),
            COLORREF(0),
            Some(&blend),
            ULW_ALPHA,
        );

        let _ = SelectObject(mem_dc, old);
        let _ = DeleteObject(dib);
        let _ = DeleteDC(mem_dc);
        let _ = ReleaseDC(HWND::default(), screen_dc);

        if updated.is_err() {
            let _ = DestroyWindow(hwnd);
            return false;
        }

        let _ = ShowWindow(hwnd, SW_SHOWNOACTIVATE);
        std::thread::sleep(Duration::from_millis(900));
        let _ = DestroyWindow(hwnd);
        true
    }
}

fn cmd_point(command: &Value) -> Value {
    let win = match resolve(command) {
        Ok(win) => win,
        Err(error) => return error,
    };
    let want = normalize(command.get("text").and_then(|v| v.as_str()).unwrap_or(""));

    if want.is_empty() {
        return json!({ "ok": false, "error": "没有要找的文字" });
    }

    let (automation, root) = match uia_root(win.hwnd) {
        Ok(pair) => pair,
        Err(error) => return json!({ "ok": false, "error": error }),
    };
    let walker = match unsafe { automation.RawViewWalker() } {
        Ok(walker) => walker,
        Err(_) => return json!({ "ok": false, "error": "没有界面自动化权限，看不到窗口里的东西" }),
    };

    let mut nodes: Vec<UiaNode> = Vec::new();
    let mut visited = 0i32;
    walk_tree(&walker, &root, 0, &mut visited, Instant::now(), &mut nodes);

    // Exact first: name/value normalized contains the target. Tolerant pass:
    // the same comparison after whitespace folding on both sides.
    let found = nodes.iter().find(|node| {
        let here = normalize(&format!("{} {}", node.name, node.value));
        here.contains(&want)
    }).or_else(|| {
        nodes.iter().find(|node| {
            let here = normalize(&format!("{}{}", node.name, node.value));
            here.contains(&want)
        })
    });

    let Some(found) = found else {
        return json!({ "ok": false, "error": "这段字不在这个窗口里，没有标" });
    };

    // Bring the item into view if it supports it, then read its current rect.
    if let Ok(pattern) = unsafe {
        found.element.GetCurrentPatternAs::<IScrollItemProvider>(UIA_ScrollItemPatternId)
    } {
        let _ = unsafe { pattern.ScrollIntoView() };
        std::thread::sleep(Duration::from_millis(150));
    }
    let rect = match unsafe { found.element.CurrentBoundingRectangle() } {
        Ok(rect) => rect,
        Err(_) => match found.rect {
            Some(rect) => rect,
            None => return json!({ "ok": false, "error": "这段字不在这个窗口里，没有标" }),
        },
    };

    let x = rect.left - win.rect.left;
    let y = rect.top - win.rect.top;
    let w = rect.right - rect.left;
    let h = rect.bottom - rect.top;
    let seen = unsafe { GetForegroundWindow() }.0 == win.hwnd.0
        && unsafe { IsWindowVisible(win.hwnd) }.0 != 0;

    // Draw the ink ring on screen. The overlay is click-through and never takes
    // the foreground; if it cannot be made we say so instead of claiming marked.
    let screen = RECT {
        left: rect.left,
        top: rect.top,
        right: rect.right,
        bottom: rect.bottom,
    };
    if !show_marker(screen) {
        return json!({ "ok": false, "error": "找到了位置，但画不出来" });
    }
    json!({ "ok": true, "seen": seen, "at": [x, y, w, h], "marked": true })
}

fn cmd_bring_forward(command: &Value) -> Value {
    let win = match resolve(command) {
        Ok(win) => win,
        Err(error) => return error,
    };
    // No SetForegroundWindow: that steals focus. Raise the window in z-order
    // and show it without activating; the real pointer is never touched.
    if unsafe { IsIconic(win.hwnd) }.0 != 0 {
        let _ = unsafe { ShowWindow(win.hwnd, SW_RESTORE) };
    }
    let _ = unsafe {
        SetWindowPos(
            win.hwnd,
            HWND_TOP,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_SHOWWINDOW,
        )
    };
    json!({ "ok": true })
}

fn cmd_is_back(command: &Value) -> Value {
    let win = match resolve(command) {
        Ok(win) => win,
        Err(error) => return error,
    };

    let front = unsafe { GetForegroundWindow() }.0 == win.hwnd.0
        && unsafe { IsWindowVisible(win.hwnd) }.0 != 0;

    let mut info = LASTINPUTINFO {
        cbSize: std::mem::size_of::<LASTINPUTINFO>() as u32,
        dwTime: 0,
    };
    let _ = unsafe { GetLastInputInfo(&mut info) };
    let now = unsafe { GetTickCount64() };
    let input = now.saturating_sub(info.dwTime as u64) as f64 / 1000.0;

    // The Mac counts mouse move / press / wheel / key within one second as the
    // owner still at the machine; GetLastInputInfo covers all of those.
    let idle = input > 1.0;
    json!({ "ok": front && idle, "front": front, "app": win.app, "input": input })
}

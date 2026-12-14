# The shell

A window for the panel, and nothing else. The brain is the same Python the Mac
app runs — this shell starts it, finds out where the panel listens, and points
the window at it. No prompt, no records, no state of its own.

```
Tako\                     ← the folder people get
  tako-shell.exe          ← this
  brain\
    Tako.exe              ← windows/build.ps1's onedir
    _internal\
```

## Build

Needs Rust (stable) and the WebView2 runtime — both are already on
`windows-latest`, so CI is where it gets built:

```
cargo build --release --manifest-path shell/src-tauri/Cargo.toml
```

The binary lands in `shell/src-tauri/target/release/tako-shell.exe`.

`tauri-build` wants `icons/icon.ico` beside `tauri.conf.json`. The repo keeps its
artwork as PNG, so `shell.yml` writes one 256 frame from `docs/assets/icon.png`
before it compiles; locally, make it the same way (any tool that turns a PNG into
an ICO does).

## Assemble a folder to try

```
./windows/build.ps1                                   # the brain, onedir
copy shell\src-tauri\target\release\tako-shell.exe dist\Tako-Windows-x64\Tako\
```

Then run `dist\Tako-Windows-x64\Tako\tako-shell.exe`. Closing the window closes
the brain with it. There is still no hands: the panel says so, as before.

## What it is not yet

- The window has a title bar. Frameless, stuck to the edge of another window,
  and following it around is the next thing, and it needs this shell to exist
  first.
- No tray icon, so quitting means closing the window.
- Nothing of `Operate.swift` has a Windows counterpart here. `hands.py` still
  answers `noHands`, which the panel already knows how to say.

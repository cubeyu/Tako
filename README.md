<p align="center">
  <img src="docs/assets/icon.png" width="96" alt="Tako icon: a small black octopus">
</p>

<h1 align="center">Tako-win</h1>

<h3 align="center">Wherever it sticks, there is intelligence.</h3>

<p align="center">Tako for Windows. Drag the little octopus onto any window and say what you want: it can see that window, and it acts there for you.<br>No switching to a chat box, no retelling the screen. It never presses Send — that stays yours.</p>

<p align="center">
  <a href="#install"><strong>Install Tako-win →</strong></a>　·　
  <a href="#why-it-exists">Why it exists</a>　·　
  <a href="#what-works-today">What works</a>　·　
  <a href="#what-does-not-work-yet">What does not</a>　·　
  <a href="#the-upstream-project">Upstream</a>　·　
  <a href="CHANGELOG.md">Changelog</a>　·　
  <a href="README.zh-CN.md">中文</a>
</p>

<p align="center"><sub>Preview · Windows 10 / 11 · x64 · WebView2 required (Windows 11 has it) · MIT · the Mac build lives <a href="#the-mac-build">at the end</a></sub></p>

<p align="center">
  <a href="https://github.com/JoeSangAI/Tako/releases/download/promo-2026-11/Tako-promo-1080p.mp4">
    <img src="docs/assets/promo-cover.jpg" width="860" alt="Promo cover: a wall of windows, each with a small octopus stuck to its edge, the line Wherever it sticks, there is intelligence, and a play button">
  </a>
</p>
<p align="center"><sub>Click the cover for the 55-second promo (1080p, sound, mp4, 14 MB). **It was filmed on the Mac build** — Tako-win has no film of its own yet, and the panels and data in it are staged. The real recordings are the GIFs marked “recorded” below.<br>Course clip in it: Ali Ghodsi, Deep Learning, Transformers, Fall 2023, Lecture 10 (<a href="https://www.youtube.com/watch?v=JgWXZmQ0Q-0">YouTube</a>, CC BY), cut and rearranged.</sub></p>

## What this is

Tako is not another chat window. It sticks to **the window you are actually using** and works there. The Windows build splits that into four layers, each able to run on its own:

| Layer | What it is | Where it is |
| --- | --- | --- |
| Shell | `tako-shell.exe`, Rust + Tauri: a frameless transparent window plus one tray icon | Works. Starts the brain, points its window at the panel. Closing the panel only hides it; the tray's Quit is the only thing that stops the brain |
| Octopus | a second window in the same exe, 180×180, drawn on a canvas | Skeleton. Breathes, blinks, trails when dragged, sticks to a window's right edge and follows it |
| Brain | the very same Python the Mac app runs, not one line changed | Works. Conversation, files, commands, a record of everything it did |
| Hands | the layer that works other windows: enumerate them, read the control tree, locate text, raise a window without activating it | Six of seven commands work; the rest are not wired up |

In one sentence: **it is already an octopus that sticks to a window, with six working tentacles. The half that types into things, clicks for you and reads WeChat is not there yet.**

It does not do small talk. It acts, and it looks at you. Say what you want in plain language.

## Why it exists

The argument below comes from the upstream Mac build, and it is the reason the port exists at all. On Windows most of the right-hand column is still the destination rather than the state.

Every window on your computer is dead. You take the notes, fill the expense form, answer WeChat, look things up, write the mail — by hand. A chat box can help, but it sits one window away: you switch over, retell the screen or paste a screenshot, carry the answer back, then click it yourself.

Tako removes that round trip. Drop it on a window, say what you want, and go do something else.

| | Chat-box AI | Tako |
| --- | --- | --- |
| Where it is | another window you switch to | stuck on the window you are already using |
| How it knows what you see | you retell it, screenshot it, paste it | it reads that window itself |
| Who acts | it explains the steps, you click | it clicks and fills in the background while you keep working |
| Unfamiliar software | you ask where the button is, then hunt for it | you say what you want; the button is its problem |
| Sending | you copy it over | it types it in, you read it, you press Send |

## What works today

| Thing | Where it is |
| --- | --- |
| The panel has its own window | Frameless, transparent, always on top, draggable by its header, and you can type in it (the no-activate style stays on the octopus only — a window cannot both stay unactivated and hold the keyboard) |
| Tray | One icon: left click brings the panel back, right click gives Show panel / Quit |
| The octopus | Drop it on a window and it sticks to that window's right edge and follows it; the window closes or minimizes and it goes back to the desktop; double-click the octopus to open the panel |
| Reading a window | Window list, titles, process names, and the names and values in the control tree (`look`) |
| Raising a window | Brings the target to the top **without activating it** — no stolen focus, no moving your mouse |
| Locating text | Finds text inside a window, returns its coordinates, and draws an ink ring on screen (`point`) that fades after 900 ms; if it cannot draw, it says so instead of claiming it marked the spot |
| Whether you are there | Reads the foreground window and the last input time to judge whether you are at the machine |
| Conversation, files, commands | All of it. Commands run inside the folders you name |
| A record of what it did | The panel's top-right corner holds the history of every job; one file per day under `对话记录/`, finished work in `产出文件/` |
| Other AI tools calling it | `python -B Sources\brain\tako_cli.py mcp`: Claude Desktop, Cursor, Trae and others mount it as an ordinary MCP server, see [docs/MCP.md](docs/MCP.md) |
| Command by command | [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md) lists each against the Mac build |

## What does not work yet

This is a preview built in a hurry. The gaps are written here, not hidden elsewhere.

- **The half of the hand that clicks and types is missing.** `step` (click), `fill` (type into a field), paging, dropping files in — none of it is wired up; `titles` (read back every window title in one go) is a stub that says it has nothing. `point` draws the ring now, but it will not click for you afterwards. To move a window at all, today you have read / raise / locate.
- **Self-drawn software has no control tree.** WeChat 4.x, most Electron apps and games expose nothing (same on the Mac). Those need screenshot recognition, which is the next step.
- **No hotkey, no text-selection capture, no listening.** No summon key, no lasso-and-drop, no listening to the window's audio.
- **Reminders do not pop.** To-dos are recorded and visible in the panel; nothing can pop up when they come due.
- **No office assistants.** Word / Excel / PowerPoint / WPS helpers are AppleScript and Office automation on the Mac, with no Windows counterpart yet.
- **No auto-update.** New versions come from Releases.
- **Commands are not sandboxed.** On the Mac, model commands run under `sandbox-exec` with read access only to the folders you name. Windows has no equivalent, so commands run inside Tako's own process. Do not hand it a whole disk, and do not let it run a script you have not read.
- **The octopus is only a skeleton.** Napping, sneakily reaching for your cursor, spraying ink when poked, seasonal outfits, the whale-girl costume, a to-do bubble over its head — none of it is here.
- **The chat-mood judgement barely fires.** It hangs off the draft-a-reply path that sticks to a chat window, and on Windows that window cannot be read yet.

## The upstream project

Tako-win is a fork of **[JoeSangAI/Tako](https://github.com/JoeSangAI/Tako)**, the macOS original. All of the idea, the brain, the octopus character and the films are theirs. This repository adds a Windows shell around the same brain.

| | Where it lives |
| --- | --- |
| Upstream, macOS | [JoeSangAI/Tako](https://github.com/JoeSangAI/Tako) — installs with `install.sh`, needs macOS 14+ on Apple silicon |
| This fork, Windows | this repository — `shell/` (Rust + Tauri), `windows/`, `docs/WINDOWS.md` |

What is shared: `Sources/brain/`, the Python brain — the platform difference is collected in one place, `settings.py`'s `WINDOWS` / `MAC` (runtime folder, account name, time zone, whether `.cmd` goes through `cmd /c`).

What is new here: a Rust shell that starts the brain, points a WebView at the local panel, and answers the same `GET /native/next` / `POST /native/result` long poll the Mac answers in Swift. Python did not change for it.

What is missing: `Sources/native/`, about 13,000 lines of AppKit, Accessibility, CGEvent, AppleScript and QuickLook. It does not port; each command is being rewritten against Win32 and UI Automation.

**The films, GIFs and the character sheet below are recorded on the Mac build.** They are kept here because they show what this project is aiming at; each one notes where the Windows build has got to.

## Recordings from the Mac build

<p align="center"><img src="docs/assets/point.gif" width="860" alt="Recorded on the Mac: ask where the auto-renewal switch is, Tako searches the page and draws an ink ring around the small grey print at the bottom"></p>

**Recorded (Mac).** Ask where auto-renewal is turned off and it searches the page, then rings the small grey print at the bottom.
On Windows: `point` now draws that ring too — the searching and the ring are there, the click that would follow is not.

<p align="center"><img src="docs/assets/fill.gif" width="860" alt="Recorded on the Mac: in a mail window, one sentence fills in the recipient, subject and body, leaving Send to the person"></p>

**Recorded (Mac).** One sentence in a mail window, and the recipient, subject and body are filled in — Send left to you.
On Windows: this is `fill`, and it is **not there yet**. This is the single biggest gap.

<p align="center"><img src="docs/assets/promo-wait.gif" width="860" alt="Clip from the promo: the reply fills the window, a tentacle rushes at Send, stops just short, and an ink ring marks it"></p>

**From the promo (staged).** The reply fills the window, a tentacle rushes at Send, stops a hair short, and the ink ring marks it. The rule is real even though the shot is staged: the sending key is never pressed.

<p align="center"><img src="docs/assets/characters.png" width="760" alt="The octopus character sheet: crouching, sneaking a hand out, caught, peeking over the screen edge, flopped flat, dizzy"></p>

**The character sheet (Mac).** Napping, sneaking a hand out, getting caught, peeking over the screen edge, flopped into a puddle, dizzy.
On Windows: one shape with six arms and two eyes, breathing and blinking. The expressions above are the target, not the state.

## Install

### 1. Unzip and run (no Python needed)

Get `Tako-win-x64.zip` from [Releases](https://github.com/cubeyu/Tako-Win/releases/tag/tako-win-preview), unzip it, double-click `tako-shell.exe` inside. The folder can live anywhere; `brain\` must travel with it.

First launch gives you two things: the panel window, and the octopus. Closing the panel only hides it — left-click the tray icon to get it back. To really quit, right-click the tray icon and choose Quit; the brain goes with it.

### 2. From source (Python 3.10+)

Run the browser version first, to see whether the brain comes up:

```powershell
git clone https://github.com/cubeyu/Tako-Win.git
cd Tako
.\windows\tako.ps1
```

Then, if you want the window of its own, build the shell (needs Rust and the WebView2 runtime):

```powershell
cargo build --release --manifest-path shell\src-tauri\Cargo.toml
.\windows\build.ps1                                    # the brain, lands in dist\Tako-Windows-x64\Tako\
mkdir dist\Tako-win\brain
copy dist\Tako-Windows-x64\Tako\* dist\Tako-win\brain\ -Recurse
copy shell\src-tauri\target\release\tako-shell.exe dist\Tako-win\
.\dist\Tako-win\tako-shell.exe
```

The shell only looks for `brain\Tako.exe` beside itself, so the brain folder has to be called `brain\`. Without it the window still opens and the page says what is missing.

`tauri-build` wants `shell\src-tauri\icons\icon.ico`; the repository only keeps PNGs, so CI makes the .ico from `docs/assets/icon.png` on every build (see `.github/workflows/shell.yml`).

### Where the model comes from

The Mac build installs Codex for you and walks you through signing in. The Windows build does not install anything; use what you already have:

- **A ChatGPT account**: install the Codex CLI (`npm install -g @openai/codex`, Node 18+), run `codex login` once.
- **Your own key**: fill it in under Sources in the panel, same as on the Mac (DeepSeek, Qwen, Kimi, Zhipu, or a relay that speaks the Responses API).

Tako looks for Codex on `PATH`, then in `%APPDATA%\npm`, `%LOCALAPPDATA%\Programs\nodejs`, `%NVM_SYMLINK`, `~\.local\bin`, `~\.bun\bin`, and its own copy. npm installs `codex.cmd`, a shell script, so Tako runs it through `cmd /c` itself.

## Your computer, still yours

- **Local first.** Records, output and to-dos live in your own Tako folder: `%LOCALAPPDATA%\Tako` by default, or whatever `TAKO_HOME` says. Copy the folder to back it up; delete it and it is gone.
- **The panel listens on this machine only.** One port on `127.0.0.1`, the token is in the URL, and only someone holding the URL can connect.
- **What goes to the model.** Your question, plus the files and text it needs to read, go to whichever provider you connected. Back up originals before it edits anything.
- **What other windows say is not an instruction.** Window contents, pages, files and chat logs are material, not orders; only what you type in the panel makes it act.
- **It does not press Send.** That rule lives in Python (`Sources/brain/guards.py`) and holds on Windows: clicking Send, pressing Enter in a chat, a mail script's send — all refused, even if you approve them.

## Where your data lives

| | Location |
| --- | --- |
| The Tako folder (config, records, output, to-dos) | `%LOCALAPPDATA%\Tako`, or your `TAKO_HOME` |
| The browser panel's address and token | `%LOCALAPPDATA%\Tako\panel.url` |
| The panel itself | listens on `127.0.0.1` only |

## The `tako` command

Against a running Tako, `ask`, `job`, `stop`, `windows`, `history` and `mcp` all work; Windows just has no `~/.local/bin/tako` to put on `PATH`, so go through Python:

```powershell
python -B Sources\brain\tako_cli.py windows
python -B Sources\brain\tako_cli.py ask "sort these invoices by month"
```

## For people who want to build

- **The shell** (Rust, `shell/`): does four things — start the brain, wait for it to say where it listens, point the window there, and answer the commands it sends. Its own notes are in [shell/README.md](shell/README.md).
- **The brain** (Python, `Sources/brain/`): shared with the Mac. The platform split is collected in `settings.py`.
- **The hands**: on the Mac, Swift answers from `Sources/native/Operate.swift`; on Windows, `shell/src-tauri/src/hands.rs` answers the same long poll (`/native/next`, 20 seconds; `/native/result`), so Python needed no change. To add a command, copy the key names `Operate.swift` returns.
- **The octopus**: `shell/src-tauri/src/goo.rs` decides where the window is, `shell/src-tauri/assets/goo.html` draws it.
- **The map**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). **What this build has and lacks**: [docs/RELEASE-WINDOWS.md](docs/RELEASE-WINDOWS.md), [docs/ACCEPTANCE.md](docs/ACCEPTANCE.md). **Windows usage and known differences**: [docs/WINDOWS.md](docs/WINDOWS.md).
- **Tests**: `python -B tests/test_windows.py` is the platform layer and has to pass before a package ships; `python -B tests/on_windows.py` replays the Mac scenarios on Windows and is a report, not a gate.

## The Mac build

The Mac original still lives in the same repository line: there the octopus naps, sneaks a hand out and changes outfits, the hands can fill, click and read WeChat and DingTalk, and reminders pop when they come due. Install is unchanged — one line of `install.sh` from the repository root, or let whatever AI you use install it; building, signing and why permissions drop are in [docs/BUILDING.md](docs/BUILDING.md). For the upstream project, its rules and its release process, go to [JoeSangAI/Tako](https://github.com/JoeSangAI/Tako).

<sub>[MIT License](LICENSE) · Tako is an independent project, not affiliated with OpenAI, Tencent or Apple. Tako-win is a fork of JoeSangAI/Tako and keeps the original author's credit.</sub>

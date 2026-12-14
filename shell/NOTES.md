# 这一层的事实（已验证，别再重新发现）

## 手是 HTTP 长轮询，Python 一行都不用改

`Sources/brain/hands.py` 的 `native()` 把命令塞进 `companion.outbox`，等一个 future。
`Sources/brain/routes.py` 里是它的另一端：

- `GET /native/next?t=<token>`：长轮询 20 秒；拿回 `{"id", "command", "expires", ...args}`，没有就是 `{}`。
  过期（`expires < now`）的命令会被丢弃，见 routes.py:110。
- `POST /native/result?t=<token>`，body `{"id": "...", "result": {...}}` → `companion.native_done(id, result)`
- `POST /native/arrival?t=<token>`：主人回到那个窗口了（`needsFront` 的挂起靠它接着做）
- `POST /stuck?t=<token>`，body `{"app","bundle","title","id"}`：贴住哪个窗口
- 面板用的还有 `/desktop`、`/ask`、`/state`、`/fill`——不是手的事

`hands.py:134` 有短路：`if os.environ.get("TAKO_NO_HANDS")` 立刻返回 `noHands`。
`windows/tako_entry.py` 用的是 `os.environ.setdefault("TAKO_NO_HANDS", "1")`，所以壳 spawn 时
传 `TAKO_NO_HANDS=""`（空串，falsy）就能让手活过来，不改任何 Python。

## 大脑怎么起

`brain\Tako.exe --port 0 --no-browser`，stdout 打印 `http://127.0.0.1:<port>/?t=<token>`。
壳现在的 `src/main.rs` 就是干这个的：起子进程、读那行、navigate。基址是 `http://127.0.0.1:<port>`，token 是 `?t=` 后面那段。

## 命令的语义在哪

- `Sources/native/Operate.swift`：macOS 的原版（窗口枚举 `openWindows()`、`resolve()`、AX、CGEvent）。
  **返回的键名照它抄**，面板和大脑都按那些键读。
- `Sources/brain/hands.py` 里的调用处：`windows` / `resolve` / `titles` / `look` / `point` /
  `bringForward` / `isBack` / `followTo` / `followDone` / `script` / `openDocument` /
  `closeDocument` / `closeFileChooser` / `entrustedSync` / `filePermission` / `endSteps`。
- `Sources/brain/guards.py`：发送、提交、删除这些拒绝规则，在 Python 一侧，Windows 不用管。

## 本地怎么验证（不要 push，不要碰远端）

Rust 在 `~/.cargo`，已经装了 `x86_64-pc-windows-msvc` target：

```sh
PATH=$HOME/.cargo/bin:/tmp/fakebin:$PATH \
CARGO_TARGET_DIR=/tmp/target-<你的名字> \
cargo check --target x86_64-pc-windows-msvc --manifest-path shell/src-tauri/Cargo.toml
```

`/tmp/fakebin/llvm-rc` 是本地假的资源编译器，只为让 `tauri-build` 过关；真正的编译在 CI 的
windows-latest 上做（`shell.yml`，最近一次 3 分 20 秒，绿）。`CARGO_TARGET_DIR` 各自分开，
两个 agent 不要抢同一个 `target/`。

## 已经定好的契约

```rust
// src/hands.rs
pub fn serve(app: tauri::AppHandle, base: String, token: String)
```

`base` = `http://127.0.0.1:<port>`，`token` = URL 里 `?t=` 的值。壳在拿到 URL 之后调它一次，
它自己起线程，之后一直活着。

`Cargo.toml` 里 `windows` crate（0.58，feature 见文件）和 `tauri` 的 `tray-icon` 已经写好了，
`serde_json`、`ureq` 也在。两个 agent 都不必再动 `Cargo.toml`，除非确实缺 feature——那时只改
`windows` 的 feature 列表，别动别的。

# Tako-win 现状（STATUS）

> 一眼看「现在到哪了」。流水账在 [`PROGRESS.md`](./PROGRESS.md)，规格在 [`ARCHITECTURE.md`](./ARCHITECTURE.md)、[`TIMELINE.md`](./TIMELINE.md)、[`FREEFALL.md`](./FREEFALL.md)。
> 本文件只回答三件事：版本是多少、每个模块真到哪一步、下一步做什么。**每次有实质改动就更新，不攒。**
> 最后核对：2026-12-19 17:00 CST。

## 一句话

仓库里现在就是 CI 编译的那份代码：36 个单测对 checkout 通过，`cargo check` 对 `x86_64-pc-windows-msvc` 退出 0（run `50467756005`，`source: the checkout, no tarball`）。“替你干活”这条链仍是半截：能认窗口、能标位置，**还不能点、不能填**；语音一行没写；记录器的 loop 没转起来。真机没验过的单列在「未验」里，不算完成。

## 版本

| 项 | 值 | 说明 |
|---|---|---|
| `VERSION` | **0.3.20** | 2026-12-13 之后没有再 bump |
| `CHANGELOG.md` | 最后一条 0.3.20 / 2026-12-13 | 12-17、12-18、12-19 三轮改动**没有条目** |

`CHANGELOG.md` 现在 42,613 B，超过单文件写入上限，追加要专门走一次提交。下次出包前必须补，否则版本号和代码对不上。

## 分支

只剩 `main`。`ci/freefall`（已 squash 成 `2712b0f`）和 `ci/check-goo`（`f744c75` 直接落 main 后废弃）在 12-19 删掉了——留着会让「New pull request」每次默认提供一条会把 main 往回拉的分支。

## 12-19 做了什么

1. **PR #1 合并**（`2712b0f`，squash 10 个 commit）：`agent.rs` 进 main。
2. **发现一条会丢代码的链**。`.ci/last-check.txt` 里印着 `recorder/win_capture.rs : 5D4823A6…`，仓库里却没有这个文件。核实后：`check.yml` 是从一个固定 tarball（`SRC_SHA 1c6e1703…`）解包编译的，**仓库比 CI 编译的那份少约 1000 行**——

   | 文件 | 仓库 | tarball |
   |---|---|---|
   | `hands.rs` | 34,280 | 42,894 |
   | `recorder/runner.rs` | 11,904 | 24,313 |
   | `recorder/capture.rs` | 7,324 | 11,559 |
   | `recorder/win_capture.rs` | 不存在 | 10,204 |
   | `agent.rs` | 16,681 | 18,486 |
   | `main.rs` | 17,559 | 17,758 |
   | `docs/FREEFALL.md` | 20,559 | 27,034 |
   | `docs/TIMELINE.md` | 45,938 | 47,001 |

   tarball 是那些字节的唯一副本，CDN 链接一断就全没了。
3. **把字节捞回仓库**（`bd834d7`）：`.github/workflows/rescue.yml` 从 tarball 解出 10 个文件写进仓库并提交，然后失效。`scripts/fetch-freefall.py` 没被覆盖——**仓库版 13,663 B 比 tarball 的 13,388 B 新**。
4. **拆掉 tarball 步骤**（`1d82089`）：`check.yml` 改为直接编译 checkout。留着比它遮住的漏洞更糟——仓库一旦往前走，CI 会把旧字节写回来。
5. **首次对仓库真实代码验证**：run `50467756005`，日志头写 `source: the checkout, no tarball`，**36 passed / 0 failed / TEST_EXIT=0 / EXIT=0**。
6. **关掉重复的 PR #2，删两个废分支**。PR #2 的 head 与 PR #1 是同一个 `9b06ec2`，`mergeable_state: dirty`；它的三个文件（`agent.rs` 16,681 / 旧 `check.yml` / 旧日志）每一个都比 main 旧。合它等于把 tarball 那条链装回去、再吞掉刚捞回的 `hands.rs`。

## 模块到哪了

### 外观（`goo.rs`，31,026 B）

| 项 | 证据 |
|---|---|
| 几何按规格 | 离线 IoU idle 0.9913 / puddle 0.9786 |
| 拖拽中让开 follow | `f744c75` |
| 真机观感 | 只到 12-17 的 `pkg-r19` |

### 手（`hands.rs`，42,894 B）

| 动作 | 状态 |
|---|---|
| `point` / `look` / `windows` / `resolve` / `bringForward` | 有 |
| `click`（点） | **没有** |
| `fill`（填） | **没有** |
| 给 freefall 让位（`agent::busy()`） | 有，单测 `the_flag_is_what_hands_reads` |
| 每步抓前后帧（`StepRecorder`） | 接上了，`recorder` 侧有测试 |

### freefall（`agent.rs`，18,486 B）

- 只起客户端：argv = `--mode background --private <App> --text <话>`。不传 `drive`（上游拒绝），不传 `--max-width`（只有 Linux 客户端有，Windows 传会 exit 2）
- stdout 每行映射到页面**已有**的状态名；退出码决定停在哪张脸
- 会话期间对 goo / panel 打 `WDA_EXCLUDEFROMCAPTURE`，结束后恢复
- 6 个单测
- **未验**：真跑一次、`--fake`、`SetWindowDisplayAffinity` 的实际效果

### 记录器（`recorder/`，11 个文件）

| 文件 | 字节 | 到什么程度 |
|---|---|---|
| `capture.rs` | 11,559 | BMP 写出、crop、帧结构，有测试 |
| `win_capture.rs` | 10,204 | GDI 抓帧，**从 tarball 抢救回来** |
| `runner.rs` | 24,313 | `StepRecorder` / `Recorder` / `Args`；`tick()` 仍是 `TODO(wire)` |
| `store.rs` | 11,919 | `Ring` 有测试；`SqliteStore` 仍是空壳（仓库里没有 rusqlite） |
| `policy.rs` | 10,374 | 黑名单优先、默认关闭且暂停，有测试 |
| `event.rs` / `api.rs` / `text.rs` / `phash.rs` / `device.rs` | — | 结构与纯逻辑，均未接线 |

### 语音

**一行没写。** WASAPI → PCM16 → 13 字节头 → `input.audio.end` 整条链是空的。

### brain

Python sidecar 与网关在 12-17 之前已通（面板回复截图在 `pkg-r19`）。这轮没动。

## 未验（要真机）

- 观感：章鱼、面板、`1.2pt` 半透明描边
- 吸附手感：拖到窗口边吸不吸得住
- freefall 真跑：起客户端、起 brain、`capture_exclusion` 实效
- GDI 出真帧；`PrintWindow` 对不吃 `PW_RENDERFULLCONTENT` 的窗口是什么样

## 下一步

1. `hands.rs` 补 `click` / `fill`（照 deepfall 的 `invoke > setValue > click` 优先级，不要自己发明 JSON DSL）
2. 接 `runner.rs::tick()`，把全天候 loop 转起来
3. 礼让与暴露判定，照 Sharkode `Window.swift` 的三条：穿透窗口跳层、用目标应用自己的 AX root、只接受 2 秒内新出现的窗口
4. 语音链（WASAPI）
5. 出包前 bump `VERSION`，补 `CHANGELOG.md`
6. `sync-goo.yml` 改造：它和刚拆掉的 tarball 是同一类——从 `.github/sync-goo.trigger` 的 URL 取一个 zip、`unzip -o` 覆盖整棵树、`git add -A` 提交。改大文件应走 `git apply` 一个几 KB 的 patch，而不是整文件覆盖

## 验收口径

**CI 绿**和**`get_file_contents` 能看到文件**必须同时满足。只信 CI 绿，会被 tarball 那类链路骗过去。任何「从外部 URL 拿文件覆盖仓库」的通道（tarball、sync-goo）都属于这一类，用之前先问：它会不会把仓库拉回去。

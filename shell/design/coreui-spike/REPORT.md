# Core UI Spike 预研报告（VIBEBOOK 实测版）

> **状态：已在 VIBEBOOK（Windows 11 Insider 10.0.29716 云电脑）编译并实测。**
> 三项数字拿到两项；第三项（150% DPI 下透明窗边缘毛刺）与 IME 组字结论**仍是"未测"**，卡点写在下面，未做任何估算填充。
>
> 预研对象：`ghboke/core-ui`（MIT，Windows 10+，Direct2D/D3D11 渲染，Fluent 2，纯 C ABI + `.uix` SFC）。本机检出 `VERSION = 1.9.0.345`。

---

## 一、结论

| # | 指标 | 实测结果 | 怎么量的 |
|---|------|----------|----------|
| 1 | 冷启动（进程创建 → 空窗可见） | **292.3 ms**（3 次：363.9 / 252.2 / 292.3；中位 292.3，均值 302.8） | `GetProcessTimes` 求"进程创建 → WinMain 入口"，此后各阶段用 `GetTickCount64` 折算成"进程创建起算毫秒"；可见 = `IsWindowVisible(hwnd)` 首次为真 |
| 2 | 空窗常驻内存 | **工作集 49.6 MB / 私有 37.4 MB**（3 次中位；三次工作集 58.16 / 49.46 / 49.58，私有 41.34 / 36.62 / 37.38） | `K32GetProcessMemoryInfo`，空窗可见后 3s 取一次（`ms_proc_to_steady`） |
| 3 | 150% DPI 下透明窗边缘毛刺 | **未测** | 见 §1.3 |
| 4 | 中文输入法在 `input` / `textarea` 里组字 | **未测** | 见 §1.4 |

补充数字（同一次运行）：入口 40.9~97.9 ms；`ui_init_with_theme` 完成 ~15 ms；空窗 `ui_page_open_window` 完成 228~302 ms；"第二窗口（IME 窗）也可见" 321.9 ms。

**读数口径必须带上的一句话**：这些数字含 **探针自身的开销**（静态 CRT、QuickJS-NG、LunaSVG、以及探针的双窗口），是"core-ui 空窗基线"，不是 Tako 成品的最终内存/启动指标。对照库 README 宣称的 `<200 ms` 与 `<30 MB`：**冷启动没达标（292 ms），内存没达标（工作集 49.6 MB）**，两项都按实测写，不替库找补。

**方向性结论：core-ui 这条支线不引入。** 理由按实测写实：① 150% DPI 下透明底未生效——`layered_canvas=1` + `ui_window_set_layered_transparent(1)` 在 build 345 上窗口仍为不透明主题色，没有桌面透出（§1.3，V10）；② `system_frame=0` 语义与文档不符，仍出标题栏与标题（V11）；③ 下游静态链接要自己补 `imm32`（§1.2，缺了就是 4 个 LNK2019）；④ 性能未达 README 宣称口径：冷启动 **292.3 ms**（宣称 <200 ms）、工作集 **49.6 MB**（宣称 <30 MB）。按"可选支线不打补丁救"的约定，不改库、不换 build 参数抢救，结论锁定为不引入。

### 1.1 为什么这次能编译（工具链到位的实证）

- **Windows SDK**：`winget install --id Microsoft.WindowsSDK.10.0.26100 --exact --silent`，exit=0。实证 `C:\Program Files (x86)\Windows Kits\10\Include\10.0.26100.0\um\windows.h` ✓、`...\ucrt\stdio.h` ✓、`Lib\10.0.26100.0\um\x64` 下 116 个 lib、`KitsRoot10 = C:\Program Files (x86)\Windows Kits\10\`。
- **Ninja**：`winget install Ninja-build.Ninja`，1.13.2，`--scope user`（解压到用户目录，PATH 需重开 shell）。
- **CMake**：winget 的 `Kitware.CMake` 在提权上下文里被拒（`requested operation is not permitted from an administrator context on packages installed within the user scope`），非提权又超时；GitHub release 直连实测 **约 2 KB/s**（`curl` 240s 只下到 512 KB / 51.87 MB）。改走镜像 `https://gh-proxy.com/https://github.com/Kitware/CMake/releases/download/v4.4.4/cmake-4.4.4-windows-x86_64.zip`，5 分钟拿到 54,400,562 B，`cmake version 4.4.4`。
- **LLVM：没装上**。winget 的 `LLVM.LLVM 23.1.7` 走 GitHub MSI，`InternetOpenUrl() failed 0x80072ee2`（超时）；镜像下载 250 MB 级 MSI 一时拿不到，**放弃 LLVM**。因此本机 **没有 clang-cl / llvm-rc**。
- **改走 MSVC 路径**：库 README 与顶层 `CMakeLists.txt` 允许 **MSVC 2019+**，本机 `VC\Tools\MSVC\14.44.35207` 在位，于是 `vcvars64.bat` + `cmake -G Ninja -DUI_CORE_STATIC=ON -DUI_CORE_MSVC_STATIC_CRT=ON` 配置，`core-ui` target 静态编译。**97/97 全绿，产出 `core-ui.lib`**，另带 `qjs.lib`(2627104 B)、`lunasvg.lib`(4414458 B)、`plutovg.lib`(782810 B)。
- **FetchContent 也踩了网络**：顶层 CMakeLists 的 QuickJS-ng `v0.14.0` 走 GitHub。改用镜像取 tarball 落到本地，`-DFETCHCONTENT_SOURCE_DIR_QUICKJS=... -DFETCHCONTENT_FULLY_DISCONNECTED=ON` 离线喂进去。
- **§2.3 的 rc.exe 卡死未复现**：MSVC 路径下 `CMakeFiles\core-ui-version.rc.res` 正常编出，ninja 没卡。此机（SDK 10.0.26100 + MSVC 14.44）不做 llvm-rc 绕行也能过。

### 1.2 探针（probe）自身的两个必要修正（= 写"能用"的人会踩的坑）

探针是照本机真 `include/ui_core.h` 新写的（`C:\Users\cubeyu\DoubaoWork\tako-win\probe\`，`probe.cpp` + `CMakeLists.txt`），**没有复用 `shell/design/coreui-spike/native/` 那套骨架**（那 13 个文件只在 Linux 本地、没推上远端）。两个必须记的点：

1. **必须加 `/utf-8`**。否则 cl 按代码页 936 解 `ui_core.h` 的中文注释，直接 `error C2061: 语法错误: 标识符"UiViewportCallback"`，连带 `probe.cpp` 一串假错。加 `target_compile_options(... /utf-8)` 后一次过。
2. **静态链必须补 `imm32`**。`UI_CORE_STATIC_SYSTEM_LIBS` 里没有它，但 `core-ui.lib(ui_window.cpp.obj)` 里有 `ImmGetContext / ImmReleaseContext / ImmSetCompositionWindow / ImmSetCandidateWindow`，不补就是 4 个 LNK2019。顶层 CMakeLists 自己链了 `imm32`，所以库内部构建不暴露这个坑，**下游静态链接一定会撞**。

### 1.3 150% DPI 下透明窗边缘毛刺 —— 未测（卡点：透明没生效）

- **面板本身就是 150%**：物理 `2560×1440`，`HKCU\Control Panel\Desktop\LogPixels = 144`，探针读回 `window_dpi = 144`、`window_scale = 1.500`，窗口 380×300 DIP 实测成 570×450 物理像素。**所以这项不需要 `WM_DPICHANGED` 注入**（`dpi144_injected = false`），是真 150% 面板。
- **但"透明窗"没做出来**：按头文件要求给了 `cfg.layered_canvas = 1`，建窗后立刻 `ui_window_set_layered_transparent(win, 1)` + `ui_window_set_background_mode(win, 1)`，页面 `.root` 背景 `transparent`、面板 `rgba(255,255,255,0.09)` + `1px rgba(255,255,255,0.32)` 描边 + `border-radius: 16px`。实测窗口整体**是不透明的主题窗口色**（不是桌面透出），与 `ui_core.h` L1792-1796 描述的"清屏全透明、alpha=0 像素点穿"不符。
- **结果**：没有真正的透明边缘可检视，**毛刺"未测"**，不写成"无毛刺"。
- **可见记录（不是结论，只是现象）**：这张实心卡片在 150% 下的圆角与 1px 描边，3 倍最近邻放大看**边缘是平滑的、没有阶梯状硬毛刺**（证据图 `probe/edge-zoom.png`）。但它画在不透明底上，**不能替代透明边缘的判定**。
- 按"可选支线不打补丁救"的约定，没有去改库、没有换 build 参数抢救，直接把事实写进报告。

### 1.4 中文输入法组字 —— 未测（卡点：前台锁 + 这台机器正在被人用）

- 探针里 `input` / `textarea` 都做了（`<input v-model="imeInput">` + `<textarea v-model="imeText">`，退出时用 `ui_page_get_json` 回读），**注入通道也写好了**（自抢前台 → `WM_LBUTTONDOWN` 点 textarea → `SendInput` 打 `nihao` + 空格），并且加了硬保险：`GetForegroundWindow() != 自己的 hwnd` 就一个键都不发。
- 实测 **`ime_focus_ok = 0`，`ime_keys_sent = 0`**：`SetForegroundWindow` 被前台锁拒（这机器前台是用户正在用的豆包客户端），连"先发一个无副作用 F24 抢占最近输入进程再抢前台"的常规解也没成功。
- 第一次尝试时（未加保险的早期脚本）按键落到了前台另一个窗口里，属误输入；随后停止注入，改用"抢不到就不打"的保险版本。
- **结论：`ime_textarea_json` / `ime_input_json` 都是空串，IME 组字"未测"**。卡点不是 core-ui 能力，是**没法在这台正在被使用的桌面上安全夺取焦点做真实键入**。要补这一项，需要一台没人用的 Windows 机（或换用户会话）再跑 `coreui-probe.exe --seconds 18 --ime-auto`。

---

## 二、文档里已经确定的约束（读文档所得，未变）

### 2.1 构建链

- 平台：Windows 10（1709+）x86_64；CMake 3.20+；编译器 **MSVC 2019+ 或 clang-cl**，C++17；生成器 Ninja。
- 库自带 `scripts/build-clang-cl.ps1`（导入 `vcvars64.bat` → `cmake -G Ninja` → 构建；target：`core-ui` / `core-ui-static` / `ui-demo-uix` / `golden_runner`）。**注意实际 target 名**：`UI_CORE_STATIC=ON` 时静态库 target 就叫 `core-ui`，`core-ui-static` 那个 target 只在非静态配置下才有——照文档写 `--target core-ui-static` 会直接 `ninja: error: unknown target`（本次实测踩到）。
- 静态链接必须定义 `UI_CORE_STATIC`，否则 `UI_API` 展开成 `__declspec(dllimport)`，链接静态归档报一堆 `unresolved __imp_ui_*`。
- 静态链建议 `/MT` CRT；系统库清单见 `UI_CORE_STATIC_SYSTEM_LIBS`（**需另补 `imm32`**，见 §1.2）。

### 2.2 不支持 MinGW

`CMakeLists.txt` L20-23 明确：MinGW 已不支持，配置期直接报错，只认 MSVC / clang-cl。

### 2.3 rc.exe 坑（llvm-rc 绕行）

文档记录：SDK `rc.exe`（10.0.26100）在 ninja 子进程里会卡死；自带脚本探测到同目录 `llvm-rc.exe` 时替换 `CMAKE_RC_COMPILER`。**本机实测（MSVC + ninja + SDK 10.0.26100）未复现卡死**，`.rc` 正常产出 `.res`。

### 2.4 `<custom>` 控件的线程 / 绘制模型

- **线程**：所有 UI API 必须在主线程调用；工作线程回主线程用 `ui_window_invoke_sync`。
- **回调签名**（`ui_core.h` L1401-1413）：draw `void(*)(UiWidget, UiDrawCtx, UiRect, void*)`；鼠标 `int(*)(UiWidget, float x, float y, int btn, void*)`，`btn=1` 表示左键按下、`0` 表示没按左键（不是按钮编号），返回非 0 吞事件，x/y 是窗口 DIP。
- **绘制接口**：draw 回调内只用 `ui_draw_*`；`UiDrawCtx` 是不透明 `void*`，没导出 raw D2D getter；离屏唯一公开路径 `ui_offscreen_begin/end`。
- **命中测试**：按最深层子节点矩形命中，无自定义命中回调；非矩形点穿未见接口。
- **焦点**：custom 默认 `focusable=0`，要接键盘先 `ui_custom_set_focusable(w,1)`。
- **页面侧挂载**：`.uix` 写 `<custom id="..."/>`，C 端 `ui_widget_find_by_id(ui_page_root(page), id)` 拿句柄挂回调。

### 2.5 透明窗在这套框架里靠什么实现

- **分层画布窗口**：`UiWindowConfig.layered_canvas = 1`（build 319）——`WS_EX_LAYERED` + `UpdateLayeredWindow`，渲染线程离屏绘制读回内存，UI 线程一次提交"位置+尺寸+画面"；**建窗时定型，不能运行中切换**；跳过开场动画；不支持最大化预置。
- **透明清屏 / 点穿**：`ui_window_set_layered_transparent(win,1)`（build 321）——清屏全透明、alpha=0 像素鼠标点穿；仅对 `layered_canvas` 窗口有效。**本机在 build 345 上按此调用未见透明生效（§1.3），记为待复核**。
- **背景不擦除**：`ui_window_set_background_mode(win,1)`——画布模式下控件自己画满客户区，避免扩窗背景闪；要求控件覆盖整个客户区。
- **弹出层**：菜单 / popup 走 DirectComposition + 透明 swap chain，圆角真 D2D 抗锯齿。
- **未覆盖项**：置顶（`HWND_TOPMOST`）、整窗 `WS_EX_TRANSPARENT` 点穿没有公开配置，需宿主拿 `ui_window_hwnd(win)` 自己拼。

### 2.6 其它已确定的框架约束

- **一个 `.uix` = 一个 Page = 一个窗口**；模板恰好一个根元素；`<import>` 1.5.0 已删；多窗口靠宿主分别 load + `ui_page_open_window`，`ui_run()` 服务全部窗口。
- **脚本**：Vue 3 Options API，QuickJS-NG 求值；无 `<script setup>`、无组合式、无 props/emit/slot、无 DOM/Web API。
- **C 端联动**：methods 不能直接调 C；模式是 JS 写状态 → 宿主 `SetTimer` 轮询 `ui_page_get_json` → 调 C API。
- **i18n**：`.lang` UTF-8、`key=value`、`#/;` 注释；`{{ $t('key') }}`；`ui_page_set_locale` 后所有 `$t` 重 fire。
- **主题**：`ui_theme_set_mode(UI_THEME_DARK/LIGHT)` 一行切换，CSS 变量重级联。
- **DPI**：库初始化时设 Per-Monitor V2 上下文，宿主不要重复设置；几何单位 DIP，换算用 `ui_window_dpi` / `ui_window_dpi_scale`。
- **自动化验证**：60+ `ui_debug_*` 事件注入 + 每窗口独立命名管道，可做点击/输入/选菜单/截图闭环自检。

---

## 三、TODO(verify) 汇总

| 编号 | 待验证项 | 现状 |
|------|----------|------|
| V1 | 是否存在库内 topmost 开关 | 未发现；宿主 HWND 方案待实测 |
| V2 | 整窗 `WS_EX_TRANSPARENT` 与 layered 路径是否冲突 | 文档未记录该 ex style 用法 |
| V3 | 能否从 `UiDrawCtx` 取 raw ID2D1DeviceContext / 位图 | 头文件无 getter |
| V4 | 非矩形（章鱼轮廓）命中裁剪 / 点穿 | 无自定义命中回调导出 |
| V5 | 目标窗选择策略与跟随锚点 | 产品决策 |
| V6 | 自带构建脚本是否放开外部源目录参数 | 脚本 `-S $repo` 写死；本次是自写 CMakeLists 对齐 |
| V7 | 应用清单 Per-Monitor V2 声明是否要补 | 库内已设上下文；并存兼容性待实测 |
| V8 | 静态归档文件名 / 输出目录 | **已实测**：`<build>/core-ui.lib`（另有 `_deps/quickjs-build/qjs.lib`、`third_party/lunasvg/lunasvg.lib`、`third_party/lunasvg/plutovg/plutovg.lib`） |
| V9 | 中文输入法组字/候选/上屏体验 | **未测**（§1.4） |
| V10 | `layered_canvas=1` + `ui_window_set_layered_transparent(1)` 在 build 345 上为何未出透明效果 | **待复核（结论：不引入）**：实测窗口仍不透明（§1.3）；按支线不救约定，不再用库自带 demo 复核用法差异还是回归 |
| V11 | `system_frame=0` 时窗口仍显示标题栏 | **待复核（结论：不引入）**：实测 `cfg.system_frame = 0`，窗口仍有标题栏与标题（页面未写 `<TitleBar>` 时同样出现），字段语义与文档不符 |

---

## 四、交付物清单

### 4.1 本目录（远端 `shell/design/coreui-spike/`）

| 文件 | 用途 |
|------|------|
| `REPORT.md` | 本报告（远端唯一文件） |
| `spike-octopus.uix` / `spike-settings.uix` / `lang/*` / `native/*` / `build.ps1` / `CMakeLists.txt` / `coreui-spike-windows.yml` | 骨架，**仍只在 Linux 本地，未推** |

### 4.2 VIBEBOOK 上真正跑起来的探针（不入库）

| 路径 | 说明 |
|------|------|
| `C:\Users\cubeyu\DoubaoWork\tako-win\core-ui\` | ghboke/core-ui 检出（VERSION 1.9.0.345）+ `build-static\core-ui.lib` |
| `C:\Users\cubeyu\DoubaoWork\tako-win\probe\probe.cpp` | 探针（`--out` / `--seconds` / `--ime-auto` / `--no-ime` / `--no-empty` / `--dpi144`） |
| `C:\Users\cubeyu\DoubaoWork\tako-win\probe\CMakeLists.txt` | 下游静态链接的最小工程（含 `/utf-8`、`imm32`、`CORE_UI_BUILD_DIR` 依赖库） |
| `...\probe\build\coreui-probe.exe` | 2,791,424 B，静态 CRT |
| `...\probe\build\run1..3.json` | 三次空窗冷启动/内存原始读数 |
| `...\probe\edge-zoom.png` | 150% 下实心卡片圆角/描边 3× 放大（现象记录，不是透明边缘结论） |

> 约束遵守：未改 Tako 源码；未改 core-ui 源码（透明未生效只记录、不打补丁）；Linux 云主机不编译；所有数字来自本机真实运行，未测项写"未测"+卡点。
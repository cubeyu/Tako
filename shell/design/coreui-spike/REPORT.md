# Core UI Spike 预研报告（草稿）

> **状态：未编译（工具链缺 Windows SDK / CMake / Ninja / clang-cl），三个数字与 IME 结论为空，待补工具链后重跑。**
>
> 预研对象：`ghboke/core-ui`（MIT，Windows 10+，Direct2D/D3D11 渲染，Fluent 2，纯 C ABI + `.uix` SFC）。
> 本报告只做「读文档 + 写骨架」，**未在本机编译、未量任何数据**。所有实测项在补齐工具链后的 Windows 机器（VIBEBOOK）上补。
> 文档依据：`llms.txt`、`docs/uix-ai-guide.md`、`docs/uix-guide.md`、`docs/debug-simulation.md`、`UI_CORE_API.md`、`docs/c-api.md`、`docs/controls.md`、`docs/getting-started.md`，并对照本地检出的 `include/ui_core.h` 导出声明核实函数名。

---

## 一、结论（待 Windows 实测后定稿）

**一句话结论：暂判「能（待验证）」** —— 章鱼窗所需的无边框、透明底、`<custom>` 自绘与鼠标回调，设置窗所需的 TitleBar、深浅主题切换、语言下拉、textarea，在库文档/头文件中都有对应控件与接口；**置顶、跟随目标窗、整窗鼠标点穿没有公开 API，需宿主用 Win32 在库窗口 HWND 上拼装**，与分层窗路径是否兼容必须实测。

### 待测数字（VIBEBOOK 上补，骨架阶段不填估算值）

| # | 指标 | 结果 | 备注 |
|---|------|------|------|
| 1 | 冷启动（进程启动 → 首帧可见） | **待测（VIBEBOOK）** ms | README 宣称 `<200 ms`，仅作对照基线，不是本 spike 实测值 |
| 2 | 空窗内存（章鱼窗 + 设置窗常驻） | **待测（VIBEBOOK）** MB | README 宣称 `<30 MB`，仅作对照基线 |
| 3 | 150% DPI 下透明窗边缘有无毛刺 | **待测（VIBEBOOK）** | 记录：有/无、毛刺位置（描边/圆角/阴影边距）、缩放切换后是否残留 |

### IME 结论（待测）

**待测（VIBEBOOK）**：中文输入法在 `textarea` / `input` 中能否正常组字、候选词选择、上屏。
- 源码侧已见到 `WM_IME_STARTCOMPOSITION / WM_IME_COMPOSITION / WM_IME_ENDCOMPOSITION` 处理与候选窗跟随光标定位（`src/ui/ui_window.cpp` L2043-2055），结果字符走 `WM_CHAR` 进入聚焦控件；`VK_PROCESSKEY` 组字期间按键不转发控件。
- 但公开文档没有 IME 测试矩阵，**不能据此判定组字体验正常**，必须在 Windows 上用中文输入法实测（组词、退格删组字串、数字选字、焦点切换）。

### 卡点（事实版：本次实测被工具链卡住，非库能力问题）

**实测环境**：VIBEBOOK，Windows 10.0.29716 云电脑。

- **在位**：MSVC 工具集 `VC\Tools\MSVC\14.44.35207`；`VC\Auxiliary\Build\vcvars64.bat`（vccars64 等价物）在位；有 `winget` 与 `choco` 可装包。
- **缺位**：
  - `C:\Program Files (x86)\Windows Kits\10` 下只有 `UnionMetadata`，**没有 `Include` / `Lib`（Windows SDK 未安装）**；
  - 没有 `cmake`、`ninja`、`clang-cl`（VS 2022 Community 的 CMake / Ninja / LLVM 组件均未装）。
- **硬卡点**：骨架源码 `#include <windows.h>` 依赖 Windows SDK 头与库；SDK 缺位时，任何 Win32 / Direct2D 目标都无法编译，clang-cl 与链接器都跑不起来。
- **本次结果**：**未能编译**；冷启动、空窗内存、150% DPI 透明窗毛刺、IME 组字四项结论**一律为空**，不填估算值。待补 Windows SDK + CMake + Ninja + LLVM（`clang-cl` / `llvm-rc`）后重跑。
- 其余库能力待验证项（V1–V9 中关于 topmost / 点穿 / raw D2D / 命中裁剪 / 跟随策略等）维持源码层 `TODO(verify)`，等可编译后再在 Windows 上实测。

---

## 二、文档里已经确定的约束

### 2.1 构建链

- 平台：Windows 10（1709+）x86_64；CMake 3.20+；编译器 **MSVC 2019+ 或 clang-cl**，C++17；生成器 Ninja。
- 构建必须从 **PowerShell** 跑库自带 `scripts/build-clang-cl.ps1`：脚本自行导入 `vcvars64.bat` 环境（INCLUDE/LIB/PATH），再 `cmake -G Ninja` 配置 + 构建；target 见 README（`core-ui` / `core-ui-static` / `ui-demo-uix` / `golden_runner`）。
- 静态链接必须定义 `UI_CORE_STATIC`，否则 `ui_core.h` 把 `UI_API` 展开成 `__declspec(dllimport)`，链接静态归档会报一堆 `unresolved __imp_ui_*`（`cmake/UiCoreHelpers.cmake` 注释；`docs/getting-started.md` 方式 B）。
- 静态链建议 `/MT` CRT（release 自带 `core-ui.lib` 按 `/MT` 编，混用 `/MD` 会触发 LNK4098）。
- 系统库清单（静态链）：`user32 gdi32 shell32 ole32 d2d1 d3d11 dxgi dxguid dwrite dwmapi uxtheme windowscodecs gdiplus shlwapi`（helper 里的 `UI_CORE_STATIC_SYSTEM_LIBS`；顶层 CMake 另含 `imm32`）。

### 2.2 不支持 MinGW

- README「Requirements」与顶层 `CMakeLists.txt`（L20-23）明确：**MinGW 已不支持**，配置期直接报错。工具链只认 MSVC / clang-cl（Windows）。

### 2.3 rc.exe 坑（llvm-rc 绕行）

- Windows SDK 的 `rc.exe`（10.0.26100 版本）在 ninja 子进程上下文里会卡死：预处理 `.rc` 后不写 `.res`。
- 自带脚本探测到同目录 `llvm-rc.exe` 时，用 `-DCMAKE_RC_COMPILER=<llvm-rc.exe>` 替换（`scripts/build-clang-cl.ps1` L116-122）。CI / 自建环境必须保证 LLVM 工具链在 PATH 上，否则资源编译会踩同一个坑。

### 2.4 `<custom>` 控件的线程 / 绘制模型

- **线程**：所有 UI API 必须在主线程调用（`UI_CORE_API.md` 注意事项 1；`c-api.md`）。库在主线程派发 draw / 鼠标 / 键盘回调。工作线程要回主线程操作控件，用 `ui_window_invoke_sync(win, fn, ud)` marshal。
- **回调签名**（`ui_core.h` L1401-1413）：
  - draw：`void (*)(UiWidget w, UiDrawCtx ctx, UiRect rect, void* ud)`
  - 鼠标：`int (*)(UiWidget w, float x, float y, int btn, void* ud)`；`btn=1` 表示左键按下、`0` 表示没按左键（**不是按钮编号**）；返回非 0 = 吞掉事件；`mouse_up` 的 `btn` 恒为 0。x/y 是窗口 DIP 坐标，与 draw rect 同一坐标系。
- **绘制接口**：draw 回调内只使用 `ui_draw_*` 系列（fill/rect/ellipse/rounded_rect/line/text/bitmap/clip/transform/layer…）；`UiDrawCtx` 是不透明 `void*`，头文件未导出原始 D2D 设备/位图 getter。离屏位图的唯一公开路径是 `ui_offscreen_begin(w,h)` → `ui_draw_*` → `ui_offscreen_end(ctx, out_bgra, stride)`（像素单位、固定 96 DPI；begin/end 同线程、不可嵌套，不要在 draw 回调内发起）。
- **命中测试**：库按最深层子节点矩形命中；未导出自定义命中测试回调。非矩形形状的点穿/裁剪在现有公开 API 中未见对应接口（TODO(verify)）。
- **焦点**：custom 默认 `focusable=0`（纯展示，不抢 Tab / 点击焦点）；要接键盘交互先 `ui_custom_set_focusable(w, 1)`。
- **页面侧挂载**：`.uix` 里写 `<custom id="..."/>`，C 端 `ui_widget_find_by_id(ui_page_root(page), id)` 拿句柄后挂回调。

### 2.5 透明窗在这套框架里靠什么实现

- **分层画布窗口**：`UiWindowConfig.layered_canvas = 1`（build 319）—— `WS_EX_LAYERED` + `UpdateLayeredWindow`，渲染线程离屏绘制并读回内存，UI 线程一次提交位置+尺寸+画面；**建窗时定型，运行中不能切换**；自动跳过开场动画；不支持最大化预置。
- **透明清屏 / 点穿**：`ui_window_set_layered_transparent(win, 1)`（build 321）—— 清屏全透明，页面没画背景的像素透出桌面，**alpha 为 0 的像素鼠标点穿**；仅对 `layered_canvas` 窗口有效。
- **背景不擦除**：`ui_window_set_background_mode(win, 1)` —— 画布模式下控件自己画满客户区，避免 `SetWindowPos` 扩窗时背景色闪；要求控件覆盖整个客户区，否则残留前帧像素。
- **弹出层**：菜单 / popup 走 DirectComposition + 透明 swap chain，圆角是真 D2D 抗锯齿，阴影 D2D 多层合成（`uix-guide.md` §17）。
- **未覆盖项**：置顶（HWND_TOPMOST）、整窗 `WS_EX_TRANSPARENT` 点穿没有公开配置；骨架取 `ui_window_hwnd(win)` 后由宿主 Win32 处理，兼容性待实测。

### 2.6 其它已确定的框架约束（影响 spike 写法）

- **一个 `.uix` = 一个 Page = 一个窗口**；模板必须恰好一个根元素；`<import>` 子组件系统 1.5.0 已删；多窗口靠宿主分别 `ui_page_load_file/string` 后各自 `ui_page_open_window`，`ui_run()` 服务全部窗口。
- **脚本能力**：Vue 3 Options API（`data()/computed/methods`），QuickJS-NG 求值；无 `<script setup>`、无组合式 API、无生命周期 hooks、无 props/emit/slot、无 DOM/Web API、不能 import npm 包。
- **C 端联动**：methods{} 不能直接调 C 函数（`ui_page_set_handler` 1.5.0 已移除）；模式是 JS 写状态 → 宿主 `SetTimer` 轮询 `ui_page_get_json` → 调 `ui_theme_set_mode` / `ui_page_set_locale` 等（参照 `demo/ui_demo_uix.cpp`）。
- **i18n**：`.lang` 文件 UTF-8、`key=value`、`#/;` 注释；模板 `{{ $t('key') }}` 或 `@key` 语法糖；`ui_page_set_locale` 后所有 `$t` 绑定自动重 fire；缺 key 回退 key 本身。
- **主题**：`ui_theme_set_mode(UI_THEME_DARK/LIGHT)` 一行切换，CSS 变量（`--bg/--fg/--accent/...`）自动重级联。
- **DPI**：库初始化时设置 Per-Monitor V2 上下文（`src/ui/ui_context.cpp`）；宿主不要在 `ui_init*` 之前重复设置。几何单位 DIP；换算用 `ui_window_dpi(win)` / `ui_window_dpi_scale(win)` + `MulDiv`。
- **自动化验证**：60+ `ui_debug_*` 事件注入 + 每窗口独立命名管道；可做点击/输入/选菜单/截图的闭环自检（`docs/debug-simulation.md`）。

---

## 三、TODO(verify) 汇总（骨架里已逐条标注）

| 编号 | 待验证项 | 依据缺失 |
|------|----------|----------|
| V1 | 是否存在库内 topmost 开关 | 对照 `ui_core.h` 窗口模块未发现；宿主侧 HWND 方案待实测 |
| V2 | 整窗 `WS_EX_TRANSPARENT` 与 layered 路径是否冲突 | 文档未记录该 ex style 用法 |
| V3 | 能否从 `UiDrawCtx` 取 raw ID2D1DeviceContext / 位图 | 头文件无 getter；`ui_draw_*` 是唯一公开绘制层 |
| V4 | 非矩形（章鱼轮廓）命中裁剪 / 点穿 | 无自定义命中测试回调导出 |
| V5 | 目标窗选择策略与跟随锚点 | 产品决策，骨架为前台窗占位 |
| V6 | 自带构建脚本是否放开外部源目录参数 | 现脚本 `-S $repo` 写死；spike 独立配置 vcvars 导入待对齐 |
| V7 | 应用清单 Per-Monitor V2 声明是否需要补充 | 库代码路径已设上下文；并存兼容性待实测 |
| V8 | 静态归档文件名 / 输出目录 | 以 Windows 构建产物为准 |
| V9 | 中文输入法组字/候选/上屏体验 | 文档无 IME 测试矩阵 |

---

## 四、交付物清单（本目录）

> 命名说明：任务原稿的 `spike.uix` 按库真实语法拆开——一个 `.uix` 只能是一个 Page / 一个窗口（§2.6），因此两个窗口对应两个文件：`spike-octopus.uix`（章鱼窗）与 `spike-settings.uix`（设置窗）。

| 文件 | 用途 |
|------|------|
| `spike-octopus.uix` | 章鱼跟随窗界面：无边框 + `<custom id="octopus-canvas">` 自绘区域 |
| `spike-settings.uix` | 设置小窗：TitleBar、主题 toggle、语言 select、IME 测试 textarea |
| `lang/zh.lang` / `lang/en.lang` | 中英 i18n 语言包（key=value） |
| `native/main.cpp` | Win32 入口：初始化、双 Page/双窗口打开、主题/语言轮询、跟随启停、收尾 |
| `native/custom_canvas.h/.cpp` | `<custom>` 绘制与鼠标回调挂载（draw/mouse down/move/up） |
| `native/overlay_follow.h/.cpp` | `SetWinEventHook` 跟随目标窗：位置同步、显隐/销毁处理 |
| `native/dpi_aware.h` | Per-Monitor V2 约定与 DIP↔px 换算辅助 |
| `build.ps1` | 构建入口：先调库自带 `build-clang-cl.ps1` 编静态归档，再配置构建 spike |
| `CMakeLists.txt` | spike 唯一工程体系：可执行目标、include、静态/动态链接回退、资源内嵌 |
| `coreui-spike-windows.yml` | `.github` 形态 CI job 片段：Windows runner、装 LLVM、跑 `build.ps1` |
| `REPORT.md` | 本报告 |

> 约束遵守：未修改 Tako 任何源码；未引入 CMake 以外的工程体系；文档没有的能力均标 `TODO(verify)` 并注明依据；Linux 云主机不编译；VIBEBOOK 因工具链缺位（Windows SDK / CMake / Ninja / clang-cl）本次未编译、未量数据。

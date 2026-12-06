# Architecture / 架构说明

本文描述 Desktop Notes 2.0 的模块边界、数据流与关键设计决策，供后续维护和原生重写参考。

## 1. 总览

```
                 ┌──────────────────────────── app.py ───────────────────────────┐
                 │ 启动参数 · 单实例 · 日志 · 设置 · 主题 · 托盘 · 生命周期          │
                 └───────────┬───────────────────────────────┬───────────────────┘
                             │                               │
                  AnnotationSession                    NotebookWindow
             (多屏 Overlay + ToolPanel)            (笔记库 + PageCanvas + 编辑器)
                             │                               │
                             └──────────────┬────────────────┘
                                            │
                                   CanvasController
                             (工具状态 · 预览 · 撤销重做 · 信号)
                                            │
                                        Document
                                  (矢量笔迹的唯一事实来源)
                                            │
                  ┌─────────────────────────┼─────────────────────────┐
             RasterRenderer            serializer.py              exporter.py
        (每屏增量 ARGB 缓存)      (.dnb ZIP 原子读写)        (PNG/PDF/合成)
```

核心原则：**矢量文档是唯一事实源**。屏幕显示、缩略图、导出均由文档派生；渲染缓存只是性能优化，可随时重建。

## 2. 目录与职责

| 模块 | 职责 |
| --- | --- |
| `app.py` | 入口、参数解析、QApplication 配置、单实例、模式切换、热键/托盘/设置接线、退出清理、`--self-test`；笔记本前台时挂起桌面标注，焦点离开本应用（`focusWindowChanged`/`applicationStateChanged`）后恢复工具栏 |
| `core/model.py` | `Document`、`Stroke`、`TextItem`、边界、文本内容、页面尺寸；序列化字典 |
| `core/controller.py` | `CanvasController`：当前工具/颜色/笔粗、预览笔迹、提交、撤销重做、清屏、信号 |
| `core/renderer.py` | `RasterRenderer`：按屏幕/画布尺寸与 DPR 建立 ARGB32_Premultiplied 缓存，支持增量线段绘制与整层重建；可选 `ink_mapper` 做仅显示用的配色适配 |
| `core/rendering.py` | 单条笔迹的绘制（画笔、荧光笔、形状、文字、激光）、激光配色、橡皮擦 `CompositionMode_Clear`；`dark_ink` 在深色纸面上提亮墨迹并保留色相与透明度 |
| `core/geometry.py` | 形状几何计算（箭头、椭圆、矩形规范化、命中区域）与 Catmull-Rom 平滑曲线 |
| `core/history.py` | `QUndoStack` 命令：`AddStrokeCommand`、`ClearCommand`、`EraseStrokesCommand`，200 步上限 |
| `core/note.py` | `Note` 数据对象（id、标题、时间、分组、路径、缩略图、背景截图、文档） |
| `core/serializer.py` | `.dnb` 写入/读取：manifest + document + thumbnail + 可选 background；`update_manifest` 只改写 manifest 键（改分组不动笔迹与日期）；原子替换、zip 路径与大小校验、schema 版本检查 |
| `services/notebook_store.py` | 笔记库：创建/加载/保存/删除（回收站）、欢迎笔记、排序、缩略图生成 |
| `services/settings.py` | `QSettings`（INI）强类型封装，默认值集中定义 |
| `services/paths.py` | 安装版/便携版/测试数据目录、自定义数据目录的引导记录与迁移、`bundled_root()` |
| `services/exporter.py` | `render_annotations`、`compose`、`save_png`、`save_pdf`、缩略图 |
| `services/logging_setup.py` | 滚动日志、Qt 消息接入、全局异常钩子（离屏时禁止弹窗） |
| `platform_win/hotkeys.py` | `RegisterHotKey` + `QAbstractNativeEventFilter`；`parse_hotkey`、`HotkeyManager.rebind` 带回滚 |
| `platform_win/single_instance.py` | `QLocalServer/QLocalSocket` 单实例与命令转发 |
| `platform_win/autostart.py` | HKCU `Run` 键开机自启 |
| `platform_win/click_through.py` | `WS_EX_TRANSPARENT` 点击穿透 |
| `platform_win/foreground.py` | `GetForegroundWindow` + 进程号比对，判断前台是否属于其它应用（用于决定挂起的标注工具栏是否恢复） |
| `platform_win/screenshot.py` | `QScreen.grabWindow(0)` 抓屏；抓屏前调用 `DwmFlush` 等待合成器提交最新画面 |
| `ui/annotation.py` | 标注会话：每屏 Overlay、冻结流程、选区抓屏（原地隐藏绘制 → 抓屏 → 恢复 UI → 导出）、复制、保存到笔记本、模式状态；`suspend()`/`resume()` 在笔记本到前台时收起窗口但保留笔迹与工具状态，选区期间临时关闭点击穿透并在结束后恢复 |
| `ui/overlay.py` | 透明覆盖窗口：文档坐标映射、绘制、鼠标/键盘、激光点、橡皮擦光标；选区拖动只重绘变化区域，抓屏期间仅选区矩形内留空，屏幕其余部分保持原样 |
| `ui/toolbar_window.py` | 置顶工具栏窗口（拖动、左右边缘/手柄调整宽度，最小宽度 56 可缩成单列竖排；调整时保留正常鼠标捕获，隐藏/失焦时取消，避免残留调整状态导致按钮失效；高度始终随换行贴合，最大高度受屏幕约束，丢弃异常的旧高度） |
| `ui/toolbar_items.py` | 标注工具栏组件注册表（键、图标、分组、默认顺序）与 JSON 序列化；`None`/空串回退默认，显式 `[]` 表示空序列 |
| `ui/tool_panel.py` | 工具栏全部按钮与弹出面板（颜色、笔粗、选区）；按可配置顺序重建布局（隐藏被移除组件、分组分隔线；当前工具不在序列中时在末尾显示该按钮作为选中提示）；显示时从控制器强制同步选中态，工具/颜色变化整面板重绘，整笔橡皮擦带圆点标记 |
| `ui/flow_layout.py` | 按可用宽度换行的 `FlowLayout`；支持行内按剩余宽度均匀分布间距（`justify`），行首/行尾自动隐藏分隔线，宽度变化时驱动高度与按钮位置 |
| `ui/notebook_window.py` | 笔记本主窗口、库列表（ExtendedSelection：`Ctrl` 多选 / `Shift` 连选、批量删除）、分区标签（`QTabBar`，追加到分组/重命名/删除）、自动保存、菜单、快捷键、右键复制、导出；获得激活或从任务栏还原时发出 `activated`，供 `app.py` 挂起桌面标注 |
| `ui/note_delegate.py` | OneNote 风格页面行绘制：标题、修改时间、缩略图、悬停与紫色选中条；深色主题下缩略图自动压暗 |
| `ui/page_canvas.py` | 笔记画布（浅色/深色纸面、点阵、缩放、平移滚轮）与编辑器工具栏；手动缩放 20%–150%，按窗口自适应铺满以“一对边贴住编辑区边界”为判据（不设百分比上限）；深色模式通过显示映射提亮墨迹，带截图底图的笔记保持原始配色 |
| `ui/settings_dialog.py` | 常规/工具栏/快捷键/关于四个页签、自启、数据目录选择与迁移、许可入口；工具栏页以自定义 MIME 拖放维护待选与序列两份列表，接受时写回 `annotation/toolbar_order` |
| `ui/hint.py` | 标注过程中的瞬时提示条：从工具栏侧边滑出（象限 1/2 在右半屏向左、3/4 在左半屏向右，避让停靠的任务栏），高度跟随工具栏，约 1.3 秒后淡出，替代逐条托盘通知 |
| `ui/dialogs.py` | 自绘无边框弹窗（删除确认、分组命名/重命名）：圆角卡片、投影、危险色按钮，跟随浅/深色主题；原生标题栏无法适配深色 |
| `ui/help_dialog.py` | 快捷使用帮助：当前全局热键、标注工具键、鼠标/滚轮操作与笔记本快捷键 |
| `ui/theme.py` | OneNote 风格的紫色强调色与暖灰中性色；浅色/深色 QSS、调色板与图标刷新 |
| `ui/tray.py` | 托盘图标与菜单 |
| `ui/icons.py` | SVG 着色渲染与图标缓存；悬停/选中态使用同一色相，不固定为白色 |
| `i18n.py` | 英文源字符串 + 中文词典，运行时切换 |

## 3. 标注数据流

1. 用户按下鼠标 → `OverlayWindow.mousePressEvent` 将局部坐标转换为虚拟桌面文档坐标。
2. `CanvasController` 创建临时 `Stroke` 并记录原始采样点；画笔、荧光笔、激光与形状通过 `preview_changed` 通知界面实时重绘整条预览。
3. 松开鼠标 → `controller.commit()` 将笔迹加入 `Document` 并推入 `QUndoStack`，再重建缓存。画笔与荧光笔使用经过每个采样点的 Catmull-Rom 三次贝塞尔曲线，因此预览与最终笔迹一致，且始终贴合光标。
4. 橡皮擦是唯一走增量渲染的工具：普通模式通过 `segment_added` 调用 `RasterRenderer.add_segment` 并 `update(局部脏矩形)`；整笔模式按 `stroke.width + 2×橡皮半径` 的描边路径命中笔迹，整条移除。
5. 撤销/重做/清屏发送 `document_rebuilt`，所有 Overlay 与画布重建缓存。

橡皮擦在透明标注层上用 `CompositionMode_Clear` 擦除；复制或保存时再与截图底图合成，因此擦除是真正的透明而不是涂白。整笔擦除一次拖动只推入一个 `EraseStrokesCommand`，撤销时按原索引恢复笔迹顺序。

保存到笔记本时，以当前屏幕逻辑尺寸作为笔记页面，把截图存为 `Note.background`、笔迹坐标平移到页面内；之后该笔记可像普通笔记一样编辑，并在笔记本内导出 PNG/PDF。

### 多屏与混合 DPI

- 文档坐标 = Qt 全局逻辑坐标（虚拟桌面），每个 Overlay 使用 `QScreen.geometry()` 映射。
- 缓存尺寸 = 屏幕逻辑尺寸 × `devicePixelRatio`，绘制时为 QImage 设置 DPR；`QPainter` 会自动应用该 DPR，因此画笔不能再手动 `scale`，否则笔迹会二次放大并偏移。
- 屏幕增删/分辨率变化触发 `refresh_screens()`，复用或重建 Overlay，并重算文档尺寸。

### 冻结截屏

隐藏工具栏与 Overlay → `QTimer` 等待合成器刷新 → 逐屏 `grabWindow(0)` → 恢复 UI 并显示底图 → 笔迹绘制在底图之上。抓屏令牌（token）防止异步流程在取消后继续。

## 4. 笔记本数据流

- 打开笔记：`NotebookStore.load` → `serializer.load_note` → `Document` → 新建 `QUndoStack`/`CanvasController` → `PageCanvas.set_controller`。
- 编辑：`CanvasController.changed` 启动 1.2 秒单次计时器；超时后 `NotebookStore.save(note, thumbnail)`。
- 保存：同目录临时文件写入 ZIP，`fsync` 后 `os.replace` 原子替换，避免半写文件。
- 切换/删除/退出：强制 flush 未保存内容；删除移动到 `trash/`，可手动恢复。

### `.dnb` 格式（schema 2）

```
note.dnb (ZIP)
├─ manifest.json    {"schema":2,"app_version":..., "title":..., "created":...,
│                    "modified":..., "page_width":..., "page_height":...,
│                    "has_background": true|false}
├─ document.json    {"schema":2,"width":..., "height":..., "strokes":[...]}
├─ thumbnail.png    可选，PNG 缩略图
└─ background.png   可选，保存桌面标注时的屏幕截图
```

读取时限制单条目与总解压大小，拒绝绝对路径/`..`，拒绝未知 schema 与非法工具值。格式升级必须递增 schema 并保留旧版读取路径。

### 数据目录切换

默认根目录由环境变量、便携标记或 `%APPDATA%\Desktop Notes` 决定。用户在设置中改目录时，`SettingsDialog` 把 `notebooks/*.dnb`、`trash/*.dnb` 与 `settings.ini` 复制到目标（不覆盖目标已有文件），并把目标路径写入默认根目录 `settings.ini` 的 `general/data_dir`。下次启动 `AppPaths()` 先读该引导记录；目标目录不可用时回退默认目录。环境变量模式不写引导记录，保持测试与便携环境隔离；切换在重启后生效。

## 5. 生命周期与线程

- 应用常驻托盘：`setQuitOnLastWindowClosed(False)`，退出只由托盘“退出”、单实例消息或系统会话结束触发。
- 全部 UI 与渲染在主线程；导出、保存都是短任务，未引入线程池，避免共享 `Document` 竞态。
- `DesktopNotesApp.shutdown()` 幂等：flush 笔记本、保存标注工具状态、隐藏 Overlay、注销热键、释放单实例、隐藏托盘、同步设置。
- 全局异常钩子写日志；开发/离屏模式不弹模态框，防止 CI 卡死。

## 6. 单实例与命令行

`SingleInstanceGuard` 使用固定本地套接字名（可用 `DESKTOP_NOTES_INSTANCE` 覆盖，自检使用独立名称）。第二个实例把 `annotate`/`freeze`/`notebook`/`settings` 消息发给首个实例后退出，实现“再次点击图标即唤起”。

## 7. 性能要点

- 增量绘制：拖动路径只画新线段，不重绘整屏。
- 每屏独立缓存，DPR 感知，避免每次 `paintEvent` 重放全部笔迹。
- 撤销栈上限 200，防止长会话内存无限增长。
- 缩略图按固定尺寸生成并缓存；笔记列表不加载完整文档。
- 启动时只创建必要的窗口；托盘/热键/单实例都是轻量对象。
- PyInstaller onedir 布局，DLL 一次映射，启动快于 onefile 解压模式。

## 8. 打包与运行环境

- PyInstaller `packaging/desktop_notes.spec`：onedir、窗口模式、排除未使用的 Qt 模块、收集 `desktop_notes/resources` 与 `docs`。
- `paths.is_frozen()` 决定数据与资源根目录；`bundled_root()` 在冻结时优先 `sys._MEIPASS`。
- 安装版数据在 `%APPDATA%\Desktop Notes`；便携版（`portable.flag` 或环境变量）在程序目录 `data/`。
- Inno Setup 安装到当前用户目录，无需管理员权限；卸载不删除用户数据。

## 9. 测试策略

- `pytest` + `pytest-qt`，强制 `QT_QPA_PLATFORM=offscreen`，不弹窗、不抢焦点。
- 单元测试覆盖模型、控制器、序列化安全、导出像素结果、笔记库、设置、热键解析、UI 布局与主题。
- `python main.py --self-test` 在临时数据目录执行端到端流程并保存截图，CI 与本地共用。
- 打包后在 `dist\DesktopNotes` 上运行同一自检，验证资源路径在冻结布局下仍然正确。

## 10. 后续原生重写的边界

Python 版本已把平台相关代码集中在 `platform_win/`，渲染抽象为“矢量文档 → 缓存”，序列化格式与 UI 无关。原生重写时可保留 `.dnb` schema、设置键名与热键默认值，替换 Qt 层即可平滑迁移用户数据。

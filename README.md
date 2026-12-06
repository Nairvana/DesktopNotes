# Desktop Notes / 桌面笔记

![Desktop Notes](desktop_notes/resources/app_128.png)

免费、无账号、无遥测、无广告的 Windows 双模式桌面工具：

- **桌面标注**：在所有窗口之上直接书写、高亮、画形状、打字、投激光笔，可冻结屏幕后再标注，标注层可点击穿透。
- **笔记本**：独立的笔记库，支持缩略图、搜索、自动保存、撤销重做、缩放、点阵纸和多格式导出；`Ctrl` / `Shift` 多选可批量删除，笔记可用侧栏分区标签分组并一键“追加到分组”。

> 本项目为闭源免费软件。Python/PySide6 实现，安装包面向 Windows 10/11 x64。

## 功能

### 桌面标注

- 多显示器独立覆盖层，支持混合 DPI 与热插拔；每个屏幕的笔迹会映射到统一的虚拟桌面坐标。
- 工具：画笔、荧光笔、橡皮擦、直线、矩形、椭圆、箭头、文字、激光笔。
- 颜色与每种工具独立的笔粗，工具状态跨会话保存；滚轮可直接调整当前工具笔粗。
- 颜色、笔粗与设置弹窗始终位于标注层之上，无需开启穿透即可操作；自定义颜色实时预览、确认后立即生效。
- 笔迹使用经过每个采样点的 Catmull-Rom 平滑曲线，实时跟随光标，快速书写也不会出现折角或圆点。
- 橡皮擦支持普通擦除与整笔擦除，右键工具按钮即可切换；整笔擦除一次拖动只占一步撤销。
- 激光笔使用当前选择的颜色与笔粗。
- 绘图实时预览，只有橡皮擦走增量缓存，长时间书写也保持流畅。
- 撤销 / 重做（`Ctrl+Z` / `Ctrl+Y`，上限 200 步）与一键清屏。
- **冻结截屏**：先抓取当前桌面作为底图，再在静止画面上标注，适合讲解与录屏。
- **点击穿透**：开启后鼠标事件直接落到下层窗口，笔迹保持可见；使用选区时临时关闭，选区结束后自动恢复。
- 一键把当前屏幕标注保存为笔记本中的新笔记（截图作为底图）并复制到剪贴板；PNG/PDF 导出在笔记本内完成。
- **选区保存**：拖框选择屏幕区域，自动保存为笔记本新笔记并把选区图片复制到剪贴板；右键或 `Esc` 取消。
- 全局快捷键（默认）：
  - `Ctrl+Alt+D` 显示 / 隐藏桌面标注
  - `Ctrl+Alt+F` 冻结屏幕并标注
  - `Ctrl+Alt+N` 打开笔记本
- 标注层内单键切换工具：`B` / `P` 画笔、`H` 荧光笔、`E` 橡皮、`L` 直线、`R` 矩形、`O` 椭圆、`A` 箭头、`T` 文字、`G` 激光笔；`I` 切换点击穿透。
- 工具栏可拖动、会记住位置；默认以紧凑的两排显示（上排绘图工具、下排颜色与操作），拖动左右边缘或右下角手柄可调整宽度，按钮会按可用宽度自动换行且高度始终贴合内容，双击左侧握把恢复默认大小；`Esc` 隐藏标注层；托盘菜单提供全部入口。
- **自定义工具栏**：在设置 → 工具栏页中，把组件从“待选”拖入“序列”即可添加，拖回待选即可移除，在序列内拖动可排序（也可双击移动）；布局自动保存，“恢复默认”可还原。误用快捷键切到已移除的工具时，该工具按钮会临时出现在序列末尾作为选中提示。
- 系统托盘常驻、单实例运行、开机自启（可选）、启动时最小化到托盘（可选）。

### 笔记本

- 笔记库列表、缩略图、按修改时间排序与即时搜索。
- 新建 / 重命名 / 删除（移入回收站），首次运行自动创建欢迎笔记。
- 自动保存（停止输入约 1.2 秒后写入），崩溃或强退后重新打开仍可恢复最近内容。
- 画布支持点阵纸、手动缩放（20%–150%）、按窗口自适应铺满（放大到一对边贴住编辑区边界）、撤销重做。
- 笔记保存为单个 `.dnb` 文件（ZIP 容器：清单 + 矢量文档 + 缩略图，桌面标注笔记另含截图底图），便于备份和迁移。
- 导出 PNG / PDF；以截图底图保存的标注笔记也会连同截图一起导出。
- 笔记列表右键可把笔记内容复制为图片到剪贴板。
- `帮助 → 快捷使用帮助`（`F1`）汇总当前全局热键、标注工具键、橡皮擦与滚轮操作和笔记本快捷键。

### 其他

- 中文 / English 界面，跟随系统或手动切换。
- 浅色 / 深色 / 跟随系统主题，切换后图标和描边立即适配；深色模式使用深色纸面并自动提亮墨迹，导出仍保持白纸原色。
- 全局快捷键可在设置中重新绑定，冲突时会提示且不会破坏原绑定。
- 无网络请求、无统计上报、无登录。应用数据完全保存在本机。

## 安装

### 安装包（推荐）

1. 运行 `DesktopNotes-Setup-<版本>.exe`。
2. 默认安装到当前用户目录（`%LOCALAPPDATA%\Programs\Desktop Notes`），无需管理员权限。
3. 安装完成后从开始菜单或桌面图标启动；关闭窗口会退出程序，最小化或按 `Esc` 隐藏窗口时继续驻留托盘。
   在开始菜单右键“Desktop Notes”→“固定到任务栏”，可让图标常驻任务栏；
   固定图标与运行实例使用同一个 AppUserModelID，不会出现两个图标。

卸载时不会删除你的笔记数据。

### 便携版

解压 `DesktopNotes-portable-<版本>.zip` 后运行 `DesktopNotes.exe`。压缩包内包含 `portable.flag`，笔记、设置与日志会保存在程序目录下的 `data` 文件夹，可整体拷贝到 U 盘。

### 开发版

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python main.py
```

要求 Python 3.10+（开发与打包使用 3.13）与 PySide6 6.8+。

## 数据位置

| 模式 | 位置 |
| --- | --- |
| 安装版 | `%APPDATA%\Desktop Notes` |
| 便携版 | `<程序目录>\data` |
| 测试 | `%TEMP%` 下的临时目录（自检模式） |

目录结构：

```
Desktop Notes/
├─ notebooks/       笔记文件（*.dnb）
├─ trash/           删除的笔记
├─ cache/           缩略图缓存与自检截图
├─ logs/            运行日志
└─ settings.ini     设置、快捷键、窗口位置
```

可在“设置 → 常规 → 数据目录”中选择其他文件夹（笔记会复制过去，重启生效），也可通过环境变量 `DESKTOP_NOTES_DATA_DIR` 指定；设置 `DESKTOP_NOTES_PORTABLE=1` 可强制便携模式。

## 命令行

```
python main.py [--silent] [--annotate] [--freeze] [--notebook] [--debug] [--version]
```

- `--silent` 启动后只驻留托盘
- `--annotate` / `--freeze` / `--notebook` 直接进入对应模式（已运行时会通过单实例通道转发）
- `--self-test` 在临时目录、离屏模式下执行完整自检并输出截图（供 CI 使用）
- `--debug` 输出调试日志

## 开发

```bash
# 代码检查
ruff check desktop_notes tests main.py tools

# 自动化测试（离屏 Qt，不会弹出窗口）
pytest

# 端到端自检（离屏）
python main.py --self-test

# 重新生成图标与安装图标
python tools/generate_assets.py
```

测试覆盖文档模型、增量渲染、撤销重做、序列化与安全校验、导出、笔记库、设置、全局快捷键解析、工具栏布局、主题、双模式生命周期以及打包后的自检路径。

### 构建 Windows 安装包

需要 [PyInstaller](https://pyinstaller.org/) 与（可选）[Inno Setup 6](https://jrsoftware.org/isinfo.php)。

```bash
python tools/build_windows.py                # 生成 dist\DesktopNotes 与便携 ZIP
python tools/build_windows.py --installer    # 额外生成 Inno Setup 安装包
python tools/build_windows.py --clean        # 清理后重新构建
```

产物位于 `dist\`：

- `DesktopNotes\` — onedir 应用目录
- `DesktopNotes-portable-<version>.zip`
- `DesktopNotes-Setup-<version>.exe`（安装 Inno Setup 后）

CI 配置见 `.github/workflows/windows.yml`：在 Windows 上执行 Ruff、pytest、离屏自检，并上传便携版与安装包工件。

## 项目结构

```
desktop_notes/
├─ app.py                 应用入口、生命周期、模式切换
├─ core/                  文档模型、画布控制器、工具、序列化
├─ services/              笔记库、导出、设置、路径、日志
├─ platform_win/          全局热键、单实例、开机自启
├─ ui/                    覆盖层、工具栏、笔记本窗口、设置、托盘、主题
└─ resources/             应用图标与 SVG 图标
packaging/                PyInstaller spec、版本信息、Inno Setup 脚本
tools/                    资源生成与 Windows 构建脚本
tests/                    离屏自动化测试
docs/                     架构、第三方许可、最终用户许可
legacy/                   初代 PyQt5 原型（仅供对照）
```

## 文档

- [使用说明（面向用户）](使用说明.md)
- [架构说明](docs/ARCHITECTURE.md)
- [打包与发布](docs/PACKAGING.md)
- [第三方组件与许可](docs/THIRD_PARTY_NOTICES.md)
- [更新日志](CHANGELOG.md)
- [最终用户许可协议](docs/EULA.txt)

## 许可

Desktop Notes 为闭源免费软件：可免费用于个人与商业环境，但不允许再分发、修改或反向工程。Qt/PySide6 等第三方组件遵循各自许可，详见 [第三方组件与许可](docs/THIRD_PARTY_NOTICES.md)。

---

**Version 2.0.20** · Windows 10/11 x64 · Python + PySide6

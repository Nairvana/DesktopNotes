# Third-party notices / 第三方组件许可

Desktop Notes 由 Python 与 Qt/PySide6 构建，并使用若干第三方组件。本文件列出这些组件及其许可。完整许可文本位于同目录的 `licenses/` 文件夹。

Desktop Notes is built with Python and Qt/PySide6. This file lists the third-party components and their licenses. Full license texts are in the `licenses/` folder.

---

## Qt for Python (PySide6) and Qt 6

- Components: PySide6, PySide6-Essentials, shiboken6, Qt 6 Core/Gui/Widgets/Svg/Network
- Version: 6.12.0 (application may be rebuilt with a newer 6.x release)
- License: GNU Lesser General Public License v3 (LGPLv3), with the Qt Company LGPL exception
- Project: <https://www.qt.io/qt-for-python>
- Source: <https://download.qt.io/official_releases/QtForPython/> and <https://code.qt.io/cgit/pyside/pyside-setup.git/>
- License texts: `licenses/LGPL-3.0.txt`, `licenses/GPL-3.0.txt`

Desktop Notes dynamically links to the unmodified Qt/PySide6 binaries shipped with the application. Under the LGPLv3 you may replace these libraries with compatible modified versions. In the installed application, the Qt/PySide6 binaries are located in the `_internal` folder next to `DesktopNotes.exe`. Replacing them keeps your rights under the LGPL. No warranty is provided for modified libraries.

Qt includes additional third-party components (for example zlib, libpng, libjpeg-turbo, FreeType, HarfBuzz, PCRE2, SQLite and others depending on the modules shipped). Their notices are distributed with the Qt source and are available from the Qt project at <https://code.qt.io/cgit/qt/qtbase.git/tree/src/3rdparty>. Qt's own licensing information: <https://www.qt.io/licensing/open-source-lgpl-obligations>.

## Python

- Version: 3.13.x
- License: Python Software Foundation License Version 2
- Project: <https://www.python.org/>
- License text: `licenses/Python-LICENSE.txt`
- Source: <https://github.com/python/cpython>

## PyInstaller

- Version: 6.22.x (build-time packaging tool, bootloader is redistributed inside the executable)
- License: GNU General Public License v2 with a special bootloader exception that permits packaging proprietary applications
- Project: <https://pyinstaller.org/>
- License text: `licenses/PyInstaller-COPYING.txt`, `licenses/GPL-2.0.txt`

## Inno Setup

- Version: 6.x (build-time installer compiler; not redistributed as a library)
- License: Inno Setup License
- Project: <https://jrsoftware.org/isinfo.php>

## Application artwork

The application icon and all SVG toolbar icons were created for this project and are proprietary to Desktop Notes.

---

If you believe a component is missing from this list, please open the log folder (`%APPDATA%\Desktop Notes\logs`) and contact the distributor with the version information shown in **Settings → About**.

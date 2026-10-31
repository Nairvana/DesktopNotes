# Packaging and release guide

This document describes how to produce and verify the Windows deliverables.

## Deliverables

| Artifact | Produced by | Contents |
| --- | --- | --- |
| `dist\DesktopNotes\` | PyInstaller spec | onedir application (`DesktopNotes.exe` + `_internal`) |
| `dist\DesktopNotes-portable-<version>.zip` | `tools/build_windows.py` | the onedir app plus `portable.flag`; data stays beside the exe |
| `dist\DesktopNotes-Setup-<version>.exe` | Inno Setup | per-user installer, Start Menu/desktop shortcuts, optional autostart |

## Prerequisites

- Windows 10/11 x64
- Python 3.13 (3.10+ works, but release builds use 3.13)
- `pip install -r requirements-dev.txt` (includes PyInstaller and Pillow)
- Inno Setup 6 for the installer (`ISCC.exe` on PATH, in Program Files, or set `INNO_SETUP_CC`)

## Version bump

Update the version in all of these locations before building:

1. `desktop_notes/version.py` — `__version__`
2. `pyproject.toml` — `project.version`
3. `packaging/version_info.txt` — `filevers`, `prodvers`, `FileVersion`, `ProductVersion`
4. `packaging/installer.iss` — default `AppVersion`
5. `CHANGELOG.md` — new section
6. User-facing docs if the feature set changed

## Build

```powershell
# quality gates
python -m ruff check desktop_notes tests main.py tools
python -m pytest
python main.py --self-test

# application + portable zip + packaged self-test
python tools/build_windows.py --clean

# additionally compile the installer
python tools/build_windows.py --clean --installer
```

The build script runs `DesktopNotes.exe --self-test` inside the packaged layout. This catches missing Qt modules, broken resource paths, and serialization problems that source tests cannot see.

## Code signing (optional)

Code signing reduces SmartScreen warnings. Use an EV or standard code-signing certificate:

```powershell
signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a `
  dist\DesktopNotes\DesktopNotes.exe
signtool sign /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 /a `
  dist\DesktopNotes-Setup-<version>.exe
```

Sign the main executable before compiling the installer so the installed executable is signed too. Verify with `signtool verify /pa /v <file>`. Keep the certificate outside the repository.

## Installer behavior

- Default install directory: `%LOCALAPPDATA%\Programs\Desktop Notes` (no elevation).
- The EULA is shown during setup.
- Optional desktop shortcut and optional autostart (`HKCU\...\Run` with `--silent`).
- Uninstall removes program files and the autostart value; it never deletes notes, settings or logs.
- The installed app keeps data in `%APPDATA%\Desktop Notes`.

## Portable ZIP behavior

`portable.flag` in the program directory enables portable mode, so `data\` is created next to `DesktopNotes.exe`. The ZIP also contains the Chinese user guide. Distributing the ZIP keeps Qt/PySide6 DLLs replaceable, which satisfies the LGPLv3 requirements described in `docs/THIRD_PARTY_NOTICES.md`.

## Release checklist

1. Bump versions and update `CHANGELOG.md`.
2. Run lint, pytest and the offscreen self-test.
3. Build with `--clean --installer`.
4. Run the packaged self-test (the build script does this automatically).
5. Install the generated setup on a clean Windows profile; verify first run, tray, hotkeys, autostart, notebook save and export.
6. Uninstall and confirm `%APPDATA%\Desktop Notes` is preserved.
7. Sign the executable and installer, then record SHA-256 hashes:

```powershell
Get-FileHash dist\DesktopNotes-Setup-<version>.exe -Algorithm SHA256
Get-FileHash dist\DesktopNotes-portable-<version>.zip -Algorithm SHA256
```

8. Attach the signed installer, portable ZIP, `CHANGELOG.md`, EULA and third-party notices to the release.

## CI

`.github/workflows/windows.yml` runs Ruff, pytest, the source self-test, then builds the portable ZIP and installer on `windows-latest` and uploads both as artifacts. The Inno Setup compiler is installed with Chocolatey in CI.

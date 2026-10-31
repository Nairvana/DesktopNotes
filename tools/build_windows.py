"""Build the Windows onedir application, portable ZIP and Inno Setup installer.

Examples (from the repository root):

    python tools/build_windows.py
    python tools/build_windows.py --installer
    python tools/build_windows.py --clean --installer --no-verify
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from desktop_notes.version import __version__  # noqa: E402

SPEC = ROOT / "packaging" / "desktop_notes.spec"
INSTALLER_SCRIPT = ROOT / "packaging" / "installer.iss"
DIST = ROOT / "dist"
APP_DIR = DIST / "DesktopNotes"
EXE = APP_DIR / "DesktopNotes.exe"


def human_size(path: Path) -> str:
    total = 0
    if path.is_file():
        total = path.stat().st_size
    else:
        for item in path.rglob("*"):
            if item.is_file():
                total += item.stat().st_size
    value = float(total)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def run(command: list[str], *, timeout: int | None = None) -> None:
    print(">", " ".join(command))
    subprocess.run(command, cwd=ROOT, check=True, timeout=timeout)


def build_application(clean: bool) -> None:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        str(SPEC),
        "--noconfirm",
        "--log-level=WARN",
    ]
    if clean:
        command.append("--clean")
    run(command)
    if not EXE.exists():
        raise SystemExit(f"Build finished but {EXE} is missing")


def build_portable_zip() -> Path:
    target = DIST / f"DesktopNotes-portable-{__version__}.zip"
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for item in sorted(APP_DIR.rglob("*")):
            if not item.is_file():
                continue
            relative = item.relative_to(APP_DIR)
            archive.write(item, f"DesktopNotes/{relative.as_posix()}")
        archive.writestr("DesktopNotes/portable.flag", "Portable mode\n")
        guide = ROOT / "使用说明.md"
        if guide.exists():
            archive.write(guide, "DesktopNotes/使用说明.md")
    return target


def find_iscc() -> Path | None:
    override = os.environ.get("INNO_SETUP_CC")
    if override:
        candidate = Path(override)
        return candidate if candidate.exists() else None
    found = shutil.which("ISCC") or shutil.which("iscc")
    if found:
        return Path(found)
    candidates = [
        Path(r"C:\Program Files (x86)\Inno Setup 6\ISCC.exe"),
        Path(r"C:\Program Files\Inno Setup 6\ISCC.exe"),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("LOCALAPPDATA", "")) / "Inno Setup 6" / "ISCC.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


def build_installer() -> Path | None:
    iscc = find_iscc()
    if iscc is None:
        print("Inno Setup 6 (ISCC.exe) was not found; skipping the installer.")
        print("Install it from https://jrsoftware.org/isinfo.php or set INNO_SETUP_CC.")
        return None
    command = [
        str(iscc),
        f"/DAppVersion={__version__}",
        f"/DRepoRoot={ROOT}",
        f"/DSourceDir={APP_DIR}",
        f"/DOutputDir={DIST}",
        str(INSTALLER_SCRIPT),
    ]
    run(command)
    target = DIST / f"DesktopNotes-Setup-{__version__}.exe"
    return target if target.exists() else None


def verify_application() -> None:
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    print("> verifying packaged application with --self-test")
    result = subprocess.run(
        [str(EXE), "--self-test"],
        cwd=APP_DIR,
        env=env,
        timeout=240,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        if result.stdout:
            print(result.stdout)
        if result.stderr:
            print(result.stderr, file=sys.stderr)
        raise SystemExit(f"Packaged self-test failed with exit code {result.returncode}")
    print("Packaged self-test passed")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--installer", action="store_true", help="also build the Inno Setup installer")
    parser.add_argument("--clean", action="store_true", help="clear PyInstaller caches before building")
    parser.add_argument("--no-verify", action="store_true", help="skip the packaged self-test")
    parser.add_argument(
        "--no-portable",
        action="store_true",
        help="skip the portable ZIP",
    )
    args = parser.parse_args(argv)

    if not sys.platform.startswith("win"):
        raise SystemExit("Windows packaging must run on Windows")
    if not SPEC.exists():
        raise SystemExit(f"Missing PyInstaller spec: {SPEC}")

    DIST.mkdir(parents=True, exist_ok=True)
    build_application(args.clean)
    print(f"Application: {APP_DIR} ({human_size(APP_DIR)})")

    if not args.no_verify:
        verify_application()

    if not args.no_portable:
        portable = build_portable_zip()
        print(f"Portable ZIP: {portable} ({human_size(portable)})")

    if args.installer:
        installer = build_installer()
        if installer is not None:
            print(f"Installer: {installer} ({human_size(installer)})")

    print(f"Version: {__version__}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

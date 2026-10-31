# Changelog

All notable changes to Desktop Notes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the project uses
semantic-looking version numbers while the application is distributed as
freeware.

## [2.0.6] - 2026-10-31

### Fixed

- Light theme icons no longer turn white on hover or selection. The settings
  gear and other toolbar icons stay visible, and colour swatch outlines follow
  the active theme instead of always being white.
- Theme changes now apply immediately: notebook, editor toolbar and tray icons
  are rebuilt in place. Only language changes still require a restart.

## [2.0.5] - 2026-10-31

### Fixed

- The colour and width popups and the Settings dialog now stay above the
  annotation overlays, so they can be used without enabling click-through.
  Settings opens centered on the screen under the cursor while annotating.
- The custom colour picker updates the ink live as colours are chosen and keeps
  the selected colour after confirming; cancelling restores the previous one.

## [2.0.4] - 2026-10-31

### Added

- Help → Quick help (also `F1` in the notebook) is a built-in shortcut
  reference. It lists the currently registered global hotkeys, annotation
  tool keys, undo/redo, eraser and mouse-wheel gestures, and notebook
  shortcuts in Chinese and English.

## [2.0.3] - 2026-10-31

### Added

- The eraser has two modes: normal pixel erasing and whole-stroke erasing
  (removes an entire stroke at once). Right-click the eraser tool or its
  toolbar button to switch; one drag is a single undo step, and the mode is
  remembered between annotation and notebook.
- The mouse wheel adjusts brush size: in annotation mode Shift multiplies the
  step, and in the notebook Ctrl+wheel keeps zooming while Shift+wheel scrolls
  the page.
- The laser pointer uses the currently selected colour and width instead of a
  fixed red.

### Fixed

- Ink is now smooth: strokes are rendered as a Catmull-Rom spline through every
  sampled pointer point, so sparse or fast movements no longer show facets or
  round dots along the trail, and the ink follows the cursor live instead of
  lagging behind.

## [2.0.2] - 2026-10-31

### Added

- Annotation mode now saves into the notebook: the toolbar's “Save” captures
  the current screen (frozen or live), stores the screenshot as the note
  background with the ink on top, and opens the new note. PNG/PDF export lives
  in the notebook, where the saved note exports like any other note.
- Note packages (schema 2) can embed a screen background. It is drawn under the
  ink in the editor, thumbnails and exports; the dot grid stays hidden while a
  captured background is present.
- Settings → General → Data folder has a “Change…” picker. Existing notes and
  preferences are copied to the new folder, which is used after a restart. The
  choice is remembered outside that folder so the app can find it again.

## [2.0.1] - 2026-10-31

### Fixed

- Annotation strokes were offset and clipped on displays with scaling above
  100%: the raster cache applied the device pixel ratio twice, so ink landed
  about 25% away from the cursor at 125%. Live strokes therefore appeared
  incomplete (missing segments) and only jumped in when the canvas repainted
  on mouse release.
- Notebook strokes had the same offset whenever the page was zoomed enough
  for the cache scale to exceed 1.0.
- Annotation mode hid the notebook window entirely, so the app's taskbar
  button (and the running indicator on a pinned icon) disappeared while
  annotating. The notebook now stays minimised in the taskbar; restoring it
  from the taskbar exits annotation mode and reopens the notebook.

## [2.0.0] - 2026-10-30

Complete rewrite of the 1.x PyQt5 prototype as a dual-mode PySide6 application.

### Added

- Notebook mode: note library with thumbnails, search, rename, trash, welcome
  note, autosave, undo/redo, dot grid, zoom and fit-to-window.
- Annotation tools: highlighter, line, rectangle, ellipse, arrow, text and
  laser pointer in addition to pen and eraser.
- Per-tool widths, shared colour, persisted tool state, and six configurable
  pen sizes.
- Multi-monitor overlays with mixed-DPI support and hot-plug refresh.
- Freeze-screen annotation: capture every screen, annotate the still image,
  then export or continue live.
- Click-through mode (`WS_EX_TRANSPARENT`) while keeping annotations visible.
- Incremental raster rendering per screen; eraser uses true transparency.
- Undo/redo (200 steps) in both modes, clear, and copy-to-clipboard.
- PNG and PDF export for annotations and notes, with remembered export folder.
- Settings dialog: language, theme, autostart, start minimised, hotkey
  rebinding with conflict detection and rollback, data folder, notices.
- System tray with all entry points, single-instance forwarding, and optional
  run-at-login through the HKCU Run key.
- `.dnb` note package: atomic ZIP writes, schema versioning, zip-bomb and path
  traversal protection, embedded thumbnail.
- Portable mode (`portable.flag` or `DESKTOP_NOTES_PORTABLE=1`).
- Offscreen self-test (`--self-test`) and a pytest/pytest-qt suite covering
  core, services, platform helpers and UI layout.
- PyInstaller onedir packaging, portable ZIP, Inno Setup per-user installer,
  Windows version resource, GitHub Actions CI.
- Chinese and English UI, light/dark/system themes, documentation and
  third-party license notices.

### Changed

- Replaced PyQt5 with PySide6 6.12 and Python 3.13 for packaging.
- Rewrote the 298-line prototype; the original is preserved at
  `legacy/prototype_pyqt5.py` for reference.
- Application data moved to `%APPDATA%\Desktop Notes` (or portable `data/`).
- Logging now goes to a rotating file; crashes no longer leave the app silent.

### Fixed

- Transparent overlay painted an opaque window background.
- Annotation overlay ignored the mouse on blank areas: Windows hit-tests
  layered windows per pixel, so a fully transparent surface now paints an
  invisible alpha=1 base layer to keep clicks on the overlay.
- Clicking the annotation layer activated and raised it above the toolbar,
  making the tools unreachable; overlays no longer accept focus and the tool
  shortcuts now live on the toolbar.
- The notebook window could restore taller than the desktop work area, hiding
  the bottom of the note page behind the taskbar; restored windows are now
  clamped to the current screen's available geometry.
- The note page stayed at its old zoom when the notebook window was resized,
  cutting off part of the page; the page now refits while fit mode is active
  and keeps a manual zoom otherwise.
- Taskbar pinning did not persist because the runtime AppUserModelID did not
  match the installed shortcuts; both now use `Nairvana.DesktopNotes`.
- Eraser painted white instead of clearing annotations.
- Global hotkeys only worked while the window had focus.
- Toolbar buttons were created but never added to the layout.
- Editor toolbar actions were clipped on the right side.
- Teardown could crash after the undo stack was destroyed.
- Tiny shapes created by a stray click were committed as empty strokes.
- New notes had no thumbnail and the welcome note lost its thumbnail in
  memory.
- Modals appearing during automated tests could hang CI.

### Removed

- PyQt5 dependency and the single-file prototype architecture.
- Placeholder UI elements that were not wired to actions.

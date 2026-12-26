# Changelog

All notable changes to Desktop Notes are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/) and the project uses
semantic-looking version numbers while the application is distributed as
freeware.

## [2.0.21] - 2026-12-07

### Added

- The note library supports multi-selection: `Ctrl` + click adds notes, `Shift`
  + click selects a range, and the delete button or context menu removes every
  selected note at once. The open page stays put while selecting, and the
  status bar shows how many notes are selected.
- Notes can be grouped: the sidebar shows `QTabBar` section tabs (the default
  group is the existing library), `+` creates a group, and *Append to group*
  moves the selected notes into a group without touching their ink or modified
  time. Group tabs can be renamed or deleted (their notes fall back to the
  default group); the active group is remembered across restarts.

### Changed

- Routine annotation feedback (selection saved, click-through toggled, export
  failures, ...) now slides out of the annotation toolbar as a strip that
  matches the toolbar height, grows towards the screen centre (quadrants 1/2
  draw left, 3/4 draw right, docked taskbars are avoided) and fades
  after about 1.3 s, instead of firing a Windows tray notification for every
  step; tray notifications are reserved for rare startup or settings messages.
- When a global hotkey is already held by another app, startup retries once and
  then reports which combination is taken and where to rebind it, instead of
  dumping the raw Win32 error.
- The delete confirmation is now a themed frameless card (danger badge, note
  title list, trash warning, danger button) instead of the native message box,
  so it matches the light and dark themes.

## [2.0.20] - 2026-11-28

### Changed

- The application icon is purple now: a violet gradient tile with the note
  sheet, a lilac pen stroke and a fuchsia dot, replacing the blue tile with the
  red stroke. The window, tray, taskbar, Start Menu shortcut, `app.ico` version
  resource and installer all pick it up from the same regenerated assets.
- Opening a note or resizing the window fits the page to the editing area
  without the old 150% ceiling: auto-fit now scales until one pair of page
  edges reaches the viewport border, so a small screen-selection note fills the
  window instead of floating in empty space. The gutter around the page was
  tightened from 36 px to 12 px so that contact reads as flush while the page
  shadow stays. Manual zooming (`Ctrl` + wheel, toolbar buttons, `+` / `-`)
  keeps its 20%-150% range, and *Fit page* returns to following the window.

## [2.0.19] - 2026-11-22

### Changed

- Saving or cancelling a selection no longer leaves click-through disabled: the
  region tool turns it off only while the rectangle is being dragged and puts it
  back - without a second notification - as soon as the selection is saved,
  cancelled or rejected as too small.

### Fixed

- Returning to the notebook from the taskbar (or with the notebook hotkey) no
  longer drops out of desktop annotation. The strokes, tools, frozen state and
  click-through stay in the session while the windows are parked, the notebook
  comes forward cleanly, and the toolbar reappears as soon as a different
  application - not the notebook - takes the foreground. The check uses the
  Windows foreground process, so a native open/save dialog from the notebook no
  longer summons the toolbar. The annotation hotkey recalls the parked toolbar
  immediately, and hiding from the toolbar still ends the session for good.

## [2.0.18] - 2026-11-22

### Added

- Settings gained a **Toolbar** tab for customizing the desktop annotation
  toolbar. Components can be dragged between *Available* and *Toolbar
  sequence* to add or remove them, dragged within the sequence to reorder, or
  moved with a double-click. The layout is stored in settings and restored at
  startup; **Restore defaults** returns to the shipped arrangement.
- Removed components stay available for later use, the sequence may be left
  empty (the drag handle remains), and the panel height follows the content.

### Fixed

- The annotation toolbar height always follows wrapping now. Widening the
  toolbar after it grew on a narrow layout shrinks it back, changing the
  component sequence refits the height immediately, and any stale oversized
  saved height is ignored. Resizing adjusts only the width; the bottom-right
  handle and the left/right edges drag horizontally.
- Tool buttons now reposition themselves while the toolbar width changes
  instead of staying pinned, even when the custom sequence is short. Rows are
  laid out with justified spacing that follows the available width, and the
  former forced break after the tool group is gone, so a wider toolbar can
  merge rows and a narrower one wraps them.
- The toolbar can now be narrowed all the way to a single vertical column.
  The minimum width dropped from 240 to 56 pixels (enough for the widest
  control), the height limit was raised so long columns are not clipped, and
  separators that fall at row edges are hidden instead of leaving stray lines.
- Width dragging now keeps the normal mouse capture for the whole gesture and
  cancels it when the toolbar hides or loses focus. Previously the press was
  swallowed by the event filter, so a drag released over a button could leave
  the resize mode stuck: hovering still worked but clicks (tool switching,
  popups, the handle) stopped responding. The window also no longer resizes
  itself from inside `resizeEvent`, so Windows' few-pixel rounding cannot flood
  the log or stall a drag. The resize handle sits in the bottom-right corner
  outside the flowing content, so it never covers the last button.
- If the active tool was removed from the custom sequence (for example after
  pressing its shortcut), its button now appears at the end of the toolbar with
  a "not in toolbar" tooltip, so the selected tool is never invisible.

## [2.0.17] - 2026-11-06

### Added

- `B` selects the pen and `E` selects the eraser while annotating; `P` remains
  an alias for the pen. `B` also works in the notebook editor.
- `I` toggles click-through on and off from the annotation layer or toolbar.
- Quick help and the user guide list the new keys.

## [2.0.16] - 2026-11-06

### Changed

- The annotation toolbar is now compact: smaller buttons, tighter spacing and a
  deliberate two-row layout (drawing tools on top; color, width and actions
  below). The default footprint drops from roughly 780x90 to 440x71, and an
  oversized saved width is restored to the compact default.
- Tool and color state now re-syncs from the controller whenever the toolbar is
  shown. All tool buttons refresh their checked state, and the whole panel is
  repainted after a tool or color change, so the active marker no longer gets
  stuck on an old selection.
- The eraser shows an accent dot when whole-stroke mode is active.

## [2.0.15] - 2026-11-06

### Changed

- Dark mode now uses a proper dark workspace: a dark paper surface with a
  lighter rim, a softer shadow and a subdued dot grid. Black and dark ink is
  automatically lifted toward a light tone so notes stay readable, while
  colored ink keeps its hue. Live previews and the laser pointer follow the
  same mapping.
- Notes with a screenshot background keep their original ink colors, and
  exports or stored thumbnails still use the white page and original colors.
- Switching themes now rebuilds the page ink immediately instead of waiting for
  the next note.

## [2.0.14] - 2026-11-06

### Changed

- Refreshed the interface with a Microsoft 365 OneNote-inspired design: a
  purple accent, warm neutral chrome, a flat section tab, a pill search field,
  and a library list with title, date and thumbnail rows plus a purple
  selection bar.
- The editor gained a ribbon-style toolbar and a white page header showing the
  note title and modified time; the empty state now uses an accent notebook
  badge.
- Active tools in both the editor and the annotation toolbar are highlighted in
  the accent color instead of staying neutral.

### Fixed

- Page thumbnails in the dark theme are dimmed with a subtle outline so they no
  longer glare in the library.
- The start-minimized setting showed an unrelated English tray message instead
  of its own label.
- The data folder field shows the beginning of the path instead of scrolling
  to the end.

## [2.0.13] - 2026-11-06

### Fixed

- Region selection no longer flickers while dragging. The overlay only repaints
  the changed part of the selection instead of the whole screen on every mouse
  move, and starting a drag no longer triggers an unnecessary full-screen
  repaint.
- Finishing a live selection no longer unmaps the full-screen overlay or hides
  annotations outside the selection. Only the selected rectangle is cleared in
  place for the grab, the compositor is flushed first, and the annotation layer
  plus toolbar return before the note is written, so the screen no longer
  blinks as a whole.

## [2.0.12] - 2026-11-06

### Added

- The annotation toolbar can now be resized by dragging its edges or the
  bottom-right handle. Size is constrained to sane minimums and the current
  screen, and is remembered between sessions. Double-click the move handle to
  restore the default size.
- The toolbar uses a flow layout: when it gets narrower, buttons wrap onto new
  rows instead of being clipped, and separators are hidden at row boundaries.
  Dragging the height taller centers the content vertically.

## [2.0.11] - 2026-11-06

### Changed

- Closing the notebook window now exits the application completely. Minimizing
  or hiding the window with `Esc` keeps it running in the tray with global
  hotkeys. The 2.0.10 first-close tray hint was removed.

## [2.0.10] - 2026-11-06

### Added

- The first time the notebook window is closed, the tray icon is re-shown and
  a tray notification explains that the app keeps running in the tray and how
  to quit completely.

## [2.0.9] - 2026-11-06

### Changed

- Saving the whole screen to the notebook now also copies the composed image to
  the clipboard, matching Save selected area.

## [2.0.8] - 2026-11-06

### Changed

- Removed the standalone Copy button from the annotation toolbar. Save selected
  area now copies by default while also saving the region to the notebook.

## [2.0.7] - 2026-11-06

### Added

- The annotation toolbar has a Save selected area action: drag a rectangle to
  save that region as a new notebook note and copy the same image to the
  clipboard. Right-click or `Esc` cancels; existing annotations are kept.
- Right-clicking a note in the notebook library now offers Copy to clipboard,
  which copies the note background and ink as an image.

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

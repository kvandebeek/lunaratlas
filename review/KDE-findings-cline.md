# KDE findings — LunarAtlas

Independent review of how the LunarAtlas app could malfunction on KDE Plasma systems.
Each finding lists severity, evidence from the code, and a suggested fix. Findings require validation
on an actual KDE/Plasma session (X11 and Wayland).

---

## KDE-01 — Menu launcher breaks when the install path contains spaces

**Severity:** High for affected installations.

**Evidence:** `packaging/linux/install.sh:6-7,14-15` substitutes `$dest/LunarAtlas` directly into the
desktop entry's `Exec=` field via sed, without quoting or escaping. With `XDG_DATA_HOME` (or `$HOME`)
containing spaces, KDE's application menu (Kicker/Application Launcher) parses `Exec` as command +
arguments and attempts to execute the first space-delimited token as the program. E.g. a path like
`/home/ann/My Data/lunaratlas/app/LunarAtlas` becomes the command `/home/ann/My` with argument
`Data/lunaratlas/app/LunarAtlas`, so the menu entry fails to start the app. Special desktop-entry
characters (`%`, `\`, `"`) in the path are likewise not escaped.

**Suggested fix:** Generate a standards-compliant, quoted and escaped `Exec=` value (quote the
executable path, escape `%` as `%%`, and handle desktop-entry field codes). Validate installation and
launch with spaces and special characters in `XDG_DATA_HOME`/`$HOME` using `desktop-file-validate`
and an actual Plasma session.

---

## KDE-02 — Work-folder link opens its parent in Dolphin

**Severity:** Medium.

**Evidence:** `lunaratlas/atlas_app.py:146-148` calls `reveal(self.folder)` for the work-folder action,
and `lunaratlas/atlas_view.py:640-648` (`reveal()`) always invokes `xdg-open` on
`os.path.dirname(os.path.abspath(path))` on Linux. That is appropriate for revealing an exported *file*
in its containing folder, but wrong for a *directory*: clicking the work-folder link in the launcher
opens the parent of `~/Pictures/LunarAtlas` (i.e. `~/Pictures`) in Dolphin instead of the LunarAtlas
work folder itself. The endpoint responds `ok` even though the requested folder was not opened. The
existing test at `lunaratlas/tests/test_platforms.py:98-106` covers only a file path, not a directory.

**Suggested fix:** Give `reveal()` an explicit directory-versus-file contract: open the directory
itself when given a directory, and open its containing directory (optionally selecting the file) when
given a file. On Linux this means `xdg-open <dir>` for directories and `xdg-open <parent>` (or a
file-manager-specific select) for files. Add tests asserting the exact `xdg-open` argument for both
cases and verify with Dolphin under Plasma.

---

## KDE-03 — Multi-selection conflicts with KWin's Alt mouse actions

**Severity:** Medium, conditional on KWin configuration.

**Evidence:** The viewer requires Alt-click or Alt-drag for multi-selection of names/drawings
(`lunaratlas/viewer/viewer.js:709-712,927-939`; `Wiki/The-viewer.md:58`). KWin can be configured to use
Alt plus mouse buttons to move, resize, or otherwise manipulate windows (`System Settings > Window
Management > Window Behaviour`). When that is set, KWin intercepts Alt+click and Alt+drag gestures
before the browser page receives them, so multi-selection cannot be performed. KDE documents Meta as
the current default in Plasma, but many users (especially those migrating from other desktops or using
custom KWin configs) set it to Alt: https://docs.kde.org/trunk_kf6/en/kwin/kcontrol/windowbehaviour/index.html

**Suggested fix:** Offer a visible multi-select mode or another configurable gesture that does not
depend on a window-manager modifier (e.g. a toolbar toggle for "selection mode", or Ctrl/Cmd as an
alternative modifier), while retaining Alt as a shortcut for those whose KWin does not claim it. Verify
both clicking and box selection in Plasma on X11 and Wayland.

---

## KDE-04 — Browser handoff URL is invalid for some data-folder names

**Severity:** High for affected installations.

**Evidence:** `lunaratlas/atlas_view.py:1086-1106` (`handoff_url()`) constructs a `file://` URL by
concatenating `'file://'` and `os.path.abspath(p)` without percent-encoding. If `XDG_DATA_HOME` or the
home path contains `#` or `?`, the browser interprets the remainder as a URL fragment or query string
rather than part of the filename; a literal `%` can be decoded as a percent-escape. Linux packaged
startup always relies on this handoff (`atlas_view.py:1113-1114` in `run_server()`), so the app page
may never open for such paths. The existing test checks only a simple ASCII temporary path
(`lunaratlas/tests/test_platforms.py:395-402`).

**Suggested fix:** Construct the URI with `pathlib.Path(p).resolve().as_uri()` or equivalent correct
percent-encoding, and test spaces, Unicode, `#`, `?`, and `%` with the real default browser under
Plasma. Preserve the private handoff file (mode 0600) and token protections.

---

## KDE-05 — Running the installed installer deletes the installed application

**Severity:** High when reinstalling from the installed folder.

**Evidence:** `packaging/linux/install.sh:5-10` computes `src` (the unpacked folder) then
`rm -rf "$dest"` and copies `$src` into `$dest`. The installer itself is copied into `$dest`, so running
that installed copy makes source and destination identical: the recursive delete removes the executable
and bundle before the copy can complete. Reproduced with an isolated temporary home and dummy bundle:
the second invocation returned exit code 1 and the installed executable was gone. This can occur when a
KDE user opens the installed directory in Dolphin and reruns `./install.sh`.

**Suggested fix:** Detect identical or nested source and destination before any deletion; stage a
complete replacement in a sibling directory and swap only after a successful copy, retaining the
previous installation on failure. Test fresh installation, self-invocation, updates, and copy failures
in temporary directories.

---

## KDE-06 — reveal() does not select the exported file in Dolphin

**Severity:** Low.

**Evidence:** `lunaratlas/atlas_view.py:640-648` (`reveal()`): on macOS it uses `open -R <path>` (reveals
and selects the file), on Windows `explorer /select,<path>` (selects the file), but on Linux it only
calls `xdg-open <parent_directory>`. Dolphin opens the containing folder but does not highlight/select
the exported file, so the user must locate the file manually. This applies both to exported images and
to any other "show in file manager" action.

**Suggested fix:** On Linux, prefer a file-manager-aware reveal that selects the file: try
`kioclient5 exec` / `dolphin --select <path>` when available, falling back to `xdg-open` on the
containing directory. Add a test asserting the preferred command order and verify with Dolphin under
Plasma.

---

## KDE-07 — Browser fallback opens the app URL as a plain file:// page

**Severity:** Medium for browser-mode (Linux default).

**Evidence:** Linux builds use the browser instead of a pywebview app window
(`packaging/README.md:13-15`), and `run_server()` opens the handoff URL via `webbrowser.open()` which on
KDE typically resolves to the user's default browser (Firefox, Chromium, Falkon, etc.) through
`xdg-open`. If the handoff URL is malformed (see KDE-04) or the browser is Snap-confined (see U-04 in
the Ubuntu findings), the user sees a blank or access-denied page instead of the app. There is no
fallback to a local windowed view on Linux.

**Suggested fix:** Combine with the KDE-04 fix (valid percent-encoded file URL). Additionally, log the
handoff URL and provide an obvious on-page fallback link so the user can open the app address manually
if the browser fails to load it. Test with Firefox, Chromium, and Falkon under Plasma.

---

## KDE-08 — Tile cache and data folders under `~/.local` may be hidden from Dolphin's "home" view

**Severity:** Low (cosmetic / discoverability).

**Evidence:** `atlas_paths.py:30-31` places Linux data under `~/.local/share/lunaratlas` and cache under
`~/.cache/lunaratlas`, both hidden (dot-prefixed) directories. On KDE, Dolphin's default Home view
does not show hidden folders unless configured, so users may not find their photos, exports, or logs
when told to look "in the LunarAtlas folder". The work folder itself (`~/Pictures/LunarAtlas`) is visible,
but all sidecar metadata, tile cache, and the `.env` live in hidden locations.

**Suggested fix:** Document clearly where each kind of file lives on Linux (packaging/README.md already
lists them; surface this in the app's "About" or a "Files and folders" page in the viewer/settings).
Offer a "Show app folder" action in the launcher that opens `~/.local/share/lunaratlas` in Dolphin.
This is low severity because it does not break functionality, only discoverability.

---

## KDE-09 — No KDE-specific integration (D-Bus, service menus, notifications)

**Severity:** Low (feature gap, not a malfunction).

**Evidence:** The app has no KDE integration: no D-Bus service name, no Dolphin service menu for
"Open with LunarAtlas", no Plasma notifications when a locate or export finishes, and no KDE file
manager integration for the "reveal" action (see KDE-02/KDE-06). It is a generic freedesktop/XDG
citizen, which works but does not take advantage of KDE facilities.

**Suggested fix:** Optional: register a Dolphin service menu (`~/.local/share/kservices5/ServiceMenus/`)
for opening images with LunarAtlas, and send a Plasma notification (`kdialog` / `notify-send` with an
icon) when long-running locate or export jobs complete. Keep these behind runtime detection so the app
still works on non-KDE desktops.

---

## Summary of highest-impact KDE issues

| ID | Issue | Severity | Primary file |
|----|-------|----------|--------------|
| KDE-01 | Menu launcher breaks with spaces in path | High | `packaging/linux/install.sh` |
| KDE-04 | Browser handoff URL invalid for special path chars | High | `lunaratlas/atlas_view.py` |
| KDE-05 | Reinstalling from installed folder deletes it | High | `packaging/linux/install.sh` |
| KDE-02 | Work-folder opens parent in Dolphin | Medium | `lunaratlas/atlas_view.py` |
| KDE-03 | Alt multi-selection conflicts with KWin | Medium | `lunaratlas/viewer/viewer.js` |
| KDE-06 | reveal() doesn't select file in Dolphin | Low | `lunaratlas/atlas_view.py` |

All findings should be validated on an actual KDE Plasma session (both X11 and Wayland) before being
treated as confirmed regressions.

# KDE findings

Reviewed the application’s Python modules, browser UI, launcher, Linux packaging, platform tests and CI for KDE/Linux integration risks. Findings apply to the current working tree, including existing uncommitted changes. Most are Linux-wide issues visible on KDE rather than KDE-only defects.

Verification: isolated temporary-directory installer reproductions confirmed the unquoted desktop entry and destructive self-reinstall; Python URL parsing confirmed the handoff path failures. The platform test suite could not start because the current Python environment lacks `cv2`. No Plasma, Dolphin, X11 or Wayland session was available, so actual desktop and browser behavior remains to be verified there.

Desktop-entry quoting rules: https://specifications.freedesktop.org/desktop-entry/latest/exec-variables.html

## KDE-01 — Menu launcher breaks when the install path contains spaces

**Severity:** High for affected installations.  
**Evidence:** `packaging/linux/install.sh:6-7,14-15` inserts the unquoted `$dest/LunarAtlas` into the desktop entry's `Exec=` field. Desktop entry `Exec` is parsed as a command and arguments, so an `XDG_DATA_HOME` (or home directory) containing spaces splits the executable path. KDE's application menu then cannot start the app, even though the shell symlink may work. Special desktop-entry characters also require proper escaping.

**Suggested fix:** Generate a standards-compliant quoted and escaped `Exec` value (including desktop-entry escaping and field-code handling), and test installation and launch with spaces and special characters in the data path using `desktop-file-validate` and an actual Plasma session.

## KDE-02 — Work-folder link opens its parent in Dolphin

**Severity:** Medium.  
**Evidence:** `lunaratlas/atlas_app.py:145-148` creates the work directory then passes that directory to `reveal()`. The Linux branch in `lunaratlas/atlas_view.py:640-648` always opens `dirname(abspath(path))`, appropriate for an exported file but wrong for a directory. Clicking the work-folder link therefore opens its parent (typically Pictures), not LunarAtlas. The platform test at `lunaratlas/tests/test_platforms.py:98-106` covers only a file.

**Suggested fix:** Give the helper an explicit directory-versus-file contract, opening directories themselves and the containing directory for files; add tests for both and check with Dolphin.

## KDE-03 — Multi-selection conflicts with KWin's Alt mouse actions

**Severity:** Medium, conditional on KWin configuration.  
**Evidence:** The viewer requires Alt-click or Alt-drag for multi-selection (`lunaratlas/viewer/viewer.js:709-712,927-939`; `Wiki/The-viewer.md:58`). KWin can be configured to use Alt plus mouse buttons to move or otherwise manipulate windows, which intercepts those gestures before the browser receives them. KDE documents Meta as the current default, so this affects configurations using Alt, not every KDE installation: https://docs.kde.org/trunk_kf6/en/kwin/kcontrol/windowbehaviour/index.html

**Suggested fix:** Offer a visible multi-select mode or another configurable gesture that does not depend on a window-manager modifier; retain Alt as a shortcut and verify both clicking and box selection in Plasma on X11 and Wayland.

## KDE-04 — Browser handoff URL is invalid for some data-folder names

**Severity:** High for affected installations.  
**Evidence:** `lunaratlas/atlas_view.py:1086-1107` constructs a file URL by concatenating `file://` and the raw path of `open.html`. If `XDG_DATA_HOME` or the home path contains `#` or `?`, the browser interprets the remainder as a fragment or query rather than part of the filename; a literal `%` can also be decoded as an escape. Linux packaged startup always relies on this handoff (`atlas_view.py:1113-1114`), so the app page may never open. The existing test checks a simple ASCII temporary path (`lunaratlas/tests/test_platforms.py:395-402`).

**Suggested fix:** Construct the URI with `pathlib.Path(p).resolve().as_uri()` or equivalent correct percent encoding, and test spaces, Unicode, `#`, `?`, and `%` with the real default browser under Plasma. Preserve the private handoff file and token protections.

## KDE-05 — Running the installed installer deletes the installed application

**Severity:** High when reinstalling from the installed folder.  
**Evidence:** `packaging/linux/install.sh:5-10` determines `src`, then recursively removes `dest` before copying from `src`. The installer itself is copied into `dest`, so running that copy makes source and destination identical and deletes the executable and bundle before the copy fails. Reproduced with an isolated temporary home and dummy bundle: the second invocation returned 1 and the installed executable was gone. This can occur when a KDE user opens the installed directory in Dolphin and reruns `install.sh`.

**Suggested fix:** Detect identical or nested source and destination before any deletion; stage a complete replacement in a sibling directory and swap only after a successful copy, retaining the previous installation on failure. Test fresh installation, self-invocation, updates, and copy failures in temporary directories.

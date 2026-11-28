# Ubuntu findings — LunarAtlas

Independent review of how the LunarAtlas app could malfunction on Ubuntu systems.
Scope: the whole app (Python core `lunaratlas/`, the `app` launcher `atlas_app.py`, the viewer server `atlas_view.py`,
paths `atlas_paths.py`, PyInstaller packaging `packaging/`, Linux installer `packaging/linux/`, viewer `lunaratlas/viewer/`).
Each finding lists severity, evidence (file:line), what can malfunction on Ubuntu, and a suggested fix.

Findings are validated against source code and the existing test suite (`lunaratlas/tests/test_platforms.py`), which
runs every platform branch by mocking `sys.platform`. No Ubuntu desktop, Docker daemon, or live Snap browser was
available, so actual Ubuntu package, desktop-launcher and Snap-browser behavior was not run end-to-end.

Validation so far: all 34 platform tests passed on macOS with platform branches mocked; Python compilation passed.

---

## U-01 — Application menu entry breaks when the install path contains spaces

**Severity:** Medium. **Evidence:** `packaging/linux/install.sh:6,14` substitutes `$dest/LunarAtlas` directly into the
desktop entry's `Exec=` field via `sed`, without quoting or escaping. With `XDG_DATA_HOME` (or `$HOME`) containing
spaces, e.g. `/home/ann/My Data/lunaratlas/app/LunarAtlas`, the desktop launcher parses `Exec` as command + arguments
and attempts to execute `/home/ann/My` with argument `Data/lunaratlas/app/LunarAtlas`. Desktop-entry field-code
characters (`%`, `\`, `"`) in the path are likewise not escaped. Ubuntu's GNOME shell and most desktop environments
interpret `Exec` this way, so the menu entry fails to start the app.

**What malfunctions on Ubuntu:** The installed LunarAtlas does not appear to start from the applications menu when
installed into a path containing spaces or special characters. The user must instead run `~/.local/bin/lunaratlas`
from a terminal.

**Suggested fix:** Generate a standards-compliant, quoted and escaped `Exec=` value — quote the executable path,
escape `%` as `%%`, and handle desktop-entry field codes — rather than interpolating through `sed`. Test installation
and launching with spaces and special characters in `XDG_DATA_HOME`/`$HOME`, using `desktop-file-validate` and an
actual Ubuntu desktop session.

## U-02 — Browser handoff URL is invalid for some Linux home/data directory names

**Severity:** Medium. **Evidence:** `lunaratlas/atlas_view.py:1086-1106` (`handoff_url()`) constructs a `file://` URL
by concatenating `'file://'` and `os.path.abspath(p)` without percent-encoding. A data directory containing `#`
produces a URL whose suffix is parsed as a fragment; `?` starts a query string; a literal `%` can be decoded as a
percent-escape. `run_server` at `atlas_view.py:1113-1114` opens this URL; Linux packaged startup always relies on this
browser-mode handoff, so the app page may never open for such paths. Linux packaged builds use browser mode by default
(`packaging/README.md:13-15`).

**What malfunctions on Ubuntu:** On Ubuntu (which ships the launcher without a pywebview app window and always opens
the browser), a user whose home or data directory name contains `#`, `?`, `%` or non-ASCII characters cannot open the
app — the browser loads a malformed redirect page or nothing at all.

**Suggested fix:** Convert the absolute path with `pathlib.Path(p).resolve().as_uri()` (correct percent-encoding),
and test names containing spaces, Unicode, `#`, `?`, and `%` with the real default browser under Ubuntu. Preserve the
private handoff file (mode 0600) and token protections.

## U-03 — Opening the work folder opens its parent instead

**Severity:** Low. **Evidence:** `lunaratlas/atlas_app.py:145-148` calls `reveal(self.folder)` for the work-folder
action. On Linux `lunaratlas/atlas_view.py:640-648` (`reveal()`) always calls `xdg-open` on the *parent* of the
supplied path (`os.path.dirname(os.path.abspath(path))`), as appropriate for revealing an exported file. So a work
folder such as `/home/ann/Pictures/LunarAtlas` causes `xdg-open /home/ann/Pictures` — the parent opens in Nautilus
(Files) instead of the LunarAtlas work folder. The endpoint responds `ok` even though the requested folder was not
opened. The existing test `lunaratlas/tests/test_platforms.py:103-106` covers only a file path, not a directory.

**What malfunctions on Ubuntu:** Clicking the work-folder link in the launcher opens `~/Pictures` (or home) in
Nautilus instead of `~/Pictures/LunarAtlas`, forcing the user to navigate into the folder manually.

**Suggested fix:** Separate opening a directory from revealing an exported file: have `reveal()` open the directory
itself when given a directory (`xdg-open <dir>`), and open its containing directory (optionally selecting the file)
when given a file. Add tests asserting the exact `xdg-open` argument for both cases and verify with Nautilus under
Ubuntu/GNOME.

## U-04 — Snap-confined browsers can be denied access to the startup handoff

**Severity:** High. **Evidence:** Linux packaged builds use a browser (`packaging/README.md`), and
`lunaratlas/atlas_view.py:1086-1106,1113-1114` opens a redirect file inside the default
`~/.local/share/lunaratlas` directory. Ubuntu ships Firefox as a Snap by default. The Snap home interface normally
excludes hidden home directories (Canonical's explanation: https://ubuntu.com/blog/hey-snap-wheres-my-data); Mozilla
documents Firefox Snap denying direct file URL access beneath such directories (Mozilla bug 1800350). Consequently,
with the default confined Firefox and default data directory, the app can open an access-denied page instead of its
launcher. This is inferred from the app's code and documented Snap behavior; it has not been reproduced on a live
Ubuntu desktop. The build smoke test uses `--no-open` (`.github/workflows/build-app.yml:55-61`), so it does not
exercise this handoff.

**What malfunctions on Ubuntu:** A fresh Ubuntu installation with default Firefox (Snap) may show an access-denied or
blank page when the packaged app tries to open its launcher, because the handoff file lives in a hidden directory the
Snap browser cannot read.

**Suggested fix:** Design a handoff accessible to confined browsers without disclosing the long-lived token through
process arguments — e.g. a loopback one-time handoff with an explicitly reviewed threat model — and exercise the
packaged app with actual Ubuntu Firefox and Chromium Snaps, including reopening an existing instance. Log the handoff
URL and provide an on-page fallback link so the user can open the app address manually if the browser fails.

## U-05 — `xdg-open` / default browser may be missing on minimal Ubuntu installs

**Severity:** Medium, conditional on installation type. **Evidence:**
`lunaratlas/atlas_view.py:640-648` (`reveal()`) and `atlas_view.py:1113-1114` (`run_server()`) both depend on
`xdg-open` / `webbrowser.open()` on Linux. `reveal()` catches `OSError` and silently passes
(`atlas_view.py:649-650`), so a missing file manager is not an error — but the export still "succeeded" while the user
never sees the containing folder. `run_server()` has no such fallback: if `webbrowser.open()` fails (no `xdg-open`,
no default browser), the app is running but nothing opens.

Ubuntu desktop installs include `xdg-utils` and a browser, but Ubuntu Server, minimal/cloud images, and some spins
may not have `xdg-utils` or a configured default browser. `webbrowser.open()` without a registered browser is a
no-op on many Linux systems.

**What malfunctions on Ubuntu:** On a minimal Ubuntu system, double-clicking the packaged launcher starts the server
but never opens a browser window — the app appears to do nothing. Exporting an image and clicking "show in folder"
also silently does nothing.

**Suggested fix:** At startup, detect whether `xdg-open`/a default browser is available; if not, log a clear message
and print the local `http://localhost:PORT/app?t=TOKEN` URL so the user can open it manually. For `reveal()`,
distinguish "no file manager" (log a hint) from success, and offer a copy-to-clipboard of the folder path as a
fallback. Verify on an Ubuntu install without `xdg-utils`.


## U-06 — No windowed fallback on Linux; browser mode is the only path

**Severity:** Medium. **Evidence:** `packaging/README.md:13-15` states Linux builds use the browser instead of a
pywebview app window because pywebview on Linux needs the distribution's GTK WebKit, which does not bundle well.
`atlas_app.py:run()` uses `webview_module()` only when `window is not False`; on Linux there is no app window path,
so `run_server()` always opens the browser (`atlas_app.py:590-591`). If the browser handoff fails (U-02, U-04, U-05)
there is no alternative windowed view on Linux.

**What malfunctions on Ubuntu:** Unlike macOS (WebKit) and Windows (WebView2), Ubuntu users have exactly one way to
see the app: the default browser. Any browser-related failure (missing `xdg-open`, Snap confinement, malformed URL,
no default browser) leaves the user with no way to use the graphical app at all.

**Suggested fix:** Bundle a lightweight web engine option for Linux (e.g. ship pywebview with the system GTK/WebKitGTK
dependency declared, or a Qt-based fallback), or at minimum provide a clearly visible "open in browser" link plus the
local URL on startup so the user is not left with a silent failure. Test the full first-launch journey on Ubuntu with
and without a working default browser.

## U-07 — Running the installed installer deletes the installed application

**Severity:** High when reinstalling from the installed folder. **Evidence:**
`packaging/linux/install.sh:5-10` computes `src` (the unpacked folder) then `rm -rf "$dest"` and copies `$src` into
`$dest`. The installer itself is copied into `$dest`, so running that installed copy makes source and destination
identical: the recursive delete removes the executable and bundle before the copy can complete. Reproduced with an
isolated temporary home and dummy bundle: the second invocation returned exit code 1 and the installed executable was
gone. This can occur when an Ubuntu user opens the installed directory in Nautilus and reruns `./install.sh`.

**What malfunctions on Ubuntu:** Rerunning `install.sh` from the already-installed location (`~/.local/share/lunaratlas/app`)
destroys the installed app. The user loses the menu entry, the `lunaratlas` command, and the application files.

**Suggested fix:** Detect identical or nested source and destination before any deletion; stage a complete replacement
in a sibling directory and swap only after a successful copy, retaining the previous installation on failure. Test
fresh installation, self-invocation, updates, and copy failures in temporary directories.

## U-08 — `.desktop` file never validated; icon cache not refreshed

**Severity:** Low. **Evidence:** `packaging/linux/install.sh:14-15` writes
`${XDG_DATA_HOME:-$HOME/.local/share}/applications/lunaratlas.desktop` from the template
`packaging/linux/lunaratlas.desktop` via `sed`, but never runs `desktop-file-validate` on the result. Icons are copied
to `${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/` (`install.sh:11-13`) but `gtk-update-icon-cache` is never
invoked, so on Ubuntu the menu entry may appear without the LunarAtlas icon until the icon cache is refreshed
elsewhere.

**What malfunctions on Ubuntu:** The menu entry may be malformed enough to not appear in GNOME's application grid,
and the LunarAtlas icon may be missing from the menu until the icon cache is regenerated.

**Suggested fix:** Run `desktop-file-validate` on the generated `.desktop` file (fail the install if it reports errors)
and invoke `gtk-update-icon-cache` (or `gtk4-update-icon-cache`) after copying icons, tolerating its absence. Validate
the `.desktop` file with `desktop-file-validate` in CI on the Linux build job.

## U-09 — `.desktop` file declares no MIME types; images cannot be opened from Nautilus

**Severity:** Low (feature gap). **Evidence:** `packaging/linux/lunaratlas.desktop:1-8` has `Exec=LunarAtlas`,
`Icon=lunaratlas`, `Categories=Graphics;Science;Astronomy;` but no `MimeType=` line and no `Actions`. There is no
D-Bus service name, no Nautilus/Dolphin service menu, and no URL handler. The app is a generic freedesktop/XDG
citizen with no integration into Ubuntu's file manager.

**What malfunctions on Ubuntu:** Right-clicking a TIFF/PNG/JPEG in Nautilus never offers "Open with LunarAtlas", and
double-clicking an image does not launch LunarAtlas. Users must use the app's own upload or `--ingest` path instead.

**Suggested fix:** Add `MimeType=image/tiff;image/png;image/jpeg;` (and `image/x-canonical-cr2` etc. if desired) to
the `.desktop` file, and register a Nautilus context-menu item (`~/.local/share/nautilus-python/extensions/` or a
`nautilus-actions` entry) for "Annotate with LunarAtlas". Keep it optional and runtime-detected so the app still
works on non-GNOME desktops.

## U-10 — Python 3.14 requirement vs. Ubuntu's older system Python

**Severity:** Medium for running from a checkout; low for the packaged app. **Evidence:** `README.md:142` states
"macOS, Linux or Windows, with Python 3.14, numpy, OpenCV and Pillow". The CI builds on `ubuntu-22.04` explicitly
"older glibc: runs on more distros" (`.github/workflows/build-app.yml:24`) and installs Python 3.14 via
`actions/setup-python` (`.github/workflows/build-app.yml:33`). Ubuntu 22.04's system Python is 3.10; Ubuntu 24.04's is
3.12. Neither ships Python 3.14. A user following "From a checkout" with the system `python3` will get a version
mismatch, and any syntax/feature requiring 3.14 will fail.

**What malfunctions on Ubuntu:** Running `python3 lunaratlas/lunaratlas.py app` from a checkout on Ubuntu 22.04/24.04
with the system Python may fail with syntax errors or missing features if the code uses 3.14-only constructs. The
packaged app is unaffected because it bundles its own Python.

**Suggested fix:** Document clearly that Ubuntu users must install Python 3.14 (e.g. via a PPA or `pyenv`) before
running from a checkout, or lower the requirement to the version actually shipped with Ubuntu LTS if 3.14 features are
not essential. Add a version check at startup (`lunaratlas.py` / `launcher.py`) that prints a clear message when the
running Python is too old, instead of an opaque traceback.

## U-11 — Handoff URL test only checks simple paths (no regression guard for U-02)

**Severity:** Low (test coverage gap). **Evidence:** `lunaratlas/tests/test_platforms.py:395-402` checks the handoff URL
only against a simple ASCII temporary path (`assert handoff_url.startswith('file://')`, token not in URL, mode 600).
It never tests `#`, `?`, `%`, spaces or non-ASCII characters in the path, so the encoding defect in U-02 has no
regression test on any platform, including Ubuntu.

**What malfunctions on Ubuntu:** The percent-encoding defect (U-02) can regress silently because no test exercises
awkward directory names. Ubuntu users with such names are the first to notice.

**Suggested fix:** Add tests for `handoff_url()` with data-folder paths containing spaces, `#`, `?`, `%` and
non-ASCII characters, asserting the produced URL is loadable (e.g. via `urllib.parse.urlparse`) and that special
characters are percent-encoded. Run these on every platform branch in the mocked test suite.

## U-12 — `reveal()` has no directory-versus-file distinction (test gap)

**Severity:** Low (test coverage gap, related to U-03). **Evidence:**
`lunaratlas/tests/test_platforms.py:98-106` (`Reveal.test_each_platform_opens_its_own_file_manager`) asserts the
Linux `xdg-open` argument only for a file path (`/a/b.png`), never for a directory. So the parent-opening defect in
U-03 is not guarded against regression.

**What malfunctions on Ubuntu:** The work-folder link opening the parent instead of the folder (U-03) can regress
without any test failure.

**Suggested fix:** Extend the reveal tests to cover directory input on Linux, asserting `xdg-open` is called on the
directory itself rather than its parent. Verify with Nautilus under Ubuntu.

---

## Summary of highest-impact Ubuntu issues

| ID | Issue | Severity | Primary file |
|----|-------|----------|--------------|
| U-04 | Snap-confined default browser denied access to handoff | High | `lunaratlas/atlas_view.py` |
| U-07 | Reinstalling from installed folder deletes it | High | `packaging/linux/install.sh` |
| U-01 | Menu launcher breaks with spaces in path | Medium | `packaging/linux/install.sh` |
| U-02 | Browser handoff URL invalid for special path chars | Medium | `lunaratlas/atlas_view.py` |
| U-05 | `xdg_open`/default browser may be missing on minimal Ubuntu | Medium | `lunaratlas/atlas_view.py` |
| U-06 | No windowed fallback on Linux; browser mode is the only path | Medium | `packaging/README.md`, `atlas_app.py` |
| U-10 | Python 3.14 requirement vs. Ubuntu's older system Python | Medium | `README.md` |
| U-03 | Work-folder link opens parent directory | Low | `lunaratlas/atlas_view.py` |
| U-08 | `.desktop` not validated; icon cache not refreshed | Low | `packaging/linux/install.sh` |
| U-09 | No MIME types; cannot open images from Nautilus | Low | `packaging/linux/lunaratlas.desktop` |
| U-11 | Handoff URL test only checks simple paths | Low | `lunaratlas/tests/test_platforms.py` |
| U-12 | `reveal()` has no directory/file distinction in tests | Low | `lunaratlas/tests/test_platforms.py` |

All findings should be validated on an actual Ubuntu desktop (GNOME, both X11 and Wayland) and on a minimal Ubuntu
install without `xdg-utils` before being treated as confirmed regressions. The Snap-confinement finding (U-04) in
particular needs live testing with Ubuntu's default Firefox Snap.
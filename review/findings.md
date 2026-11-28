# LunarAtlas consolidated findings

This report combines the findings from the six KDE, macOS/Windows and Ubuntu reviews. Repeated reports of the same underlying issue are consolidated into one entry; the originating finding IDs are listed for traceability. Platform-specific impacts and validation limits are retained.

Each finding has been checked against the code (2026-11-28). The **Review** line gives the verdict and any severity change, the **Plan** line the work agreed for it, and the **Result** line what was done and how it was checked (2026-11-29). The table below tracks implementation.

## Implementation status

Status values: **Not started** · **In progress** · **Done** · **Needs decision** (waiting for a choice before work starts) · **Merged** (carried out under another item) · **Deferred** (not planned for this round).

| Phase | Item | Title | Reviewed severity | Progress | Status | Target check |
|---|---|---|---|---|---|---|
| 1 | [LNX-04](#lnx-04--re-running-the-installed-linux-installer-can-delete-the-installed-application) | Re-running the installed installer deletes the app | High | 3/3: guard · staged swap · tests | Done | Passed (Docker, Ubuntu 24.04) |
| 1 | [LNX-01](#lnx-01--linux-application-menu-entry-breaks-when-the-install-path-contains-spaces-or-special-characters) | Menu entry breaks on paths with spaces or special characters | Medium | 3/3: escaping · awk write · tests | Done | Passed (Docker: desktop-file-validate); menu launch pending (KDE VM) |
| 1 | [LNX-08](#lnx-08--desktop-entry-and-icon-integration-may-be-incomplete) | Desktop entry not validated, icon cache not refreshed | Low | 1/1: optional validate + cache refresh | Done | Passed (Docker) |
| 1 | [MW-02](#mw-02--ingest-handoff-may-not-locate-an-unpositioned-photo-or-show-its-result-in-the-active-app) | Ingest handoff: unpositioned photos, page not updated | High | 3/4: ingest() · page pickup · window forward; UI journey pending | In progress | Pending: needs the reference data restored for the browser journeys |
| 1 | [MW-01](#mw-01--image-import-fails-on-filesystems-that-do-not-support-hard-links) | Import fails without hard links (exFAT, network shares) | High | 2/2: O_EXCL fallback · tests (+ ._ files ignored) | Done | Passed (exFAT image; Windows SMB share; Samba share on the Pi) |
| 2 | [LNX-02](#lnx-02--browser-handoff-url-is-malformed-for-windows-paths-and-paths-containing-url-reserved-characters) | Handoff file URL not encoded | Medium | 2/2: as_uri · tests | Done | Passed (Linux container); Windows pending a new build |
| 2 | [LNX-05](#lnx-05--linux-startup-can-fail-silently-when-the-browser-or-xdg-open-is-unavailable) | Silent failure without a browser or xdg-open | Medium | 2/2: fallback message · tests | Done | Passed (Linux container without xdg-utils) |
| 2 | [LNX-06](#lnx-06--linux-has-no-windowed-fallback-when-browser-startup-fails) | No Linux windowed fallback | Low | Fallback message under LNX-05; native window deferred | Merged | — |
| 2 | [LNX-07](#lnx-07--snap-confined-browsers-may-not-be-able-to-read-the-startup-handoff-file) | Snap browsers cannot read the hidden handoff file | High (unverified) | 2/2: handoff page in the work folder · tests | Done | Pending (Ubuntu VM with Snap Firefox) |
| 2 | [MW-03](#mw-03--missing-webview2-runtime-can-crash-the-packaged-windows-app) | Missing WebView2 crashes the Windows app | Medium | 2/2: browser fallback · docs | Done | Pending: Windows, needs a new build |
| 3 | [LNX-03](#lnx-03--work-folder-action-opens-or-reveals-the-parent-folder-instead-of-opening-the-work-folder) | Work-folder button reveals the parent instead | Low–medium | 3/3: open_folder() · /app/folder · tests | Done | Pending: Windows and KDE with a new build |
| 3 | [MW-07](#mw-07--windows-explorer-file-reveal-is-fragile-for-paths-containing-commas) | Explorer /select breaks on commas | Low | Done with the LNX-03 reveal rewrite | Done | Passed (Windows: old command opened Documents, new one selects the file) |
| 3 | [LNX-11](#lnx-11--linux-reveal-behavior-and-handoff-url-tests-do-not-cover-the-reported-edge-cases) | Missing tests for reveal and handoff URL | Low | Tests written under LNX-02 and LNX-03 | Merged | — |
| 3 | [MW-04](#mw-04--case-insensitive-file-systems-are-not-consistently-respected) | Case-insensitive file systems | Low | 2/2: case-insensitive export match · same_folder() | Done | Passed (Mac, case-insensitive APFS) |
| 3 | [MW-05](#mw-05--windows-long-paths-are-not-handled) | Windows long paths | Low (no change needed) | 2/2: manifest already longPathAware · read at 394 chars | Done | Passed (Windows, installed 1.0 build) |
| 4 | [LNX-10](#lnx-10--python-314-checkout-requirement-exceeds-ubuntu-lts-system-python-versions) | Clear message on Python older than 3.14 | Low | 1/1: version check | Done | Passed (Docker, Python 3.10 and 3.12) |
| 4 | [LNX-12](#lnx-12--kde-alt-based-multi-selection-can-conflict-with-kwin-mouse-bindings) | Alt-click/drag can clash with KWin | Low | 1/1: Shift-drag box | Done | Pending (KDE VM) |
| 4 | [LNX-13](#lnx-13--kde-data-and-cache-folders-may-be-difficult-to-discover-in-dolphin) | Hidden data/cache folders hard to find | Low | 1/1: folders on the Settings page | Done | Pending: browser check (reference data) |
| 4 | [LNX-09](#lnx-09--linux-desktop-entry-does-not-register-image-mime-types-or-file-manager-actions) | Linux "Open with" / MIME registration | Feature | Deferred: a new feature, not a fix | Deferred | — |
| 4 | [MW-06](#mw-06--the-macos-app-bundle-does-not-register-image-document-types-or-finder-ingest-handoff) | macOS document types / Finder open | Feature | Deferred: a new feature, not a fix | Deferred | — |

**Target check** says where an item is verified on a real or virtual target system (see [Test environments](#test-environments)): **Pending (where)** · **Passed** · **Failed** · **—** (nothing to check separately).

**Phase order.** 1: data loss and broken installs. 2: the app failing to open. 3: file manager and path handling. 4: polish and feature gaps.

**Decisions taken (2026-11-29, the recommended option in each case):**

1. **LNX-07:** on Linux the hand-off page is `Open LunarAtlas.html` in the default work folder (visible, mode 0600); macOS and Windows keep the data folder. The one-time loopback code was not used, because it would put a secret in the browser's argv again.
2. **LNX-09 / MW-06:** deferred. "Open with" is a new feature. MW-02's `App.ingest()` is the route it would use.
3. **MW-01:** the refusal is replaced by an exclusive-create claim (`O_CREAT|O_EXCL`), which is as race-safe as the hard link.

**Tests.** The full suite on this Mac gives the same result as an untouched copy of the last commit: 680 tests, 8 errors, all from the missing LOLA data (`lunaratlas/data/lola`, `iau` and `fonts` are links to `/Volumes/Astro/scripts/moon_atlas/data`, which no longer exists), and 267 skipped for missing reference data or speed. 22 tests are new. `test_platforms.py` also passes on Linux (50 tests, Python 3.14 container).

## Test environments

Checked 2026-11-29. Mac: Apple Silicon, 24 GB, UTM and Docker Desktop installed (start Docker first). Windows: `touptek-win` (192.168.10.50), Windows 10 22H2, SSH with key, WebView2 158, LongPathsEnabled = 1; Python there is only the Store placeholder, so a real Python 3.14 has to be installed first.

| Environment | Used for | How |
|---|---|---|
| Docker, Ubuntu 24.04 | LNX-01, LNX-04, LNX-05, LNX-08, LNX-10 | Installer runs into a temporary `HOME`; a minimal image without `xdg-utils` for LNX-05; Python 3.12 for LNX-10 |
| UTM VM, Ubuntu 24.04 arm64 | LNX-07, LNX-09 | Snap Firefox and Chromium (Snap does not run in Docker); `firefox --headless --screenshot` on a test page in `~/.local/share/…` and in `~/Pictures/…` before and after the fix |
| UTM VM, Fedora KDE aarch64 | LNX-01, LNX-03, LNX-12 | Menu launch, Dolphin, Alt- and Shift-drag under KWin; needs eyes on the screen |
| Mac, exFAT disk image | MW-01 | `hdiutil create -fs ExFAT -size 512m`, then the upload tests against that volume |
| SMB share | MW-01 | A Windows share mounted on the Mac, or the reverse |
| Windows over SSH | MW-02, MW-03, MW-04, MW-05, MW-07, LNX-02, LNX-03 | Unit tests and builds over SSH; anything with a window runs as a temporary scheduled task in the logged-on session, and the result is checked with a screenshot taken the same way (proven 2026-11-29) |
| Windows over VNC | MW-03, MW-07, LNX-03 window and Explorer checks | For checks that need clicks or keys (the work-folder button, Explorer's selection, the window fallback). Can be scripted from the Mac (for example with `vncdotool`: click, type, capture), or done by hand |

Limits: Linux on the Mac is arm64, so the shipped x86_64 Linux build is not exercised. A missing WebView2 cannot be produced by uninstalling it; it is simulated by pointing `WEBVIEW2_BROWSER_EXECUTABLE_FOLDER` at a folder that does not exist. The Windows screenshot route needs the user to be logged on to that machine.

## Shared Linux findings

### LNX-01 — Linux application menu entry breaks when the install path contains spaces or special characters

**Severity:** Medium to high for affected installations. **Sources:** KDE-01 (Cline/Codex), U-01 (Cline/Codex).

**Evidence:** `packaging/linux/install.sh` substitutes the install path directly into the desktop entry's `Exec=` value without desktop-entry quoting and escaping. A path containing spaces is parsed as separate command arguments; characters such as `%`, `\\` and `"` can also be misinterpreted. The menu launcher may fail even if the command-line symlink works.

**Suggested fix:** Generate a standards-compliant escaped `Exec` value, including literal percent signs and field-code handling. Test paths with spaces and special characters using `desktop-file-validate` and a real desktop launcher.

**Review:** Confirmed ([install.sh:14](../packaging/linux/install.sh#L14)). The path comes from `$XDG_DATA_HOME` or `$HOME`, so it only breaks for unusual home or XDG paths: severity **Medium**. One more problem: the path is the replacement text of a `sed s|…|…|`, so a `|` or `&` in it corrupts the line or makes `sed` fail.

**Plan:** Build the `Exec` value in the shell: wrap the path in double quotes, backslash-escape `"`, `` ` ``, `$` and `\`, then double every backslash (string-level escaping) and turn `%` into `%%`. Write the line with `printf` or `awk` instead of `sed` replacement text. Add a test that installs into a temporary `XDG_DATA_HOME` containing spaces, `%`, `"`, `|` and `&`, then parses the `Exec` line back. Where `desktop-file-validate` is installed, the test runs it too.

**Result:** Done. `install.sh` escapes the path as the spec asks and writes the line with `awk` from the environment. Tests: `test_platforms.LinuxInstaller` (path with space, `%`, `"`, `|`, `&`, `$`, backtick, backslash). On Ubuntu 24.04 (Docker) `desktop-file-validate` reports the entry valid. Its only hint: `Graphics` and `Science` are both main categories, so some menus may list the app twice; left as it was. Still to check: launching from a real KDE menu.

### LNX-02 — Browser handoff URL is malformed for Windows paths and paths containing URL-reserved characters

**Severity:** High for affected browser-mode installations; Windows behavior is browser-dependent. **Sources:** KDE-04 (Cline/Codex), U-02 (Cline/Codex), MW-01 (Cline/Codex).

**Evidence:** `lunaratlas/atlas_view.py` builds the handoff URL by concatenating `file://` and a raw absolute path. On Windows this can yield backslashes and an invalid drive-path URL. On any platform, `#`, `?`, and `%` in the path can be treated as a fragment, query or escape instead of filename characters. Linux packaged startup always uses browser mode; browser mode and second-instance handoffs also use this URL on macOS/Windows.

**Suggested fix:** Convert a resolved path to a correctly encoded file URI (for example, `Path.resolve().as_uri()` with explicit UNC coverage). Test spaces, Unicode, `#`, `?`, `%`, Windows drive paths and UNC paths. Preserve the private handoff file and token protections.

**Review:** Confirmed ([atlas_view.py:1106](../lunaratlas/atlas_view.py#L1106)). The file always lives in `user_dir('data')`, so trouble needs a home folder with spaces or reserved characters, or any Windows install (backslashes). Severity **Medium**; on Windows it is reached in browser mode and second-instance opens.

**Plan:** Return `pathlib.Path(p).resolve().as_uri()`. Absorbs LNX-11's URL tests: spaces, Unicode, `#`, `?`, `%`, a drive path and a UNC path (`PureWindowsPath` on non-Windows), each parsed back with `urllib` to the original path.

**Result:** Done. `handoff_url()` returns `Path.resolve().as_uri()`. This also fixed macOS, where the raw path had the space of `Application Support` in it. Tests: `test_platforms.HandoffPage` (spaces, `#`, `?`, `%`, `&`, `;`, ü, a Windows drive and a UNC path); the tests that read the file back now decode the URL (`_support.file_url_path`).

### LNX-03 — Work-folder action opens or reveals the parent folder instead of opening the work folder

**Severity:** Low to medium. **Sources:** KDE-02 (Cline/Codex), U-03 (Cline/Codex), MW-04 (Cline/Codex).

**Evidence:** The launcher passes its work directory to `reveal()`. The Linux implementation always opens the supplied path's parent, appropriate for revealing an exported file but wrong for a directory. On macOS (`open -R`) and Windows (`explorer /select,`) the folder is selected in its parent, so the user must open it again. Existing tests covered file input but not this folder action.

**Suggested fix:** Separate opening a directory from revealing a file. Open a directory itself with the platform's normal folder-open command; reveal exported files in their containing folder. Test both cases on every platform and verify with Dolphin, Nautilus, Finder and Explorer.

**Review:** Confirmed. `/app/folder` calls `reveal(self.folder)` ([atlas_app.py:147](../lunaratlas/atlas_app.py#L147)); the other caller passes a file (the export, [atlas_view.py:1066](../lunaratlas/atlas_view.py#L1066)) and is correct.

**Plan:** Add `open_folder(path)` in `atlas_view.py` (`open` / `explorer` / `xdg-open` on the folder itself) and use it for `/app/folder`. Leave `reveal()` for files. While in `reveal()`, fix MW-07. Tests mock `subprocess.Popen` for each platform branch, for file and folder input (LNX-11).

**Result:** Done. New `open_folder()`; `/app/folder` uses it and returns `ok` and the folder path, and the home page shows the full path when no file manager could be opened. `reveal()` and `open_folder()` now return False on failure. Tests: `test_platforms.Reveal`.

### LNX-04 — Re-running the installed Linux installer can delete the installed application

**Severity:** High when reinstalling from the installed folder. **Sources:** KDE-05 (Cline/Codex), U-07 (Cline/Codex).

**Evidence:** `packaging/linux/install.sh` removes its destination before copying from the source. Since the installer itself is copied into the installed destination, running that copy makes source and destination identical; removal deletes the source before the copy completes. Temporary-directory reproductions in the KDE and Ubuntu Cline reviews reported exit code 1 and a missing executable after the second invocation.

**Suggested fix:** Reject identical or nested source/destination paths before mutation. Stage the complete replacement beside the destination and swap only after a successful copy, retaining the previous install on failure. Exercise fresh install, self-invocation, update and copy-failure cases.

**Review:** Confirmed ([install.sh:5-9](../packaging/linux/install.sh#L5-L9)): `rm -rf "$dest"` runs before copying from `$src`, and the installed copy has `src = dest`. Severity stays **High**: the installed app is wiped with no recovery.

**Plan:** Compare `pwd -P` of both folders. If they are the same, say "already installed here" and refresh only the menu entry, symlink and icons. If one is inside the other, refuse. Otherwise copy to `app.new`, move the old install to `app.old`, rename `app.new` into place and delete `app.old`; any failure leaves the previous install untouched. Test fresh install, re-run from the installed folder, update, and a forced copy failure, in a temporary `XDG_DATA_HOME`/`HOME`.

**Result:** Done. Same folder: only the menu entry, command and icons are refreshed. Nested folders: refused. Otherwise: copy to `app.new.PID`, swap, and restore the old install if the swap fails. Tests: `test_platforms.LinuxInstaller`; all 5 fail on the old script. Ubuntu 24.04 (Docker): a re-run from the installed copy keeps the app.

### LNX-05 — Linux startup can fail silently when the browser or `xdg-open` is unavailable

**Severity:** Medium on minimal/server installations. **Sources:** U-05 (Cline).

**Evidence:** `run_server()` relies on `webbrowser.open()` and has no visible fallback when no default browser or `xdg-open` exists. The Linux `reveal()` path catches `OSError` and silently returns. Ubuntu desktop installs normally include these tools, but minimal/cloud/server installations may not.

**Suggested fix:** Detect launch failure, log a clear message and print an appropriate local app address for manual opening. Report file-manager failures to the user and offer the folder path as a fallback. Verify on a minimal Ubuntu install without `xdg-utils`.

**Review:** Confirmed: the result of `webbrowser.open()` is ignored ([atlas_view.py:1114](../lunaratlas/atlas_view.py#L1114), [atlas_app.py:576](../lunaratlas/atlas_app.py#L576)), and the printed address has no token when a browser is meant to open.

**Plan:** When `webbrowser.open()` returns False, log "no browser could be started: open file:///…/open.html in a browser". That handoff file holds no secret in its path, so the existing rule against printing the token is kept. `reveal()` and `open_folder()` return False on failure, and `/app/folder` then returns the folder path for the page to show. Tests use a mocked `webbrowser`. Limitation: a launch from the menu (`Terminal=false`) still has nowhere to show the message.

**Result:** Done. New `open_in_browser()`, used at start, by a second start and by the page's reopen button. Tested on Linux without `xdg-utils` (Python 3.14 container): it logs `no browser could be started: open file:///home/ann/Pictures/LunarAtlas/Open%20LunarAtlas.html in a browser`, without the token. Tests: `test_platforms.HandoffPage`.

### LNX-06 — Linux has no windowed fallback when browser startup fails

**Severity:** Medium. **Sources:** U-06 (Cline).

**Evidence:** Linux packaging uses a browser rather than pywebview because the Linux web engine dependency is not bundled. If the browser is missing, confined from the handoff file, or cannot load the handoff URL, there is no alternate graphical view.

**Suggested fix:** Consider a supported Linux webview fallback or, at minimum, surface a usable manual browser address and clear startup status. Verify first launch with working and unavailable browsers.

**Review:** Overlaps LNX-05 and LNX-07. Bundling a GTK WebKit was ruled out on purpose ([packaging/README.md](../packaging/README.md)). Severity **Low** as a separate item.

**Plan:** Merged. The manual address is done under LNX-05 and the confined-browser case under LNX-07. A native Linux window is deferred.

**Result:** Merged into LNX-05 and LNX-07.

### LNX-07 — Snap-confined browsers may not be able to read the startup handoff file

**Severity:** High for affected Ubuntu/Snap configurations; inferred, not live-reproduced. **Sources:** U-04 (Cline/Codex), KDE-07 (Cline, related fallback concern).

**Evidence:** The handoff file is placed under the hidden default data directory (`~/.local/share/lunaratlas`) and opened as a local file. The Ubuntu reviews cite Canonical and Mozilla documentation describing Snap restrictions on hidden home directories and Firefox direct-file access. This can prevent the default confined browser from reading the file. No live Ubuntu Snap verification was available. KDE-07 also notes there is no Linux windowed fallback if the handoff fails.

**Suggested fix:** Design a handoff accessible to confined browsers without exposing the long-lived token in process arguments; assess a one-time loopback handoff with an explicit threat model. Test packaged startup and existing-instance reopening with Ubuntu Firefox and Chromium Snaps.

**Review:** Plausible and important: Firefox is a Snap by default on Ubuntu, and the Snap `home` interface excludes dot-folders. Not reproduced, so it stays **High (unverified)**. It needs testing on Ubuntu 24.04 before and after the fix.

**Plan:** Needs decision (see the top of this document). Recommended: on Linux, write the 0600 handoff file into a visible folder in `$HOME`, beside the default work folder. Keep the current location on macOS and Windows. If even that fails (work folder on removable media), the LNX-05 message applies. Verify with the Firefox and Chromium Snaps, for both a fresh start and a second start.

**Result:** Done. On Linux the page is `~/Pictures/LunarAtlas/Open LunarAtlas.html` (or `~/LunarAtlas/…`, mode 0600); the work folder's own mode is left alone. `work_folder()` moved to `atlas_paths` so that `atlas_view` can use it. Tests: `test_platforms.HandoffPage`; on Linux the file is created 0600 in the visible folder. Still to check: Snap Firefox and Chromium in an Ubuntu VM.

### LNX-08 — Desktop entry and icon integration may be incomplete

**Severity:** Low. **Sources:** U-08 (Cline).

**Evidence:** The installer writes the generated `.desktop` entry without validating it and copies icons without refreshing the icon cache. Depending on the desktop environment, the entry may be rejected or the icon may not appear promptly.

**Suggested fix:** Validate the generated entry with `desktop-file-validate` and refresh the icon cache when the relevant tool is available. Add Linux CI validation.

**Review:** Confirmed, low impact.

**Plan:** Done as part of the installer work for LNX-01 and LNX-04. Where available, run `desktop-file-validate` (warning only), `update-desktop-database` and `gtk-update-icon-cache -t` on `~/.local/share/icons/hicolor`, ignoring their absence.

**Result:** Done, in the same installer change. `desktop-file-validate` (warning only), `update-desktop-database` and `gtk-update-icon-cache` run when they are installed. Checked on Ubuntu 24.04 (Docker): `icon-theme.cache` is written.

### LNX-09 — Linux desktop entry does not register image MIME types or file-manager actions

**Severity:** Low; feature gap. **Sources:** U-09 (Cline), KDE-09 (Cline, broader KDE integration gap).

**Evidence:** The Linux desktop entry has no image `MimeType` declaration or file-manager actions. Users cannot open images through the desktop's “Open with” flow, and KDE-specific service menus, D-Bus integration and notifications are absent.

**Suggested fix:** If desktop integration is desired, register supported image MIME types and optional file-manager actions; keep desktop-specific integrations optional and verify on GNOME and KDE.

**Review:** Accurate feature gap. It needs `Exec=… --ingest %f` and therefore depends on MW-02.

**Plan:** Needs decision (see the top of this document). If approved: `MimeType=image/tiff;image/png;image/jpeg;` and `Exec="…/LunarAtlas" --ingest %f`, after MW-02 is done. No KDE service menus or D-Bus.

**Result:** Deferred (decision 2).

### LNX-10 — Python 3.14 checkout requirement exceeds Ubuntu LTS system Python versions

**Severity:** Medium for source checkouts; packaged builds are unaffected. **Sources:** U-10 (Cline).

**Evidence:** The README requires Python 3.14, while the reviewed Ubuntu 22.04 and 24.04 system Python versions were 3.10 and 3.12. A user running from a checkout with system `python3` may encounter an unsupported interpreter or opaque syntax/runtime errors.

**Suggested fix:** State the supported checkout interpreter requirement and installation options clearly, or lower the minimum if feasible. Add a startup version check with an actionable message.

**Review:** The 3.14 requirement is deliberate (locks are compiled for 3.14) and already documented ([README.md:142](../README.md#L142)). Only the unclear failure is a problem: severity **Low**.

**Plan:** At the very top of the `lunaratlas.py` entry point, before other imports, check `sys.version_info`. Write the check in syntax old Pythons can parse, and on failure print "LunarAtlas needs Python 3.14 or newer (this is X.Y)", with a pointer to the README.

**Result:** Done. Checked right after `import sys` in `lunaratlas.py`; the file still parses on 3.10 and 3.12. On python:3.10-slim and 3.12-slim it prints `LunarAtlas needs Python 3.14 or newer; this is Python 3.12 (…)` and exits 1.

### LNX-11 — Linux reveal behavior and handoff URL tests do not cover the reported edge cases

**Severity:** Low; test coverage gap. **Sources:** U-11/U-12 (Cline), KDE-02/KDE-04 (both reviewers).

**Evidence:** Existing platform tests check a simple ASCII handoff path and file reveal behavior, but not URL-reserved path characters or directory input. Those gaps leave LNX-02 and LNX-03 unguarded against regression.

**Suggested fix:** Add handoff URI cases for spaces, Unicode, `#`, `?`, `%`, plus directory-versus-file reveal assertions for each platform branch.

**Review:** Accurate.

**Plan:** Merged. The tests are written with the fixes they guard, under LNX-02 and LNX-03.

**Result:** Merged; the tests are listed under LNX-02 and LNX-03.

### LNX-12 — KDE Alt-based multi-selection can conflict with KWin mouse bindings

**Severity:** Medium, conditional on KWin configuration. **Sources:** KDE-03 (Cline/Codex).

**Evidence:** The viewer uses Alt-click and Alt-drag for multi-selection. KWin configurations that use Alt plus mouse buttons for window manipulation can intercept those gestures before the browser receives them. KDE documentation says Meta is the current default, so this is configuration-dependent.

**Suggested fix:** Offer a visible multi-select mode or another configurable gesture alongside Alt. Verify click and box selection on Plasma X11 and Wayland with relevant KWin settings.

**Review:** Partly accurate. Only Alt-drag (the box selection in the Pan tool, [viewer.js:939](../lunaratlas/viewer/viewer.js#L939)) uses Alt; there is no Alt-click. KWin's default is Meta, so severity **Low**.

**Plan:** Also start the box selection on Shift-drag in the Pan tool (Shift is used only on double-click zoom and in undo/redo shortcuts, so they do not clash). Update the viewer help text and the Wiki. Add it to the UI journey for box selection.

**Result:** Done. **Correction to the review above:** Alt-click does exist; it goes through the same code as Alt-drag, and a click is a box that did not move. Shift-drag now draws the same box. A Shift-click picks nothing, because Shift-double-click is the zoom out. The hint on the page and The-viewer wiki page say so. Still to check: KWin with Alt bound to window moves.

### LNX-13 — KDE data and cache folders may be difficult to discover in Dolphin

**Severity:** Low; discoverability. **Sources:** KDE-08 (Cline).

**Evidence:** Linux data and cache are stored under hidden `~/.local` locations. Dolphin's default Home view hides dot-prefixed folders, which can make sidecar metadata, cache and configuration hard to find.

**Suggested fix:** Document the locations in an easy-to-find in-app or viewer page, and consider an action that opens the application data directory.

**Review:** Accurate, low. It applies equally to `~/Library` on macOS and `%LOCALAPPDATA%` on Windows.

**Plan:** Show the data and cache paths on the Settings page, each with an "Open" button that uses `open_folder()` from LNX-03.

**Result:** Done. Settings has a section "Where LunarAtlas keeps its files" with the work, data and cache folders and an Open button for each (`GET /app/folders`, `POST /app/folders/open` with a key; a path is never accepted). Tests: `test_platforms.Reveal.test_settings_opens_the_named_folders_and_no_other_path`. Not yet seen in a browser.

## macOS and Windows findings

### MW-01 — Image import fails on filesystems that do not support hard links

**Severity:** High for affected Windows/macOS installations. **Sources:** MW-02 (Cline/Codex).

**Evidence:** `lunaratlas/atlas_app.py` publishes uploaded images with `os.link()` and fails when hard links are unsupported, including some exFAT and network-share configurations. The default work folder can be on a redirected, external or network volume, and the GUI has no persistent work-folder picker; the override is command-line only.

**Suggested fix:** Provide a safe atomic no-overwrite fallback, or expose a persistent work-folder choice and offer it from this error. Test concurrent same-name imports on exFAT and representative network shares.

**Review:** Confirmed, and deliberate: `App.place()` refuses these filesystems so that the old check-then-rename race (BUG-03) cannot come back ([atlas_app.py:64-67](../lunaratlas/atlas_app.py#L64-L67), [atlas_app.py:248-256](../lunaratlas/atlas_app.py#L248-L256)). Severity stays **High**: OneDrive-redirected Pictures folders and NAS shares are common, and import is the app's first step.

**Plan:** If `os.link()` fails with a `NO_HARD_LINKS` errno, claim the name with `os.open(dest, O_CREAT | O_EXCL | O_WRONLY)` (atomic, also on exFAT and SMB), close it, then `os.replace(tmp, dest)`. A racing upload hits `FileExistsError` and moves on to "NAME (2)", as now. Small cost: a racing upload can see the empty placeholder and take a "(2)" name even when the photo is identical. Tests: force `os.link` to fail with `ENOTSUP`, then check that concurrent same-name uploads both survive and an identical re-upload is still deduplicated. Needs confirmation (decision 3 at the top).

**Result:** Done. New `App.claim()`: a hard link, else an exclusive placeholder followed by `os.replace`. On a real exFAT image on the Mac, `os.link` fails with ENOTSUP, four uploads racing for one name keep four intact photos, and a repeat upload is recognised. The same holds on the Windows machine's SMB share mounted on the Mac (`os.link`: ENOTSUP there too). The same again on the Raspberry Pi's Samba 4.17 share (`NAS`, mounted from Finder): ENOTSUP, four racing uploads intact, the repeat recognised, and macOS's `._NAME` files written beside each photo (which the photo list now ignores). The earlier refusal tests are replaced by tests of the new behaviour. Also: macOS's `._NAME` files on such drives are no longer listed as photos (`RecentPhotos.test_hidden_files_are_not_photos`).

### MW-02 — Ingest handoff may not locate an unpositioned photo or show its result in the active app

**Severity:** High for LunarMosaic handoff and other `--ingest` consumers. **Sources:** MW-03 (Cline/Codex).

**Evidence:** Both fresh and existing-instance routes call `App.open()`, which rejects photos without a positioning sidecar instead of locating them. The active home page checks status only once at startup and has no handoff notification; a running app can remain on its previous screen, and fast ready/failed jobs may be missed. The reviews also note inconsistent `app.path` state on fresh startup.

**Suggested fix:** Make handoff a visible state transition, set the image path consistently, route unpositioned photos through the normal locating workflow, and handle ready/error outcomes regardless of timing. Add fresh-start and already-running UI journeys for positioned and unpositioned images.

**Review:** Confirmed on all three points. A fresh start calls `app.open()` without setting `app.path` ([atlas_app.py:585-586](../lunaratlas/atlas_app.py#L585-L586)). `open()` fails with "not positioned yet" ([atlas_app.py:296-303](../lunaratlas/atlas_app.py#L296-L303)). The home page only resumes for `locating`/`opening`/`equipment` and checks once ([app.js:385-389](../lunaratlas/viewer/app.js#L385-L389)), so a `ready` or `failed` result is never shown. Severity stays **High**: this is the LunarMosaic integration that was just added.

**Plan:**
1. Add an `App.ingest(path)` that sets `path`, `error` and `lines`, then calls `locate()` when there is no sidecar and `open()` when there is. Use it from both `run()` and `/app/ingest`.
2. Add a handoff counter to `status()`. The home page polls it slowly (every 2 s) while idle; when it changes, the page switches to the progress view and follows the existing ready/failed handling. That handling also covers a `ready` or `failed` phase found at page load.
3. In window mode, `/app/ingest` also brings the window forward.
4. UI journeys: fresh start and already-running, each with a positioned and an unpositioned image.

**Result:** Steps 1–3 done. `App.ingest()` locates or opens, the image is allowed to the page's later locate/open/thumbnail calls, `status()` carries `handoff` / `handoff_shown`, `POST /app/handoff/seen` lets one page take a handoff up, the home page checks every 2 s and on load, and a window is brought forward. A bad `--ingest` path at start is logged and skipped. Tests: `test_app.Ingest` (5 tests). Step 4 (browser journeys) is still open: the UI journeys need the reference data, which is missing on this Mac.

### MW-03 — Missing WebView2 runtime can crash the packaged Windows app

**Severity:** High on Windows installations without WebView2. **Sources:** MW-05 (Cline).

**Evidence:** The packaged window uses the system Edge WebView2 engine. The code catches a missing Python pywebview import but does not detect or handle an absent WebView2 runtime; window creation/start errors can propagate and terminate the app instead of falling back to browser mode.

**Suggested fix:** Detect and clearly report a missing runtime, document the prerequisite, and fall back to browser mode if window startup fails. Verify on Windows without WebView2.

**Review:** Confirmed in code: `webview.start()` is unguarded ([atlas_app.py:598-601](../lunaratlas/atlas_app.py#L598-L601)). WebView2 ships with Windows 11 and current Windows 10, so severity **Medium**.

**Plan:** Wrap `create_window`/`start` so that an exception before the window shows logs "no app window (…): using the browser" and continues in browser mode with the same server; a normal window close keeps the current shutdown path. Mention WebView2 in the Windows install notes. A unit test makes a fake `webview` raise and checks that the app falls back to the browser.

**Result:** Done. If `create_window` or `start` raises before the window has shown, the app logs `no app window (…): using the browser`, opens the browser and serves until Quit or the idle exit. Documented in packaging/README and Troubleshooting. Test: `Startup.test_a_window_that_cannot_start_falls_back_to_the_browser`. Still to check on Windows: a new build with `WEBVIEW2_BROWSER_EXECUTABLE_FOLDER` pointing at a missing folder.

### MW-04 — Case-insensitive file systems are not consistently respected

**Severity:** Medium on macOS and Windows. **Sources:** MW-06 (Cline).

**Evidence:** Export-name recognition uses a case-sensitive `_atlas(_|$)` regular expression, and `App.inside()` compares real paths without case normalization. Case variants can be misidentified as unsolved photos or compare inconsistently on default case-insensitive volumes.

**Suggested fix:** Make export-name matching case-insensitive and normalize paths for identity comparisons. Test case-only variants on macOS and Windows.

**Review:** Accurate but narrow. Exports are always written in lower case, so a mismatch needs a user rename. `inside()` compares a path the server itself built from `self.folder`. Severity **Low**.

**Plan:** Use `re.IGNORECASE` in `is_export_name` ([atlas_paths.py:51](../lunaratlas/atlas_paths.py#L51)). In `inside()` and `place()`, compare folders with `os.path.normcase` on both sides, or `os.path.samefile` when both exist. Unit tests cover `_ATLAS` and a case-changed folder.

**Result:** Done. `is_export_name` ignores case; new `atlas_paths.same_folder()` (normcase, then samefile) is used by `inside()` and `place()`. Tests: `test_platforms.CaseInsensitiveNames`, which runs the real case-variant check on this Mac's case-insensitive volume.

### MW-05 — Windows long paths are not handled

**Severity:** Medium on Windows. **Sources:** MW-07 (Cline).

**Evidence:** No long-path awareness or validation is described in the reviewed code. Deeply nested work folders and long image names can push tile-cache and export paths beyond the traditional Windows path limit, causing filesystem or image I/O errors.

**Suggested fix:** Enable long-path awareness where supported, shorten generated cache paths where practical, and report paths that exceed supported limits. Test deeply nested folders and long names on Windows.

**Review:** Not demonstrated. The work folder defaults to `%USERPROFILE%\Pictures\LunarAtlas`, so hitting 260 characters needs a very long file name or a custom folder. Whether the packaged exe is long-path aware depends on PyInstaller's manifest. Severity **Low–medium (unverified)**.

**Plan:** First check whether the built `LunarAtlas.exe` manifest has `longPathAware` (`mt.exe -inputresource` or `sigcheck -m`) and add it in the spec if missing; this only has effect when the Windows LongPathsEnabled policy is on. Then report a too-long output path as a clear error instead of a raw OpenCV/Pillow failure.

**Result:** No code change needed. The installed `LunarAtlas.exe` (Windows) already declares `longPathAware` and LongPathsEnabled is on. `lunaratlas-cli.exe locate` read and measured an image at a 394-character path. Severity lowered to **Low**.

### MW-06 — The macOS app bundle does not register image document types or Finder ingest handoff

**Severity:** Medium on macOS. **Sources:** MW-08 (Cline).

**Evidence:** The PyInstaller app bundle metadata does not declare TIFF/PNG/JPEG document types, and the CLI `--ingest` route is not wired to a Finder open-document event or URL handler. Finder therefore cannot offer LunarAtlas as an image handler or invoke that ingest flow directly.

**Suggested fix:** Register supported document types in the app bundle and handle Finder's open-document event by invoking the ingest path. Verify double-click and “Open With” behavior.

**Review:** Accurate: `info_plist` has no `CFBundleDocumentTypes` ([lunaratlas.spec:40-45](../packaging/lunaratlas.spec#L40-L45)). It is a feature gap rather than a defect, severity **Feature**. The Apple Event handling needs PyInstaller `argv_emulation` or a pywebview/Cocoa hook.

**Plan:** Needs decision (see the top of this document), together with LNX-09. If approved: declare `CFBundleDocumentTypes` for public.tiff/png/jpeg with the role Viewer, and handle open-document by calling `App.ingest()` from MW-02.

**Result:** Deferred (decision 2).

### MW-07 — Windows Explorer file reveal is fragile for paths containing commas

**Severity:** Low on Windows. **Sources:** MW-09 (Cline), related to LNX-03 folder behavior.

**Evidence:** `reveal()` forms `explorer /select,<path>` as one argument. A comma can interfere with `/select` parsing; selecting a folder also reveals it in its parent instead of opening it, covered by LNX-03.

**Suggested fix:** Use a robustly escaped Explorer invocation or fall back to opening the containing folder for awkward paths. Keep directory-open behavior separate from file reveal and test commas, spaces and Unicode.

**Review:** Plausible. `subprocess` quotes the whole argument as `"/select,C:\…"`, and Explorer splits on commas inside it.

**Plan:** Merged into LNX-03. On Windows, pass a command string, `explorer /select,"<normpath>"`, rather than an argument list. Paths that contain `"` (not allowed on Windows) cannot occur. Test that the string is built correctly for commas, spaces and Unicode.

**Result:** Done (with LNX-03). On the Windows machine, in a folder named `Moon, Sep 2026`: the old command line opened Documents, while the new `explorer /select,"…"` opened the folder with the image selected (screenshots). Tests: `test_platforms.Reveal.test_explorer_gets_the_whole_path_even_with_commas`.

## Validation and review limits

The source reviews do not establish end-to-end behavior on every named operating system or desktop environment. The following validation notes were reported:

- The KDE Codex review could not start platform tests because its Python environment lacked `cv2`; no KDE Plasma, Dolphin, X11 or Wayland session was available. The KDE Cline review reports isolated temporary-directory reproductions for the menu quoting and destructive self-reinstall findings.
- Ubuntu Codex reports all 34 mocked platform tests passed on macOS and Python compilation passed; temporary install and URL parsing reproduced U-01 and U-02. No Ubuntu desktop, Docker daemon or live Snap browser was available. Ubuntu Cline also reports all 34 platform tests and compilation passed, but no live Ubuntu, minimal-install or Snap testing.
- The macOS/Windows Codex review reports 34 platform tests (1 skipped), 31 app tests (1 skipped), 13 equipment tests, 50 security tests and 234 functional tests (2 skipped) passed in its available LunarMosaic environment; it did not exercise Windows, the packaged Windows app, Edge WebView2, Finder bundle integration or exFAT/network-share behavior. The macOS/Windows Cline review could not run the end-to-end suite because `cv2` was unavailable and had no Windows or Safari/Edge WebView2 runtime.
- KDE-specific gesture, file-manager and launcher behavior; Ubuntu Snap confinement and minimal-install behavior; and Windows-native path, Explorer, WebView2 and long-path behavior all require verification on the target systems.

**Target-system checks still open (2026-11-29):** LNX-07 on Ubuntu 24.04 with the Firefox and Chromium Snaps; LNX-01 menu launch, LNX-03 and LNX-12 on a KDE desktop; MW-03, LNX-02 and LNX-03 on Windows with a new build; MW-02 and LNX-13 in the browser journeys, once `lunaratlas/data` has its reference data again. Done: LNX-01/04/05/08/10 (Docker, Ubuntu 24.04 and Python containers), MW-01 (exFAT, Windows SMB, Samba), MW-04 (Mac), MW-05 and MW-07 (Windows).

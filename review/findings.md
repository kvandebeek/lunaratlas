# LunarAtlas consolidated findings

This report combines the findings from the six KDE, macOS/Windows and Ubuntu reviews. Repeated reports of the same underlying issue are consolidated into one entry; the originating finding IDs are listed for traceability. Platform-specific impacts and validation limits are retained. Severity reflects the source reviews and is not a new prioritization pass.

## Shared Linux findings

### LNX-01 — Linux application menu entry breaks when the install path contains spaces or special characters

**Severity:** Medium to high for affected installations. **Sources:** KDE-01 (Cline/Codex), U-01 (Cline/Codex).

**Evidence:** `packaging/linux/install.sh` substitutes the install path directly into the desktop entry's `Exec=` value without desktop-entry quoting and escaping. A path containing spaces is parsed as separate command arguments; characters such as `%`, `\\` and `"` can also be misinterpreted. The menu launcher may fail even if the command-line symlink works.

**Suggested fix:** Generate a standards-compliant escaped `Exec` value, including literal percent signs and field-code handling. Test paths with spaces and special characters using `desktop-file-validate` and a real desktop launcher.

### LNX-02 — Browser handoff URL is malformed for Windows paths and paths containing URL-reserved characters

**Severity:** High for affected browser-mode installations; Windows behavior is browser-dependent. **Sources:** KDE-04 (Cline/Codex), U-02 (Cline/Codex), MW-01 (Cline/Codex).

**Evidence:** `lunaratlas/atlas_view.py` builds the handoff URL by concatenating `file://` and a raw absolute path. On Windows this can yield backslashes and an invalid drive-path URL. On any platform, `#`, `?`, and `%` in the path can be treated as a fragment, query or escape instead of filename characters. Linux packaged startup always uses browser mode; browser mode and second-instance handoffs also use this URL on macOS/Windows.

**Suggested fix:** Convert a resolved path to a correctly encoded file URI (for example, `Path.resolve().as_uri()` with explicit UNC coverage). Test spaces, Unicode, `#`, `?`, `%`, Windows drive paths and UNC paths. Preserve the private handoff file and token protections.

### LNX-03 — Work-folder action opens or reveals the parent folder instead of opening the work folder

**Severity:** Low to medium. **Sources:** KDE-02 (Cline/Codex), U-03 (Cline/Codex), MW-04 (Cline/Codex).

**Evidence:** The launcher passes its work directory to `reveal()`. The Linux implementation always opens the supplied path's parent, appropriate for revealing an exported file but wrong for a directory. On macOS (`open -R`) and Windows (`explorer /select,`) the folder is selected in its parent, so the user must open it again. Existing tests covered file input but not this folder action.

**Suggested fix:** Separate opening a directory from revealing a file. Open a directory itself with the platform's normal folder-open command; reveal exported files in their containing folder. Test both cases on every platform and verify with Dolphin, Nautilus, Finder and Explorer.

### LNX-04 — Re-running the installed Linux installer can delete the installed application

**Severity:** High when reinstalling from the installed folder. **Sources:** KDE-05 (Cline/Codex), U-07 (Cline/Codex).

**Evidence:** `packaging/linux/install.sh` removes its destination before copying from the source. Since the installer itself is copied into the installed destination, running that copy makes source and destination identical; removal deletes the source before the copy completes. Temporary-directory reproductions in the KDE and Ubuntu Cline reviews reported exit code 1 and a missing executable after the second invocation.

**Suggested fix:** Reject identical or nested source/destination paths before mutation. Stage the complete replacement beside the destination and swap only after a successful copy, retaining the previous install on failure. Exercise fresh install, self-invocation, update and copy-failure cases.

### LNX-05 — Linux startup can fail silently when the browser or `xdg-open` is unavailable

**Severity:** Medium on minimal/server installations. **Sources:** U-05 (Cline).

**Evidence:** `run_server()` relies on `webbrowser.open()` and has no visible fallback when no default browser or `xdg-open` exists. The Linux `reveal()` path catches `OSError` and silently returns. Ubuntu desktop installs normally include these tools, but minimal/cloud/server installations may not.

**Suggested fix:** Detect launch failure, log a clear message and print an appropriate local app address for manual opening. Report file-manager failures to the user and offer the folder path as a fallback. Verify on a minimal Ubuntu install without `xdg-utils`.

### LNX-06 — Linux has no windowed fallback when browser startup fails

**Severity:** Medium. **Sources:** U-06 (Cline).

**Evidence:** Linux packaging uses a browser rather than pywebview because the Linux web engine dependency is not bundled. If the browser is missing, confined from the handoff file, or cannot load the handoff URL, there is no alternate graphical view.

**Suggested fix:** Consider a supported Linux webview fallback or, at minimum, surface a usable manual browser address and clear startup status. Verify first launch with working and unavailable browsers.

### LNX-07 — Snap-confined browsers may not be able to read the startup handoff file

**Severity:** High for affected Ubuntu/Snap configurations; inferred, not live-reproduced. **Sources:** U-04 (Cline/Codex), KDE-07 (Cline, related fallback concern).

**Evidence:** The handoff file is placed under the hidden default data directory (`~/.local/share/lunaratlas`) and opened as a local file. The Ubuntu reviews cite Canonical and Mozilla documentation describing Snap restrictions on hidden home directories and Firefox direct-file access. This can prevent the default confined browser from reading the file. No live Ubuntu Snap verification was available. KDE-07 also notes there is no Linux windowed fallback if the handoff fails.

**Suggested fix:** Design a handoff accessible to confined browsers without exposing the long-lived token in process arguments; assess a one-time loopback handoff with an explicit threat model. Test packaged startup and existing-instance reopening with Ubuntu Firefox and Chromium Snaps.

### LNX-08 — Desktop entry and icon integration may be incomplete

**Severity:** Low. **Sources:** U-08 (Cline).

**Evidence:** The installer writes the generated `.desktop` entry without validating it and copies icons without refreshing the icon cache. Depending on the desktop environment, the entry may be rejected or the icon may not appear promptly.

**Suggested fix:** Validate the generated entry with `desktop-file-validate` and refresh the icon cache when the relevant tool is available. Add Linux CI validation.

### LNX-09 — Linux desktop entry does not register image MIME types or file-manager actions

**Severity:** Low; feature gap. **Sources:** U-09 (Cline), KDE-09 (Cline, broader KDE integration gap).

**Evidence:** The Linux desktop entry has no image `MimeType` declaration or file-manager actions. Users cannot open images through the desktop's “Open with” flow, and KDE-specific service menus, D-Bus integration and notifications are absent.

**Suggested fix:** If desktop integration is desired, register supported image MIME types and optional file-manager actions; keep desktop-specific integrations optional and verify on GNOME and KDE.

### LNX-10 — Python 3.14 checkout requirement exceeds Ubuntu LTS system Python versions

**Severity:** Medium for source checkouts; packaged builds are unaffected. **Sources:** U-10 (Cline).

**Evidence:** The README requires Python 3.14, while the reviewed Ubuntu 22.04 and 24.04 system Python versions were 3.10 and 3.12. A user running from a checkout with system `python3` may encounter an unsupported interpreter or opaque syntax/runtime errors.

**Suggested fix:** State the supported checkout interpreter requirement and installation options clearly, or lower the minimum if feasible. Add a startup version check with an actionable message.

### LNX-11 — Linux reveal behavior and handoff URL tests do not cover the reported edge cases

**Severity:** Low; test coverage gap. **Sources:** U-11/U-12 (Cline), KDE-02/KDE-04 (both reviewers).

**Evidence:** Existing platform tests check a simple ASCII handoff path and file reveal behavior, but not URL-reserved path characters or directory input. Those gaps leave LNX-02 and LNX-03 unguarded against regression.

**Suggested fix:** Add handoff URI cases for spaces, Unicode, `#`, `?`, `%`, plus directory-versus-file reveal assertions for each platform branch.

### LNX-12 — KDE Alt-based multi-selection can conflict with KWin mouse bindings

**Severity:** Medium, conditional on KWin configuration. **Sources:** KDE-03 (Cline/Codex).

**Evidence:** The viewer uses Alt-click and Alt-drag for multi-selection. KWin configurations that use Alt plus mouse buttons for window manipulation can intercept those gestures before the browser receives them. KDE documentation says Meta is the current default, so this is configuration-dependent.

**Suggested fix:** Offer a visible multi-select mode or another configurable gesture alongside Alt. Verify click and box selection on Plasma X11 and Wayland with relevant KWin settings.

### LNX-13 — KDE data and cache folders may be difficult to discover in Dolphin

**Severity:** Low; discoverability. **Sources:** KDE-08 (Cline).

**Evidence:** Linux data and cache are stored under hidden `~/.local` locations. Dolphin's default Home view hides dot-prefixed folders, which can make sidecar metadata, cache and configuration hard to find.

**Suggested fix:** Document the locations in an easy-to-find in-app or viewer page, and consider an action that opens the application data directory.

## macOS and Windows findings

### MW-01 — Image import fails on filesystems that do not support hard links

**Severity:** High for affected Windows/macOS installations. **Sources:** MW-02 (Cline/Codex).

**Evidence:** `lunaratlas/atlas_app.py` publishes uploaded images with `os.link()` and fails when hard links are unsupported, including some exFAT and network-share configurations. The default work folder can be on a redirected, external or network volume, and the GUI has no persistent work-folder picker; the override is command-line only.

**Suggested fix:** Provide a safe atomic no-overwrite fallback, or expose a persistent work-folder choice and offer it from this error. Test concurrent same-name imports on exFAT and representative network shares.

### MW-02 — Ingest handoff may not locate an unpositioned photo or show its result in the active app

**Severity:** High for LunarMosaic handoff and other `--ingest` consumers. **Sources:** MW-03 (Cline/Codex).

**Evidence:** Both fresh and existing-instance routes call `App.open()`, which rejects photos without a positioning sidecar instead of locating them. The active home page checks status only once at startup and has no handoff notification; a running app can remain on its previous screen, and fast ready/failed jobs may be missed. The reviews also note inconsistent `app.path` state on fresh startup.

**Suggested fix:** Make handoff a visible state transition, set the image path consistently, route unpositioned photos through the normal locating workflow, and handle ready/error outcomes regardless of timing. Add fresh-start and already-running UI journeys for positioned and unpositioned images.

### MW-03 — Missing WebView2 runtime can crash the packaged Windows app

**Severity:** High on Windows installations without WebView2. **Sources:** MW-05 (Cline).

**Evidence:** The packaged window uses the system Edge WebView2 engine. The code catches a missing Python pywebview import but does not detect or handle an absent WebView2 runtime; window creation/start errors can propagate and terminate the app instead of falling back to browser mode.

**Suggested fix:** Detect and clearly report a missing runtime, document the prerequisite, and fall back to browser mode if window startup fails. Verify on Windows without WebView2.

### MW-04 — Case-insensitive file systems are not consistently respected

**Severity:** Medium on macOS and Windows. **Sources:** MW-06 (Cline).

**Evidence:** Export-name recognition uses a case-sensitive `_atlas(_|$)` regular expression, and `App.inside()` compares real paths without case normalization. Case variants can be misidentified as unsolved photos or compare inconsistently on default case-insensitive volumes.

**Suggested fix:** Make export-name matching case-insensitive and normalize paths for identity comparisons. Test case-only variants on macOS and Windows.

### MW-05 — Windows long paths are not handled

**Severity:** Medium on Windows. **Sources:** MW-07 (Cline).

**Evidence:** No long-path awareness or validation is described in the reviewed code. Deeply nested work folders and long image names can push tile-cache and export paths beyond the traditional Windows path limit, causing filesystem or image I/O errors.

**Suggested fix:** Enable long-path awareness where supported, shorten generated cache paths where practical, and report paths that exceed supported limits. Test deeply nested folders and long names on Windows.

### MW-06 — The macOS app bundle does not register image document types or Finder ingest handoff

**Severity:** Medium on macOS. **Sources:** MW-08 (Cline).

**Evidence:** The PyInstaller app bundle metadata does not declare TIFF/PNG/JPEG document types, and the CLI `--ingest` route is not wired to a Finder open-document event or URL handler. Finder therefore cannot offer LunarAtlas as an image handler or invoke that ingest flow directly.

**Suggested fix:** Register supported document types in the app bundle and handle Finder's open-document event by invoking the ingest path. Verify double-click and “Open With” behavior.

### MW-07 — Windows Explorer file reveal is fragile for paths containing commas

**Severity:** Low on Windows. **Sources:** MW-09 (Cline), related to LNX-03 folder behavior.

**Evidence:** `reveal()` forms `explorer /select,<path>` as one argument. A comma can interfere with `/select` parsing; selecting a folder also reveals it in its parent instead of opening it, covered by LNX-03.

**Suggested fix:** Use a robustly escaped Explorer invocation or fall back to opening the containing folder for awkward paths. Keep directory-open behavior separate from file reveal and test commas, spaces and Unicode.

## Validation and review limits

The source reviews do not establish end-to-end behavior on every named operating system or desktop environment. The following validation notes were reported:

- The KDE Codex review could not start platform tests because its Python environment lacked `cv2`; no KDE Plasma, Dolphin, X11 or Wayland session was available. The KDE Cline review reports isolated temporary-directory reproductions for the menu quoting and destructive self-reinstall findings.
- Ubuntu Codex reports all 34 mocked platform tests passed on macOS and Python compilation passed; temporary install and URL parsing reproduced U-01 and U-02. No Ubuntu desktop, Docker daemon or live Snap browser was available. Ubuntu Cline also reports all 34 platform tests and compilation passed, but no live Ubuntu, minimal-install or Snap testing.
- The macOS/Windows Codex review reports 34 platform tests (1 skipped), 31 app tests (1 skipped), 13 equipment tests, 50 security tests and 234 functional tests (2 skipped) passed in its available LunarMosaic environment; it did not exercise Windows, the packaged Windows app, Edge WebView2, Finder bundle integration or exFAT/network-share behavior. The macOS/Windows Cline review could not run the end-to-end suite because `cv2` was unavailable and had no Windows or Safari/Edge WebView2 runtime.
- KDE-specific gesture, file-manager and launcher behavior; Ubuntu Snap confinement and minimal-install behavior; and Windows-native path, Explorer, WebView2 and long-path behavior all require verification on the target systems.

Repeated source findings have been consolidated, but differing platform impacts and evidence strength are preserved above. Feature gaps and test-coverage findings are labeled as such rather than represented as confirmed runtime defects.

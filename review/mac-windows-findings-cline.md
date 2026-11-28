# macOS and Windows findings — LunarAtlas

Scope: the whole LunarAtlas app (Python core `lunaratlas/`, the `app` launcher `atlas_app.py`, the viewer server `atlas_view.py`, paths `atlas_paths.py`, settings `tool_settings.py`, PyInstaller packaging `packaging/`, viewer `lunaratlas/viewer/`, tests). Reviewed on a macOS checkout; every finding below is about behaviour that can malfunction on macOS and/or Windows. Each finding lists severity, evidence (file:line) and a suggested fix. Findings MW-01 to MW-04 were previously captured in `review/mac-windows-findings-codex.md`; they are restated here so this file is a complete Mac/Windows review, with MW-05 onwards newly confirmed in this inspection.

Verification note: the test suite could not be run end-to-end here because the current Python environment lacks `cv2`; no Windows machine and no Safari/Edge WebView2 runtime were available, so runtime behaviour on Windows and the macOS app window remains to be verified live.

---

## MW-01 — Browser handoff builds an invalid `file://` URL on Windows and does not percent-encode

**Severity:** High when using browser mode on Windows; conditional on macOS.

**Evidence:** `lunaratlas/atlas_view.py:1118-1138` (`handoff_url`) returns `'file://' + os.path.abspath(p)`. A Windows path such as `C:\Users\Name\...\open.html` becomes `file://C:\Users\...`, which is not a valid local file URL (it lacks the `//` host and keeps backslashes). On either system, `#`, `?` and `%` in the user's data-folder path are not percent-encoded, so a folder containing them can be read as a fragment/query/escape and the redirect page never loads. `run_server` uses this for browser startup (`atlas_view.py:1113-1114`), and `atlas_app.py` uses it for browser mode and second-instance handoff (`atlas_app.py:575-576`). The packaged native-window first launch does not use this path.

**Suggested fix:** Build the URL with `pathlib.Path(p).resolve().as_uri()` (with UNC-path coverage, `file://host/share`), and add end-to-end browser-handoff tests on Windows and macOS using user-data paths containing spaces and `#`, `?`, `%`.

---

## MW-02 — Image import fails when the work folder does not support hard links

**Severity:** High for affected Windows and macOS installations.

**Evidence:** `lunaratlas/atlas_app.py:230-266` (`place`) publishes every uploaded photo with `os.link()` and deliberately fails when hard links are unsupported (`NO_HARD_LINKS`, `:64-67`) — as on exFAT and some network shares/OneDrive-redirects. `work_folder()` (`:44-47`) defaults to `~/Pictures/LunarAtlas` or home; either can live on a redirected or external volume. The error tells the user to pick another work folder, but the graphical app has no work-folder picker — the override exists only as `app --folder` (`lunaratlas/lunaratlas.py:834`). So ordinary image selection cannot succeed for users in that configuration.

**Suggested fix:** Provide a safe atomic no-overwrite fallback (temp file beside, then `os.replace` with retry) for filesystems without hard links, and/or expose a persistent, accessible work-folder choice in the app and offer it directly on this error. Exercise uploads and concurrent same-name imports on exFAT and representative network shares on both platforms.

---

## MW-03 — A handed-off photo is not located, and the app can silently stay on its previous screen

**Severity:** High for the macOS LunarMosaic `--ingest` handoff and other consumers of `--ingest` on either platform.

**Evidence:** Both the existing-instance route (`atlas_app.py:159-168`) and fresh startup (`:581-586`) call `App.open()` directly. `App.open()` (`:296-314`) rejects a photo without an existing positioning sidecar instead of locating it, although a newly built mosaic normally needs locating. Moreover the already-displayed home page checks `/app/status` only once at startup (`lunaratlas/viewer/app.js:384-389`), and the viewer has no handoff notification: focusing an already-running window therefore does not show the new job or its error. Even on a fresh start, a job that reaches `ready` or `failed` before that one status check is ignored, and the fresh-start branch does not set `app.path`. The caller is told the handoff succeeded as soon as the background open is scheduled.

**Suggested fix:** Make handoff a visible state transition in the active window, set the image path consistently, locate unpositioned images through the normal equipment/quality workflow, and handle ready/error states regardless of timing. Add real fresh-start and already-running UI journeys for both positioned and unpositioned mosaics, including a busy app.

---

## MW-04 — The work-folder link reveals the parent folder instead of opening it

**Severity:** Low.

**Evidence:** The home page labels its footer link as where photos and exports are kept (`lunaratlas/viewer/app.html:265`) and the manual says it opens that folder (`Wiki/Files-and-folders.md:30`). The handler passes the folder to `reveal()` (`atlas_app.py:145-148`), which invokes macOS `open -R` or Windows `explorer /select,` (`atlas_view.py:640-650`). Those reveal/select an item *in its parent*, so the user must open the selected folder again to see the photos. On Windows `explorer /select,<path>` also breaks when the path contains a comma.

**Suggested fix:** Separate opening a directory from revealing an exported file: use the platform's ordinary directory-open action for the footer (`open <folder>` on macOS, `explorer <folder>` on Windows) and keep select/reveal (`open -R` / `explorer /select,`) for an individual finished export. Verify both actions in Finder and Explorer.

---

## MW-05 — A missing WebView2 runtime on Windows crashes the packaged app window instead of falling back to the browser

**Severity:** High on Windows installations without WebView2 (Windows Server, older Windows 10, lean/IoT images).

**Evidence:** The packaged window uses pywebview on the system web engine: WebKit on macOS, Edge WebView2 on Windows (`packaging/README.md:12-13`). `webview_module()` (`atlas_app.py:545-551`) only catches `ImportError` of the Python package; it does not detect whether the WebView2 *runtime* is present. `webview.create_window` / `webview.start` (`atlas_app.py:598-601`) are not wrapped, so when WebView2 is absent the exception propagates and the packaged app dies instead of falling back to the browser. There is no graceful degradation path.

**Suggested fix:** Wrap window creation/start in `try/except`; on a WebView2-related failure log the reason and fall back to `webbrowser.open(handoff_url(...))` in browser mode. Document WebView2 as a Windows prerequisite and detect its presence at startup so the user gets a clear message rather than a crash.

---

## MW-06 — Case-insensitive file systems (macOS APFS/HFS+, Windows NTFS) are not respected

**Severity:** Medium on macOS and Windows.

**Evidence:** `is_export_name()` (`lunaratlas/atlas_paths.py:45-53`) matches the export stem with a case-sensitive regex `_atlas(_|$)`. On macOS/Windows a file named `IMAGE_ATLAS.TIF` or `Moon_Atlas.tif` is therefore not recognised as an app export: it can be listed as an unsolved photo and re-located, and its own exports collide. `App.inside()` (`atlas_app.py:176-184`) compares `os.path.realpath` dirnames exactly with no `os.path.normcase`, so case-only path variants can mismatch or be confused. Nothing in the codebase normalises case.

**Suggested fix:** Make `is_export_name` case-insensitive (`re.IGNORECASE`) and use `os.path.normcase` for the folder/path comparisons in `inside()` (and anywhere two paths are compared for identity). Test with case-only variants of the same name on macOS and Windows.

---

## MW-07 — Windows long paths (> 260 characters / MAX_PATH) are not handled

**Severity:** Medium on Windows; low on macOS (which allows much longer path components).

**Evidence:** There is no long-path awareness anywhere: no `\\?\` prefix, no manifest `longPathAware`, no path-length validation. Tile cache paths live under `%LOCALAPPDATA%\LunarAtlas\Cache\tiles\<16 hex>\<level>\<col>_<row>.jpg` (`atlas_view.py:55-57, 217-225`) and exports sit next to long-named source images, so a deeply nested work folder or a long image name can exceed the Windows 260-char MAX_PATH and produce `FileNotFoundError`/`OSError` in OpenCV, JSON and `os.replace` operations. macOS permits far longer names, so this is effectively Windows-only.

**Suggested fix:** Enable long-path awareness (app manifest, or `\\?\` prefixes where safe), keep cache/export paths hash-short, and validate/report paths approaching the limit. Test with a deeply nested work folder and long image names on Windows.

---

## MW-08 — The macOS `.app` declares no document types, so Finder cannot open images with LunarAtlas and `--ingest` is unreachable from Finder

**Severity:** Medium on macOS.

**Evidence:** `lunaratlas/packaging/lunaratlas.spec:33-45` sets `info_plist` with `CFBundleDisplayName`, version and high-resolution, but no `CFBundleDocumentTypes` for TIFF/PNG/JPEG. The LunarMosaic in-place handoff exists only as the CLI `--ingest` option (`lunaratlas/lunaratlas.py:834-840`), with no `NSAppleEventHandler`/URL handler wired to it. Double-clicking an image, or Finder's "Open With", never offers LunarAtlas, and LunarMosaic's "open in LunarAtlas" cannot target the installed `.app`.

**Suggested fix:** Add `CFBundleDocumentTypes` (`.tif/.tiff/.png/.jpg`, role `Editor`, uniform type identifiers `public.tiff`, `public.png`, `public.jpeg`) to the `info_plist`, and handle the open-document event by invoking `app --ingest <path>` (or register a URL scheme handler). Test double-click and "Open With" on macOS.

---

## MW-09 — Windows `explorer /select,<path>` is fragile for awkward paths

**Severity:** Low on Windows.

**Evidence:** `reveal()` (`atlas_view.py:660-661`) builds `['explorer', '/select,' + os.path.normpath(path)]` as a single argument. A path containing a comma breaks `explorer`'s `/select` parsing; a path on a network share or a very long path can make Explorer open the wrong location or hang. `explorer /select,` on a folder also selects it in its parent rather than opening it (overlaps MW-04).

**Suggested fix:** Quote/escape the path correctly, strip or reject commas (or fall back to opening the containing folder), and prefer opening the folder itself when the target is a directory. Verify with paths containing commas, spaces and non-ASCII characters on Windows.

---

## Summary

The app already handles several Mac/Windows concerns well: Unicode image I/O via `cv_imread`/`cv_imwrite` (`atlas_paths.py:177-198`), Windows retry on `os.replace` sharing violations (`:160-167`), per-platform file locks (`:84-136`), `SO_EXCLUSIVEADDRUSE` on Windows (`atlas_view.py:746-748`), `CREATE_NO_WINDOW` for the CLI twin (`atlas_view.py:547`), per-platform user folders (`atlas_paths.py:21-32`, `tool_settings.py:21-24`), BOM-tolerant `.env` reading (`tool_settings.py:167`), and device-pixel-ratio handling for Retina/high-DPI (`lunaratlas/viewer/viewer.js:1737-1748`).

The remaining real malfunctions on Mac/Windows are: the invalid `file://` handoff URL on Windows (MW-01), hard-link-dependent import with no GUI work-folder picker (MW-02), silent handoff/locate failures (MW-03), the work-folder link revealing the parent (MW-04), a missing WebView2 runtime crashing the app window (MW-05), case-insensitive file systems not respected (MW-06), unhandled Windows long paths (MW-07), and the macOS `.app` lacking document types so Finder cannot hand images to LunarAtlas (MW-08), plus the fragile Windows `explorer /select,` (MW-09). Each has a suggested fix above; none are covered by end-to-end tests that run on the target platform, so the highest-value next step is to add Mac/Windows end-to-end tests for the handoff URL, hard-link import failure, WebView2 absence and long paths.

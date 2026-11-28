# macOS and Windows findings

Review of the current working tree. Findings are recorded with source evidence and suggested fixes; Windows-native validation is noted where needed.

## MW-01 — Browser handoff produces invalid file URLs on Windows and for special characters

**Severity:** Medium for affected browser-mode installations; Windows behavior needs native verification.  
**Evidence:** `lunaratlas/atlas_view.py:1086-1106` constructs the redirect address with `'file://' + os.path.abspath(p)` instead of converting the path to a URL. A Windows path such as `C:\\Users\\Name\\...\\open.html` becomes `file://C:\\Users\\...`, instead of the standard `file:///C:/Users/...` form. Some browser URL parsers repair this form, so the Windows result depends on the browser and launch mechanism. On either system, `#`, `?`, and `%` in the user's data-folder path are not percent-encoded and can be interpreted as URL delimiters. `run_server` uses this handoff for browser-based viewing and `atlas_app.py` uses it for browser mode and second-instance handoff, so the browser may not reach the app when the path contains those characters. The packaged native-window first launch does not use this path.  
**Suggested fix:** Use `pathlib.Path(p).resolve().as_uri()` (with appropriate UNC-path coverage), and add end-to-end browser handoff tests on Windows and macOS using user-data paths containing spaces and URL-reserved characters.

## MW-02 — Import is unavailable when the work folder does not support hard links

**Severity:** High for affected Windows and macOS installations.  
**Evidence:** `lunaratlas/atlas_app.py:236-256` requires `os.link()` to publish every uploaded photo and deliberately fails if hard links are unsupported, as on exFAT and some network shares. `work_folder()` at lines 44-47 chooses a folder under the user's Pictures directory (or home); either can reside on a redirected or external volume. The error advises choosing a different work folder, but the graphical app has no work-folder picker: the override exists only as `app --folder` in `lunaratlas/lunaratlas.py:834`. Thus ordinary image selection cannot succeed for users in that configuration.  
**Suggested fix:** Provide a safe atomic no-overwrite fallback for filesystems without hard links, or expose a persistent, accessible work-folder choice in the app and offer it directly on this error. Exercise uploads and concurrent same-name imports on exFAT and representative network shares on both platforms.

## MW-03 — A handed-off photo is not located, and the app can silently stay on its previous screen

**Severity:** High for the macOS LunarMosaic handoff and other consumers of `--ingest` on either platform.  
**Evidence:** Both the existing-instance route (`lunaratlas/atlas_app.py:159-168`) and fresh startup (`:581-586`) call `App.open()` directly. `App.open()` (`:296-314`) rejects a photo without an existing positioning sidecar instead of locating it, although a newly built mosaic normally needs locating. Moreover, the already displayed home page checks `/app/status` only once at startup (`lunaratlas/viewer/app.js:384-389`), and the viewer has no handoff notification; focusing an already running window therefore does not show the new job or its error. Even on a fresh start, a job that reaches `ready` or `failed` before that one status check is ignored, and the fresh-start branch does not set `app.path`. The caller is told the handoff succeeded as soon as the background open is scheduled.  
**Suggested fix:** Make handoff a visible state transition in the active window, set the image path consistently, locate unpositioned images through the normal equipment and quality workflow, and handle ready/error states regardless of timing. Add real fresh-start and already-running UI journeys for both positioned and unpositioned mosaics, including a busy app.

## MW-04 — The work-folder link selects the folder instead of opening it

**Severity:** Low.  
**Evidence:** The home page labels its footer link as the location where photos and exports are kept (`lunaratlas/viewer/app.html:265`), and the manual says it opens that folder (`Wiki/Files-and-folders.md:30`). The handler passes the folder to the file-reveal function (`lunaratlas/atlas_app.py:145-148`), which invokes Finder `open -R` or Explorer `/select,` (`lunaratlas/atlas_view.py:640-646`). Those commands reveal/select an item in its parent, so the user must open the selected folder again to see the photos.  
**Suggested fix:** Separate opening a directory from revealing an exported file: use the platform's ordinary directory-open action for the footer, and keep select/reveal for an individual finished export. Verify both actions in Finder and Explorer.

## Review scope and validation

Reviewed the current source tree, including the launcher and local server, image/geometry and rendering modules, viewer and settings pages, platform paths, packaging, installer, CI and relevant tests. The worktree already contained unrelated changes, which were preserved. The review is source-led; it is not a claim that every input or OS configuration was exercised.

On this Mac, using the available LunarMosaic Python environment, the platform suite passed 34 tests (1 skipped), the app suite passed 31 (1 skipped), equipment passed 13, security passed 50, and the functional suites passed 234 (2 skipped). Some tests emitted unclosed-file ResourceWarnings. No Windows machine, actual Windows installer or Edge WebView2 was exercised, and neither the packaged native-window handoff nor exFAT/network-share behavior was independently exercised during this review. Existing mocked tests and source evidence do not replace those checks.

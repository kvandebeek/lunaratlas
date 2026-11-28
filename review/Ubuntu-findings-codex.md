# Ubuntu findings

Review of the application structure and Ubuntu-facing paths: launcher, installation and packaging, browser handoff, file handling, viewer interactions, dependencies, and platform tests. Findings include source-confirmed defects and one sandbox incompatibility inferred from documented behavior; the latter is explicitly marked. Existing working-tree changes were included in the review.

Validation: all 34 platform tests passed on macOS with platform branches mocked; Python compilation passed. A temporary install with a space in XDG_DATA_HOME generated the unquoted Exec line in U-01, and URL parsing reproduced U-02. No Ubuntu desktop or Docker daemon was available, so actual Ubuntu package, desktop launcher and Snap browser behavior were not run. The tests do not establish end-to-end Ubuntu compatibility.

## U-01 — Application menu entry breaks when the data directory contains spaces

**Severity:** Medium. **Evidence:** `packaging/linux/install.sh:6,14` substitutes the installation path directly into the desktop file's `Exec=` value without quoting or escaping. With `XDG_DATA_HOME='/home/ann/My Data'`, it produces `Exec=/home/ann/My Data/lunaratlas/app/LunarAtlas`; desktop launchers interpret the space as an argument separator, so they attempt to execute `/home/ann/My`. Paths containing desktop-entry field codes such as `%` or sed replacement characters can also be misinterpreted.

**Suggested fix:** Generate a properly escaped and quoted desktop-entry Exec argument, including literal percent signs, rather than interpolating through sed; test installation and launching with spaces and special characters in `XDG_DATA_HOME`.

## U-02 — Browser handoff URL is invalid for some Linux home/data directory names

**Severity:** Medium. **Evidence:** `lunaratlas/atlas_view.py:1086-1106` constructs a file URL by concatenating `file://` with an unencoded filesystem path. A data directory containing `#` produces a URL whose suffix is parsed as a fragment, and `%` sequences can be decoded into different path characters. `run_server` at lines 1113–1114 opens this URL; browser-mode startup therefore cannot load the redirect page for such paths. Linux packages use browser mode by default (`packaging/README.md`).

**Suggested fix:** Convert the absolute path with `pathlib.Path(p).as_uri()` (and test names containing `#`, `%`, spaces and non-ASCII characters), keeping the redirect file private.

## U-03 — Opening the work folder opens its parent instead

**Severity:** Low. **Evidence:** `lunaratlas/atlas_app.py:148-150` calls `reveal(self.folder)` for the work-folder action. On Linux `lunaratlas/atlas_view.py:641-648` always calls `xdg-open` on the *parent* of the supplied path, as appropriate for an exported file, so a work folder such as `/home/ann/Pictures/LunarAtlas` opens `/home/ann/Pictures` instead. The endpoint responds `ok` even though the requested folder was not opened.

**Suggested fix:** Separate opening a directory from revealing an exported file, or have `reveal` distinguish directories from files; add a test asserting the exact xdg-open argument for the work-folder action.

## U-04 — Snap-confined browsers can be denied access to the startup handoff

**Severity:** High. **Evidence:** Linux packaged builds use a browser (`packaging/README.md`), and `lunaratlas/atlas_view.py:1086-1106,1113-1114` opens a redirect file inside the default `~/.local/share/lunaratlas` directory. The Snap home interface normally excludes hidden home directories ([Canonical's explanation](https://ubuntu.com/blog/hey-snap-wheres-my-data)); Mozilla documents Firefox Snap denying direct file URL access beneath such directories ([Mozilla bug 1800350](https://bugzilla.mozilla.org/show_bug.cgi?id=1800350)). Consequently, with such a confined default browser and default data directory, the app can open an access-denied page instead of its launcher. This is inferred from the app's code and documented sandbox behavior; it has not been reproduced on a live Ubuntu desktop in this review. The build smoke test uses `--no-open` (`.github/workflows/build-app.yml:55-61`), so does not exercise this handoff.

**Suggested fix:** Design a handoff accessible to confined browsers without disclosing the long-lived token through process arguments or weakening its secrecy; exercise the packaged app with actual Ubuntu Firefox and Chromium snaps, including reopening an existing instance. A loopback one-time handoff with an explicitly reviewed threat model is one possible direction.

# lunaratlas

IAU feature names on your own lunar images, like LROC QuickMap but with your data. It works on full disks, any phase, mosaics and close-ups without a limb. It finds the image's position, orientation, mirroring and libration automatically, refuses images that are too poor to annotate, and exports labelled images at 1:1 or smaller (never upscaled). It needs Python 3.14 with numpy, OpenCV and Pillow, like the mosaic tools, on macOS, Linux or Windows.

| File | What it does |
|---|---|
| `lunaratlas.py` | The CLI: `locate`, `export`, `batch`, `copy-edits`, `data`, `info`, `find`, `view`, `app`. |
| `atlas_geo.py` | Positioning of full disks: limb fit, orientation candidates verified by terrain matching, perspective sphere model with a smooth correction, and sidecar I/O. |
| `atlas_closeup.py` | Close-ups without a limb: optics, the lit LOLA relief reference, and the blind search. |
| `atlas_equipment.py`, `viewer/settings.html`, `viewer/cameras.json` | The equipment and observing site (`equipment.json`), the Settings page and the camera list. |
| `atlas_ephem.py` | Ephemeris (Meeus) from the SharpCap UTC time: libration, subsolar point, Earth–Moon distance. |
| `atlas_quality.py` | The quality gate's measures and verdict; the calibrated limits ship as `quality_thresholds.json` beside it (a `data/quality_thresholds.json` of your own wins). |
| `atlas_names.py` | IAU nomenclature (9087 features) and landing sites. The count is of the current download: USGS updates the list. |
| `atlas_data.py` | The reference data on this computer (`data`, Settings › Data on this computer): sizes and versions, fetching the names again, removing optional data, emptying the cache. |
| `atlas_update.py` | The opt-in update notice (Settings): at most once a day `api.github.com/…/releases/latest`, compared with `version.txt` (written into the app by the packaging spec); `prefs.json` in the data folder. |
| `atlas_fits.py` | FITS input without astropy: the primary HDU, mono or three planes, 8/16/32-bit or float, BSCALE/BZERO, rows top-down (ROWORDER, else bottom-up), DATE-OBS as the capture time; `atlas_paths.cv_imread` hands `.fit/.fits/.fts` to it. |
| `atlas_maria.py` | The maria's real outlines: the LROC global mare map (Nelson et al. 2014), read without a GIS library, matched to the gazetteer, cached as `data/maria/outlines.json`. |
| `atlas_meta.py` | The XMP metadata written into every export. |
| `atlas_knowledge.py`, `knowledge/` | The feature knowledge bundle (official IAU facts, researched articles, mission-image references), one merged record per IAU ID, and the mission-view previews. Only the viewer's server loads it, on the first knowledge request; `knowledge/README.md` is the editors' guide. |
| `atlas_render.py` | Label layout and drawing, lat/lon grid, the viewer's drawings, and the info block. |
| `atlas_view.py`, `viewer/` | `view`: the local browser viewer and editor. |
| `atlas_app.py`, `viewer/app.html` | `app`: the browser launcher (pick a photo, locate, view, export), also what the packaged app runs. |
| `atlas_paths.py` | Data, cache and settings folders per platform, from a checkout or from the packaged app. |
| `data/` | Downloaded once (a fixed product, with its sha256, resumes an interrupted download from `.NAME.resume` with an HTTP Range request; the checksum decides at the end): IAU list, LROC WAC 643 nm albedo, LOLA elevation (16 px/deg, ≈ 33 MB; 64 px/deg, ≈ 530 MB, close-ups only; `lola/`), fonts. In the packaged app: the user's application-data folder; `LUNARATLAS_DATA` overrides it. |
| `experiments/quality/` | Quality survey, labelling page, `calibrate.py`, and `baseline.py` (a regression test, exit 1 on a regression). |
| `tests/viewer_selftest.js` | Editor self-test (open `/selftest` on a running viewer; `?group=NAME` runs one journey). |
| `tests/` | The test suite, stdlib `unittest` and nothing else: `python3 -m unittest discover -s lunaratlas/tests -t lunaratlas/tests`. On GitHub, `quick.yml` runs on every push and pull request (Ubuntu, no Moon maps: `_LUNARATLAS_NO_DOWNLOAD=1` makes every download refuse and the tests that need the maps skip, plus syntax and `.env.example` checks); `test.yml` (three systems, the maps, headless Chrome) runs on Mondays and `browsers.yml` on Wednesdays, and both by hand. |

## Typical use

```sh
A=../lunaratlas/lunaratlas.py   # path to lunaratlas.py in your checkout
python3 $A locate mosaic_finished.tif          # quality gate, then position (10–20 s; close-ups 30–100 s)
python3 $A info mosaic_finished.tif
python3 $A view mosaic_finished.tif            # browser viewer and editor
python3 $A export mosaic_finished.tif --max-size 2400 -o overview.jpg
python3 $A export mosaic_finished.tif --around Copernicus --size 3600x2400
python3 $A export mosaic_finished.tif --north-up -o north_up.tif        # north up, east right, never mirrored
python3 $A export mosaic_finished.tif --around Copernicus --fit         # the view sized from the crater's own diameter
python3 $A find mosaic_finished.tif "Rupes Recta" Tycho --csv           # several names, as data (or --json)
python3 $A batch ~/Pictures/session --max-size 2400                     # every photo of a folder, then a table
python3 $A app                                 # no terminal needed after this: pick photos in the browser
```

## Quality gate

Before locating, the image is measured:
- saturation (the largest clipped area);
- the limb's edge width;
- dark and bright rings at the limb (over-sharpening);
- grain in flat maria;
- JPEG blocking on the Moon;
- posterisation;
- colour boost (chroma);
- red/blue fringes at the limb relative to its width.

The limits were calibrated on 80 labelled images (`calibrate.py`) and ship with the code as `lunaratlas/quality_thresholds.json` (bundled by the packaging spec); `calibrate.py --write` puts a new calibration in `data/`, which is read first, and only when neither file can be read do the lenient `PROVISIONAL` limits apply. They refuse every rejected image that can be located (6 of 9) and none of the 71 accepted ones. A refused image is not annotated. Use `--force` on `locate`, `export` or `view` to override. `find` always works. `info` shows the verdict, which is also stored in the sidecar.

## Close-ups without a limb

The equipment (telescopes, barlows, cameras with their binnings) and the observing site live in `equipment.json` in the user's data folder (`LUNARATLAS_EQUIPMENT` names another file). The app writes it: the short form at the first close-up, and the Settings page. The CLI reads it too. Nothing is assumed when it is missing: no equipment means every scale is searched, and no site means a geocentric ephemeris (the parallax moves the libration by at most 1°). The old `.env` keys (`LUNARATLAS_TELESCOPE`, `_FOCAL_MM`, `_EXTENDERS`, `_CAMERAS`, `_BINNINGS`, `_OBSERVER_*`) are no longer read, and a warning says where they went.

A close-up needs its capture time, taken from the SharpCap name `YYYY-MM-DD-HHMM_T-…` in UTC. A file whose camera wrote EXIF can take it with `--time-from-exif` (`exif_time`: DateTimeOriginal with OffsetTimeOriginal; without an offset tag `--exif-tz UTC|±HH:MM` is required, never guessed; also on `batch`). A file that has been renamed can be given its time with `--time YYYY-MM-DDTHH:MM` (UTC) on `locate` (or on `export`, `view` and `find`, which locate a photo that has no positioning yet): the time is kept in the sidecar and used by every later step, the name's own time still comes first. For a mosaic, the middle of its panels' times from `mosaic_layout.json` is used. From the time, the ephemeris gives the lighting and the libration. The scale comes from the setup it was taken with: `--setup ID` (an id from the equipment, as `t1/b1/c1/1`: telescope, barlow or `native`, camera, binning), else the folder's `lunaratlas_optics.json`. A known setup is searched at ±15 %, because a barlow's real factor depends on its distance to the camera. With neither, or `--any-scale`, every scale is searched: each of the user's setups plus 0.1–2″/px, merged where they are within 5 % of each other and filled in where they are more than 10 % apart, because a place whose scale is 10 % off is lost. The setup that fits is then recognised and saved for the folder. When a frame is not found at the given scale (for example one taken binned, or with another barlow, on the same night), every scale is tried before it is refused, and the folder's file is left as it is. `--ask-equipment` (what the app passes) stops a close-up with no equipment at all, so the page can ask what took it instead of searching blind.

The search works in four steps:
1. The image is reduced to 4.8 km/px and turned in 4° steps, mirrored and not.
2. Each view is correlated against LOLA relief of the whole Earth-facing hemisphere, lit by the real Sun and multiplied by the albedo, at the same coarse scale (a quarter of the pixels). The best distinct places of each scale are kept (30 in all, at least 3 per scale): ranked across scales, a small view's chance peak would push out the true place at a slightly wrong scale.
3. Each of those is searched again at 2.4 km/px, in a window around where it was found, at every 1° within ±4° of its angle. The correlation is sharp in angle, so this also finds the angle better than the 4° steps of a full search at 2.4 km/px (still available as `blind_search_full`).
4. The best places of each scale are verified by terrain matching, each scale's best first. A fit counts only with at least 15 matches and at most 6 px rms: a wrong place can gather 15 matches that agree with each other at 20 px or more. The winner is fitted with the libration held.

Compared with the full search on synthetic close-ups, it finds the same place and is 2–3 times faster overall (28 s to 15 s with known optics, 97 s to 38 s with the 12 unbinned setups). With binning and the filled-in scales, a folder's first real close-up takes about 1.5–2 minutes; its later ones search 3 scales.

Measured on 5 of the user's close-ups and one close-up mosaic: all found correctly, in 20–100 s (before the coarse-to-fine search; see below for the speed-up).

## Settings

Per-machine settings live in `.env` in the repository root (the packaged app: in its data folder, see the Wiki's Files and folders), which is not committed; `.env.example` lists every key with its default. The same file serves lunaratlas, lunar_finish and mosaic_builder.
- **lunaratlas:** export defaults (font, detail level, label size, night side, JPEG quality) and the viewer port. The equipment and the observing site are not here: see "Close-ups without a limb".

Command-line options override `.env`; environment variables of the same name override the file; `--help` on export, batch, view and app shows the value in effect. All 55 settings are declared once in `tool_settings.py`, with their type, default and range. A `.env` saved by Windows as UTF-8 with a byte-order mark is read correctly. `.env.example` is generated from there (`python3 tool_settings.py --example`), so its documented ranges are the enforced ones. `python3 tool_settings.py --check` shows the value in effect for every setting and reports out-of-range values and unknown keys, which fall back to the default. On/off settings have both forms on the command line, for example `--rims` / `--no-rims`.

## Export

```sh
--format tiff|png|jpg|svg    --scale S | --max-size N    --region x,y,w,h | --around NAME --size WxH
--min-size PX (24)       --font FAMILY               --font-scale F    --night hide|dim|show
--layers area,crater,lettered,relief,landing|none    --no-rims  --no-lettered  --no-landing
--no-grid  --no-drawings  --no-info                  --quality Q (JPEG)  --force
--no-knowledge-cards     --card-panel auto|below|beside
--overlay  (markings only, 16-bit BGRA PNG/TIFF)
--north-up               --around NAME --fit         --time YYYY-MM-DDTHH:MM (UTC, if it must be located)
--overwrite  (with -o: replace a file that is already there; the default name is always replaced)
```

`--north-up` turns the picture (and the drawings and moved names with it) so lunar north is up and east is right, never mirrored. Turning by other than a right angle makes the canvas larger; its corners are black. It works on the whole picture or with `--around`; `--region` counts pixels of the picture as it was taken and is refused with it. The viewer's export dialog has the same choice.

`--format svg` writes the markings as vector graphics instead (`atlas_render.svg_overlay`, from the same label and line lists: text keeps its width with `textLength`, the soft shadow is an SVG filter). `--overlay` writes only the markings, transparent elsewhere: they are drawn once over black and once over white, and `overlay_rgba` recovers each pixel's alpha and colour from the difference, so the overlay is exactly what the export draws (laid over the photo it gives the export, to rounding). The viewer's dialog has the same choice.

`--fit` with `--around` sizes the view from the feature's diameter in the gazetteer (2.2 times it, at least 600 px); `--size` then gives only the shape. A feature without a diameter (a landing site) uses `--size` as it is.

Files are written through a temporary file: an export that is stopped never leaves a half-written picture. Each export carries an XMP packet (`atlas_meta.py`: APP1 in a JPEG, iTXt in a PNG, tag 700 plus ImageDescription in a classic TIFF): capture time, title, description, the placed names as `dc:subject` keywords (largest first, at most 400), and `lunaratlas:` fields for the centre's lat/lon, km per output px, north angle and mirroring. A BigTIFF is written without it.

### Several photos: `batch`

```sh
python3 lunaratlas.py batch FOLDER [-r] [--skip-existing] [--locate-only] [export options except -o and --time]
```

Locates (when needed) and exports every TIFF, PNG, JPEG and FITS in the folder in name order (`-r`: the sub-folders too), skipping hidden files and earlier exports (`IMAGE_atlas….ext`). One photo that cannot be done (damaged, refused by the quality gate, no limb and no time) is reported and the rest carry on; a table at the end lists each photo's result, and the exit status is 1 if any failed. `--skip-existing` leaves alone photos whose export is still current: `OUTPUT.export.json` beside each export records a fingerprint of the photo, its sidecar (edits included) and the effective options, and the export file's own signature; with `--locate-only`, photos already positioned. Each photo uses its own viewer edits.

`batch --edits-from PHOTO` gives every photo that photo's edits in place of its own before it is exported (written only when they differ, so `--skip-existing` still skips a current export).

### One photo's edits on others: `copy-edits`

`copy-edits SOURCE PHOTO… [--what names,drawings,style] [--replace]` carries the source's edits through the Moon (`carry_edits`): every drawing point goes source px → lat/lon → destination px, a circle's radius by the local scale, an ellipse or rectangle that the destination shows turned or mirrored becomes a closed outline; a moved name's offset goes through the local 2×2 map. Drawings off the destination's disk are left out and counted. Knowledge cards are never carried, and each destination keeps its own, also with `--replace` and `batch --edits-from`; a destination whose edits are from a newer LunarAtlas is refused (see Saving).

### Finding features: `find`

`find IMAGE NAME [NAME …]` answers for each name: the exact name first, else names that start with what you typed (the others that fit are listed: `Copernicus` also lists `Copernicus A`, `B`, …), and a misspelt name gets suggestions. `--json` or `--csv` print the answers as data (progress messages go to stderr then); the exit status is 1 if any name was not found. `find IMAGE --all [--layers LIST]` lists every feature whose centre is in the picture instead (maria first, then by size), with a `layer` column in place of `asked`.

### The sky at the capture time

With a capture time (name or `--time`), `info` prints the phase (`first quarter, 51 % of the disk lit`), the phase angle, where the Sun is overhead, the colongitude and the Earth–Moon distance. The export's info block and the viewer's top bar show the phase too (the viewer's tooltip has the Sun and colongitude). They use the observing site of your settings for the parallax.

Exports include:
- the names, in the default colour or the layer's or name's own, with maria in larger spaced capitals, IBM Plex Sans and a soft shadow; a crater's name goes below, above, right or left of its rim, else on a diagonal or a line further out (`atlas_render.layout` and `viewer.js layout()` try the same places), and the log says how many names large enough for this output found no free place;
- crater outlines;
- the lat/lon grid, labelled along the equator and the central meridian;
- the drawings and measurements made in the viewer;
- names hidden, moved or restyled in the viewer;
- an info block with an optional title (`--title`, else `edits.title` from the export dialog), the capture time, the optics, a scale bar and N/E arrows;
- the fact cards (`edits.knowledge_cards`; `--no-knowledge-cards` to leave them out; never in SVG or `--overlay`): every card through `atlas_render.draw_card`. On photo cards follow the crop and scale, are turned north up about their centres and kept upright (`transform_edits(card_size=…)`), are left out with a log line when not wholly inside the view, and are moved clear of the info block where there is room (`clear_of_info`: up or to the right, whichever is nearer; a note says so, or that there was no room); their area is kept free of names; Next to photo cards in a panel laid out by `atlas_render.plan_panel` (`--card-panel`), whose `--max-size` limit covers the whole output. `plan_cards` does the planning, and `export_plan` runs it without the pixels for the viewer's `POST /export/plan`, so the dialog's Output line is the exporter's own: it also answers where each On photo card is drawn (`placed`, output px), which cards are left out, and `notes` (a card that was moved, a pointer whose end is outside the view), which the dialog shows before the export. `write_sources` writes `OUT_sources.json` (OUT with its extension, so each format keeps its own) (the drawn cards with full source URLs, each source's ID in the knowledge bundle and the date the article was reviewed, and the ones left out) before the manifest, which records its SHA-256; `export_is_current` treats a missing or changed one as stale. The XMP lists the cards (`lunaratlas:factCards`). An output over `MAX_OUTPUT_PIXELS` is refused before it is allocated, and `export_plan` refuses it too. The card options count in the export fingerprint only when the photo has cards the format can draw.

On close-ups, night-side names are hidden by the Sun's elevation at the capture time.

## Viewer (`view`)

A local server on 127.0.0.1 opens the page in the browser.
- **Opening again is quick:** the tile pyramid (checked tile by tile, and built again if some are missing) and the night side of every name are kept in the cache folder, so the photo is not decoded again, which matters for 200 MP mosaics.
- **Tiles** are cached in `~/Library/Caches/LunarAtlas` (Windows `%LOCALAPPDATA%\LunarAtlas\Cache`, Linux
  `~/.cache/lunaratlas`) and rebuilt when the image changes.
- **Only this machine, and only its own page:** requests with a foreign `Host` (DNS rebinding), another site's `Origin` or `Sec-Fetch-Site` (a script or image include, a frame), or without this run's token are refused; only GET and POST are answered. The token is made at every start; the address the browser is sent to carries it once and it is then kept in an HttpOnly, SameSite=Strict cookie (`lunaratlas.py view --no-open` prints that address, `--open` sends the browser to it and prints none). `LUNARATLAS_TOKEN` sets a token instead (for scripts and tests). Pages get a strict Content-Security-Policy (no inline script, no framing), the page data is JSON that the page fetches (`/data.json`; it does not name your account), and request bodies, uploads and drawings have size limits.
- **Names** appear by zoom level: craters from 24 px across, one label colour. Outlines show for the selected feature only (a crater's rim, a mare's real outline from `atlas_maria`); a switch shows them all, and exports draw them with `--rims`.
- **Search and info:** search, an info card, and a lat/lon grid (G).
- **Keyboard:** N/⇧N step through the placed names (card open), ]/[ through the drawings (editor open), Enter with a drawing tool places one at the view's centre, ? lists every key; `#srstatus` (a polite live region) says what was selected; the canvas is focusable with a description.
- **How it was positioned:** a status-bar chip from data.json `quality` (matches and rms, or `manual` with its landmarks), explained on a click.
- **Measuring:** km along the great circle. A measurement's editor draws its elevation profile (`GET /profile?a=LAT,LON&b=LAT,LON` → `atlas_closeup.elevation_profile`, the finest LOLA LDEM on disk, memory-mapped, never downloaded there). Circles, ellipses, rectangles and outlines say their size on the Moon (`atlas_render.shape_size`, `viewer.js sizeText`: diameter, width × height, length, and the area of a closed shape, from the drawing as drawn); `showSize` draws it in the viewer and the export. An open outline (Closed unticked) is a path. A measurement marked `shadow` gives the height that casts it (`atlas_render.shadow_height`: h = L tan e − L²/2R, e the Sun's elevation at the end nearer the Sun, from the capture time; the page gets the subsolar point as `sun`).
- **Your own drawings:** circles, ellipses, rectangles, outlines, arrows, text and pins (`P`: a ring and a dot, label above).
- **Several names and drawings at once:** hold Alt (⌥ on a Mac) and click names or drawings to add them to a selection or take them out
  again, or Alt-drag a box around an area. Delete hides the names and deletes the drawings in one undo step; Esc clears. Picked drawings
  move together (drag, arrow keys) and can be recoloured or duplicated (⌘D) from the bar.
- **Fill and opacity:** closed drawings can be filled (their colour at `FILL_ALPHA` = 25 %), any drawing made fainter (`opacity`, 10–100 %); the export draws both.
- **Copies:** Duplicate in a drawing's editor (⌘D) puts a copy beside it; ⌘C and ⌘V paste one at the pointer.
- **Nudging:** the arrow keys move the open drawing by a screen pixel (Shift: ten), in one undo step with the rest of the edit.
- **Hidden names:** the Layers panel counts them; its list shows one or all of them again, or flies to one (its card then offers Show label).
- **Editing:** drag drawings and their square handles; drag a name to move it, and recolour, resize or retext it in its card (`edits.labels[NAME].text`, one line, at most 120 characters); undo and redo with ⌘Z and ⇧⌘Z.
- **Colours:** every colour row (a name's card, a layer, a drawing) ends with the system colour picker (`<input type="color">`); colours already used in the photo are offered as swatches. Only `#rrggbb` is saved: `atlas_render.clean_hex` drops anything else from a shared sidecar.
- **Fonts:** IBM Plex Sans, Source Sans 3 and Roboto, bundled with the app (lunaratlas/fonts, SIL Open Font License): nothing is downloaded. `--font` still accepts any Google Fonts family, downloaded once.
- **Saving:** edits are stored in `IMAGE.atlas.json` under `edits`, a moment after each change. Saves go one after the other, are numbered (a late one never replaces a newer one), and are sent again when the page is left, reloaded or closed, or "Other image" is used. Export first saves; if the drawings cannot be saved it does not start and says why. The record is `lunaratlas.edits/2` (`EDITS_SCHEMA`); `write_edits` refuses, with a message, to save over edits whose schema number is newer, since its own `clean_edits` would drop what it does not know, and the page then stops saving and says so. Older records load as they are.
- **Mission-view previews:** a curated image shows a preview in the knowledge panel only when its record carries a reviewed `rights` object with `display: allowed` (knowledge/README.md, "Image rights"). The page asks `GET /knowledge/preview/<image ID>?sid=…`; the server looks the address up in the bundle (never one from the request), fetches it over https from the hosts and folders of `atlas_knowledge.PREVIEW_PATHS` only (a redirect: those hosts, at most three; the host check is `atlas_geo.https_check`, as for every download, and `_LUNARATLAS_NO_DOWNLOAD` refuses it too), refuses more than 8 MB, 15 s or 40 megapixels, re-encodes a JPEG of at most 640 px and keeps it in the cache folder (`knowledge-previews`, 64 MB, least recently used first), which also serves it offline. A source that fails is not asked again for ten minutes, the entry says the preview is unavailable, and the failure (or a cache that cannot be written) is in the log. LROC location matches have no previews. The Content Security Policy is unchanged: the page loads no remote image.
- **Fact cards:** "Add to photo" on an official fact or a researched claim in the knowledge panel makes a card in `edits.knowledge_cards` with a frozen copy of its text and sources, each source with its ID in the bundle, and for a claim the date its article was reviewed (`atlas_render.clean_card` bounds and checks it; the export never loads the knowledge bundle). The card's editor cites each source as the export prints it (`citeParts`, a port of `card_cite`). On photo: anchored by its top-left corner in image px, width and text size in output px at font scale 1, an optional pointer; drag it, its corner, or its pointer's end. Next to photo: ordered by `edits.knowledge_layout.next_order`. `GET /knowledge/refs` tells the page whether each card's claim ID or official value is still current; a card that is not keeps its text and is marked "no longer current". The viewer checks a card against `clean_card`'s rules before making it (one link rule, `URL_FORBIDDEN`, for the bundle's links and the cards'); a card the server still does not keep is taken off the page with a message. With edits from a newer LunarAtlas the page saves and exports nothing, and says why.
- **Export preview:** drawn by the viewer's own code at the export's scale, with the info block (`infoLayout`/`drawInfo`, a port of `info_block` fed by data.json `info`) and, with North up, the flat preview turned by `north_up_matrix`'s port onto the larger canvas. The On photo fact cards are drawn last, at the places `POST /export/plan` answered (`KC.previewPlace`; until it answers, at their own places, which a turned preview cannot show).
- **Export:** the Export button runs the real export, with progress and a button that shows the result in
  the desktop file manager (Finder, Explorer, or whatever `xdg-open` picks).

## Launcher (`app`)

`lunaratlas.py app` opens a page where a photo is dropped or chosen, and the rest runs without a terminal:
locate (with its log on the page), then the viewer on the same server, with its Export button. A page link, "Other
image", goes back.
- **Work folder:** a browser gives the page a file's contents, not its path, so the photo is copied into
  `~/Pictures/LunarAtlas` (or `~/LunarAtlas`; `--folder` to change). Its sidecar and exports land next to the copy.
  `--ingest IMAGE` (LunarMosaic's handoff) is the exception: that image is opened in place, and its sidecar and exports stay beside it.
  The same photo again (the same bytes, not just the same name and size) is recognised and opens at once; a different photo of the same name gets a copy of its own (`NAME (2).tif`) and the earlier one is left alone. Earlier photos are listed on the page.
- **Capture time:** when the name has no SharpCap/WinJUPOS time, the page asks for it (local time; optional for full
  disks, needed for close-ups) and puts it in front of the copy's name, so every later step finds it.
- **Refused photos:** a quality-gate refusal shows its reasons and an "Annotate anyway" button (`--force`).
- **Place it by hand** (`/align`, `viewer/align.js`): when a photo is not found, the page offers to place it from landmarks: clicks on a picture of at most `ALIGN_SIDE` px, names from the gazetteer, `POST /app/align` fits (`lunaratlas.align_photo`) and returns the residuals and the big craters and maria where the fit puts them; with `save` (refused beyond 1 % of the radius unless `force`) it is kept as positioned by hand and opened.
- **Equipment:** the first close-up with no equipment known stops and asks what took it: telescope (name, focal
  length), barlow and camera (searched by model or sensor in `viewer/cameras.json`, or a name and pixel size). Full
  disks never ask. Later photos get a "Taken with" choice, set to the last setup; "Not sure" searches every scale.
  When a close-up is not found, the page offers "Try every scale" and "It was another setup…". Settings (`/settings`)
  edits the telescopes, barlows, cameras, the observing site ("Use my location" rounds to 0.1°; it is never sent
  anywhere or written into an export) and which setups are in use.
- **Window or browser:** with [pywebview](https://pywebview.flowrl.com) installed the page gets an app window of its
  own (WebKit on macOS, Edge WebView2 on Windows) and closing it stops the launcher, including a locate or export
  that is still running. Without it (or with `--no-window`) the browser is used; `--idle-exit SECONDS` then stops the
  launcher that long after its last page was closed (the pages ping it every 20 s).
- **Several photos:** dropping or choosing more than one makes a queue: each is uploaded as above (with its EXIF time when the name has none), then `POST /app/batch` runs `lunaratlas.py batch PHOTO… --results FILE` (the CLI's own engine); `GET /app/batch` reads that JSON progress file, `POST /app/batch/cancel` stops it. A single locate or open waits while a queue runs.
- **One at a time:** a second start brings the running window forward (or opens a browser page on it). It finds the first one through a file only you can read (`running.json` in the data folder) and checks, with a proof that needs the token, that what answers on the port is that launcher.
  "Quit LunarAtlas" on the page stops it.

The packaged app (see [`packaging/`](../packaging/README.md)) is this launcher with Python and the libraries built in.

## Positioning by hand (`align`)

`align IMAGE NAME@X,Y …` (and the app's Place it by hand) fits `atlas_geo.fit_landmarks`: the landmarks' lat/lon are projected from the sub-observer point (the capture time's, else a 1° then 0.1° search within ±8° from four landmarks; with three, (0, 0)) and matched to their image px by a similarity, with and without a mirror (complex least squares). It prints each landmark's residual; `--save` keeps it only within 1 % of the radius (`--force`), with `quality.manual`, the landmarks and the rms in the sidecar and a gate line that says "positioned by hand".

## How positioning works (full disks)

1. **Limb:** a RANSAC circle through the sharp sunlit edge.
2. **Orientation:** a brute-force score over every angle, both mirror states and the libration. The best 10 peaks are refined and each is verified by real terrain matching. On crescents the highest score is often wrong.
3. **Terrain matching:** 200–1000 patches are matched coarse to fine (disk 1024 → 2048 → 4096 px). The grid gets denser when little sunlit terrain is available. The reference is LOLA relief lit by the Sun, times the albedo. The Sun comes from the capture time or, without one, from the terminator, which covers the polar regions and terminator shadows. A weak finer stage never replaces a good coarser one.
4. **Model:** a perspective sphere (Earth–Moon distance 221 lunar radii), an affine map, and a smooth polynomial correction whose degree is chosen by cross-validation.

Measured on 2026-09-28, with the lit-relief reference, using `experiments/quality/baseline.py`:

| Image | Matches | RMS |
|---|---|---|
| 25 Sep mosaic | 620 | 1.55 px |
| 5 Aug | 390 | 0.42 px |
| 23 Sep | 353 | 0.58 px |
| 22 Sep | 464 | 0.62 px |

## Limits

- Close-ups need a capture time, from the name or from `--time`.
- Very thin crescents downloaded without a timestamp often cannot be located: 28 of 78 of that test set locate. The rest are close-ups without a time and thin crescents.
- The correction field is fitted on the sunlit side and extrapolates onto the night side (up to about 4 px); night-side names are hidden by default.

Data: USGS Gazetteer of Planetary Nomenclature (IAU); LROC WAC empirically normalized 643 nm mosaic (NASA/GSFC/Arizona State University); LOLA gridded elevation LDEM 16 and 64 px/deg (NASA/GSFC). Landing-site positions are approximate.

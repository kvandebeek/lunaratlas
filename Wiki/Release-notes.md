# Release notes

## 1.2.1 — Copernicus

[Download 1.2.1](https://github.com/kvandebeek/lunaratlas/releases/tag/v1.2.1-Copernicus) · [Compare with 1.0.1 – Langrenus](https://github.com/kvandebeek/lunaratlas/compare/v1.0.1-Langrenus...v1.2.1-Copernicus)

Try selecting **Copernicus** on one of your own Moon photos. Press **K**, pick a fact about the crater and choose **Add to photo**. You can put it next to the crater or outside the image, and keep the sources with your export.

These changes include everything since **1.0.1 – Langrenus**, the previous public release.

[Browse the six screenshots](Screenshots)

![Explore Copernicus and its sources](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/1.2.1-01-explore.jpg)

### Exploring the Moon

- Select a feature and press **K** to see its official name, type, coordinates, size, naming history and source. The built-in catalogue covers **9,087 IAU features**.
- Read **33 feature articles** covering geology, history and curiosities. Follow 181 curated mission image references and over 9,000 LROC observation records. The viewer distinguishes images chosen for the feature from observations matched by location.

### Fact cards and citations

- Choose **Add to photo** to put a fact or a passage from an article directly on the image, or in a panel below or beside it. Add up to 40 cards per photo.
- Move and resize cards, aim a pointer at a feature, change text size, switch between light and dark styles, and reorder the panel. Saved cards retain their wording and references. The viewer flags entries that have changed.
- JPEG, PNG and TIFF exports can include the cards. A companion `_sources.json` file carries the full references. The preview warns when a crop would omit a card or the information block would displace one.

### Importing and positioning photos

- Open monochrome and three-plane colour **FITS** images alongside TIFF, PNG and JPEG. LunarAtlas reads FITS observation times and can use a camera’s EXIF time with a specified time zone.
- Improved matching for long-focus limb images and small crops, including work at 3,000–4,000 mm focal lengths. The status bar shows the positioning method and fit error.
- If automatic matching fails, choose **Place it by hand**. Identify at least three landmarks, inspect their individual errors and check the predicted crater positions before accepting the fit. Without a capture time, give four or more well-spaced landmarks to let Atlas estimate the tilt.
- The packaged app now includes the calibrated image-quality thresholds. It also checks image dimensions, memory and disk space before demanding operations.

### Labels, drawing and navigation

- Set a custom colour for a name, a layer or a drawing. Reuse recent colours, change label text or add a crater’s diameter. Restore hidden names individually or all at once.
- Enlarged labels stay visible in the viewer and exports. Neighbouring names make room. Lunar seas, lakes and marshes now follow mapped outlines.
- Drop a pin with **P**, fill shapes, adjust opacity, duplicate, copy, paste and nudge drawings. Select several to move, recolour, copy or delete together.
- Navigate names and drawings by keyboard, draw without a mouse and hear selections with a screen reader. Press **?** for shortcuts.

### Measurements and terrain

- See a drawing’s diameter, dimensions or area on the Moon. Trace a path to measure its total length.
- Open an **elevation profile** along a measurement using NASA’s LOLA terrain data.
- Measure a shadow and use the capture time and local Sun angle to estimate the height of a peak or crater rim.

### Export and image editing

- Add a title and preview the information block, north-up rotation, crops, card layout and final pixel dimensions. Half-size exports now respect the selected scale.
- Export just the markings as a **transparent 16-bit PNG or TIFF**, or as **SVG** for a vector editor. Fact cards are available on the regular image exports only.
- Exported photos carry metadata such as capture time, title and feature names as keywords. Large JPEG citation sets keep their full references in the companion file.
- Large TIFF exports use less memory. For mosaics, use classic TIFF up to **400 megapixels** and **32,766 pixels per side**. Export a crop or a reduced copy of larger files. BigTIFF is unsupported.

### Batch processing and automation

- Drop several photos into one queue, follow each file’s progress and stop even while files are copying. Batch processing checks uncertain camera times and detects changed inputs, settings and outputs.
- Transfer label choices, drawing positions and styles between registered images with `copy-edits` or `batch --edits-from`. Drawings follow lunar coordinates across different framing and rotation. Each photo keeps its own fact cards.
- Command-line additions include `align`, `find --all`, `--time-from-exif`, `--version`, `--ingest` and `receive`. The export dialog and command help reflect configured defaults.

### LunarMosaic integration

- Compatible LunarMosaic builds can send a finished 16-bit TIFF with capture time and image scale when available. Atlas checks that the details match the image, positions it independently and keeps the file in Recent photos.
- The receiver can start Atlas or use an open window. It reports when a photo is ready, needs input or cannot be opened. Pending edits are checked before switching images.
- LunarMosaic is a separate app. With an older build, export a TIFF and open it directly in LunarAtlas.

### Saving, recovery and settings

- Added protection against failed edit loads, conflicting saves, replaced photos, damaged records and newer edit formats. Photos with the same base name get separate outputs. Modified exports are protected from accidental replacement.
- Interrupted map downloads resume. A failed catalogue refresh preserves the working copy. Settings shows data versions, storage use and folder locations, with controls to refresh the names or free space.
- More reliable equipment settings, capture times, tile caching, cancellation and recovery after failed jobs. Update notifications are optional and off by default.

### macOS, Windows and Linux

- Improved handling of work folders on exFAT drives and network shares, and clearer options when the desktop window or browser cannot open.
- Windows can fall back to a browser when WebView2 is unavailable. Showing an export in Explorer now works with commas in the folder name.
- Linux installation and upgrades handle paths with spaces more reliably. Snap browsers can open the launcher, and Shift-drag works on KDE when Alt-drag moves a window.
- Expanded automated tests cover editing, exports, image switching, the knowledge catalogue and the receiver in the packaged apps.

**Before updating multiple computers** — Edit photos with fact cards in LunarAtlas 1.2.1 or later. Saving those photos in older versions can remove the cards.

---

## 1.1.1 — Petavius

One addition, for programs that work with LunarAtlas:

**The app tells its version** (`--version`). `lunaratlas.py --version`, or the installed app's own
executable with `--version`, prints `LunarAtlas 1.1.1` and stops, opening nothing. LunarMosaic uses it to
check that the installed app can take a photo handed over with `--ingest` (1.1.0 and later) before it
sends one; an older app used to fail without a word. Nothing else changes.

## 1.1.0 — Petavius

What is new since 1.0.2:

### Annotating

- **A colour of your own** for a name, a whole layer or a drawing, from your system's colour picker. Colours
  you have used come back as swatches (follows [#4](https://github.com/kvandebeek/lunaratlas/issues/4)).
- **Hidden names come back in one click**: the Layers panel counts them and lists them, with Show and Show all.
- **A name can say something else**: type its label text, or add its diameter in one click.
- **Drawings**: duplicate, copy and paste; move with the arrow keys; pick several with ⌥ and move, recolour,
  copy or delete them together; fill a shape and make any drawing fainter; a new **pin** tool (`P`).
- **Measuring**: drawings say their size on the Moon (diameter, width × height, length, area); an open outline
  is a path; a measured **shadow gives the height** that casts it; a measurement shows its **elevation profile**.
- **Maria, lakes and marshes have their real outlines**, from the LROC mare map.
- **Everything with the keyboard**: step through names (`N`) and drawings (`]`), draw without a pointer, and
  press `?` for every key. A screen reader hears what was selected.

### Exporting

- A **title** in the info block, kept with the photo.
- **Only the markings, on transparency** (16-bit PNG or TIFF), or as an **SVG**, to lay over the photo in an
  editor.
- Exports carry their own **metadata**: capture time, title, and the names in the picture as keywords.
- The **preview** shows the info block, and the turn of North up.
- The export dialog starts from your `.env` settings
  ([#4](https://github.com/kvandebeek/lunaratlas/issues/4)), and a whole layer can have its own colour (new
  setting `LUNARATLAS_COLOURS`).
- **1:2 is half size** even when `.env` sets a smaller `LUNARATLAS_MAX_SIZE`, and the **Output** line allows
  for a feature view cut off at the picture's edge and for the turned canvas of North up.

### Photos that are hard to place

- **Place it by hand**: when a photo is not found, click three or more features you recognise and name them;
  LunarAtlas fits the Moon to them, shows each one's error and the big craters where it puts them, and keeps it
  only when you say so — marked as placed by hand. On the command line: `align`.
- The status bar says **how a photo was positioned** and how closely.
- **Long-focus close-ups**: limb panels and small crops at 3000–4000 mm now locate.
- **FITS** photos open like any other.

### Several photos

- **Drop several photos on the app**: they are named and exported one after the other, with a row each.
- `copy-edits` and `batch --edits-from` put one photo's edits on others, through the Moon.
- `find --all` lists every feature in a picture; `--time-from-exif` takes a capture time from the camera,
  with an explicit timezone.
- `--ingest` opens a photo handed over by LunarMosaic, in place. A photo that is not positioned yet is
  located first, and a page that is already open follows the handed-over photo.

### Platforms

- **Work folders on exFAT drives and network shares** take uploads. They used to be refused, because
  those drives have no hard links; two uploads of the same name still never overwrite each other.
- **Linux installer:** running `install.sh` again from the installed folder no longer deletes the app,
  an update keeps the old version until the new one is fully copied, and the menu entry works when the
  install path has spaces or other unusual characters.
- **Linux: Ubuntu's Snap browsers** (Firefox, Chromium) can open the app. The small start page they
  are sent to, `Open LunarAtlas.html`, is now in the work folder, which they may read, instead of
  `~/.local/share`, which they may not.
- **No browser, no window:** if no browser can be started, the app says which page to open by hand.
  On Windows without the Edge WebView2 runtime the app opens in the browser instead of not starting.
- **The work-folder link opens that folder**, rather than showing it inside its parent. Settings now
  lists the photo, data and cache folders, each with an **Open** button.
- **Windows:** "show in Explorer" after an export works when the folder name has a comma in it.
- **Box selection with Shift-drag** as well as ⌥/Alt-drag, for KDE desktops where Alt with the mouse
  moves windows.
- Running from a checkout on a Python older than 3.14 now says so, instead of failing with a
  confusing error.

### Under the hood

- The **calibrated quality limits ship with the app**; a fresh install used lenient provisional ones.
- An interrupted download of the Moon maps **continues where it stopped**.
- **Settings › Data on this computer**: sizes and versions, fetch the names again, free space.
- An **update notice**, off unless you ask for it.
- Linux: programs LunarAtlas starts (the browser, the file manager) get your own library path, not the
  app's ([#3](https://github.com/kvandebeek/lunaratlas/issues/3)).
- Every push gets a quick automatic check; the whole suite runs on three systems every week.
- `--help` shows the value in effect for each option, `.env` included.
- No more "unknown setting" warning for `LUNARATLAS_PATH`.

---

## 1.0.2 — Langrenus

A bug fix.

**A name made Large or Extra large no longer disappears**
([#1](https://github.com/kvandebeek/lunaratlas/issues/1)). Choosing **Large** or **Extra large** in a
name's card made the name vanish instead of grow, and only **Small** or **Normal** brought it back. The
names are placed so they never overlap, and a larger name often found no free spot among its
neighbours, so it was left out without a word. A name you make larger now always keeps its place, and
its neighbours make room for it. It also stays inside the screen when it sits near an edge. The same goes
for exported images, where such a name was missing as well.

---

## 1.0.1 — Langrenus

In practice the first release you can use.

**macOS builds can be opened at all.** 1.0.0's macOS builds shipped with an invalid code signature: the
build wrote the third-party licence notices into the app bundle *after* it had been sealed, which broke
the seal. macOS refused those builds outright with *"LunarAtlas is damaged and can't be opened"* — not
the ordinary unsigned-app warning, and no **Open Anyway** could get past it. The bundle is now sealed
again once everything is in place, and the build verifies the seal, so this cannot ship unnoticed again.

Windows and Linux were unaffected by that. Alongside it:

- the Windows installer carries its own version and publisher metadata, so it no longer shows up with no
  publisher at all in its file properties;
- the build can be Authenticode-signed as soon as a certificate exists, timestamped and verified;
- the manual gained this wiki, and the release page now explains how to get past the first-start warning
  on both macOS and Windows.

**1.0.0 has been withdrawn.** Its downloads are gone, because its macOS builds could not be started.
Everything below describes what 1.0.1 is, since 1.0.0 never really ran.

---

## 1.0.0 — Langrenus (withdrawn)

The first release. LunarAtlas puts IAU feature names on your own photos of the Moon, and it is an app
now: there is nothing to install besides the app itself, and no terminal is needed at any point.

### What it does

- **Positions your photo by itself.** Full disks, any phase, mosaics, and close-ups that show no edge of
  the Moon at all. It works out the position, orientation, mirroring and libration without being told.
- **Names what it sees**, from the IAU gazetteer: 9087 features at the time — maria, craters, lettered satellite
  craters, mountains, rilles, ridges — plus landing sites.
- **Refuses what it cannot trust.** A quality check measures the photo first and explains, in plain
  language, what is wrong; **Name it anyway** overrides it and the photo keeps the warning.
- **A viewer and editor** in the browser, or in its own window: search, measure in km along the surface,
  draw, move names, hide names, restyle them.
- **Exports** at 1:1 or smaller — never upscaled — as 16-bit TIFF, 16-bit PNG or JPEG, with the names,
  your drawings, the grid and an info block drawn in.
- **Your edits are kept** in a sidecar beside the photo, and are used again by command-line exports.
- **A command line** for whole folders at once, scripted exports, and feature positions as JSON or CSV.

### Accuracy

On a 200-megapixel mosaic: 620 terrain matches at 1.55 px RMS — 0.43 km. Across 590+ test files, no
confidently-wrong result was seen. See [How it works](How-it-works).

### Platforms

| macOS | Windows | Linux |
|---|---|---|
| `.dmg`, Apple silicon and Intel | installer `.exe`, per user, no admin rights | `.tar.gz`, with an optional menu entry |

Developed and measured on macOS (Apple silicon). Windows and Linux are built and tested on every change
but have had less real-world use — reports welcome.

### Known limits

Steeply oblique views of the limb, very thin crescents without a timestamp, and mare outlines. All
described honestly in [Limits](Limits). (Since then, long-focus limb panels locate on the development
version; see *Unreleased* at the top.)

### Credits and licence

Apache License 2.0. Data from USGS, NASA/GSFC and Arizona State University — see
[Credits and licences](Credits-and-licences).

---

## About version numbers

Releases are tagged `v1.2.3`. A tag may carry a crater name after the version — `v1.0.1-Langrenus` — and
it builds version 1.0.1, titled *LunarAtlas 1.0.1 – Langrenus*. The name is decoration; the version is
what counts, and it is the number that goes into the app, since macOS and Windows want one.

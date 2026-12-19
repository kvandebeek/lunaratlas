# Release notes

## 1.2.1 — Copernicus

LunarAtlas now receives a rendered TIFF and its observation details from compatible LunarMosaic builds.
The receiver reports whether the image is ready, waiting for input, or refused. Atlas checks that the
metadata belongs to the TIFF and keeps a link to the original file in Recent photos.

Edits are protected against failed loads, simultaneous saves and replacement photos. Changed export files
are preserved, and new exports keep the image and its references together. Batch Stop also works while
copying files. Manual alignment checks the landmark geometry before accepting a fit.


- **Explore feature** (`K`): a panel beside the photo with a feature's official IAU facts, a researched
  article where there is one, and mission views, each with its source.
- **Fact cards**: put a fact or an article entry on the photo, or next to it, with its citation. Exports draw
  the cards and write a `…_sources.json` with the full source addresses.

**If you also use an older LunarAtlas, read this.** Fact cards are saved with the photo's other edits, in a
new format (`lunaratlas.edits/2`). Versions released before this one do not know fact cards. Open a photo
that has cards in one of them and change anything there, and it saves the edits without the cards: they are
gone from the photo, and no message says so. A version that is already released cannot be changed. This
version and later ones refuse to save over edits made by a newer LunarAtlas, and say why. Until every
computer you use has this version, edit a photo with fact cards only in this version.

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

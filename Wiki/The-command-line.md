# The command line

Everything the app does, and a few things it does not: whole folders at once, scripted exports, and
feature positions as data.

From a checkout:

```sh
python3 lunaratlas/lunaratlas.py COMMAND …
```

The packaged app ships the same thing as `lunaratlas-cli` beside the app binary.

| Command | What it does |
|---|---|
| `locate IMAGE` | Work out where every pixel lies on the Moon; saves `IMAGE.atlas.json`. |
| `export IMAGE` | A labelled 16-bit TIFF, 16-bit PNG or JPEG, at 1:1 or smaller. |
| `info IMAGE` | The geometry and quality of a photo already located. |
| `find IMAGE NAME …` | Where named features are in the image. |
| `batch FOLDER` | Locate and export every photo in a folder, then a table of what happened. |
| `align IMAGE NAME@X,Y …` | Position a photo the search refuses, by hand, from three or more landmarks. |
| `data` | The reference data on this computer: what, how big, which version; fetch the names again or remove what is optional. |
| `copy-edits PHOTO PHOTO …` | One photo's edits on others: hidden and restyled names, drawings on the same places, the look. |
| `view IMAGE` | The browser viewer and editor. |
| `app` | The launcher: pick a photo, locate it, view and export it. |

A typical session:

```sh
A=lunaratlas/lunaratlas.py
python3 $A locate mosaic_finished.tif                       # 10–20 s; close-ups 30–100 s
python3 $A info   mosaic_finished.tif
python3 $A view   mosaic_finished.tif                       # look around, draw, hide names
python3 $A export mosaic_finished.tif --max-size 2400 -o overview.jpg
python3 $A export mosaic_finished.tif --around Copernicus --size 3600x2400
```

## locate

```
locate IMAGE [--force] [--time UTC] [--setup ID] [--any-scale]
```

| | |
|---|---|
| `--force` | Locate even if [the quality check](The-quality-check) refuses the photo. |
| `--time YYYY-MM-DDTHH:MM` | The capture time in **UTC**, for a file whose name has none. |
| `--time-from-exif` | Take the capture time from the photo's EXIF instead (a camera JPEG, for example). The camera's clock is local: its own offset tag is used when it wrote one, otherwise `--exif-tz` must say what the clock was set to (`UTC`, `+02:00`, `-05:00`). LunarAtlas never guesses a timezone. Also on `export`, `view`, `find` and `batch`, for photos that still need locating. |
| `--setup ID` | For a close-up: the equipment it was taken with (an id from your equipment). |
| `--any-scale` | For a close-up: search every scale instead of the known optics. |

The result is saved beside the photo as `IMAGE.atlas.json`, and every later command reuses it.

## export

```
export IMAGE [-o FILE] [--format tiff|png|jpg|svg] [--time UTC] [options]
```

**How much, and how big**

| | |
|---|---|
| `--scale S` | Output scale, at most 1 (never upscaled). |
| `--max-size N` | Longest output side in px (never upscaled). |
| `--region x,y,w,h` | A rectangle in source pixels. |
| `--around NAME` | Centre on a named feature. |
| `--size WxH` | The view size for `--around` (default 3000x2000). |
| `--fit` | With `--around`: size the view from the feature's own diameter — 2.2 × it, at least 600 px. `--size` then gives only the shape. |
| `--north-up` | Turn so lunar north is up and east right, never mirrored. Not with `--region`. |

**What goes on it**

| | |
|---|---|
| `--min-size PX` | Smallest crater that gets a name, in output px (default 24). |
| `--layers LIST` | `area,crater,lettered,relief,landing`, or `none`. |
| `--no-rims` / `--no-lettered` / `--no-landing` | Drop crater outlines, satellite craters, landing sites. |
| `--no-grid` / `--no-drawings` / `--no-info` | Drop the grid, your viewer drawings, the info block. |
| `--no-knowledge-cards` | Drop the fact cards added in the viewer (they are never in SVG or `--overlay` exports). |
| `--card-panel auto\|below\|beside` | Where the Next to photo fact cards go. With `--max-size` the limit includes their panel. A companion `OUTPUT_sources.json` (the output's full name, extension included, then `_sources.json`) lists every card's sources. |
| `--format svg` | Only the markings, as vector graphics (text as text, the names' font named), the size of the export. |
| `--overlay` | Only the markings, on a transparent background (16-bit PNG or TIFF with alpha), the same size as the export: a layer to lay over the photo. Named `IMAGE_atlas_overlay.EXT` by default. |
| `--title TEXT` | A title at the top of the info block. Default: the one typed in the viewer's export dialog; `--title ""` for none. |
| `--night hide\|dim\|show` | Names on the unlit side (default `dim`). |
| `--font FAMILY` | IBM Plex Sans, Source Sans 3, Roboto (bundled) or any Google Fonts family (downloaded once). |
| `--font-scale F` | Label size factor. |
| `--quality Q` | JPEG quality (default 92). |
| `--force` | Export despite the quality check. |
| `--overwrite` | With `-o`: replace a file that is already there. Automatic names replace only an unchanged export of the same photo with a matching manifest. |
| `--time YYYY-MM-DDTHH:MM` | The capture time in UTC, for a file whose name has none — used if the photo must be located first. |

Every on/off option has both forms, for example `--rims` / `--no-rims`, so you can override a `.env`
default from the command line.

Your viewer edits are used automatically: hidden names, moved names, the colour and size of single names,
layer colours, the font, drawings and measurements. The viewer's display settings are not: which layers
are on, night side, detail, label size, grid and outlines come from the options above and `.env`.

## batch

```
batch FOLDER_OR_PHOTO [FOLDER_OR_PHOTO …] [-r] [--skip-existing] [--locate-only] [any export option]
```

Locates (when needed) and exports every TIFF, PNG, JPEG and FITS in the folder, in name order, or the photos you name
(folders and photos can be mixed). `-r` includes
sub-folders. Hidden files and earlier exports (`IMAGE_atlas….ext`) are skipped. Every export option
works except `-o` (each photo gets its default name) and `--time` (each photo's time comes from its name,
or from its EXIF with `--time-from-exif`).

One photo that cannot be done — damaged, refused, no limb and no time — is reported and the rest carry
on. A table at the end lists every photo's result, and the exit status is 1 if any failed.

`--skip-existing` leaves a photo alone when its export is still current: the same photo, the same viewer
edits and the same effective options (including `.env` defaults) as last time. That is recorded in a small
`EXPORT.export.json` beside each export; without it, or if the export file was changed since, the photo is
exported again. With `--locate-only`, it leaves alone photos that are already positioned.

```sh
python3 $A batch ~/Pictures/session --max-size 2400 --format jpg --skip-existing
```

`--edits-from PHOTO` gives every photo in the folder that photo's edits, in place of its own, before it is
exported: annotate one frame of a night in the viewer, then export them all the same way.

```sh
python3 $A batch ~/Pictures/session --edits-from ~/Pictures/session/best.tif --format jpg
```

## align

```
align IMAGE NAME@X,Y NAME@X,Y NAME@X,Y [...] [--save] [--force] [--time UTC]
```

For a photo the automatic search refuses — a featureless stretch of mare, a very thin crescent, a tiny crop.
Name three or more features you can recognise and give their place in the photo in pixels, as
`"Tycho@812,1430"`. LunarAtlas fits the Moon to them (turned, scaled, mirrored if need be, seen from where the
capture time puts the Earth, or searched within the libration from four landmarks) and prints how far each
landmark is from where the fit puts it. Nothing is saved until you add `--save`, and not even then when the
landmarks disagree by more than 1 % of the disk's radius (`--force` overrides). The photo is then marked as
positioned by hand: `info` and the viewer say so.

## data

```
data [--refresh-names] [--remove lola64|maria|cache] [--json]
```

Lists the Moon maps and the cache with their sizes and versions. `--refresh-names` fetches the IAU list of names
again (the one in use stays until the new one is complete). `--remove` frees space: the 64 px/° elevation model
(close-ups only, about 530 MB), the mare outlines, or the cache. Each comes back when it is needed.

## copy-edits

```
copy-edits PHOTO PHOTO [PHOTO …] [--what all|names,drawings,style] [--replace]
```

Puts the first photo's edits on the others, which must be positioned already. Drawings go through the Moon,
not through pixels: a circle round Copernicus is round Copernicus on the other photo too, however it is turned,
sized or mirrored. A drawing that falls off the other photo's disk is left out and counted. A moved name keeps
its move, turned and scaled as that photo shows it.

`--what` picks the parts: `names` (hidden and restyled names), `drawings`, `style` (layers, colours, font,
night side, the title). The edits are added to each photo's own; `--replace` puts them in their place.
Fact cards from the knowledge panel are not copied, and each photo keeps its own, also with `--replace`.

## find

```
find IMAGE NAME [NAME …] [--json|--csv] [--time UTC]
find IMAGE --all [--layers LIST] [--json|--csv]
```

Answers, for each name, where it is in your picture. An exact name wins; otherwise names that start with
what you typed (`Copernicus` also lists `Copernicus A`, `B`, …); a misspelling gets suggestions.

`--json` and `--csv` print the answers as data, with progress messages going to stderr so you can pipe
cleanly. The exit status is 1 if any name was not found. `find` ignores the quality check.

```sh
python3 $A find mosaic.tif "Rupes Recta" Tycho --csv
```

`--all` lists every feature whose centre lies in your picture instead, maria first and then by size, as the
names are ranked; `--layers` limits it (`--layers crater,lettered`). With `--csv` it is a table you can open in
a spreadsheet, with a `layer` column in place of `asked`: an index of everything your photo shows.

```sh
python3 $A find mosaic.tif --all --csv > features.csv
```

## info

Prints the geometry, the quality of the fit (matches, RMS), and the quality-check verdict. With a capture
time it also prints the sky: the phase (`first quarter, 51 % of the disk lit`), the phase angle, where
the Sun was overhead, the colongitude and the Earth–Moon distance.

## view

```
view IMAGE [--port PORT] [--no-open] [--force] [--time UTC]
```

Starts a local server on 127.0.0.1 and opens the page. `--no-open` prints the address instead.

## app

```
app [--port PORT] [--no-open] [--folder FOLDER] [--no-window] [--idle-exit SECONDS] [--ingest IMAGE]
```

The launcher — what the packaged app runs. `--folder` changes the work folder (default
`~/Pictures/LunarAtlas`). With [pywebview](https://pywebview.flowrl.com) installed it gets a window of
its own; `--no-window` forces the browser, and `--idle-exit SECONDS` then stops it that long after the
last page was closed.

`lunaratlas-cli receive` reports compatibility for LunarMosaic in JSON.
See the [handoff format](https://github.com/kvandebeek/lunaratlas/blob/main/packaging/README.md)
for delivery, acknowledgement and retries.

`--ingest IMAGE` opens a photo handed over by another local app (LunarMosaic) where it is, without copying
it to the work folder, so its sidecar and exports stay beside it. A photo that is not positioned yet is
located first, as an upload would be.

Starting it twice brings the running one forward instead of starting a second; with `--ingest`, the running
one takes the photo, and its open page follows it.

## Settings and precedence

Options can be given defaults in a `.env` file; see [Settings reference](Settings-reference).

```
command-line option  >  environment variable  >  .env  >  built-in default
```

`--help` on `export`, `batch`, `view` and `app` shows the value actually in effect for each option that
has a setting.

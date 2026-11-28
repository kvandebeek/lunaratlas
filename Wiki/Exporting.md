# Exporting

An export draws the names, your drawings and your measurements **into** your image, at its own resolution.

The rule LunarAtlas never breaks: your picture is never enlarged. 1:1 or smaller, always.

Press **Export** in the viewer's status bar.

![The export dialog](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/export-dialog.png)

The preview on the right is the real thing, in miniature, and follows every choice you make: the region, the
names and drawings, the grid and the info block. With **North up** it shows the picture turned on its larger
canvas; in the export the names are then set upright again in their new places.

## Region — how much of the picture

| | |
|---|---|
| **Whole image** | Everything, at its full size. |
| **Current view** | Exactly what you are looking at now. |
| **Around feature** | The area around the name you have selected. Select one first. |

![Exporting the current view](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/export-current-view.png)

## Scale — how big the file is

1:1 keeps every pixel you captured. 1:2 halves it, even when `.env` sets a smaller `LUNARATLAS_MAX_SIZE`.
**Longest side** lets you give a number — handy for a
forum or a post, where a 200-megapixel mosaic is not welcome.

## Format

| | |
|---|---|
| **TIFF** | 16-bit. The archival choice; keeps everything. |
| **PNG** | 16-bit, compressed, widely readable. |
| **JPEG** | 8-bit, quality 92 by default. Smallest, for sharing. |
| **SVG** | Only the markings, as vector graphics: text stays text, lines stay lines. For Illustrator, Inkscape or Affinity Designer, or for printing a large poster sharply. Lay it over the photo of the same size. |

## Include

Tick what belongs in the picture:

- **Names**, exactly as you left them in Layers — including the ones you hid and moved;
- **Crater outlines**;
- **Lat/lon grid**, labelled along the equator and the central meridian;
- **Your drawings and measurements**;
- **Info block** — capture time, phase, your optics, a scale bar and north/east arrows; with a **title** at its
  top if you type one under the switches. The title is kept with the photo, so a later export, from the app
  or the command line, has it too;
- **North up, east right** — turns the picture so lunar north is up, never mirrored. Turning by anything
  other than a right angle makes the canvas larger, with black corners. It works on the whole picture or
  around a feature, but not with "current view".

- **Only the markings, on transparency** — the names, drawings, grid and info block with nothing behind
  them, as a 16-bit PNG or TIFF with transparency, the same size as the normal export. Lay it over your photo
  as a layer in Photoshop, Affinity, GIMP or darktable to keep editing the photo underneath. It gets its own
  file name (`…_atlas_overlay.png`), so it never replaces a normal export.

The **Output** line at the bottom gives the size in pixels and the format of the file you will get. It
allows for a feature view that runs off the edge of the picture (the export is cut to the picture, so it
comes out smaller) and for the larger canvas of **North up**.

## What the file says about itself

Every export carries an XMP block, which photo libraries such as Lightroom, darktable, digiKam and Apple
Photos read: the capture time, your title, a description, and the names in the picture as **keywords** (the
largest first), so you can search your library for *Copernicus*. It also records where on the Moon the
picture's centre is, its scale in km per pixel, and which way lunar north points. In a TIFF the description is
in the ordinary ImageDescription field too. Your observing site is never written into it.

## What comes out

A whole disk, exported at 1800 px with everything on:

![An exported full disk](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/export-whole-disk.jpg)

The same photo, exported around Copernicus, sized from the crater's own diameter:

![An export around Copernicus](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/export-around-copernicus.jpg)

Names are drawn in one default colour, unless you gave a whole layer or a single name its own colour in
the viewer (or set `LUNARATLAS_COLOURS` in `.env`). Maria are in larger spaced capitals, and every name has a soft
shadow so it stays readable over bright terrain. Night-side names are dimmed or hidden by where the Sun actually was.

## Where it goes

Next to the photo LunarAtlas has open, named after it (`NAME_atlas.tif`, or `NAME_atlas_Copernicus.jpg`
when you exported around a feature). Usually that is the copy in `Pictures/LunarAtlas`. A photo handed over
by LunarMosaic is opened where it is, without a copy, so its export goes into LunarMosaic's own folder. When the export finishes, a button
shows it in Finder, Explorer, or your Linux file manager.

Exports are written through a temporary file, so an export you cancel never leaves a half-written picture
behind.

## Exporting many photos at once

Drop several photos on the app's window at once (or choose several): they become a queue. Pick the format
and, if you like, the longest side, then **Name them all**. Each photo is copied into your LunarAtlas folder
(with the camera's capture time when its name has none), positioned and exported with all its names, one after
the other, and its row says how it went. **Stop** ends the queue at once (the photo in hand is left as it was, and its export is never half written); **Try the failed
ones again** runs only those; a click on an exported row opens it in the viewer.

A close-up still needs its capture time and is searched at the scales of your equipment; one that cannot be
found is reported in its row and the queue carries on.

For a folder on disk, or scripts, the command line has `batch`, which is what the queue runs:

```sh
python3 lunaratlas/lunaratlas.py batch ~/Pictures/session --max-size 2400
```

See [The command line](The-command-line), which also lists every export option in full — several of them
(fonts, label density, which classes of names, JPEG quality) are not in the dialog.

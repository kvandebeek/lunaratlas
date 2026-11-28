# Exporting

An export draws the names, your drawings and your measurements **into** your image, at its own resolution.

The rule LunarAtlas never breaks: your picture is never enlarged. 1:1 or smaller, always.

Press **Export** in the viewer's status bar.

![The export dialog](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/export-dialog.png)

The preview on the right shows the export in miniature and follows your choices of region, names,
outlines, grid and drawings. It is a close guide, not an exact copy: it leaves out the info block, and with
**North up** it still shows the picture as it was taken, not turned.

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

## Include

Tick what belongs in the picture:

- **Names**, exactly as you left them in Layers — including the ones you hid and moved;
- **Crater outlines**;
- **Lat/lon grid**, labelled along the equator and the central meridian;
- **Your drawings and measurements**;
- **Info block** — capture time, phase, your optics, a scale bar and north/east arrows;
- **North up, east right** — turns the picture so lunar north is up, never mirrored. Turning by anything
  other than a right angle makes the canvas larger, with black corners. It works on the whole picture or
  around a feature, but not with "current view".

The **Output** line at the bottom gives the size in pixels and the format of the file you will get. It
allows for a feature view that runs off the edge of the picture (the export is cut to the picture, so it
comes out smaller) and for the larger canvas of **North up**.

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

The app does one photo at a time. For a whole evening's session, the command line has `batch`:

```sh
python3 lunaratlas/lunaratlas.py batch ~/Pictures/session --max-size 2400
```

See [The command line](The-command-line), which also lists every export option in full — several of them
(fonts, label density, which classes of names, JPEG quality) are not in the dialog.

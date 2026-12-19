<div align="center">

<img src="packaging/icon/png/square/lunaratlas-256.png" width="104" alt="LunarAtlas">

# LunarAtlas

**The names of craters, seas and mountains — on your own photo of the Moon.**

Like LROC QuickMap, but with your data.

<p>
  <a href="https://github.com/kvandebeek/lunaratlas/releases/latest"><img src="https://img.shields.io/github/v/release/kvandebeek/lunaratlas?label=Download&color=F5A742&labelColor=0A0F25&cacheSeconds=300" alt="Download the latest release"></a>
  <a href="https://github.com/kvandebeek/lunaratlas/wiki"><img src="https://img.shields.io/badge/Manual-wiki-8FD8EC?labelColor=0A0F25" alt="The manual, in the wiki"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Licence-Apache%202.0-B7BFD8?labelColor=0A0F25" alt="Licence: Apache 2.0"></a>
</p>

<p>
  <a href="https://github.com/kvandebeek/lunaratlas/actions/workflows/quick.yml"><img src="https://github.com/kvandebeek/lunaratlas/actions/workflows/quick.yml/badge.svg" alt="Quick check"></a>
  <a href="https://github.com/kvandebeek/lunaratlas/actions/workflows/test.yml"><img src="https://github.com/kvandebeek/lunaratlas/actions/workflows/test.yml/badge.svg" alt="Test"></a>
  <a href="https://github.com/kvandebeek/lunaratlas/actions/workflows/browsers.yml"><img src="https://github.com/kvandebeek/lunaratlas/actions/workflows/browsers.yml/badge.svg" alt="Browsers"></a>
  <a href="https://github.com/kvandebeek/lunaratlas/actions/workflows/build-app.yml"><img src="https://github.com/kvandebeek/lunaratlas/actions/workflows/build-app.yml/badge.svg" alt="Build app"></a>
</p>

</div>

<table>
<tr>
<td width="50%" align="center"><img src="design/readme/moon-as-taken.jpg" alt="A stacked photograph of a waxing gibbous Moon, unlabelled"></td>
<td width="50%" align="center"><img src="design/readme/moon-named.jpg" alt="The same photograph with IAU names, crater outlines, a lat/lon grid and an info block drawn into it"></td>
</tr>
<tr>
<td align="center"><b>Your photo.</b><br>No coordinates, no plate solving, no calibration.</td>
<td align="center"><b>Twenty seconds later.</b><br>Position, orientation, mirroring and libration, worked out from the picture itself.</td>
</tr>
</table>

<div align="center">

Full disks, any phase, mosaics, and close-ups that show no edge of the Moon at all.<br>
It refuses photos too poor to annotate rather than guessing, and exports at 1:1 or smaller — never upscaled.

</div>

---

## Download

No terminal needed. Get the app, start it, drop a photo of the Moon on its window.

<div align="center">

| macOS | Windows | Linux |
|:--:|:--:|:--:|
| `.dmg` | installer `.exe` | `.tar.gz` |
| Apple silicon &amp; Intel | per user, no admin rights | with an optional menu entry |

### [Download the latest LunarAtlas release](https://github.com/kvandebeek/lunaratlas/releases/latest)

[Installation guide](https://github.com/kvandebeek/lunaratlas/wiki/Installing) · [All releases](https://github.com/kvandebeek/lunaratlas/releases)

</div>

Exports go to `Pictures/LunarAtlas`. The first photo downloads about 145 MB of Moon maps, once; the first
close-up about 530 MB more. After that it works offline.

> **New here?** [Installing](https://github.com/kvandebeek/lunaratlas/wiki/Installing) →
> [Your first photo](https://github.com/kvandebeek/lunaratlas/wiki/Your-first-photo) →
> [The viewer](https://github.com/kvandebeek/lunaratlas/wiki/The-viewer)

---

## What you get

[Six screenshots from 1.2.1 – Copernicus](https://github.com/kvandebeek/lunaratlas/wiki/Screenshots) · [All changes since 1.0.1](https://github.com/kvandebeek/lunaratlas/wiki/Release-notes)

<table>
<tr>
<td width="50%"><img src="Wiki/images/1.2.1-01-explore.jpg" alt="Explore Copernicus and its sources"></td>
<td width="50%"><img src="Wiki/images/1.2.1-03-cards.jpg" alt="Point a cited fact at Copernicus"></td>
</tr>
<tr>
<td><b>Explore a feature.</b> Select a name and press <kbd>K</kbd> for official facts, sources and mission views. The catalogue covers 9,087 IAU features.</td>
<td><b>Add a fact card.</b> Point to the crater, or place the citation in a panel beside the photo. The full references travel with the export.</td>
</tr>
<tr>
<td width="50%"><img src="Wiki/images/1.2.1-04-full-moon.jpg" alt="See the card on the full lunar disk"></td>
<td width="50%"><img src="Wiki/images/1.2.1-06-editor.jpg" alt="Edit the card’s style and position"></td>
</tr>
<tr>
<td><b>See the whole disk.</b> Zoom out to see where a feature sits on your own Moon photo. Labels adjust as you zoom.</td>
<td><b>Edit the card.</b> Pick a light or dark style, resize the text and aim the pointer.</td>
</tr>
<tr>
<td width="50%"><img src="Wiki/images/1.2.1-02-elevation.jpg" alt="View the elevation profile along a measurement"></td>
<td width="50%"><img src="Wiki/images/1.2.1-05-export.png" alt="Preview the north-up TIFF with two cards"></td>
</tr>
<tr>
<td><b>Measure the terrain.</b> Draw a line to see the distance along the lunar surface and an elevation profile from NASA’s LOLA data.</td>
<td><b>Preview your export.</b> Check the north-up rotation, card layout and final dimensions before writing a TIFF, PNG or JPEG.</td>
</tr>
<tr>
<td width="50%"><img src="Wiki/images/viewer-closeup.jpg" alt="A close-up frame with no limb in view, fully named"></td>
<td width="50%"><img src="Wiki/images/quality-refused.png" alt="The quality check refusing a photo, with reasons in plain language"></td>
</tr>
<tr>
<td><b>Close-ups without a limb.</b> No edge of the Moon to fit a circle to, so it searches the whole near side for the matching terrain — given the capture time and what took the picture.</td>
<td><b>It refuses rather than guesses.</b> A quality check measures the photo first and explains what is wrong, in plain language. You can override it; the photo keeps the warning.</td>
</tr>
</table>

---

## Command line

```sh
python3 lunaratlas/lunaratlas.py locate mosaic_finished.tif    # position it (10–20 s; close-ups 30–100 s)
python3 lunaratlas/lunaratlas.py view   mosaic_finished.tif    # the viewer and editor
python3 lunaratlas/lunaratlas.py export mosaic_finished.tif --around Copernicus --fit
python3 lunaratlas/lunaratlas.py batch  ~/Pictures/session --max-size 2400
```

<div align="center">

**Measured on a 200 Mpx lunar mosaic: 620 terrain matches at 1.55 px RMS — 0.43 km.**

Across 590+ test files, no confidently-wrong result.

</div>

Every command and option: [**The command line**](https://github.com/kvandebeek/lunaratlas/wiki/The-command-line).
How the positioning actually works: [**How it works**](https://github.com/kvandebeek/lunaratlas/wiki/How-it-works).
What it cannot do: [**Limits**](https://github.com/kvandebeek/lunaratlas/wiki/Limits).

---

## The manual

The [**wiki**](https://github.com/kvandebeek/lunaratlas/wiki) is the manual, written for someone holding a
photo rather than reading the code. Its source lives in [`Wiki/`](Wiki/).

<div align="center">

| | | |
|:--|:--|:--|
| [Installing](https://github.com/kvandebeek/lunaratlas/wiki/Installing) | [Your first photo](https://github.com/kvandebeek/lunaratlas/wiki/Your-first-photo) | [The viewer](https://github.com/kvandebeek/lunaratlas/wiki/The-viewer) |
| [Exporting](https://github.com/kvandebeek/lunaratlas/wiki/Exporting) | [Close-ups and equipment](https://github.com/kvandebeek/lunaratlas/wiki/Close-ups-and-equipment) | [The quality check](https://github.com/kvandebeek/lunaratlas/wiki/The-quality-check) |
| [Troubleshooting](https://github.com/kvandebeek/lunaratlas/wiki/Troubleshooting) | [Settings reference](https://github.com/kvandebeek/lunaratlas/wiki/Settings-reference) | [Files and folders](https://github.com/kvandebeek/lunaratlas/wiki/Files-and-folders) |

</div>

---

## From a checkout

macOS, Linux or Windows, with Python 3.14, numpy, OpenCV and Pillow:

```sh
python3 -m pip install -r requirements.txt
python3 lunaratlas/lunaratlas.py app          # the same window the app opens
```

Developed and measured on macOS (Apple silicon). Every change gets a quick check; the whole suite runs on
Linux, Windows and macOS every week and before a release. Linux and Windows have had far less real use — do
tell me if something is wrong there.

Per-machine settings live in `.env`, which is not committed; [`.env.example`](.env.example) lists every key
with its default. All settings are declared once in [`tool_settings.py`](tool_settings.py) with their type,
default and range, and `.env.example` is generated from it:

```sh
python3 tool_settings.py --check      # the value in effect for every setting, with warnings
python3 tool_settings.py --example    # regenerate .env.example
```

Precedence: command-line option → environment variable → `.env` → built-in default.

| | |
|---|---|
| [`lunaratlas/README.md`](lunaratlas/README.md) | The developer's map of the modules. |
| [`packaging/README.md`](packaging/README.md) | Building the app yourself, and the locked dependencies. |
| [`Wiki/README.md`](Wiki/README.md) | Editing and publishing the manual. |

---

## Credits

Names from the **USGS Gazetteer of Planetary Nomenclature** (IAU). Terrain from the **LROC WAC** 643 nm
albedo mosaic (NASA/GSFC/Arizona State University), mare outlines from the **LROC global mare map**
(Nelson et al. 2014), and **LOLA** gridded elevation (NASA/GSFC), lit from
where the Sun actually was that night — which is why it works at any phase.
[Full credits](https://github.com/kvandebeek/lunaratlas/wiki/Credits-and-licences).

[LunarMosaic](https://github.com/kvandebeek/lunarmosaic) can send a finished 16-bit TIFF to LunarAtlas from a compatible build.
You can also open a TIFF directly. Use classic TIFF up to 400 megapixels, with each side at most
32,766 pixels. For a larger mosaic, export a smaller copy or a crop.

## Licence

[Apache License 2.0](LICENSE). Use it, change it, build on it, commercially or not; keep the copyright
notice and say where it came from.

<div align="center">

If it saved you time, [sponsoring](https://github.com/sponsors/kvandebeek) is welcome but never expected.

</div>

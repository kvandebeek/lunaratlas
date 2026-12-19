# Files and folders

Where LunarAtlas puts things, so you can find them, back them up, or delete them.

## Your photos and exports

| macOS | Windows | Linux |
|---|---|---|
| `~/Pictures/LunarAtlas` | `Pictures\LunarAtlas` | `~/Pictures/LunarAtlas` |

When you drop a photo on the app, a **copy** lands here. Your original is never touched or moved.
(A web page is handed a file's contents, not its path, so there is no way for the app to work in place.)
The one exception is a photo handed over by LunarMosaic: that one is opened where it is, so its sidecar
and exports go beside it, in LunarMosaic's folder.

Each photo here is joined by:

| File | What it is |
|---|---|
| `NAME.tif` | The copy of your photo. |
| `NAME.tif.atlas.json` | Its position on the Moon, the quality of the fit, and all your viewer edits. |
| `NAME_atlas.tif` | An export of the whole picture. |
| `NAME_atlas_Copernicus.jpg` | An export around a feature. |
| `NAME_atlas.tif.export.json` | Beside each export: what it was made from, so `batch --skip-existing` can tell whether it is still current. Safe to delete; the next such batch makes the export again. |

Keep the photo and its `.atlas.json` file together. Removing that file loses your edits and requires
positioning the photo again. A `.recovery-` copy can contain the last position and edits from a
replaced photo. Keep it until you have recovered your work.

Open the folder from the app: the link at the bottom of the home page opens it in Finder, Explorer or
your Linux file manager. **Settings → Where LunarAtlas keeps its files** opens this folder, the data
folder and the cache folder; the last two are hidden on Linux.

On Linux the work folder also holds `Open LunarAtlas.html`, the small private page the browser is sent to
when the app starts (Ubuntu's Snap browsers cannot read `~/.local/share`). Opening it while LunarAtlas
runs brings you back to the app.

A work folder on an exFAT drive or a network share works too. On a Mac, such drives get a hidden
`._NAME` file beside each photo; LunarAtlas ignores those.

The command line does not copy anything: it works on the file you name, and writes the sidecar and
exports beside it.

## The downloaded reference data

| macOS | Windows | Linux |
|---|---|---|
| `~/Library/Application Support/LunarAtlas` | `%LOCALAPPDATA%\LunarAtlas\Data` | `~/.local/share/lunaratlas` |

| In it | Size |
|---|---|
| IAU nomenclature | ≈ 24 MB |
| LROC WAC 643 nm albedo mosaic | ≈ 88 MB |
| LOLA elevation, 16 px/degree | ≈ 33 MB |
| LROC mare boundaries (`maria/`) | ≈ 9 MB |
| LOLA elevation, 64 px/degree (close-ups only) | ≈ 530 MB |
| Fonts; your own quality thresholds, if you calibrated them | small |

Also here: `equipment.json` (your telescopes, cameras and observing site), `.env` if you use one, and
`lunaratlas.log`.

**Settings › Data on this computer** lists all of it with its size and version. There you can fetch the list
of names again (USGS adds and corrects names now and then), empty the cache, and remove the close-up elevation
model or the mare outlines to free space; they are downloaded again when they are needed. From the command
line: `lunaratlas.py data`.

Deleting this folder costs you your equipment settings and means the maps are downloaded again. Nothing
else is lost.

Running from a checkout, the data goes to `lunaratlas/data/` instead. `LUNARATLAS_DATA` overrides it
either way.

## The tile cache

| macOS | Windows | Linux |
|---|---|---|
| `~/Library/Caches/LunarAtlas` | `%LOCALAPPDATA%\LunarAtlas\Cache` | `~/.cache/lunaratlas` |

The viewer's zoom pyramid, so that reopening a 200-megapixel mosaic does not decode it again. Rebuilt
automatically when a photo changes, and completely safe to delete at any time — it just costs you one
slow reopen.

**This is the folder to clear if you need disk space back in a hurry.**

## Privacy

Everything above is on your own computer.

- The viewer is a local server on `127.0.0.1`, reachable only from your machine, and only by pages that
  carry the token made at that start. Requests with a foreign `Host`, another site's `Origin`, or no
  token are refused, and only GET and POST are answered at all.
- Your **observing site** is stored in `equipment.json` and nowhere else. It is never sent anywhere, and
  never written into an exported image, its metadata, or the info block. "Use my location" rounds it to
  0.1°, about 10 km.
- Nothing about your photos, your account or your usage is sent anywhere. The only network traffic
  LunarAtlas makes is downloading, and only from an explicit list of allowed hosts:
  - the maps (LROC albedo, LOLA elevation) from NASA's archives, each file checked against a known
    SHA-256;
  - the IAU nomenclature from USGS. USGS updates it, so it has no fixed checksum; it is checked for size
    and for being a valid archive with the expected table;
  - only if you ask for a font that is not bundled (`--font` or `LUNARATLAS_FONT`): that font's files from
    Google Fonts on GitHub.

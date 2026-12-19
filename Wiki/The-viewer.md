# The viewer

The viewer is where you actually use the result: look around, find things, measure, annotate, and decide
which names belong in the picture you will export.

![The viewer](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer.jpg)

Four areas:

- **top bar** — the photo's name, the Moon's phase that night, and the search box;
- **tool rail**, left — pan, measure, and the drawing tools;
- **Layers panel**, right — which names appear, how many, and how dense;
- **status bar**, below — where your cursor is on the Moon, the scale, the zoom, and **Export**. A small chip
  says how the photo was positioned and how closely: *620 matches · 1.55 px* for one LunarAtlas found by its
  terrain, *Placed by hand · 5 landmarks* for one you placed. Click it for what that means.

## Moving around

| | |
|---|---|
| Drag | Pan |
| Scroll / pinch | Zoom at the pointer |
| Double-click / ⇧ double-click | Zoom in / out at the pointer (with the pan tool) |
| `+` (or `=`) / `-` | Zoom in / out |
| `F` | Fit the whole picture |
| `1` | Actual pixels, 1:1 |

The status bar shows the latitude and longitude under your cursor and the scale in **km per pixel**, so
you always know how much Moon one pixel of your photo is worth.

## Names appear as there is room

Of the 9087 names in the IAU gazetteer, about 6,400 lie on the side of the Moon that faces us, and a full
disk can show all of those — but LunarAtlas does not draw them all at once. A crater is named when it is at least about 24 pixels across
on your screen, so zooming in brings in smaller features, and names that would collide give way to the
more important ones (type first, then size).

![Zoomed in near Copernicus](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer-zoomed.jpg)

The **Detail** slider in the Layers panel changes that threshold if you want more or fewer names, and
**Label size** changes how big they are drawn.

## Searching

Press `/` or click the search box and start typing. It searches all the names in your picture.

![Searching for a name](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer-search.jpg)

Pick a result and the viewer flies there and selects it. From the keyboard: `↓` and `↑` move through the
results, `Enter` picks one, and `Esc` closes the list.

## Clicking a name

![A feature card](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer-feature-card.jpg)

Clicking a name selects the feature and opens a card with what the gazetteer knows about it: its kind,
diameter, position, and where that is in your picture, plus who or what it is named after and a link to
its IAU page when the gazetteer has them. A crater is outlined along its rim; a mare, lake or marsh along its
real outline, traced on LROC images (the LROC global mare map, downloaded once, about 9 MB); any other
feature gets a small ring at its centre.

To pick **several** names at once, hold ⌥ (Alt on Windows and Linux) and click them, or ⌥-drag a box
around an area. Shift-drag draws the same box, for desktops where Alt with the mouse moves windows (a KDE
setting). `Delete` or `Backspace` (or the Hide button) hides them all in one step, which you can undo. `Esc`
clears the selection.

**Getting hidden names back.** Once you have hidden a name, the Layers panel shows a *Hidden names* row with
how many there are. Click it for the list: **Show** brings one name back, **Show all** brings back every one,
and clicking a name flies to it and opens its card, where the button now says **Show label**. Searching
for a hidden name and picking it brings it back too.

## Explore a feature and add a fact card

Select a name such as **Copernicus** and press **K**. The panel shows official facts, sources and, where available, a short article and mission image references. Location matches tell you where an instrument looked. They may include only part of the feature.

![Explore Copernicus and its sources](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/1.2.1-01-explore.jpg)

Choose **Add to photo** beside a fact. **On photo** gives you a card you can drag, resize and point at a feature. **Next to photo** puts the card in a separate panel on export. The Fact cards row in Layers controls visibility and panel order. Select the card to change its style or placement.

![Edit the card’s style and position](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/1.2.1-06-editor.jpg)

Use LunarAtlas 1.2.1 or later to edit photos with cards. Earlier releases can erase saved cards.

## Measuring

Press `M`, click where you want to start, click where you want to end.

![Measuring a distance](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer-measure.jpg)

The distance is the real one along the Moon's curved surface (a great circle), not a flat ruler on your
photo. Click a saved measurement to adjust or delete it. Measurements are saved with the photo and are
drawn into exports.

**Elevation profile.** Click a measurement and then **Elevation profile**: a small chart of the ground's height
along the line, from NASA's LOLA elevation model, with how far it rises from its lowest to its highest point.
It uses the elevation data LunarAtlas already downloaded (the 64 px/° model after your first close-up, else the
16 px/° one) and works offline.

![View the elevation profile along a measurement](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/1.2.1-02-elevation.jpg)

**Heights from shadows.** A mountain or a crater rim near the terminator casts a long shadow, and its
length gives the height. Measure from the peak (or rim) to where its shadow ends, click the measurement, and
tick **It is a shadow**. The label then reads, for example, *≈ 1 850 m high · shadow 12.3 km*, with the Sun's
elevation at the peak beside it. LunarAtlas knows where the Sun was from the capture time, so this needs one;
which end you start from does not matter. It is the classic amateur method: good to a few tens of metres on a
sharp photo, and best where the Sun is low, under about 10°.

**Sizes of your drawings.** A circle, ellipse, rectangle or outline also says what it measures on the Moon,
in its editor under *On the Moon*: a circle's diameter, an ellipse's or rectangle's width × height, an
outline's length, and the area inside any closed shape in km². Like the measurement, these follow the curved
surface. Tick **Show it on the picture** to draw the figure under the shape, in the viewer and in exports.

**Measuring a path.** Draw an outline (`O`, click the points, `Enter`), then untick **Closed**: it becomes an
open path and says its length along the surface — a rille, a chain of craters, a wrinkle ridge.

## Drawing your own things

| Key | Tool |
|---|---|
| `V` | Pan and select |
| `M` | Measure |
| `C` | Circle |
| `E` | Ellipse |
| `R` | Rectangle |
| `O` | Outline — click points, double-click or press `Enter` to close |
| `T` | Text |
| `A` | Arrow |
| `P` | Pin — click to mark a spot |

A **pin** is the quickest mark: press `P` and click. It is a small ring with a dot, its label above it, and
unlike an empty text it stays even with no label.

Draw an arrow and a panel opens beside it, offering the names nearby as ready-made labels:

![Annotating with an arrow](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer-annotate.jpg)

Everything you draw can be moved (drag it), reshaped (drag its square handles), recoloured and made
fainter (**Opacity**). Shapes, arrows and text can also be resized and given their own font; shapes and
arrows can be made dashed. Circles, ellipses, rectangles and closed outlines can also be **Filled**: their
colour at a quarter of its strength inside, so a region stands out while the ground still shows through.
Exports draw them the same way. A measurement has a colour only. `Delete` or `Backspace` removes the
drawing you are editing.

`⌘Z` / `Ctrl+Z` undoes. `⇧⌘Z` / `Ctrl+Shift+Z` redoes, and so do `⌘Y` / `Ctrl+Y`.

**Copies.** With a drawing open, **Duplicate** (or `⌘D` / `Ctrl+D`) puts a copy beside it, label and colour
included. `⌘C` / `Ctrl+C` copies it, and `⌘V` / `Ctrl+V` pastes the copy where the pointer is, which is the
quickest way to circle five craters the same way.

**Small moves.** With a drawing open, the arrow keys move it by one screen pixel, or ten with `⇧`. One `⌘Z`
undoes the whole series of moves.

**Several drawings at once.** The same ⌥-click (Alt on Windows and Linux) that picks names picks drawings:
click on a drawing's outline or label. ⌥-drag a box to pick every drawing whose middle is inside it, along
with the names. Picked drawings get a dashed amber trace. Drag one of them, or use the arrow keys, and they
all move; the bar at the bottom gives them one colour, duplicates them (`⌘D`) or deletes them. `Delete`
deletes the picked drawings and hides the picked names, in one step you can undo.

## Moving a name out of the way

Drag a name and it moves; a thin dashed line stays, pointing at the feature it belongs to, so the picture
stays honest.

![A moved name keeps a line to its feature](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer-moved-name.jpg)

You can also recolour or resize a single name from its card, and change what it says: type into **Label text**
(for example a nickname or a note), or click **+ 93 km** to add the crater's diameter to its name.
**The IAU name** puts the original back; search always finds a feature by its IAU name. All of this is kept,
and used by the export.

**Your own colours.** Every row of colours — a name's card, a layer, a drawing — ends with a rainbow swatch that
opens your system's colour picker. A colour you have used once in a photo appears as an ordinary swatch in every
row from then on, so you can give a second name or an arrow the same colour in one click. One `⌘Z` undoes a
colour, however long you spent in the picker.

## The Layers panel

![Craters switched off](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer-layers-off.jpg)

| Switch | What it controls |
|---|---|
| Maria, lakes, bays | The big named areas, in spaced capitals |
| Craters | Named craters |
| Lettered craters | The satellite craters: Copernicus A, B, … (follows the Craters switch) |
| Mountains, rilles, ridges | Montes, Rimae, Dorsa, Rupes, … |
| Landing sites | Apollo, Luna, Surveyor, Chang'e, … (positions are approximate) |
| All outlines | Normally only the selected feature is outlined; this shows the rim of every named crater and the outline of every named mare |
| Lat/lon grid | `G` |
| My drawings | Everything you drew and measured |

The counts on the right tell you how many of each are in this picture.

**Colour of a whole layer** — click the coloured dot in front of a name layer, for example to make all
maria, lakes and bays one colour and all landing sites another. Click the same dot again to close the
colours; the first colour in the row is the default. The last swatch, the rainbow one, opens your system's
colour picker for any colour you like. The choice is kept with the photo and used by the
export. A colour given to a single name from its card still wins. To start every photo with your own
colours, set `LUNARATLAS_COLOURS` in `.env` (see [Settings reference](Settings-reference)).

![The lat/lon grid](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer-grid.jpg)

**Names on the night side** — hide, dim, or show. The default is hide: LunarAtlas knows where the Sun
was, so it knows which features are in darkness. Showing them is useful on a crescent, when most of the
disk is unlit but you still want to know what is there.

**Font** — IBM Plex Sans, Source Sans 3 or Roboto, all bundled with the app. Nothing is downloaded.

`L` switches all name layers off and on together, which is the quickest way to compare your picture with
and without annotation.

## With the keyboard alone

Everything on the photo can be reached without a mouse. Press **?** for the full list of keys.

- `N` and `⇧N` step through the names on screen, left to right and row by row, each with its card open: from
  there you can hide it, recolour it or give it your own text.
- `]` and `[` step through your drawings, each opened in its editor; the arrow keys move it (`⇧` for ten times
  as far) and `Delete` deletes it.
- With a drawing tool chosen, `Enter` puts one in the middle of the view, ready to label and move.

A screen reader hears what was selected: the name, its kind and size, or the drawing and its measurement.

## Your edits are saved

Everything — hidden names, moved names, colours, drawings, measurements, the layer switches — is saved
automatically a moment after each change, in a small `IMAGE.atlas.json` file beside the photo. It
survives closing the app, and the viewer opens the photo again as you left it.

The **Export** button uses all of it. The command-line `export` uses your edits to the picture: hidden
names, moved names, the colour and size of single names, layer colours, the font, and your drawings and
measurements. It does not take over the viewer's display settings — which layers are on, night side,
**Detail**, **Label size**, the grid and the crater outlines. Those come from its own options and `.env`
(see [The command line](The-command-line)).

The status bar says *saved* when it has been written. If a save ever fails, an export will refuse to
start and tell you why, rather than quietly exporting the wrong thing.

## In a small window

The panels fold themselves away when there is no room:

![The viewer in a small window](https://raw.githubusercontent.com/wiki/kvandebeek/lunaratlas/images/viewer-narrow.jpg)

## Next

[Exporting](Exporting) — turning this into a picture you can keep.

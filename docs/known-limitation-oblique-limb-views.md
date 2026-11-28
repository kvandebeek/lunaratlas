# Known limitation: extreme oblique/polar limb views don't locate — 2026-10-01

## Status

**Fixed 2026-10-03** (see "Resolution" at the end). Kept for the history: a
user's report of a 4000 mm frame led back to this.

## What it is

Found during a large batch test (`scripts/test_testimages.py` over
`/Users/kristofvandebeek/Documents/TestImages`, 590+ files across Originals
and ~38 deliberately-edited variant folders). Across that run, 7 of 101
**unedited** Originals files refused to locate — all mosaic panels or
single-channel (R/G/B) frames showing the Moon's edge at a steep, oblique
angle (near the pole, often near the terminator too), for example:

- `2026-05-26-2013_0-Moonmos__lapl2_ap13020.tif`
- `2026-05-22-2101_7-MoonRGB__lapl4_ap467.tif`
- `2026-05-21-1941_9-Moon2__lapl3_ap902.tif`

## Why

Two things compound:

1. **The full-disk circle fit is unstable on a shallow arc.** When the
   visible limb is only gently curved across the frame (a grazing view,
   not a full round disk), fitting a circle to it is ill-conditioned: small
   point noise swings the fitted centre/radius wildly, sometimes far
   outside the frame entirely. This used to crash outright (see the two
   crash fixes below); it now refuses cleanly instead
   (`atlas_geo.py`: the `disk.sum() < 100` guard in `locate()`, and the
   `usable_centres`/`grid` guard against a degenerate matching window).
2. **The close-up fallback doesn't pick it up either.** `locate()` falls
   back to `locate_closeup()` on any full-disk failure, but the close-up
   blind search also comes back with 0 terrain matches on these frames —
   the combination of extreme foreshortening near the limb/pole and partial
   shadow near the terminator seems to be a harder matching problem than a
   typical tight crater crop.

## What's confirmed, so this is scoped correctly

- It is not a crash (both crash classes behind it are fixed and covered by
  regression tests — see `test_functional_geometry.py` and
  `test_closeup_search.py`).
- It is not a wrong answer: across the whole batch, 0 "solved but >1° from
  the Originals ground truth" results were seen (the per-file comparison in
  `scripts/report_testimages.py`). So the existing accept gates
  (`MAX_CLOSEUP_RMS_PX`, the `>= 15` match floor) are holding up; images in
  this class correctly refuse rather than confidently mislabel.

## If this is picked back up

Start from one of the three files above with
`python3 lunaratlas/lunaratlas.py locate <file>` and look at why the
close-up blind search's candidates all land near 0 terrain matches even
at scores of 0.3-0.4 — that's the open question, not the full-disk side
(which is already behaving as designed: refuse rather than guess).

## Resolution (2026-10-03)

The open question above had a plain answer: **terrain was never matched near
the limb.** Both the full-disk path and the close-up check put patches only at
r ≤ 0.88 of the disk radius (`usable_centres`). At 3000 mm the Moon is ~13 000
px across, and a frame holding the limb lies almost wholly outside that: 13 % of
the lit Moon in `2026-05-21-1941_9-Moon2__lapl3_ap902.tif` is inside 0.88. So
every candidate, the right one included, scored 0 matches.

What changed:

- `match_patches`/`usable_centres` take `rmax` (0.88 stays the default, for the
  full-disk fit); the close-up `verify` uses `VERIFY_RMAX = 0.97`.
- `atlas_closeup.limb_pose`: a close-up with a stretch of limb is placed from
  the arc before any blind search: `partial_pose` proposes the turn, each is
  checked by the close-up `verify` within ±2° and over `LIMB_RADII` (a shallow
  arc's radius is a few % off; the matches hold from 0.98 to 1.10 of the true
  one, but the turn must be right to ~1–2°). The gate is the arc's length, not
  its angle: a long-focus frame holds only 12–20° of limb.

Tried and left out: zeroing sky and night in the blind-search template (where
`normalise` lifts their noise to the strength of terrain). It did not rescue
`2013_0`, and it would have changed every terminator close-up's search.

Measured: `1941_9` located in 27 s (it was refused after 105 s); the solved
geometry puts the photo's own limb at 1.0004 of the radius, though the limb was
not used to solve it. `2013_0` (north polar limb) located in 22 s, 445 matches
(refused after 163 s).

Against the original code, back to back on 24 close-ups that already located
(12 with a limb in view): all 24 still locate; 13 come out identical. Five limb
panels now go through `limb_pose`, in 16–17 s instead of 24–53 s, and move by
0.01–0.18°. In every one of those, and in the search-path panels with a real
limb that moved 0.02–0.04° (more matches near the edge), the new geometry puts
the photo's own limb nearer the model's, e.g. 12.7 → 5.2 px on `1940_9`, 38.4 →
27.7 px on `2034_0`. One panel (`2011_8`) is 23 s slower: `limb_pose` tries and
declines before the search.

Not explained, and older than this: on the 2026-05-26 mosaic panels the photo's
limb lies 25–40 px outside the model's, with either version.

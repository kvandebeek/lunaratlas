# Limits

What LunarAtlas does not do, and where it is known to fall short. Everything here is measured, not
guessed.

## Large mosaics

Use classic TIFF for 16-bit images. BigTIFF is unsupported. Keep each side at or below 32,766 pixels
and the image at or below 400 megapixels. A smaller image may still need several gigabytes of memory
and temporary disk space. If the image exceeds a limit, export a smaller copy or crop in LunarMosaic
and keep your full-resolution original.

## It refuses rather than guesses

This is the design decision everything else follows from. Across a batch of 590+ test files there were
**zero** cases of "positioned confidently, but more than 1° from the truth". When the evidence is not
there, LunarAtlas says it cannot place the photo.

The cost is that some legitimate photos are refused. For those you can place the photo yourself from
landmarks you recognise (`lunaratlas.py align`, or **Place it by hand** in the app); it is then marked as
positioned by hand, never passed off as found.

## Long focal lengths

At 3000–4000 mm and beyond, the Moon is 12 000 px or more across, and a close-up is a small piece of it.
Two kinds of frame needed care, and both are now handled:

- **A frame with the Moon's edge in it.** The edge is then only a gently curved arc, and almost all of
  the terrain lies very close to the limb. LunarAtlas places such a frame from the arc itself, with the
  capture time, and checks it against the terrain right up to the edge. Two 3000 mm limb panels that
  used to be refused, one of them near the north pole, now locate in about 25 seconds.
- **A small region of interest.** A 640 × 480 crop at 4000 mm covers less than 100 km of the Moon. Such a
  frame is searched more finely. One that covers too little to search at all (under about 70 km across
  at its scale) is refused with that reason.

A frame of a featureless stretch of mare can still be impossible to place, at any focal length.

## Very thin crescents without a timestamp

Of one test set of 78 such images, 28 locate. The rest are close-ups with no capture time, and thin
crescents. A capture time helps a great deal here, because it fixes the lighting that the shape alone
cannot.

## Close-ups need a capture time

No exception. Without one there is no way to know how the Moon was lit or tilted. The name usually
provides it; `--time` or the app's question covers the rest.
See [Close-ups and your equipment](Close-ups-and-equipment).

## The unlit side is extrapolated

The smooth correction field is fitted on the sunlit terrain and extrapolated onto the night side, where
it can be off by up to about 4 pixels. That is why night-side names are hidden by default; `dim` and
`show` are there when you want them anyway.

## Bays and marshes inside a mare have no outline of their own

Clicking a mare, lake or marsh draws its real outline, from the LROC global mare map (Nelson et al. 2014),
which traces the lava itself. That map draws a bay that is part of a larger mare — Sinus Iridum in Mare
Imbrium, Sinus Medii, Palus Putredinis — as part of that mare, so those keep a small circle at their centre
rather than an invented boundary. Rilles and ridges are names at one point, and an elongated crater is drawn as
the circle the gazetteer's diameter gives.

## Landing-site positions are approximate

Good enough to point at the right place, not survey data.

## What it is not

- **Not a stacker, sharpener or mosaic builder.** Give it a finished picture.
  [LunarMosaic](https://github.com/kvandebeek/lunarmosaic) builds the mosaics; this annotates them.
- **Not a plate solver for the sky.** It positions a photo on the *Moon*, not among the stars.
- **Not an atlas of the far side.** It names what your photo shows, which is the Earth-facing hemisphere
  plus whatever libration brings into view.
- **Not a measurement instrument.** The km figures are good to the accuracy in [How it works](How-it-works)
  — around half a kilometre on a good mosaic — but they are derived from a fit, not from a survey.

## Platform caveat

Developed and measured on macOS (Apple silicon). Windows and Linux are tested automatically every week,
and every change gets a quick check, but they have had far less use on real hardware. If something is wrong there, please
[say so](https://github.com/kvandebeek/lunaratlas/issues).

# Club face artwork

One photograph per club family, drawn behind the strike dots on `/impact`.
Family names match `club_family()` in `src/shotledger/clubs.py` exactly, so
the lookup is a direct mapping with no translation table:

| File          | Covers                                  |
| ------------- | --------------------------------------- |
| `driver.jpg`  | Driver, 1W                              |
| `fairway.jpg` | Woods and hybrids (3W, 5W, 7W, 4H, U3…) |
| `iron.jpg`    | 3–9 iron                                |
| `wedge.jpg`   | PW, GW/AW, SW, LW, 50°/56°/60°          |

Putter and unrecognised clubs have no artwork by design: `club_family()`
returns `None` and the page falls back to the neutral millimetre grid rather
than showing a misleading substitute club.

## faces.json

The calibration that turns a photograph into a measuring instrument. Without
it the picture would be decoration and the dots would land at arbitrary
places, so `impact.py` refuses to use an entry it cannot parse.

| Key              | Meaning                                                      |
| ---------------- | ------------------------------------------------------------ |
| `file`           | Image filename in this directory                              |
| `image_px`       | `[width, height]` of that image                               |
| `centre_px`      | Where a centred strike lands, in image pixels                 |
| `px_per_mm`      | Scale: image pixels per millimetre of real club face          |
| `face_mm`        | `[width, height]` of the depicted striking face, millimetres  |
| `face_bounds_mm` | Face edges as signed mm from centre: `[left, top, right, bottom]` |
| `target_mm`      | Ideal strike as `[offset_mm, height_mm]` from centre, or absent |
| `target_note`    | What that target is, shown to the reader                      |
| `toe`            | Which side the toe is on; always `left` as shipped            |

To move a centre, edit `centre_px` **and** recompute `face_bounds_mm` as
`(face_edge_px − centre_px) / px_per_mm` for each edge; the test
`test_face_art_is_calibrated_for_every_club_family` checks the four bounds
still reconstruct `face_mm` and stay inside the image.

## centre_px is TrackMan's zero

The two axes are set on different grounds, and the difference matters if you
ever revisit them.

### Vertical: proven by the archive

A Pitching Wedge measured **25.1 mm below zero carried 104 yards**, so at
least 25.1 mm of face must exist below zero:

| Candidate zero | Face below it | Deepest strike | Verdict |
| -------------- | ------------- | -------------- | ------- |
| geometric centre | 26.0 mm     | 25.1 mm        | fits, 0.9 mm to spare |
| 4th groove       | 12.3 mm     | 25.1 mm        | would be under the sole |

So the vertical zero is the geometric face centre for **every** family, and
`face_bounds_mm` is symmetric top-to-bottom. Anchoring an iron or wedge lower
displaces every dot: 15% of the archive's wedge strikes would render below
the leading edge. Do not move this without redoing that containment sum.

That 0.9 mm margin is also the best evidence the **scale** is right. If
`px_per_mm` were off by even 5% the deepest strikes would either spill off the
sole or never reach it. `test_archive_strikes_fit_inside_every_face_we_draw`
keeps that property pinned.

### Horizontal: a judgement, not a proof

Driver and fairway are centred on the blade. **Iron and wedge are centred on
the groove field instead**, which sits a little heelward.

These two renders leave about 20 mm of ungrooved toe — far more than a real
iron, which leaves 3–6 mm — so the silhouette is a poor guide to where the
face is actually centred. Reading the grooved area as the face rather than
the whole blade changes the scale by only 2.6% (7.82 vs 7.62 px/mm), so the
validated millimetre calibration survives either reading, but it moves the
origin by 8.4 mm on the iron.

The strike data cannot settle it: offsets only reach ~60% of the way to the
heel edge, so both anchors contain every point. It is set to the groove
midpoint because that is what reads correctly over the artwork. The trade-off
is that archive iron strikes then read ~12 mm heelward of the blade middle
rather than ~3.6 mm. To revert, set `centre_x` back to the blade midpoint in
the calibration and recompute `face_bounds_mm`.

## target_mm is where the club should be struck

Separate from the origin. On an iron or wedge the ball should be delivered
around the **fourth groove up from the leading edge** — below centre and,
in these renders, heelward of it. It draws as a dashed blue ring and never
moves a dot.

Keeping the two apart is what makes the view useful: anchored at zero, the
archive's iron median is **+0.2 mm** and wedge **−2.3 mm**, which says the
strikes land near face centre and *above* the target. Anchoring on the target
instead would bake that gap into the origin and hide it.

Driver and fairway have no `target_mm`: centre is the target.

`px_per_mm` is derived from the heel-to-toe face width, the dimension that can
be measured most reliably. The renders are orthographic, so a single scale
serves both axes and the 16 mm centre ring draws as a true circle. `face_mm`
height is therefore a *consequence* of that scale, not a second independent
guess — the values it yields (55.4 / 33.0 / 45.4 / 52.0 mm for driver /
fairway / iron / wedge) are all realistic, which is what cross-checks the
calibration.

## Orientation

These are **right-handed** clubs viewed face-on: **toe left, heel right**,
matching TrackMan's own impact-location graphic. Stored `impact_offset` keeps
its TrackMan meaning, where positive is always toward the toe; only the
drawing direction changes. For a left-handed player both the artwork and the
offset axis flip together — flipping one without the other would put every toe
strike over the heel. `tests/js/impact_harness.mjs` pins this.

## Replacing or adding an image

1. Shoot or source the club face-on, filling the frame, on a near-black
   backdrop so it seams into the panel (`#0a0a0a`).
2. Crop out any watermark or label.
3. Measure the striking face's heel-to-toe span in image pixels and divide by
   the club's real face width in millimetres to get `px_per_mm`.
4. Record the face centre in image pixels as `centre_px`.
5. Run the suite: `test_face_art_is_calibrated_for_every_club_family` checks
   the numbers are self-consistent and that the asset exists.

Verify visually afterwards with `calibration.html` (served at
`/static/faces/calibration.html`): it reads this file live and overlays the
centre, rings and bounds on the real artwork. A calibration can be
arithmetically valid and still point at the wrong spot.

Its **Plot known strikes** box takes `offset,height` pairs in millimetres and
draws them, so you can check a specific coordinate without touching the
database — `0,0` must land exactly on the crosshair, `20,0` must sit toward
the toe.

## How the millimetres were validated

Three independent checks, none of which assume the others:

1. **Containment.** The deepest wedge strike in the archive is 25.1 mm below
   zero against 26.0 mm of available face — it approaches the leading edge
   without crossing it. A scale wrong by 5% would overshoot or fall short.
   Pinned by `test_archive_strikes_fit_inside_every_face_we_draw`.
2. **Smash factor falloff.** Mean smash declines monotonically with radial
   miss on every family (driver 1.481 → 1.375 from 0–5 mm out to 25–60 mm).
   Energy transfer peaks at the centre of percussion, so this is physical
   evidence that TrackMan's zero is the real sweet spot, independent of any
   artwork.
3. **Pixel round-trip.** Dots detected in a browser screenshot of eight real
   driver shots matched their stored millimetres to a **mean 0.15 mm, max
   0.18 mm** — under one pixel, i.e. anti-aliasing noise. This exercises
   payload, template, JS geometry and canvas together.

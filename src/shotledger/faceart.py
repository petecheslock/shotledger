"""Raster club-face images for the impact view.

The canvas starts from a shaded metal *image* of a representative club face
— one per family (driver, fairway wood/hybrid, iron, wedge) — instead of a
flat vector outline: a steel gradient, machined grooves, a satin sheen under
the crown, the head visible as a thin band around the face, and the hosel
with a short shaft at the heel.  Faces are drawn face-on, toe right, at a
fixed pixels-per-millimetre scale tied to the same millimetre geometry as
:mod:`shotledger.impact`, so the strike heat map and dots land exactly where
they belong on the metal.

These are honest renderings of a generic club face, not photographs of any
specific head.  :func:`ensure_assets` builds any missing or stale PNG into
``web/static/faces/`` once; every payload ships the image's scale and the
geometry signature it was rendered from (``face.art``), so the renderer and
the density clip can never disagree with the art.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from .impact import face_geometry

PPM = 12.0              # pixels per millimetre in the generated images
MARGIN_MM = 16.0        # transparent margin for off-face strikes and the shaft

_SHELL_TOP = (222, 230, 238)     # head band above the face (crown, lit)
_SHELL_BOTTOM = (150, 164, 179)  # head band below (sole, in shadow)
_FACE_HI = (204, 214, 224)       # face plate top (catches the light)
_FACE_LO = (143, 157, 172)       # face plate bottom (shadow toward the sole)
_OUTLINE = (71, 85, 105)         # matches the outline colour in impact.js

FAMILIES = ("driver", "fairway", "iron", "wedge")
_SAMPLE_CLUB = {"driver": "Driver", "fairway": "3 Wood",
                "iron": "7 Iron", "wedge": "50 Wedge"}


def face_polygon(face: dict, steps: int = 72) -> list[tuple[float, float]]:
    """Bézier silhouette sampled into a closed mm polygon (edge then top)."""
    def bez(p0, p1, p2, p3, t):
        mt = 1 - t
        return tuple(mt**3*a + 3*mt*mt*t*b + 3*mt*t*t*c + t**3*d
                     for a, b, c, d in zip(p0, p1, p2, p3))
    poly = []
    for curve in (face["curves"]["bottom"], face["curves"]["top"]):
        for k in range(steps + 1):
            poly.append(bez(*curve, k / steps))
    return poly


def _grow_up(poly, mm):
    """Silhouette offset outward, stronger where the edge faces up.

    The visible head band should be thick along the crown and thin at the
    leading edge (a face-on head shows crown, barely any sole), so the
    outward normal is weighted by how much it points up.
    """
    n = len(poly)
    out = []
    for i in range(n):
        px, py = poly[i]
        ax, ay = poly[(i - 1) % n]
        bx, by = poly[(i + 1) % n]
        tx, ty = bx - ax, by - ay                      # local tangent
        length = math.hypot(tx, ty) or 1.0
        nx, ny = ty / length, -tx / length             # outward (polygon CW)
        w = 0.35 + 0.65 * max(0.0, ny * 0.5 + 0.5)     # up-facing gets more
        out.append((px + nx * mm * w, py + ny * mm * w))
    return out


def _gradient_rgba(size, top, bottom, y0, y1):
    """Full-size RGBA image with a vertical gradient between pixel rows."""
    grad = Image.new("RGBA", size, (0, 0, 0, 0))
    pixels = grad.load()
    span = max(y1 - y0 - 1, 1)
    for y in range(max(y0, 0), min(y1, size[1])):
        t = (y - y0) / span
        row = tuple(int(a + (b - a) * t) for a, b in zip(top, bottom))
        for x in range(size[0]):
            pixels[x, y] = row + (255,)
    return grad


def _shade(img, mask, top, bottom, y0, y1):
    """Composite a clipped vertical gradient into ``img``."""
    grad = _gradient_rgba(img.size, top, bottom, y0, y1)
    clipped = Image.new("RGBA", img.size, (0, 0, 0, 0))
    clipped.paste(grad, (0, 0), mask)
    img.alpha_composite(clipped)


def render_family(family: str) -> Image.Image:
    """Render one representative face image (RGBA) for a club family."""
    face = face_geometry(_SAMPLE_CLUB[family])
    poly_mm = face_polygon(face)

    width = face["width_mm"] + 2 * MARGIN_MM
    height = (face["top_mm"] - face["bottom_mm"]) + 2 * MARGIN_MM
    img = Image.new("RGBA", (round(width * PPM), round(height * PPM)),
                    (0, 0, 0, 0))
    ox = (face["width_mm"] / 2 + MARGIN_MM) * PPM      # pixel x of face centre
    oy = (face["top_mm"] + MARGIN_MM) * PPM            # pixel y of face centre
    px = lambda poly: [(x * PPM + ox, oy - y * PPM) for x, y in poly]

    face_px = px(poly_mm)
    shell_px = px(_grow_up(poly_mm, 2.4))
    top_px = int(oy - round(face["top_mm"] * PPM))
    bottom_px = int(oy - round(face["bottom_mm"] * PPM))

    # --- Head shell: the body visible as a band around the face. ----------
    shell_mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(shell_mask).polygon(shell_px, fill=255)
    _shade(img, shell_mask, _SHELL_TOP, _SHELL_BOTTOM,
           top_px - round(3.0 * PPM), bottom_px + round(3.0 * PPM))

    # --- Face plate: steel gradient. ---------------------------------------
    face_mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(face_mask).polygon(face_px, fill=255)
    _shade(img, face_mask, _FACE_HI, _FACE_LO, top_px, bottom_px)
    x0, _, x1, _ = face_mask.getbbox()

    def clipped(layer: Image.Image) -> None:
        """alpha_composite ``layer`` through the face plate mask."""
        out = Image.new("RGBA", img.size, (0, 0, 0, 0))
        out.paste(layer, (0, 0), face_mask)
        img.alpha_composite(out)

    # --- Machining grain: faint horizontal lines across the plate. ---------
    grain = Image.new("RGBA", img.size, (0, 0, 0, 0))
    gl = ImageDraw.Draw(grain)
    for y in range(top_px, bottom_px, 4):
        gl.line([(x0, y), (x1, y)], fill=(255, 255, 255, 14))
        gl.line([(x0, y + 1), (x1, y + 1)], fill=(45, 60, 76, 12), width=1)
    clipped(grain)

    # --- Grooves: crisp dark lines with a bright crest, every 3.4 mm. ------
    # The lines span the plate's bounding box but are composited through the
    # face mask, so nothing paints above the crown or below the leading edge.
    if face["grooves"]:
        grooves = Image.new("RGBA", img.size, (0, 0, 0, 0))
        gd = ImageDraw.Draw(grooves)
        step = round(3.4 * PPM)
        y = top_px + step
        while y < bottom_px - 2:
            gd.line([(x0, y), (x1, y)], fill=(96, 111, 127, 170), width=3)
            gd.line([(x0, y + 3), (x1, y + 3)], fill=(242, 246, 250, 110), width=1)
            y += step
        clipped(grooves)

    # --- Satin sheen: soft light bar under the crown, blurred and clipped. -
    band = Image.new("L", img.size, 0)
    bar_top = top_px + round((bottom_px - top_px) * 0.10)
    ImageDraw.Draw(band).rectangle(
        [x0, bar_top, x1, bar_top + round((bottom_px - top_px) * 0.16)],
        fill=90)
    band = band.filter(ImageFilter.GaussianBlur(5))
    clipped_layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    clipped_layer.paste((255, 255, 255, 120), (0, 0), band)
    clipped(clipped_layer)

    # --- Hosel + shaft at the heel-top corner. ------------------------------
    # The hosel is drawn before the face outline strokes so the crisp face
    # edge crosses it; it overlaps the face corner by a pixel so they meet
    # without a seam.
    hosel = face["hosel"]
    if hosel:
        hw, hh = hosel["width_mm"] * PPM, hosel["height_mm"] * PPM
        hx = ox - face["width_mm"] / 2 * PPM
        hy = oy - face["curves"]["top"][3][1] * PPM
        draw = ImageDraw.Draw(img)

        # Shaft: a thick tapered steel rod leaning toe-ward from the boss,
        # with a bright specular streak down its length.
        sx, sy = hx + hw * 0.52, hy - hh + 2
        ex, ey = sx + 5.0 * PPM, sy - 13.0 * PPM
        dx, dy = ex - sx, ey - sy
        length = math.hypot(dx, dy)
        nx, ny = -dy / length, dx / length          # unit normal
        w_root, w_tip = 0.34 * PPM, 0.24 * PPM      # ferrule to tip taper
        draw.polygon([(sx + nx * w_root, sy + ny * w_root),
                      (ex + nx * w_tip, ey + ny * w_tip),
                      (ex - nx * w_tip, ey - ny * w_tip),
                      (sx - nx * w_root, sy - ny * w_root)],
                     fill=(146, 160, 175, 255))
        draw.line([(sx + nx * w_root * 0.45, sy + ny * w_root * 0.45),
                   (ex + nx * w_tip * 0.45, ey + ny * w_tip * 0.45)],
                  fill=(232, 238, 244, 235), width=max(2, round(0.10 * PPM)))

        # Hosel boss: a polished cylinder between shaft and heel corner.
        draw.polygon([(hx - hw * 0.10, hy + 2),
                      (hx - hw * 0.02, hy - hh),
                      (hx + hw * 0.98, hy - hh),
                      (hx + hw * 0.72, hy + 2)],
                     fill=(170, 184, 198, 255))
        draw.line([(hx + hw * 0.05, hy - hh + 3), (hx + hw * 0.90, hy - hh + 3)],
                  fill=(236, 241, 247, 210), width=3)

    # --- Strokes: crisp face outline, soft shell outline, inner shadow. ----
    stroke = Image.new("RGBA", img.size, (0, 0, 0, 0))
    sd = ImageDraw.Draw(stroke)
    sd.line(shell_px + [shell_px[0]], fill=(*_OUTLINE, 90), width=2)
    sd.line(face_px + [face_px[0]], fill=(*_OUTLINE, 210), width=2)
    img.alpha_composite(stroke)

    shadow = Image.new("L", img.size, 0)
    ImageDraw.Draw(shadow).line(face_px + [face_px[0]], fill=255, width=6)
    inner = Image.new("L", img.size, 0)
    inner.paste(shadow, (0, 3), face_mask)
    dark = Image.new("RGBA", img.size, (0, 0, 0, 0))
    dark.paste((35, 48, 62, 90), (0, 0), inner)
    img.alpha_composite(dark)
    return img


def geometry_signature() -> dict:
    """The geometry each rendered family image encodes."""
    out = {}
    for family, club in _SAMPLE_CLUB.items():
        f = face_geometry(club)
        out[family] = {
            "top_mm": f["top_mm"], "bottom_mm": f["bottom_mm"],
            "width_mm": f["width_mm"], "curves": f["curves"],
            "hosel": f["hosel"], "grooves": f["grooves"],
        }
    return out


def ensure_assets(static_dir: Path) -> dict:
    """Render missing/stale face images; return {family: {file, ppm, ...}}.

    ``static_dir`` is the package's ``web/static`` directory.  An image is
    rebuilt whenever its sidecar ``.json`` disagrees with the current face
    geometry, so a shipped ``face.art`` always matches its PNG.
    """
    faces_dir = static_dir / "faces"
    faces_dir.mkdir(parents=True, exist_ok=True)
    signatures = geometry_signature()
    assets = {}
    for family in FAMILIES:
        png = faces_dir / f"{family}.png"
        meta = faces_dir / f"{family}.json"
        wanted = {**signatures[family], "ppm": PPM, "margin_mm": MARGIN_MM}
        current = None
        if png.exists() and meta.exists():
            try:
                current = json.loads(meta.read_text())
            except (ValueError, OSError):
                current = None
        if current != wanted:
            render_family(family).save(png)
            meta.write_text(json.dumps(wanted, sort_keys=True))
        assets[family] = {"file": f"/static/faces/{family}.png",
                          "ppm": PPM, "margin_mm": MARGIN_MM,
                          # The geometry this exact PNG was rendered from:
                          # the renderer trusts the art only while these
                          # match the live face geometry in the payload.
                          "matches_geometry": True}
    return assets

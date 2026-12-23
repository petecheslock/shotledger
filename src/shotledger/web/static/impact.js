/* Club-face strikes drawn over a photograph of the matching club.
 *
 * The payload carries a millimetre calibration for the artwork (centre_px,
 * px_per_mm), so every dot is placed from measured values and the picture is
 * never merely decorative. The photos are right-handed clubs viewed face-on:
 * toe LEFT, heel right, which is the convention TrackMan uses. Positive
 * impact_offset means toe, so it is drawn toward the toe side -- leftward for
 * a right-hander, rightward (with the art mirrored) for a left-hander.
 *
 * Families with no artwork -- putter, unrecognised names -- fall back to the
 * neutral millimetre grid. Click a dot to open the shot. The mode toggle
 * switches between centre strikes (default) and all shots.
 */
(function () {
  "use strict";

  const PANEL_HEIGHT = 440;
  const PANEL_BG = "#0a0a0a";
  const DEFAULT_EXTENT_MM = 60;
  const DEFAULT_STEP_MM = 10;
  const DOT = "#ff7a18";          // strike marker, readable on dark art
  const DOT_FAINT = "rgba(255,122,24,.38)";
  const GUIDE = "rgba(226,232,240,.55)";
  const TARGET = "rgba(56,189,248,.95)";   // ideal strike point, not a strike

  function finite(value) {
    return typeof value === "number" && Number.isFinite(value);
  }

  /* Layout for the club-photo view: fit the artwork into the panel, then
   * express face centre and scale in panel pixels. `sign` folds handedness
   * into the x axis so callers never repeat the mirror logic. */
  function faceGeometry(width, face) {
    const [imgW, imgH] = face.image_px;
    const fit = Math.min(width / imgW, PANEL_HEIGHT / imgH);
    const drawW = imgW * fit, drawH = imgH * fit;
    const originX = (width - drawW) / 2, originY = (PANEL_HEIGHT - drawH) / 2;
    // Mirroring reflects the centre about the artwork's vertical midline.
    const cxImage = face.mirror ? imgW - face.centre_px[0] : face.centre_px[0];
    // Face edges in mm from centre. The box is NOT symmetric -- on an iron
    // the sweet spot sits near the fourth groove, low and heelward -- so the
    // guides are drawn from these edges rather than +/- half the face size.
    const [bl, bt, br, bb] = face.face_bounds_mm ||
      [-face.face_mm[0] / 2, -face.face_mm[1] / 2,
        face.face_mm[0] / 2, face.face_mm[1] / 2];
    return {
      kind: "face",
      drawW, drawH, originX, originY, fit,
      centreX: originX + cxImage * fit,
      centreY: originY + face.centre_px[1] * fit,
      scale: face.px_per_mm * fit,
      sign: face.mirror ? 1 : -1,   // positive offset is toe
      // toeMm/heelMm are sides of the picture, so they swap when mirrored.
      toeMm: Math.abs(bl), heelMm: Math.abs(br),
      upMm: Math.abs(bt), downMm: Math.abs(bb),
    };
  }

  // Equal x/y scale in pixels per mm, the grid centred in the panel.
  function gridGeometry(width, payload) {
    const grid = payload.grid || {};
    const extent = finite(grid.extent_mm) ? grid.extent_mm : DEFAULT_EXTENT_MM;
    const padMm = extent * 0.25;   // room for the Heel/Toe/High/Low labels
    const span = 2 * (extent + padMm);
    return {
      kind: "grid",
      extent,
      scale: (Math.min(width, PANEL_HEIGHT) - 24) / span,
      step: finite(grid.step_mm) ? grid.step_mm : DEFAULT_STEP_MM,
      centreX: width / 2,
      centreY: PANEL_HEIGHT / 2,
      sign: payload.face && payload.face.mirror ? 1 : -1,
      // the grid is symmetric, so every reach is the same
      toeMm: extent, heelMm: extent, upMm: extent, downMm: extent,
    };
  }

  /* How far the depicted face reaches on each side of the panel, in pixels.
   * Toe and heel are physical sides of the club, so which screen edge each
   * lands on depends on handedness. */
  function reach(view) {
    const toe = view.toeMm * view.scale, heel = view.heelMm * view.scale;
    return {
      left: view.sign > 0 ? heel : toe,
      right: view.sign > 0 ? toe : heel,
      up: view.upMm * view.scale,
      down: view.downMm * view.scale,
    };
  }

  function geometry(width, payload, image) {
    return payload.face && image
      ? faceGeometry(width, payload.face)
      : gridGeometry(width, payload);
  }

  // Panel x for an offset in millimetres, honouring toe side and handedness.
  function screenX(view, offsetMm) {
    return view.centreX + view.sign * offsetMm * view.scale;
  }

  function drawPhoto(ctx, view, image) {
    ctx.save();
    if (view.sign > 0) {           // left-handed: reflect the right-handed art
      ctx.translate(view.originX * 2 + view.drawW, 0);
      ctx.scale(-1, 1);
    }
    ctx.drawImage(image, view.originX, view.originY, view.drawW, view.drawH);
    ctx.restore();
  }

  /* Dashed crosshairs through the calculated face centre, bounded by the
   * depicted face rather than the whole canvas, so the lines read as part of
   * the club and not as a graticule over the whole panel. */
  function drawCrosshairs(ctx, view) {
    const r = reach(view);
    ctx.save();
    ctx.setLineDash([6, 5]);
    ctx.strokeStyle = GUIDE;
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(view.centreX, view.centreY - r.up);
    ctx.lineTo(view.centreX, view.centreY + r.down);
    ctx.moveTo(view.centreX - r.left, view.centreY);
    ctx.lineTo(view.centreX + r.right, view.centreY);
    ctx.stroke();
    ctx.restore();
  }

  function drawGrid(ctx, view, width) {
    ctx.fillStyle = "#f8fafc";
    ctx.fillRect(0, 0, width, PANEL_HEIGHT);

    const half = (view.extent + view.extent * 0.25) * view.scale;
    ctx.fillStyle = "#eef2f6";
    ctx.fillRect(view.centreX - half, view.centreY - half, half * 2, half * 2);

    ctx.strokeStyle = "rgba(148, 163, 184, .35)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    for (let mm = -view.extent; mm <= view.extent; mm += view.step) {
      ctx.moveTo(view.centreX + mm * view.scale, view.centreY - view.extent * view.scale);
      ctx.lineTo(view.centreX + mm * view.scale, view.centreY + view.extent * view.scale);
      ctx.moveTo(view.centreX - view.extent * view.scale, view.centreY - mm * view.scale);
      ctx.lineTo(view.centreX + view.extent * view.scale, view.centreY - mm * view.scale);
    }
    ctx.stroke();

    ctx.strokeStyle = "#94a3b8";
    ctx.beginPath();
    ctx.moveTo(view.centreX, view.centreY - view.extent * view.scale);
    ctx.lineTo(view.centreX, view.centreY + view.extent * view.scale);
    ctx.moveTo(view.centreX - view.extent * view.scale, view.centreY);
    ctx.lineTo(view.centreX + view.extent * view.scale, view.centreY);
    ctx.stroke();
  }

  /* Where the club should be struck, when that is not the centre: on an iron
   * or wedge, around the fourth groove up. Drawn as a distinct dashed ring so
   * it never reads as a strike, and plotted through screenX so it mirrors
   * with everything else for a left-hander. */
  function drawTarget(ctx, view, face) {
    const target = face && face.target_mm;
    if (!target) return;
    const [offsetMm, heightMm] = target;
    if (!finite(offsetMm) || !finite(heightMm)) return;
    const x = screenX(view, offsetMm);
    const y = view.centreY - heightMm * view.scale;
    const r = 8 * view.scale;        // 8 mm: a club-length-agnostic target
    ctx.save();
    ctx.strokeStyle = TARGET;
    ctx.lineWidth = 1.5;
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.arc(x, y, r, 0, Math.PI * 2);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.beginPath();                 // a small cross marks the exact point
    ctx.moveTo(x - 5, y); ctx.lineTo(x + 5, y);
    ctx.moveTo(x, y - 5); ctx.lineTo(x, y + 5);
    ctx.stroke();
    ctx.restore();
  }

  function drawCentreRing(ctx, view, radiusMm, onPhoto) {
    if (!finite(radiusMm)) return;
    ctx.strokeStyle = onPhoto ? "rgba(255,255,255,.62)" : "#1f6fb2";
    ctx.lineWidth = 1.5;
    ctx.beginPath();
    ctx.arc(view.centreX, view.centreY, radiusMm * view.scale, 0, Math.PI * 2);
    ctx.stroke();
  }

  /* Heel/Toe/High/Low read off the geometry, so they follow the mirror
   * instead of being hard-coded to a side. */
  function drawLabels(ctx, view, onPhoto) {
    const r = reach(view);
    ctx.font = "12px sans-serif";
    ctx.textAlign = "center";
    // On a photo a label can land on black backdrop or bright chrome within
    // the same frame, so it carries a dark halo rather than one flat colour.
    const label = (text, x, y) => {
      if (onPhoto) {
        ctx.lineWidth = 3;
        ctx.strokeStyle = "rgba(0,0,0,.75)";
        ctx.strokeText(text, x, y);
      }
      ctx.fillStyle = onPhoto ? "#f1f5f9" : "#526577";
      ctx.fillText(text, x, y);
    };
    const toeRight = view.sign > 0;
    label(toeRight ? "Heel" : "Toe", view.centreX - r.left - 24, view.centreY + 4);
    label(toeRight ? "Toe" : "Heel", view.centreX + r.right + 24, view.centreY + 4);
    label("High", view.centreX, view.centreY - r.up - 10);
    label("Low", view.centreX, view.centreY + r.down + 18);
  }

  function drawDots(ctx, view, points, radiusMm) {
    points.forEach(p => {
      if (!finite(p.offset_mm) || !finite(p.height_mm)) return;
      const centre = p.radial_mm <= radiusMm;
      ctx.beginPath();
      ctx.arc(screenX(view, p.offset_mm),
              view.centreY - p.height_mm * view.scale,
              centre ? 5 : 4, 0, Math.PI * 2);
      ctx.fillStyle = centre ? DOT : DOT_FAINT;
      ctx.fill();
      ctx.strokeStyle = "rgba(0,0,0,.55)";
      ctx.lineWidth = 1;
      ctx.stroke();
    });
  }

  function activePoints(payload, state) {
    return payload.points.filter(p =>
      finite(p.offset_mm) && finite(p.height_mm) &&
      (state.mode === "all" || p.radial_mm <= payload.centre_radius_mm));
  }

  function draw(canvas, payload, state) {
    if (!canvas || !payload) return;
    const bounds = canvas.getBoundingClientRect();
    const width = Math.max(1, Math.round(bounds.width || canvas.clientWidth || 640));
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(width * ratio);
    canvas.height = Math.round(PANEL_HEIGHT * ratio);
    canvas.style.height = `${PANEL_HEIGHT}px`;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, PANEL_HEIGHT);

    const image = state.image;
    const view = geometry(width, payload, image);
    const onPhoto = view.kind === "face";
    if (onPhoto) {
      ctx.fillStyle = PANEL_BG;
      ctx.fillRect(0, 0, width, PANEL_HEIGHT);
      drawPhoto(ctx, view, image);
      drawCrosshairs(ctx, view);
    } else {
      drawGrid(ctx, view, width);
    }
    drawCentreRing(ctx, view, payload.centre_radius_mm, onPhoto);
    drawTarget(ctx, view, payload.face);
    drawLabels(ctx, view, onPhoto);
    drawDots(ctx, view, activePoints(payload, state), payload.centre_radius_mm);
    canvas.dataset.orientation = payload.orientation.x + "; " + payload.orientation.y;
  }

  window.initImpactMap = function (canvas, payload) {
    if (!canvas || !payload || !payload.points.length) return;
    const state = { mode: payload.mode === "all" ? "all" : "centre", image: null };

    function syncControls(toggles) {
      toggles.forEach(button =>
        button.classList.toggle("active", button.dataset.toggle === state.mode));
    }
    function refresh() {
      draw(canvas, payload, state);
    }

    const toggles = Array.from(document.querySelectorAll("#impact-toggles button"));
    toggles.forEach(button => {
      button.addEventListener("click", () => {
        if (button.dataset.toggle === "centre" || button.dataset.toggle === "all")
          state.mode = button.dataset.toggle;
        syncControls(toggles);
        refresh();
      });
    });
    syncControls(toggles);
    refresh();   // dots render immediately; the photo repaints when it lands

    // A failed or slow image must never hide the strikes, so the grid draws
    // first and the photo is an enhancement layered on arrival.
    if (payload.face && payload.face.url) {
      const image = new Image();
      image.addEventListener("load", () => { state.image = image; refresh(); });
      image.addEventListener("error", () => { state.image = null; refresh(); });
      image.src = payload.face.url;
    }

    if (typeof ResizeObserver === "function") {
      let previousWidth = canvas.clientWidth;
      const observer = new ResizeObserver(() => {
        if (canvas.clientWidth !== previousWidth) {
          previousWidth = canvas.clientWidth;
          refresh();
        }
      });
      observer.observe(canvas);
    }

    canvas.addEventListener("click", event => {
      const rect = canvas.getBoundingClientRect();
      const view = geometry(rect.width, payload, state.image);
      const x = event.clientX - rect.left, y = event.clientY - rect.top;
      let nearest = null, distance = 12;
      activePoints(payload, state).forEach(p => {
        const px = screenX(view, p.offset_mm);
        const py = view.centreY - p.height_mm * view.scale;
        const d = Math.hypot(px - x, py - y);
        if (d <= distance) { nearest = p; distance = d; }
      });
      if (nearest && typeof window.openShotPanel === "function") {
        window.openShotPanel(nearest.shot_id, nearest.report_id);
      }
    });
  };
}());

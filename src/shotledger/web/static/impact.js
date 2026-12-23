/* Club-face strikes drawn on a representative club face.
 *
 * Three silhouettes, the right *shape* per club family (typical published
 * face dimensions — not a specific model's CAD), drawn face-on with the toe
 * right: a big rounded-triangular pear for the driver, a lower rounded
 * square for woods/hybrids, and a classic iron/wedge face — straight top
 * line tilted up to the toe, hosel socket at the heel, leading edge rising
 * heel→toe.  TrackMan's zero sits at the face centre (centre of gravity),
 * which is low in the face, so the crown is drawn taller than the sole.
 * Density (default) colours a server-computed grid that is Gaussian-smoothed
 * and clipped to the face outline; raw-dot mode plots one dot per strike.
 * Off-face strikes are faded dots outside the outline.  The plate itself is
 * a shaded raster image (server-generated metal texture: gradient, grooves,
 * satin sheen, hosel and shaft) drawn under the heat map at the live mm
 * scale, with the vector face as fallback until the image loads.  This
 * release is visually gated: browser and interactive accessibility checks
 * are automated as far as this environment allows (see tests).
 */
(function () {
  "use strict";

  const PANEL_HEIGHT = 440;
  const DEFAULT_PAD_MM = 12;

  function finite(value) {
    return typeof value === "number" && Number.isFinite(value);
  }

  function rampColor(ramp, value) {
    // Piecewise-linear interpolation over [[stop, [r, g, b]], ...].
    const v = Math.max(0, Math.min(1, value));
    let lo = ramp[0], hi = ramp[ramp.length - 1];
    for (let i = 0; i < ramp.length - 1; i++) {
      if (v >= ramp[i][0] && v <= ramp[i + 1][0]) { lo = ramp[i]; hi = ramp[i + 1]; break; }
    }
    const span = hi[0] - lo[0] || 1;
    const t = (v - lo[0]) / span;
    const mix = (a, b) => Math.round(a + (b - a) * t);
    return [mix(lo[1][0], hi[1][0]), mix(lo[1][1], hi[1][1]), mix(lo[1][2], hi[1][2])];
  }

  // Equal x/y scale in pixels per mm, the whole face (plus a margin for
  // off-face strikes) centred in the panel.
  function geometry(width, payload) {
    const face = payload.face || {};
    const top = finite(face.top_mm) ? face.top_mm : 36;
    const bottom = finite(face.bottom_mm) ? face.bottom_mm : -36;
    const halfWidth = (finite(face.width_mm) ? face.width_mm : 72) / 2;
    const pad = finite(face.pad_mm) ? face.pad_mm : DEFAULT_PAD_MM;
    const spanX = 2 * (halfWidth + pad);
    const spanY = (top - bottom) + 2 * pad;
    const scale = (Math.min(width, PANEL_HEIGHT) - 88) / Math.max(spanX, spanY);
    return {
      scale,
      halfWidth, top, bottom,
      face,
      centreX: width / 2,
      // Pin TrackMan's zero where it sits inside the drawn face.
      centreY: PANEL_HEIGHT / 2 + ((top + bottom) / 2) * scale,
    };
  }

  // Face silhouette: cubic Béziers from the payload (`bottom` heel→toe,
  // `top` toe→heel, millimetres): a rounded pear for woods, straight-edged
  // for irons.  Falls back to a plain trapezoid if the payload predates the
  // curve metadata.
  function traceFace(ctx, view) {
    const {scale, centreX, centreY, halfWidth, top} = view;
    const px = mm => centreX + mm * scale;
    const py = mm => centreY - mm * scale;
    const curves = (view.face || {}).curves;
    ctx.beginPath();
    if (curves && curves.bottom && curves.top) {
      const b = curves.bottom, t = curves.top;
      ctx.moveTo(px(b[0][0]), py(b[0][1]));
      ctx.bezierCurveTo(px(b[1][0]), py(b[1][1]), px(b[2][0]), py(b[2][1]),
                        px(b[3][0]), py(b[3][1]));
      ctx.lineTo(px(t[0][0]), py(t[0][1]));
      ctx.bezierCurveTo(px(t[1][0]), py(t[1][1]), px(t[2][0]), py(t[2][1]),
                        px(t[3][0]), py(t[3][1]));
      ctx.closePath();
      return;
    }
    const cut = 0.25 * halfWidth;
    ctx.moveTo(px(-halfWidth), py(-0.5 - 0.125 * halfWidth));
    ctx.lineTo(px(halfWidth), py(-0.5 + 0.125 * halfWidth));
    for (let a = -Math.PI / 2; a <= Math.PI / 2; a += Math.PI / 12)
      ctx.lineTo(px(halfWidth - cut) + cut * scale * Math.cos(a),
                 py(top) + cut * scale * Math.sin(a));
    ctx.lineTo(px(-halfWidth), py(top));
    ctx.closePath();
  }

  function clipFace(ctx, view) {
    traceFace(ctx, view);
    ctx.clip();
  }

  // Raster face image cache: the server ships a shaded metal face per family
  // (face.art).  It covers exactly face.width_mm x (top - bottom) plus a
  // margin, drawn at art.ppm pixels per millimetre with the face centre at
  // (margin + width/2, margin + top) in image pixels.  Drawn at the live view
  // scale, so art mm and payload mm coincide.  A family is drawn from the
  // image only after the picture has loaded; until then (and if it fails)
  // the vector face below paints, so the panel is never blank.
  const artCache = new Map();   // family -> {img, ok}

  function artRect(view) {
    const art = (view.face || {}).art;
    if (!art || !finite(art.ppm) || art.ppm <= 0) return null;
    const margin = finite(art.margin_mm) ? art.margin_mm : 0;
    const wMm = view.face.width_mm + 2 * margin;
    const hMm = (view.top - view.bottom) + 2 * margin;
    return {
      x: view.centreX - (view.face.width_mm / 2 + margin) * view.scale,
      y: view.centreY - (view.top + margin) * view.scale,
      w: wMm * view.scale,
      h: hMm * view.scale,
    };
  }

  function loadArt(face, repaint) {
    const art = face.art;
    const family = face.family;
    if (!art || !art.file || !family) return null;
    let entry = artCache.get(family);
    if (!entry) {
      entry = {img: null, ok: false, requested: false};
      artCache.set(family, entry);
    }
    if (!entry.requested) {
      entry.requested = true;
      const img = new Image();
      img.onload = () => { entry.img = img; entry.ok = true; repaint(); };
      img.onerror = () => { entry.ok = false; };
      img.src = art.file;
    }
    return entry.ok ? entry.img : null;
  }

  function drawFace(ctx, view, payload, width, repaint) {
    ctx.fillStyle = "#f8fafc";
    ctx.fillRect(0, 0, width, PANEL_HEIGHT);

    // Photoreal metal face image, when available and it matches geometry.
    const art = (view.face || {}).art;
    const img = loadArt(view.face, repaint);
    const rect = artRect(view);
    if (img && rect) {
      ctx.drawImage(img, rect.x, rect.y, rect.w, rect.h);
      drawOverlays(ctx, view, payload, width, {fromImage: true});
      return;
    }

    // Hosel: the socket where the shaft enters at the heel corner.  Part of
    // the head, not the striking face.  It attaches to the face's actual
    // heel-top point (the crown corner, below the crown apex on woods) and
    // is painted before the face so they always meet seamlessly.
    const hosel = (view.face || {}).hosel;
    if (hosel && finite(hosel.width_mm) && finite(hosel.height_mm)) {
      const heelTop = (view.face.curves || {}).top;
      const hyMm = heelTop ? heelTop[3][1] : view.top;
      const hw = hosel.width_mm * view.scale, hh = hosel.height_mm * view.scale;
      const hx = view.centreX - view.halfWidth * view.scale;   // heel line
      const hy = view.centreY - hyMm * view.scale;             // heel-top point
      ctx.beginPath();
      ctx.moveTo(hx, hy);
      ctx.lineTo(hx - hw * 0.15, hy - hh);
      ctx.lineTo(hx + hw * 0.85, hy - hh);
      ctx.lineTo(hx + hw * 0.45, hy);
      ctx.closePath();
      ctx.fillStyle = "#c3cfda";
      ctx.fill();
      ctx.strokeStyle = "#475569";
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    // Metal face.
    traceFace(ctx, view);
    ctx.fillStyle = "#dde5ec";
    ctx.fill();
    drawOverlays(ctx, view, payload, width, {fromImage: false});
  }

  // Grain, grid and axes on the plate.  The raster image already carries
  // its own grooves and machining grain, so only the reference grid, axes
  // and centre ring are drawn over it.
  function drawOverlays(ctx, view, payload, width, opts) {
    const face = payload.face || {};

    ctx.save();
    clipFace(ctx, view);

    if (!opts.fromImage) {
      // Grooves: horizontal lines, drawn for every family that has them.
      if (face.grooves !== false) {
        ctx.strokeStyle = "#c6d2dc";
        ctx.lineWidth = 1;
        ctx.beginPath();
        for (let mm = Math.ceil(view.bottom); mm <= view.top; mm += 3) {
          ctx.moveTo(view.centreX - view.halfWidth * view.scale, view.centreY - mm * view.scale);
          ctx.lineTo(view.centreX + view.halfWidth * view.scale, view.centreY - mm * view.scale);
        }
        ctx.stroke();
      }
    }

    // 10 mm reference grid, clipped to the face.
    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(148, 163, 184, .35)";
    ctx.beginPath();
    for (let mm = -60; mm <= 60; mm += 10) {
      ctx.moveTo(view.centreX + mm * view.scale, view.centreY - view.top * view.scale);
      ctx.lineTo(view.centreX + mm * view.scale, view.centreY - view.bottom * view.scale);
      ctx.moveTo(view.centreX - view.halfWidth * view.scale, view.centreY - mm * view.scale);
      ctx.lineTo(view.centreX + view.halfWidth * view.scale, view.centreY - mm * view.scale);
    }
    ctx.stroke();

    // Axes through TrackMan's calculated face centre.
    ctx.strokeStyle = "#94a3b8";
    ctx.beginPath();
    ctx.moveTo(view.centreX, view.centreY - view.top * view.scale);
    ctx.lineTo(view.centreX, view.centreY - view.bottom * view.scale);
    ctx.moveTo(view.centreX - view.halfWidth * view.scale, view.centreY);
    ctx.lineTo(view.centreX + view.halfWidth * view.scale, view.centreY);
    ctx.stroke();
    ctx.restore();

    // Centre-strike ring.
    const radius = payload.centre_radius_mm;
    if (finite(radius)) {
      ctx.strokeStyle = "#1f6fb2";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(view.centreX, view.centreY, radius * view.scale, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Face outline on top of everything it clips (the raster art already
    // carries its own edge line, so it gets a lighter one).
    traceFace(ctx, view);
    ctx.strokeStyle = opts.fromImage ? "rgba(71, 85, 105, .55)" : "#475569";
    ctx.lineWidth = 2;
    ctx.stroke();

    // Direct labels: where the face parts are.
    ctx.fillStyle = "#526577";
    ctx.font = "12px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("Heel", view.centreX - view.halfWidth * view.scale - 22, view.centreY + 4);
    ctx.fillText("Toe", view.centreX + view.halfWidth * view.scale + 20, view.centreY + 4);
    ctx.fillText("High", view.centreX, view.centreY - view.top * view.scale - 8);
    ctx.fillText("Low", view.centreX, view.centreY - view.bottom * view.scale + 16);
    ctx.fillText(`Representative ${face.family || ""} face · ${face.width_mm || ""} × ` +
                 `${face.height_mm || ""} mm · ${radius} mm centre-strike circle`,
                 view.centreX, PANEL_HEIGHT - 12);
  }

  // Closed polygon (panel px) through the silhouette control points: the
  // straight chord hull the server used to zero density cells, so cells at
  // or outside it are never painted even where the Bézier bulges a pixel
  // past the chord.
  function faceHullPath(ctx, view) {
    const curves = (view.face || {}).curves;
    if (!curves || !curves.bottom || !curves.top) return false;
    const px = mm => view.centreX + mm * view.scale;
    const py = mm => view.centreY - mm * view.scale;
    const poly = curves.bottom.concat(curves.top);
    ctx.beginPath();
    poly.forEach(([x, y], i) => i ? ctx.lineTo(px(x), py(y)) : ctx.moveTo(px(x), py(y)));
    ctx.closePath();
    return true;
  }

  function drawDensity(ctx, view, payload, width) {
    const density = payload.density;
    if (!density) return;
    const {cols, rows, cell_mm: cell, left_mm: left, top_mm: top, values} = density;
    const {scale, centreX, centreY} = view;
    const ramp = payload.ramp && payload.ramp.length ? payload.ramp
      : [[0, [214, 228, 240]], [0.3, [74, 144, 217]], [0.55, [56, 183, 152]],
         [0.75, [245, 197, 66]], [1, [215, 38, 61]]];

    ctx.save();
    clipFace(ctx, view);
    if (faceHullPath(ctx, view)) ctx.clip();
    values.forEach((value, index) => {
      if (!(value > 0.1)) return;   // the ramp's cool end must not wash the plate
      const row = Math.floor(index / cols), col = index % cols;
      const x = centreX + (left + col * cell) * scale;
      const y = centreY - (top - row * cell) * scale;
      const [r, g, b] = rampColor(ramp, value);
      ctx.fillStyle = `rgb(${r},${g},${b})`;
      const size = cell * scale + 1;   // overlap by 1px: no hairline seams
      ctx.fillRect(x, y, size, size);
    });
    ctx.restore();
    drawLegend(ctx, ramp, width);
  }

  // Legend for the heat colours: blue where hits are rare, red where they
  // are most frequent.
  function drawLegend(ctx, ramp, width) {
    const barW = 120, barH = 10;
    const x0 = width - barW - 24, y0 = 24;
    for (let i = 0; i < barW; i++) {
      const [r, g, b] = rampColor(ramp, i / (barW - 1));
      ctx.fillStyle = `rgb(${r},${g},${b})`;
      ctx.fillRect(x0 + i, y0, 1, barH);
    }
    ctx.strokeStyle = "#94a3b8";
    ctx.lineWidth = 1;
    ctx.strokeRect(x0, y0, barW, barH);
    ctx.fillStyle = "#526577";
    ctx.font = "11px sans-serif";
    ctx.textAlign = "left";
    ctx.fillText("fewer hits", x0, y0 + barH + 14);
    ctx.textAlign = "right";
    ctx.fillText("more hits", x0 + barW, y0 + barH + 14);
  }

  function drawDots(ctx, view, points, style, faceRadiusMm) {
    const {scale, centreX, centreY, halfWidth, top, bottom} = view;
    points.forEach(p => {
      if (!finite(p.offset_mm) || !finite(p.height_mm)) return;
      const onFace = Math.abs(p.offset_mm) <= halfWidth &&
                     p.height_mm >= bottom && p.height_mm <= top;
      ctx.beginPath();
      ctx.arc(centreX + p.offset_mm * scale, centreY - p.height_mm * scale,
              style.radius, 0, Math.PI * 2);
      ctx.fillStyle = onFace ? style.fill : style.outsideFill || style.fill;
      ctx.fill();
      if (style.stroke) {
        ctx.strokeStyle = style.stroke;
        ctx.lineWidth = style.strokeWidth || 1;
        ctx.stroke();
      }
    });
    void faceRadiusMm;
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

    const view = geometry(width, payload);
    drawFace(ctx, view, payload, width, () => draw(canvas, payload, state));
    if (state.density) drawDensity(ctx, view, payload, width);
    if (state.dots)
      drawDots(ctx, view, activePoints(payload, state),
               {radius: 4, fill: "rgba(31,111,178,.85)",
                outsideFill: "rgba(31,111,178,.35)", stroke: "#ffffff", strokeWidth: 1});
    canvas.dataset.orientation = payload.orientation.x + "; " + payload.orientation.y;
  }

  window.initImpactMap = function (canvas, payload) {
    if (!canvas || !payload || !payload.points.length) return;
    // Density is the default only when the server said the grid is ready;
    // sparse clubs open in raw-dot mode instead of a lonely smear.
    const state = {
      mode: payload.mode === "all" ? "all" : "centre",
      density: payload.density_status === "gated",
      dots: payload.density_status !== "gated",
    };

    function syncControls(toggles) {
      toggles.forEach(button => {
        const on = button.dataset.toggle === "density" ? state.density : state.dots;
        button.classList.toggle("active", on);
        button.setAttribute("aria-pressed", on ? "true" : "false");
      });
      const note = document.getElementById("impact-density-note");
      if (note) note.hidden = !state.density;
    }
    function refresh() {
      // A mode switch keeps the layers but re-renders dots for the new set;
      // the density grid itself is always centre-strike based.
      draw(canvas, payload, state);
    }

    const toggles = Array.from(document.querySelectorAll("#impact-toggles button"));
    toggles.forEach(button => {
      button.addEventListener("click", () => {
        const key = button.dataset.toggle;
        if (key === "density" || key === "dots") {
          if (key === state.density && key === state.dots) return;  // never both off…
          state[key] = !state[key];
          if (!state.density && !state.dots) state[key === "density" ? "dots" : "density"] = true;
        } else if (key === "mode") {
          state.mode = state.mode === "centre" ? "all" : "centre";
        }
        syncControls(toggles);
        refresh();
      });
    });
    syncControls(toggles);
    refresh();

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
      const view = geometry(rect.width, payload);
      const x = event.clientX - rect.left, y = event.clientY - rect.top;
      let nearest = null, distance = 12;
      activePoints(payload, state).forEach(p => {
        const px = view.centreX + p.offset_mm * view.scale;
        const py = view.centreY - p.height_mm * view.scale;
        const d = Math.hypot(px - x, py - y);
        if (d <= distance) { nearest = p; distance = d; }
      });
      if (nearest && typeof window.openShotPanel === "function") {
        window.openShotPanel(nearest.shot_id, nearest.report_id);
      }
    });
  };

  // Exposed for tests: the density colour ramp used by the canvas.
  window.impactRampColor = rampColor;
}());

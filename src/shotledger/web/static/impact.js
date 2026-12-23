/* Club-face strikes drawn on a neutral millimetre coordinate field.
 *
 * There is deliberately no club-head outline: the plate is a plain
 * measurement grid centred on TrackMan's calculated face centre, with the
 * solid circle marking the 16 mm centre-strike radius.  Heel is left, toe is
 * right, high is up, low is down; one dot per strike, click a dot to open
 * the shot.  Mode toggles between centre strikes (default) and all shots.
 */
(function () {
  "use strict";

  const PANEL_HEIGHT = 440;
  const DEFAULT_EXTENT_MM = 60;
  const DEFAULT_STEP_MM = 10;

  function finite(value) {
    return typeof value === "number" && Number.isFinite(value);
  }

  // Equal x/y scale in pixels per mm, the grid centred in the panel.
  function geometry(width, payload) {
    const grid = payload.grid || {};
    const extent = finite(grid.extent_mm) ? grid.extent_mm : DEFAULT_EXTENT_MM;
    const padMm = extent * 0.25;   // room for the Heel/Toe/High/Low labels
    const span = 2 * (extent + padMm);
    const scale = (Math.min(width, PANEL_HEIGHT) - 24) / span;
    return {
      scale, extent,
      step: finite(grid.step_mm) ? grid.step_mm : DEFAULT_STEP_MM,
      centreX: width / 2,
      centreY: PANEL_HEIGHT / 2,
    };
  }

  function drawGrid(ctx, view, payload) {
    ctx.fillStyle = "#f8fafc";
    ctx.fillRect(0, 0, ctx.canvas.clientWidth || 640, PANEL_HEIGHT);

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

    // Axes through TrackMan's calculated face centre.
    ctx.strokeStyle = "#94a3b8";
    ctx.beginPath();
    ctx.moveTo(view.centreX, view.centreY - view.extent * view.scale);
    ctx.lineTo(view.centreX, view.centreY + view.extent * view.scale);
    ctx.moveTo(view.centreX - view.extent * view.scale, view.centreY);
    ctx.lineTo(view.centreX + view.extent * view.scale, view.centreY);
    ctx.stroke();

    // Centre-strike radius.
    const radius = payload.centre_radius_mm;
    if (finite(radius)) {
      ctx.strokeStyle = "#1f6fb2";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(view.centreX, view.centreY, radius * view.scale, 0, Math.PI * 2);
      ctx.stroke();
    }

    // Direct labels: the two axes that matter.
    ctx.fillStyle = "#526577";
    ctx.font = "12px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText("Heel", view.centreX - view.extent * view.scale - 26, view.centreY + 4);
    ctx.fillText("Toe", view.centreX + view.extent * view.scale + 24, view.centreY + 4);
    ctx.fillText("High", view.centreX, view.centreY - view.extent * view.scale - 8);
    ctx.fillText("Low", view.centreX, view.centreY + view.extent * view.scale + 16);
  }

  function drawDots(ctx, view, points, radiusMm) {
    points.forEach(p => {
      if (!finite(p.offset_mm) || !finite(p.height_mm)) return;
      const centre = p.radial_mm <= radiusMm;
      ctx.beginPath();
      ctx.arc(view.centreX + p.offset_mm * view.scale,
              view.centreY - p.height_mm * view.scale,
              centre ? 5 : 4, 0, Math.PI * 2);
      ctx.fillStyle = centre ? "rgba(31,111,178,.85)" : "rgba(31,111,178,.35)";
      ctx.fill();
      ctx.strokeStyle = "#ffffff";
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

    const view = geometry(width, payload);
    drawGrid(ctx, view, payload);
    drawDots(ctx, view, activePoints(payload, state), payload.centre_radius_mm);
    canvas.dataset.orientation = payload.orientation.x + "; " + payload.orientation.y;
  }

  window.initImpactMap = function (canvas, payload) {
    if (!canvas || !payload || !payload.points.length) return;
    const state = { mode: payload.mode === "all" ? "all" : "centre" };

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
}());

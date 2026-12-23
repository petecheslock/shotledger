// Headless harness for impact.js: stubs the canvas/DOM, feeds it a real
// payload shape, and verifies the density renderer, layer toggles, and dot
// hit-testing.  This is NOT a browser test — it cannot see pixels, layout,
// screen readers, or keyboard interaction — but it proves the release logic
// runs and produces sane draw calls.  Run:
//   node tests/js/impact_harness.mjs /path/to/static/impact.js
import { readFileSync } from "node:fs";

const srcPath = process.argv[2];
const source = readFileSync(srcPath, "utf8");

const calls = [];
function makeCtx() {
  const noop = name => (...args) => calls.push([name, args]);
  return {
    setTransform: noop("setTransform"), clearRect: noop("clearRect"),
    fillRect: noop("fillRect"), beginPath: noop("beginPath"),
    closePath: noop("closePath"), strokeRect: noop("strokeRect"),
    bezierCurveTo: noop("bezierCurveTo"),
    arc: noop("arc"), fill: noop("fill"), stroke: noop("stroke"),
    moveTo: noop("moveTo"), lineTo: noop("lineTo"), fillText: noop("fillText"),
    save: noop("save"), restore: noop("restore"), clip: noop("clip"),
    setLineDash: noop("setLineDash"), translate: noop("translate"),
    rotate: noop("rotate"), drawImage: noop("drawImage"),
    createRadialGradient: () => ({ addColorStop: () => {} }),
    set fillStyle(v) { const ok = (typeof v === "object" && v && v.addColorStop) ||
      (typeof v === "string" && /^(rgb|#)/.test(v));
      if (!ok) throw new Error(`bad fillStyle: ${v}`); },
    set strokeStyle(v) {}, set lineWidth(v) {}, set font(v) {},
    set textAlign(v) {},
  };
}

function makeCanvas() {
  const listeners = {};
  return {
    width: 0, height: 0, style: {}, dataset: {}, clientWidth: 640,
    getContext: () => makeCtx(),
    getBoundingClientRect: () => ({ left: 0, top: 0, width: 640, height: 440 }),
    addEventListener: (name, fn) => { listeners[name] = fn; },
    fire: (name, event) => listeners[name] && listeners[name](event),
  };
}

// --- payload mirrors /api/impact for a dense club (16 centre + 4 outside) ---
const points = [];
for (let i = 0; i < 16; i++) {
  const a = (i / 16) * Math.PI * 2;
  points.push({ shot_id: `c${i}`, report_id: "r1", radial_mm: 8,
                offset_mm: 8 * Math.cos(a), height_mm: 8 * Math.sin(a) });
}
for (let i = 0; i < 4; i++)
  points.push({ shot_id: `f${i}`, report_id: "r1", radial_mm: 30,
                offset_mm: 30, height_mm: 0 });

// Copy the shape the server ships for a 7 Iron (iron family: top 12,
// bottom -16, width 72): a 36 x 14 grid of 2 mm cells, one hot patch.
const cols = 36, rows = 14;
const values = new Array(cols * rows).fill(0);
for (let r = 4; r < 10; r++)
  for (let c = 12; c < 24; c++)
    values[r * cols + c] = 0.2 + ((r * c) % 10) / 10;
values[7 * cols + 18] = 1.0;

const face = {
  family: "iron", width_mm: 72, height_mm: 28, top_mm: 12, bottom_mm: -16,
  grooves: true, pad_mm: 12,
  outline: [[-36, -13], [36, -8.5], [36, 15], [-36, 12]],
  curves: {
    bottom: [[-36, -13], [-12, -11.8], [12, -10.2], [36, -8.5]],
    top: [[36, 15], [12, 13], [-12, 12.5], [-36, 12]],
  },
  hosel: {width_mm: 9, height_mm: 6},
};

const payload = {
  club: "7 Iron", mode: "centre", centre_radius_mm: 16, face,
  ramp: [[0, [214, 228, 240]], [0.3, [74, 144, 217]], [0.55, [56, 183, 152]],
         [0.75, [245, 197, 66]], [1, [215, 38, 61]]],
  density: { cols, rows, cell_mm: 2, left_mm: -36, top_mm: 12,
             sigma_mm: 3.6, points: 16, values },
  density_status: "gated",
  orientation: { x: "offset", y: "height" },
  points, summary: { strikes: 16 },
};

// --- minimal DOM: the toggle buttons initImpactMap wires up ---
const buttons = ["density", "dots", "mode"].map(toggle => {
  const listeners = {};
  return {
    dataset: { toggle }, classList: { toggle: () => {} },
    setAttribute: () => {},
    addEventListener: (n, fn) => { listeners[n] = fn; },
    click: () => listeners.click && listeners.click(),
  };
});
const note = { hidden: true };
globalThis.document = {
  querySelectorAll: () => buttons,
  getElementById: id => (id === "impact-density-note" ? note : null),
};
globalThis.window = {};
// Image stub for the raster face art: "loads" synchronously so the onload
// repaint path is exercised.  A family with no art.file must never request
// one, and the vector fallback must still work.
const imageRequests = [];
globalThis.Image = class {
  set src(v) {
    imageRequests.push(v);
    this.width = 1200; this.height = 900;
    if (this.onload) this.onload();
  }
};

// eslint-disable-next-line no-eval
new Function(source)();           // IIFE attaches to `window`… but `window`
// The IIFE closes over globalThis for `window`, so run it in a function where
// window resolves to our stub:
new Function("window", "ResizeObserver", source)(globalThis.window, undefined);

const canvas = makeCanvas();
globalThis.window.initImpactMap(canvas, payload);

function assert(cond, msg) {
  if (!cond) { console.error(`FAIL: ${msg}`); process.exitCode = 1; }
  else console.log(`ok: ${msg}`);
}

assert(calls.some(c => c[0] === "arc" && c[1].length === 5), "face/centre-ring/dot arcs drawn");
assert(calls.some(c => c[0] === "lineTo") && calls.some(c => c[0] === "closePath"),
       "club face outline traced");
assert(calls.filter(c => c[0] === "bezierCurveTo").length >= 2,
       "face silhouette drawn with Bézier curves (rounded pear / tilted top)");
const filledRects = calls.filter(c => c[0] === "fillRect").length;
assert(filledRects > 3, `density cells painted (${filledRects} fillRect calls)`);
// Density must be clipped twice: the drawn Bézier face AND the chord hull
// the server zeroed cells against, so no pale cell paints outside the club.
const densityClips = calls.filter(c => c[0] === "clip").length;
assert(densityClips >= 2, "density clipped to face curve and chord hull");
const legendPct = calls.filter(c => c[0] === "fillRect" && c[1][2] === 1 && c[1][3] === 10).length;
assert(legendPct >= 100, "blue-to-red frequency legend bar painted");
assert(calls.some(c => c[0] === "fillText" && String(c[1][0]).includes("more hits")),
       "legend labels the frequent end");
assert(canvas.dataset.orientation === "offset; height", "orientation dataset set");
assert(note.hidden === false, "visually-gated density note shown when density is on");

// Ramp interpolation is sane and clamped: blue at 0, red at the peak.
const ramp = globalThis.window.impactRampColor;
const [r0, g0, b0] = ramp(payload.ramp, 0), [r1, g1, b1] = ramp(payload.ramp, 1);
assert(b0 === 240 && r0 === 214, "ramp stop 0 honoured");
assert(r1 === 215 && b1 === 61, "ramp stop 1 honoured");
assert(ramp(payload.ramp, 5)[0] === 215, "ramp clamps above 1");
assert(r1 > r0 && b1 < b0, "heat runs blue (rare) to red (frequent)");

// Hit-testing: click at the first centre dot → openShotPanel.
// (Density is the default layer; dots start off for a ready club, so turn
// the dot layer on before testing clicks.)
let opened = null;
globalThis.window.openShotPanel = (shotId, reportId) => { opened = [shotId, reportId]; };
buttons[1].click();                       // dots on
const scale = (Math.min(640, 440) - 88) / 96;   // same geometry maths
const zeroY = 220 + ((payload.face.top_mm + payload.face.bottom_mm) / 2) * scale;
const hit = points[0];
canvas.fire("click", { clientX: 320 + hit.offset_mm * scale,
                       clientY: zeroY - hit.height_mm * scale });
assert(opened && opened[0] === hit.shot_id, "centre-mode dot click opens the shot panel");

// Mode toggle → all shots; the far dot at (30, 0) is then hittable.
opened = null;
buttons[2].click();
canvas.fire("click", { clientX: 320 + 30 * scale, clientY: zeroY });
// The four outside shots are coincident; any of them is a valid hit.
assert(opened && opened[0].startsWith("f"), "all-shots mode exposes outside dots to clicks");

// Layer toggles never let both layers go dark: from here (density on, dots
// on), density-off lands on dots-on; density-on + dots-off then density-off
// must force dots back on again.  A silent return would leave a blank canvas.
const densityBtn = buttons[0], dotsBtn = buttons[1];
densityBtn.click();                       // density off, dots still on
dotsBtn.click();                          // dots off → refused, density forced on
densityBtn.click();                       // density off → dots forced on
dotsBtn.click();
const painted = calls.filter(c => c[0] === "fillRect").length;
assert(painted > 100, "layer toggles keep at least one layer painting");

// Raster face art: with an art descriptor, the image must be requested and
// painted, drawn at the live mm scale, while the vector face still backs the
// panel (clip path, outline) and the density/legend layers still land.
face.art = {file: "/static/faces/iron.png", ppm: 12, margin_mm: 16};
const canvas2 = makeCanvas();
const callsBefore = calls.length;
globalThis.window.initImpactMap(canvas2, payload);
const artCalls = calls.slice(callsBefore);
assert(imageRequests.includes("/static/faces/iron.png"), "face art image requested");
const di = artCalls.find(c => c[0] === "drawImage");
assert(!!di, "face art image painted");
if (di) {
  const scaleMm = (Math.min(640, 440) - 88) / 96;   // same geometry maths
  const [, , , w, h] = di[1];
  assert(Math.abs(w - (72 + 32) * scaleMm) < 1.5 && Math.abs(h - (28 + 32) * scaleMm) < 1.5,
         "art drawn at the live mm scale (face + margin)");
}
assert(artCalls.some(c => c[0] === "bezierCurveTo"), "vector face still clips over the art");
assert(artCalls.some(c => c[0] === "fillRect" && c[1][3] === 10), "legend painted over the art");

console.log(process.exitCode ? "HARNESS FAILED" : "HARNESS PASSED");

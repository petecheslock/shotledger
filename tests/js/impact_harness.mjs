/* Headless harness for web/static/impact.js.
 *
 * The renderer's one genuinely reversible decision is which way a positive
 * impact_offset is drawn. The club photographs are right-handed clubs seen
 * face-on -- toe LEFT -- so a toe strike must land left of centre for a
 * right-hander and right of centre for a left-hander, with the artwork
 * mirrored to match. Getting that backwards is invisible in Python tests and
 * silently puts every toe strike over the heel, so it is pinned here.
 *
 * Run: node tests/js/impact_harness.mjs
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import vm from "node:vm";

const here = dirname(fileURLToPath(import.meta.url));
const source = readFileSync(
  resolve(here, "../../src/shotledger/web/static/impact.js"), "utf8");

const PANEL_HEIGHT = 440;
const CANVAS_WIDTH = 640;

/** A 2d context that records the arcs and images the renderer draws. */
function recordingContext() {
  const calls = { arcs: [], images: [], lines: [], transforms: [] };
  let pending = null;
  const ctx = {
    canvas: { clientWidth: CANVAS_WIDTH },
    setTransform() {}, clearRect() {}, fillRect() {}, save() {}, restore() {},
    beginPath() { pending = null; }, moveTo() {}, lineTo() {}, stroke() {},
    setLineDash() {}, fillText() {}, strokeText() {}, measureText: () => ({ width: 10 }),
    translate(x, y) { calls.transforms.push(["translate", x, y]); },
    scale(x, y) { calls.transforms.push(["scale", x, y]); },
    arc(x, y, r) { pending = { x, y, r }; },
    fill() { if (pending) calls.arcs.push({ ...pending }); },
    drawImage(img, x, y, w, h) { calls.images.push({ x, y, w, h }); },
  };
  return { ctx, calls };
}

function harness() {
  const { ctx, calls } = recordingContext();
  const listeners = {};
  const canvas = {
    width: CANVAS_WIDTH, height: PANEL_HEIGHT, style: {}, dataset: {},
    clientWidth: CANVAS_WIDTH, clientHeight: PANEL_HEIGHT,
    getContext: () => ctx,
    getBoundingClientRect: () => ({
      width: CANVAS_WIDTH, height: PANEL_HEIGHT, left: 0, top: 0,
    }),
    addEventListener(name, fn) { listeners[name] = fn; },
  };

  const images = [];
  class FakeImage {
    constructor() { this._on = {}; images.push(this); }
    addEventListener(name, fn) { this._on[name] = fn; }
    set src(value) { this._src = value; }
    get src() { return this._src; }
    load() { this._on.load && this._on.load(); }
    fail() { this._on.error && this._on.error(); }
  }

  const sandbox = {
    window: {}, Image: FakeImage, ResizeObserver: undefined,
    devicePixelRatio: 1,
    document: { querySelectorAll: () => [] },
    Math, Number, Array, Object, console,
  };
  sandbox.window.devicePixelRatio = 1;
  vm.createContext(sandbox);
  vm.runInContext(source, sandbox);
  return { canvas, calls, images, listeners, init: sandbox.window.initImpactMap };
}

function point(id, offsetMm, heightMm) {
  return {
    shot_id: id, report_id: "r1", club: "7 Iron",
    offset_mm: offsetMm, height_mm: heightMm,
    radial_mm: Math.hypot(offsetMm, heightMm), carry_yd: 150,
  };
}

const IRON_FACE = {
  family: "iron", url: "/static/faces/iron.jpg",
  image_px: [1092, 570], centre_px: [367, 317.5],
  px_per_mm: 7.8205, face_mm: [78, 45.4], mirror: false,
};

function payload(overrides = {}) {
  return {
    club: "7 Iron", clubs: ["7 Iron"], family: "iron", handedness: "Right",
    face: { ...IRON_FACE }, grid: { extent_mm: 60, step_mm: 10 },
    view: "club_face", mode: "all", modes: ["centre", "all"],
    centre_radius_mm: 16,
    orientation: { toe: "left", x: "x", y: "y" },
    points: [point("toe", 20, 0), point("heel", -20, 0),
             point("high", 0, 20), point("low", 0, -20)],
    summary: {},
    ...overrides,
  };
}

/** Dot positions keyed by the order the points were supplied. */
function render(data, { loadImage = true } = {}) {
  const h = harness();
  h.init(h.canvas, data);
  if (loadImage && h.images.length) h.images[0].load();
  // the last four fills are this frame's dots, in point order
  const dots = h.calls.arcs.slice(-data.points.length);
  return { h, dots };
}

let failures = 0;
function check(name, fn) {
  try { fn(); console.log(`  ok  ${name}`); }
  catch (error) { failures++; console.error(`FAIL  ${name}\n      ${error.message}`); }
}

console.log("impact.js renderer");

check("right-handed: a toe strike draws LEFT of face centre", () => {
  const { dots } = render(payload());
  const [toe, heel, high, low] = dots;
  assert.ok(toe.x < heel.x, "toe must sit left of heel");
  // symmetric offsets straddle the centre by the same distance
  const centreX = (toe.x + heel.x) / 2;
  assert.ok(Math.abs((centreX - toe.x) - (heel.x - centreX)) < 1e-6);
  assert.ok(high.y < low.y, "a high strike draws above a low one");
});

check("left-handed: the axis and the artwork both flip", () => {
  const left = payload({ handedness: "Left",
                         face: { ...IRON_FACE, mirror: true },
                         orientation: { toe: "right", x: "x", y: "y" } });
  const { dots, h } = render(left);
  const [toe, heel] = dots;
  assert.ok(toe.x > heel.x, "toe must sit right of heel for a left-hander");
  const flips = h.calls.transforms.filter(t => t[0] === "scale" && t[1] === -1);
  assert.equal(flips.length, 1, "artwork must be mirrored exactly once");
});

check("mirroring is a reflection, not a shift: |toe offset| is preserved", () => {
  const rightDots = render(payload()).dots;
  const leftDots = render(payload({
    handedness: "Left", face: { ...IRON_FACE, mirror: true },
  })).dots;
  const spread = d => Math.abs(d[0].x - d[1].x);
  assert.ok(Math.abs(spread(rightDots) - spread(leftDots)) < 1e-6,
            "the toe-to-heel distance must not change with handedness");
});

check("dots are scaled by the payload calibration, not a guessed constant", () => {
  const data = payload({ points: [point("a", 10, 0), point("b", 20, 0)] });
  const { dots } = render(data);
  const fit = Math.min(CANVAS_WIDTH / 1092, PANEL_HEIGHT / 570);
  const expected = 10 * IRON_FACE.px_per_mm * fit;   // 10 mm apart on screen
  assert.ok(Math.abs(Math.abs(dots[0].x - dots[1].x) - expected) < 1e-6,
            `expected ${expected}px between 10mm-apart dots`);
});

check("a club with no artwork still plots every dot on the grid", () => {
  const data = payload({ family: null, face: null, view: "face_grid" });
  const { dots, h } = render(data, { loadImage: false });
  assert.equal(dots.length, 4, "all four strikes must still be drawn");
  assert.equal(h.calls.images.length, 0, "no photo should be drawn");
  assert.ok(dots[0].x < dots[1].x, "toe stays left on the fallback grid too");
});

check("a broken image falls back to the grid instead of blanking the panel", () => {
  const h = harness();
  const data = payload();
  h.init(h.canvas, data);
  h.images[0].fail();
  const dots = h.calls.arcs.slice(-data.points.length);
  assert.equal(dots.length, 4, "strikes must survive a failed image load");
  assert.equal(h.calls.images.length, 0);
});

check("strikes render before the photo arrives", () => {
  const h = harness();
  h.init(h.canvas, payload());          // no image load yet
  assert.ok(h.calls.arcs.length >= 4, "dots must not wait on the network");
});

console.log(failures ? `\n${failures} failing` : "\nall renderer checks passed");
process.exit(failures ? 1 : 0);

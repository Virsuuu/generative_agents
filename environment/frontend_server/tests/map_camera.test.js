"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const code = fs.readFileSync(path.join(__dirname, "../static_dirs/js/map_camera.js"), "utf8");
const { createMapCamera } = vm.runInNewContext(code + "\n({ createMapCamera });");

function target() {
  const events = new Map();
  return {
    addEventListener(name, callback) { events.set(name, callback); },
    removeEventListener(name) { events.delete(name); },
    fire(name, event) { events.get(name)?.(event); },
  };
}

const canvas = {
  ...target(),
  classList: new Set(),
  getBoundingClientRect: () => ({ left: 20, top: 10, width: 750, height: 400 }),
  setPointerCapture(id) { this.captured = id; },
};
canvas.classList.remove = canvas.classList.delete;
const camera = {
  width: 1500, height: 800,
  setZoom(value) { this.zoom = value; },
  centerOn(x, y) { this.center = [x, y]; },
};
const controls = { in: target(), out: target(), fit: target(), reset: target() };
const control = createMapCamera(camera, canvas, 4480, 3200, controls);
assert.equal(camera.zoom, 1);
assert.deepEqual(camera.center, [800, 400]);

controls.fit.fire("click");
assert.equal(camera.zoom, 0.25);
assert.deepEqual(camera.center, [2240, 1600]);
assert.equal(controls.out.disabled, true);
controls.in.fire("click");
assert.equal(camera.zoom, 0.3125);
controls.out.fire("click");
assert.equal(camera.zoom, 0.25);

controls.reset.fire("click");
control.pan(1000, 800);
const offset = [200, 100];
const oldPoint = camera.center.map((value, i) => value + offset[i] / camera.zoom);
let wheelHandled = false;
canvas.fire("wheel", {
  clientX: 20 + (750 + offset[0]) / 2,
  clientY: 10 + (400 + offset[1]) / 2,
  deltaY: -1,
  preventDefault() { wheelHandled = true; },
});
assert.equal(wheelHandled, true);
assert.equal(camera.zoom, 1.15);
camera.center.forEach((value, i) => {
  assert.ok(Math.abs(value + offset[i] / camera.zoom - oldPoint[i]) < 1e-8);
});
const beforeDrag = camera.center[0];
canvas.fire("pointerdown", { pointerId: 7, button: 0, clientX: 200, clientY: 100 });
assert.equal(canvas.captured, 7);
assert.equal(canvas.classList.has("map-dragging"), true);
canvas.fire("pointermove", { pointerId: 7, clientX: 250, clientY: 100 });
assert.ok(Math.abs(camera.center[0] - (beforeDrag - 100 / camera.zoom)) < 1e-8);
canvas.fire("pointercancel", { pointerId: 7 });
assert.equal(canvas.classList.has("map-dragging"), false);
control.pan(100000, 100000);
assert.equal(camera.center[0], 4480 - 750 / camera.zoom);
assert.equal(camera.center[1], 3200 - 400 / camera.zoom);

controls.reset.fire("click");
assert.deepEqual(camera.center, [800, 400]);
control.destroy();
controls.fit.fire("click");
assert.equal(camera.zoom, 1);
console.log("Map camera checks passed.");

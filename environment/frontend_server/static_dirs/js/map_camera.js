"use strict";

// All coordinates here are in camera pixels or map world pixels, never tile indices.
function createMapCamera(camera, canvas, mapWidth, mapHeight, controls) {
  const fitZoom = Math.min(camera.width / mapWidth, camera.height / mapHeight);
  const maxZoom = Math.max(3, fitZoom);
  let zoom = 1;
  let x = 800;
  let y = 288;
  let drag = null;

  function clampCenter(value, mapSize, viewSize) {
    const half = viewSize / (2 * zoom);
    return 2 * half >= mapSize ? mapSize / 2
      : Math.max(half, Math.min(mapSize - half, value));
  }

  function render() {
    x = clampCenter(x, mapWidth, camera.width);
    y = clampCenter(y, mapHeight, camera.height);
    camera.setZoom(zoom);
    camera.centerOn(x, y);
    controls.in.disabled = zoom >= maxZoom;
    controls.out.disabled = zoom <= fitZoom;
  }

  function setZoom(value, offsetX = 0, offsetY = 0) {
    const next = Math.max(fitZoom, Math.min(maxZoom, value));
    // Keep the world point under the pointer fixed where the bounds allow.
    x += offsetX * (1 / zoom - 1 / next);
    y += offsetY * (1 / zoom - 1 / next);
    zoom = next;
    render();
  }

  function reset() {
    zoom = Math.max(fitZoom, 1);
    x = 800;
    y = 288;
    render();
  }

  function pointerPosition(event) {
    const rect = canvas.getBoundingClientRect();
    return {
      x: (event.clientX - rect.left) * camera.width / rect.width,
      y: (event.clientY - rect.top) * camera.height / rect.height,
    };
  }

  function pan(dx, dy) {
    x += dx / zoom;
    y += dy / zoom;
    render();
  }

  function wheel(event) {
    event.preventDefault();
    if (!event.deltaY) return;
    const point = pointerPosition(event);
    setZoom(zoom * (event.deltaY < 0 ? 1.15 : 1 / 1.15),
      point.x - camera.width / 2, point.y - camera.height / 2);
  }

  function startDrag(event) {
    if (event.button !== 0 || drag) return;
    drag = { id: event.pointerId, ...pointerPosition(event) };
    canvas.setPointerCapture(event.pointerId);
    canvas.classList.add("map-dragging");
  }

  function moveDrag(event) {
    if (!drag || drag.id !== event.pointerId) return;
    const point = pointerPosition(event);
    pan(drag.x - point.x, drag.y - point.y);
    Object.assign(drag, point);
  }

  function endDrag(event) {
    if (!drag || drag.id !== event.pointerId) return;
    drag = null;
    canvas.classList.remove("map-dragging");
  }

  const handlers = [
    [canvas, "wheel", wheel, { passive: false }],
    [canvas, "pointerdown", startDrag],
    [canvas, "pointermove", moveDrag],
    [canvas, "lostpointercapture", endDrag],
    [canvas, "pointerup", endDrag],
    [canvas, "pointercancel", endDrag],
    [controls.in, "click", () => setZoom(zoom * 1.25)],
    [controls.out, "click", () => setZoom(zoom / 1.25)],
    [controls.fit, "click", () => {
      zoom = fitZoom;
      x = mapWidth / 2;
      y = mapHeight / 2;
      render();
    }],
    [controls.reset, "click", reset],
  ];
  for (const [target, event, callback, options] of handlers) {
    target.addEventListener(event, callback, options);
  }
  controls.fit.disabled = false;
  controls.reset.disabled = false;
  reset();

  return {
    pan,
    destroy() {
      for (const [target, event, callback, options] of handlers) {
        target.removeEventListener(event, callback, options);
      }
      canvas.classList.remove("map-dragging");
    },
  };
}

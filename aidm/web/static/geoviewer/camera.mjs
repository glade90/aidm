/* AIDM-DES-018.2.2 — GeoViewer camera maths. Pure: no DOM, no Three.js.
 *
 * Purpose: One orbit camera (yaw, pitch, visible height, target) and the single
 *          projection used for the SVG overlay, labels and picking. The Three.js
 *          camera is configured from the same numbers, so the 3D picture and the
 *          overlay cannot disagree. Read-only with respect to the game: a camera
 *          never changes combat state.
 * Usage:   const cam = fitCamera(bounds, aspect); const p = project(cam, viewport, point);
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial camera.
 *
 * Coordinates are AIDM feet: x east, y north, z up. The projection is
 * orthographic (parallel), so the top-down view is a true-to-scale plan and
 * the isometric preset is a true isometric view. Screen y grows downwards.
 *   yaw    0 = looking north, increasing yaw moves the camera counter-clockwise
 *          seen from above (yaw 90° = camera east of the target, looking west).
 *   pitch  elevation of the camera above the table: 90° is straight down.
 *   viewHeightFt  how many feet fit in the viewport height (the zoom).
 */

export const DEG = Math.PI / 180;
export const PITCH_MIN = 10 * DEG;
export const PITCH_MAX = 90 * DEG;
export const ISO_PITCH = Math.atan(1 / Math.SQRT2);   // 35.264°, true isometric
export const ISO_YAW = 45 * DEG;
export const MIN_VIEW_FT = 8;
export const MIN_RADIUS_FT = 9;
export const FIT_MARGIN = 1.25;
export const STEPS = Object.freeze({
  rotate: 10 * DEG, tilt: 8 * DEG, zoom: 1.25, pan: 0.1,
});

const TAU = Math.PI * 2;
const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
const wrap = (a) => ((a % TAU) + TAU) % TAU;

export function createCamera(overrides = {}) {
  return {
    yaw: ISO_YAW, pitch: ISO_PITCH, viewHeightFt: 100,
    target: { x: 0, y: 0, z: 0 }, ...overrides,
    ...(overrides.target ? { target: { ...overrides.target } } : {}),
  };
}

export const cloneCamera = (c) => ({ ...c, target: { ...c.target } });

/** Bounds of all drawable points. A lone point still gets a usable radius. */
export function sceneBounds(points) {
  if (!points.length) {
    return { min: { x: 0, y: 0, z: 0 }, max: { x: 0, y: 0, z: 0 },
      center: { x: 0, y: 0, z: 0 }, radius: MIN_RADIUS_FT, floorZ: 0 };
  }
  const min = { x: Infinity, y: Infinity, z: Infinity };
  const max = { x: -Infinity, y: -Infinity, z: -Infinity };
  for (const p of points) {
    for (const k of ["x", "y", "z"]) {
      min[k] = Math.min(min[k], p[k]);
      max[k] = Math.max(max[k], p[k]);
    }
  }
  const center = { x: (min.x + max.x) / 2, y: (min.y + max.y) / 2, z: (min.z + max.z) / 2 };
  const radius = Math.max(MIN_RADIUS_FT, Math.hypot(max.x - min.x, max.y - min.y, max.z - min.z) / 2);
  return { min, max, center, radius, floorZ: Math.min(0, min.z) };
}

/** Frame the whole scene. The bounding sphere makes the fit independent of rotation. */
export function fitCamera(bounds, aspect, base = {}) {
  const a = aspect > 0 ? aspect : 1;
  const cam = createCamera({ yaw: ISO_YAW, pitch: ISO_PITCH, ...base });
  cam.target = { x: bounds.center.x, y: bounds.center.y, z: bounds.floorZ };
  cam.viewHeightFt = 2 * bounds.radius * FIT_MARGIN * Math.max(1, 1 / a);
  return cam;
}

export function zoomLimits(bounds, aspect = 1) {
  const fit = fitCamera(bounds, aspect).viewHeightFt;
  return { min: MIN_VIEW_FT, max: Math.max(400, fit * 12) };
}

/** Right, up and back (towards the camera) unit vectors in AIDM coordinates. */
export function basis(yaw, pitch) {
  const sy = Math.sin(yaw), cy = Math.cos(yaw), sp = Math.sin(pitch), cp = Math.cos(pitch);
  return {
    right: { x: cy, y: sy, z: 0 },
    up: { x: -sp * sy, y: sp * cy, z: cp },
    back: { x: cp * sy, y: -cp * cy, z: sp },
  };
}

const dot = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z;

/** World point -> viewport pixels. depth grows towards the camera (draw order). */
export function project(cam, viewport, p) {
  const b = basis(cam.yaw, cam.pitch);
  const d = { x: p.x - cam.target.x, y: p.y - cam.target.y, z: p.z - cam.target.z };
  const s = viewport.height / cam.viewHeightFt;
  return {
    x: viewport.width / 2 + dot(d, b.right) * s,
    y: viewport.height / 2 - dot(d, b.up) * s,
    depth: dot(d, b.back),
  };
}

export const pixelsPerFoot = (cam, viewport) => viewport.height / cam.viewHeightFt;

/** Pixel -> the point on the horizontal plane z = planeZ under it. */
export function unprojectToPlane(cam, viewport, px, py, planeZ = cam.target.z) {
  const b = basis(cam.yaw, cam.pitch);
  const s = viewport.height / cam.viewHeightFt;
  const a = (px - viewport.width / 2) / s;
  const u = -(py - viewport.height / 2) / s;
  const t = (planeZ - cam.target.z - u * b.up.z) / b.back.z;      // back.z = sin(pitch) > 0
  return {
    x: cam.target.x + a * b.right.x + u * b.up.x + t * b.back.x,
    y: cam.target.y + a * b.right.y + u * b.up.y + t * b.back.y,
    z: planeZ,
  };
}

// ── Camera commands. Each returns a NEW camera; none touches game state. ────────
export const presetTopDown = (cam) => ({ ...cloneCamera(cam), pitch: PITCH_MAX, yaw: 0 });
export const presetIsometric = (cam) => ({ ...cloneCamera(cam), pitch: ISO_PITCH, yaw: ISO_YAW });

export function orbit(cam, dYaw, dPitch) {
  return { ...cloneCamera(cam), yaw: wrap(cam.yaw + dYaw), pitch: clamp(cam.pitch + dPitch, PITCH_MIN, PITCH_MAX) };
}

export function zoom(cam, factor, limits) {
  return { ...cloneCamera(cam), viewHeightFt: clamp(cam.viewHeightFt * factor, limits.min, limits.max) };
}

/** Zoom while the ground point under (px, py) stays under it. */
export function zoomAbout(cam, factor, viewport, px, py, limits) {
  const before = unprojectToPlane(cam, viewport, px, py);
  const next = zoom(cam, factor, limits);
  const after = unprojectToPlane(next, viewport, px, py);
  next.target = { x: cam.target.x + before.x - after.x, y: cam.target.y + before.y - after.y, z: cam.target.z };
  return next;
}

/** Drag by (dxPx, dyPx): the ground follows the pointer. */
export function pan(cam, dxPx, dyPx, viewport, bounds) {
  const b = basis(cam.yaw, cam.pitch);
  const s = viewport.height / cam.viewHeightFt;
  const forward = { x: -Math.sin(cam.yaw), y: Math.cos(cam.yaw) };   // ground direction away from the camera
  const along = dyPx / (s * Math.max(Math.sin(cam.pitch), Math.sin(PITCH_MIN)));
  const across = -dxPx / s;
  const next = cloneCamera(cam);
  next.target.x += across * b.right.x + along * forward.x;
  next.target.y += across * b.right.y + along * forward.y;
  return clampTarget(next, bounds);
}

/** Keyboard/button pan: fractions of the visible height along the screen axes. */
export function panBy(cam, rightFrac, upFrac, bounds) {
  const b = basis(cam.yaw, cam.pitch);
  const forward = { x: -Math.sin(cam.yaw), y: Math.cos(cam.yaw) };
  const next = cloneCamera(cam);
  const h = cam.viewHeightFt;
  next.target.x += rightFrac * h * b.right.x + upFrac * h * forward.x;
  next.target.y += rightFrac * h * b.right.y + upFrac * h * forward.y;
  return clampTarget(next, bounds);
}

/** Never let the table be panned completely out of view. */
export function clampTarget(cam, bounds) {
  const m = Math.max(10, bounds.radius * 0.25);
  cam.target.x = clamp(cam.target.x, bounds.min.x - m, bounds.max.x + m);
  cam.target.y = clamp(cam.target.y, bounds.min.y - m, bounds.max.y + m);
  return cam;
}

export function sameCamera(a, b, eps = 1e-9) {
  return ["yaw", "pitch", "viewHeightFt"].every((k) => Math.abs(a[k] - b[k]) <= eps)
    && ["x", "y", "z"].every((k) => Math.abs(a.target[k] - b.target[k]) <= eps);
}

/** Feet between minor grid lines so they stay at least minPx apart on screen. */
export function gridStep(cam, viewport, minPx = 22) {
  const ladder = [1, 5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000];
  const s = pixelsPerFoot(cam, viewport);
  return ladder.find((feet) => feet * s >= minPx) ?? ladder.at(-1);
}

/** Presentation diameter of a counter in feet: its nominal size, clamped on screen. */
export function counterDiameterFt(cam, viewport, nominalFt = 4, minPx = 30, maxPx = 88) {
  const s = pixelsPerFoot(cam, viewport);
  return clamp(nominalFt * s, minPx, maxPx) / s;
}

/**
 * Three.js camera settings for the same view (AIDM -> Three: x, z, -y).
 * Orthographic frustum, camera on the `back` side of the target, `up` explicit
 * so the straight-down preset has no look-at singularity.
 */
export function threeView(cam, viewport, extentFt) {
  const b = basis(cam.yaw, cam.pitch);
  const toThree = (v) => ({ x: v.x, y: v.z, z: -v.y });
  const dist = Math.max(500, extentFt * 4);
  const back = toThree(b.back);
  const t = toThree(cam.target);
  const halfH = cam.viewHeightFt / 2;
  const halfW = halfH * (viewport.width / viewport.height);
  return {
    left: -halfW, right: halfW, top: halfH, bottom: -halfH,
    near: 1, far: dist * 2 + extentFt * 2,
    position: { x: t.x + back.x * dist, y: t.y + back.y * dist, z: t.z + back.z * dist },
    up: toThree(b.up), target: t,
  };
}

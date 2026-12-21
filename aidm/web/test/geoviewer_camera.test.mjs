/* AIDM-DES-018.2.2 — offline Node tests for the GeoViewer camera maths.
 * Usage: node --test aidm/web/test/geoviewer_camera.test.mjs
 * No browser, WebGL, server, npm dependency or network.
 */
import test from "node:test";
import assert from "node:assert/strict";
import {
  DEG, ISO_PITCH, ISO_YAW, PITCH_MAX, PITCH_MIN, MIN_VIEW_FT, STEPS, basis, clampTarget, cloneCamera,
  counterDiameterFt, createCamera, fitCamera, gridStep, orbit, pan, panBy, pixelsPerFoot,
  presetIsometric, presetTopDown, project, sameCamera, sceneBounds, threeView, unprojectToPlane,
  zoom, zoomAbout, zoomLimits,
} from "../static/geoviewer/camera.mjs";

const VP = { width: 800, height: 400 };
const close = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) <= eps, `${a} !~ ${b}`);
const dot = (a, b) => a.x * b.x + a.y * b.y + a.z * b.z;
const cross = (a, b) => ({ x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x });
const norm = (a) => Math.hypot(a.x, a.y, a.z);

test("the view basis is orthonormal and right-handed at every angle, including straight down", () => {
  for (const yaw of [0, 0.7, ISO_YAW, 2.1, 4.4, 6.2]) {
    for (const pitch of [PITCH_MIN, 0.4, ISO_PITCH, 1.2, PITCH_MAX]) {
      const { right, up, back } = basis(yaw, pitch);
      for (const v of [right, up, back]) close(norm(v), 1);
      close(dot(right, up), 0); close(dot(right, back), 0); close(dot(up, back), 0);
      const c = cross(right, up);              // right x up = back for a camera looking down -back
      close(c.x, back.x); close(c.y, back.y); close(c.z, back.z);
    }
  }
});

test("north is up and east is right in the top-down view; the target is the viewport centre", () => {
  const cam = presetTopDown(createCamera({ viewHeightFt: 100, target: { x: 10, y: 20, z: 0 } }));
  const centre = project(cam, VP, { x: 10, y: 20, z: 0 });
  close(centre.x, 400); close(centre.y, 200);
  const north = project(cam, VP, { x: 10, y: 30, z: 0 });
  const east = project(cam, VP, { x: 20, y: 20, z: 0 });
  assert.ok(north.y < centre.y && Math.abs(north.x - centre.x) < 1e-6);
  assert.ok(east.x > centre.x && Math.abs(east.y - centre.y) < 1e-6);
  close(centre.y - north.y, 10 * (400 / 100));          // true to scale: px per foot
});

test("the isometric preset shows all three axes at the same length (a true isometric view)", () => {
  const cam = presetIsometric(createCamera({ viewHeightFt: 100 }));
  const origin = project(cam, VP, { x: 0, y: 0, z: 0 });
  const len = (p) => Math.hypot(p.x - origin.x, p.y - origin.y);
  const lx = len(project(cam, VP, { x: 1, y: 0, z: 0 }));
  const ly = len(project(cam, VP, { x: 0, y: 1, z: 0 }));
  const lz = len(project(cam, VP, { x: 0, y: 0, z: 1 }));
  close(lx, ly, 1e-9); close(ly, lz, 1e-9);
  assert.ok(Math.abs(ISO_PITCH / DEG - 35.264) < 0.001 && ISO_YAW === 45 * DEG);
  // Higher z appears higher on screen; farther north appears higher too.
  assert.ok(project(cam, VP, { x: 0, y: 0, z: 5 }).y < origin.y);
  assert.ok(project(cam, VP, { x: 0, y: 5, z: 0 }).y < origin.y);
});

test("depth grows towards the camera so nearer counters are drawn last", () => {
  const cam = createCamera({ yaw: 0, pitch: 30 * DEG });
  const near = project(cam, VP, { x: 0, y: -10, z: 0 });    // south = nearer when looking north
  const far = project(cam, VP, { x: 0, y: 10, z: 0 });
  assert.ok(near.depth > far.depth);
});

test("projecting then unprojecting onto the ground plane is the identity", () => {
  const cam = createCamera({ yaw: 1.1, pitch: 0.6, viewHeightFt: 80, target: { x: 5, y: -3, z: 0 } });
  for (const [x, y] of [[0, 0], [12, 7], [-30, 22], [5, -3]]) {
    const p = project(cam, VP, { x, y, z: 0 });
    const back = unprojectToPlane(cam, VP, p.x, p.y, 0);
    close(back.x, x, 1e-6); close(back.y, y, 1e-6);
  }
  const lifted = project(cam, VP, { x: 4, y: 4, z: 9 });
  const onPlane = unprojectToPlane(cam, VP, lifted.x, lifted.y, 9);
  close(onPlane.x, 4, 1e-6); close(onPlane.y, 4, 1e-6);
});

test("a full 360 degree rotation returns to the same view and the elevation stays in range", () => {
  let cam = createCamera({ yaw: 0.3, pitch: 0.7 });
  const start = cloneCamera(cam);
  for (let i = 0; i < 36; i += 1) cam = orbit(cam, STEPS.rotate, 0);
  assert.ok(sameCamera(cam, start, 1e-9));
  for (let i = 0; i < 40; i += 1) cam = orbit(cam, -STEPS.rotate, 0);
  assert.ok(cam.yaw >= 0 && cam.yaw < Math.PI * 2);
  let tilted = orbit(start, 0, 10);                                   // far beyond straight down
  assert.equal(tilted.pitch, PITCH_MAX);
  tilted = orbit(start, 0, -10);
  assert.equal(tilted.pitch, PITCH_MIN);
});

test("zoom is clamped, and zooming about the cursor keeps the ground point under it", () => {
  const bounds = sceneBounds([{ x: 0, y: 0, z: 0 }, { x: 0, y: 25, z: 0 }]);
  const limits = zoomLimits(bounds, VP.width / VP.height);
  let cam = fitCamera(bounds, 2);
  for (let i = 0; i < 60; i += 1) cam = zoom(cam, 1 / STEPS.zoom, limits);
  assert.equal(cam.viewHeightFt, MIN_VIEW_FT);
  for (let i = 0; i < 80; i += 1) cam = zoom(cam, STEPS.zoom, limits);
  assert.equal(cam.viewHeightFt, limits.max);
  const before = fitCamera(bounds, 2);
  const [px, py] = [610, 120];
  const under = unprojectToPlane(before, VP, px, py);
  const after = zoomAbout(before, 1 / STEPS.zoom, VP, px, py, limits);
  assert.ok(after.viewHeightFt < before.viewHeightFt);
  const still = project(after, VP, under);
  close(still.x, px, 1e-6); close(still.y, py, 1e-6);
});

test("dragging pans so the ground follows the pointer, at any rotation and elevation", () => {
  const bounds = sceneBounds([{ x: -500, y: -500, z: 0 }, { x: 500, y: 500, z: 0 }]);
  for (const [yaw, pitch] of [[0, PITCH_MAX], [ISO_YAW, ISO_PITCH], [2.3, 0.5], [5, 0.2]]) {
    const cam = createCamera({ yaw, pitch, viewHeightFt: 60, target: { x: 3, y: 4, z: 0 } });
    const point = { x: 10, y: -6, z: 0 };
    const was = project(cam, VP, point);
    const moved = pan(cam, 37, -22, VP, bounds);
    const now = project(moved, VP, point);
    close(now.x, was.x + 37, 1e-6); close(now.y, was.y - 22, 1e-6);
  }
});

test("button and keyboard panning moves along the screen axes and never loses the table", () => {
  const bounds = sceneBounds([{ x: 0, y: 0, z: 0 }, { x: 0, y: 25, z: 0 }]);
  const cam = presetTopDown(fitCamera(bounds, 2));
  const right = panBy(cam, STEPS.pan, 0, bounds);
  assert.ok(right.target.x > cam.target.x && right.target.y === cam.target.y);
  const up = panBy(cam, 0, STEPS.pan, bounds);
  assert.ok(up.target.y > cam.target.y);                     // north is up at yaw 0
  let far = cam;
  for (let i = 0; i < 500; i += 1) far = panBy(far, 1, 1, bounds);
  assert.ok(far.target.x <= bounds.max.x + Math.max(10, bounds.radius * 0.25) + 1e-9);
  const clamped = clampTarget(cloneCamera({ ...cam, target: { x: 1e6, y: -1e6, z: 0 } }), bounds);
  assert.ok(clamped.target.x < 1000 && clamped.target.y > -1000);
});

test("fit frames the whole scene at every rotation, and a narrow viewport zooms out", () => {
  const pts = [{ x: 0, y: 0, z: 0 }, { x: 80, y: 40, z: 12 }, { x: -20, y: 90, z: 0 }];
  const bounds = sceneBounds(pts);
  const wide = fitCamera(bounds, 2);
  const tall = fitCamera(bounds, 0.5);
  assert.ok(tall.viewHeightFt > wide.viewHeightFt);
  const size = { width: 800, height: 400 };
  for (const yaw of [0, 1, 2, 3, 4, 5]) {
    for (const pitch of [PITCH_MIN, ISO_PITCH, PITCH_MAX]) {
      const cam = { ...cloneCamera(wide), yaw, pitch };
      for (const p of pts) {
        const s = project(cam, size, p);
        assert.ok(s.x > 0 && s.x < size.width && s.y > 0 && s.y < size.height, `${yaw} ${pitch} ${JSON.stringify(s)}`);
      }
    }
  }
  assert.equal(wide.yaw, ISO_YAW);
  assert.equal(wide.pitch, ISO_PITCH);
  assert.equal(wide.target.z, 0);
});

test("an empty or single-point scene still gets a usable view", () => {
  for (const pts of [[], [{ x: 3, y: 4, z: 0 }]]) {
    const cam = fitCamera(sceneBounds(pts), 1.6);
    assert.ok(Number.isFinite(cam.viewHeightFt) && cam.viewHeightFt >= MIN_VIEW_FT);
  }
  const below = sceneBounds([{ x: 0, y: 0, z: -12 }, { x: 5, y: 5, z: 3 }]);
  assert.equal(below.floorZ, -12);
});

test("presets keep zoom and target; orbit, zoom and pan return new cameras", () => {
  const cam = createCamera({ yaw: 2, pitch: 1, viewHeightFt: 33, target: { x: 7, y: 8, z: 0 } });
  const top = presetTopDown(cam);
  const iso = presetIsometric(cam);
  assert.equal(top.pitch, PITCH_MAX); assert.equal(top.yaw, 0);
  assert.equal(iso.pitch, ISO_PITCH); assert.equal(iso.yaw, ISO_YAW);
  for (const next of [top, iso]) {
    assert.equal(next.viewHeightFt, 33);
    assert.deepEqual(next.target, { x: 7, y: 8, z: 0 });
    assert.notEqual(next.target, cam.target);                // never aliases the old camera
  }
  assert.equal(cam.yaw, 2);                                   // the original is untouched
});

test("grid step and counter size adapt to zoom but stay readable", () => {
  const cam = createCamera({ viewHeightFt: 40 });
  assert.equal(gridStep(cam, VP), 5);                         // 10 px/ft: 5 ft cells are 50 px
  assert.equal(gridStep(createCamera({ viewHeightFt: 2000 }), VP), 250);
  assert.equal(gridStep(createCamera({ viewHeightFt: 8 }), VP), 1);
  const s = pixelsPerFoot(cam, VP);
  close(counterDiameterFt(cam, VP) * s, 40, 1e-9);            // 4 ft nominal at 10 px/ft
  close(counterDiameterFt(createCamera({ viewHeightFt: 4000 }), VP) * pixelsPerFoot(createCamera({ viewHeightFt: 4000 }), VP), 30, 1e-9);
  close(counterDiameterFt(createCamera({ viewHeightFt: 8 }), VP) * pixelsPerFoot(createCamera({ viewHeightFt: 8 }), VP), 88, 1e-9);
});

test("the Three.js camera is the same view: AIDM x,y,z become x,z,-y and the frustum matches the zoom", () => {
  const cam = createCamera({ yaw: 0, pitch: PITCH_MAX, viewHeightFt: 50, target: { x: 4, y: 6, z: 0 } });
  const view = threeView(cam, VP, 120);
  close(view.top, 25); close(view.bottom, -25); close(view.right, 50); close(view.left, -50);
  assert.deepEqual(view.target, { x: 4, y: 0, z: -6 });
  assert.ok(view.position.y > 0 && Math.abs(view.position.x - 4) < 1e-9 && Math.abs(view.position.z + 6) < 1e-9);
  // Straight down: Three's "up" is AIDM north, i.e. -Z, never parallel to the view direction.
  close(view.up.x, 0); close(view.up.y, 0); close(view.up.z, -1);
  assert.ok(view.far > view.near && view.near > 0);
  // The camera looks from `position` to `target`; that direction is -back.
  const iso = threeView(presetIsometric(cam), VP, 120);
  const look = { x: iso.target.x - iso.position.x, y: iso.target.y - iso.position.y, z: iso.target.z - iso.position.z };
  const b = basis(ISO_YAW, ISO_PITCH);
  const expected = { x: -b.back.x, y: -b.back.z, z: b.back.y };
  const k = norm(look);
  close(look.x / k, expected.x, 1e-9); close(look.y / k, expected.y, 1e-9); close(look.z / k, expected.z, 1e-9);
  close(dot(iso.up, { x: look.x / k, y: look.y / k, z: look.z / k }), 0, 1e-9);
});

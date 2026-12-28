/* AIDM-DES-018.2.3 — GeoGraph illumination: model parsing, layer geometry and the viewer on a fake DOM.
 *
 * Purpose: Prove the browser only DRAWS the server's lighting: the rim of every lit area is exactly the rule radius
 *          in world space, state follows the accepted scene version (no stale or mixed lighting), daylight draws no
 *          darkness, unknown never reads as lit or dark, and camera, selection and pointer handling are untouched.
 * Usage:   node --test aidm/web/test/geoviewer_illumination.test.mjs
 * Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests.
 */
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import * as Cam from "../static/geoviewer/camera.mjs";
import * as Layer from "../static/geoviewer/illumination.mjs";
import * as Model from "../static/geoviewer/model.mjs";
import { floorLights } from "../static/geoviewer/scene.mjs";
import { mountGeoViewer } from "../static/geoviewer/viewer.mjs";
import { combatView, foe, lightJson, lightingJson, litSceneJson, party, sceneJson, target } from "./geoviewer_fixtures.mjs";
import { makeRig } from "./geoviewer_fake_dom.mjs";

async function started(scene = litSceneJson(), rigOptions = {}) {
  const rig = makeRig(rigOptions);
  const viewer = mountGeoViewer(rig.doc, rig.options);
  viewer.update(combatView(scene));
  await rig.settle();
  return { rig, viewer };
}
const layerRoot = (rig) => rig.find(".geo-illumination");
const newer = (scene, version) => ({ ...scene, state_version: version });

// ── Model: the lighting block ────────────────────────────────────────────────

test("an available lighting block is parsed into a frozen model that keeps only the allowlisted fields", () => {
  const raw = lightingJson({ secret: "x" }, [lightJson({ extra: 1, secret: "y" })]);
  const parsed = Model.parseScene(litSceneJson(raw));
  assert.equal(parsed.ok, true);
  const lighting = parsed.scene.illumination;
  assert.equal(lighting.status, "AVAILABLE");
  assert.equal(lighting.ambient, "DARKNESS");
  assert.equal(lighting.ledgerVersion, 1);
  assert.deepEqual(Object.keys(lighting).sort(), ["ambient", "clockSeconds", "ledgerVersion", "source", "sources", "status"]);
  assert.deepEqual(Object.keys(lighting.sources[0]).sort(),
    ["bearerId", "emission", "grounded", "id", "label", "ownSide", "point", "radiusFt", "remainingSeconds"]);
  assert.ok(Object.isFrozen(lighting) && Object.isFrozen(lighting.sources) && Object.isFrozen(lighting.sources[0]));
  assert.equal(lighting.sources[0].radiusFt, 30);
});

test("a scene without a lighting block, or with an unavailable one, never shows lit or dark", () => {
  for (const scene of [sceneJson(), sceneJson({ illumination: { status: "UNAVAILABLE", source: "DES-018.2.3" } }),
    sceneJson({ illumination: null })]) {
    const parsed = Model.parseScene(scene);
    assert.equal(parsed.ok, true);
    assert.deepEqual(parsed.scene.illumination, { status: "UNAVAILABLE", source: "DES-018.2.3" });
  }
});

test("a malformed lighting block makes the whole scene unverifiable, never half drawn", () => {
  const bad = [
    lightingJson({ ambient: "TWILIGHT" }), lightingJson({ clock_seconds: -1 }), lightingJson({ clock_seconds: Infinity }),
    lightingJson({ ledger_version: -1 }), lightingJson({ ledger_version: 1.5 }), lightingJson({ sources: "torch" }),
    lightingJson({ status: "LIT" }), "lit", 7,
    lightingJson({}, [lightJson({ radius_ft: 0 })]), lightingJson({}, [lightJson({ radius_ft: -5 })]),
    lightingJson({}, [lightJson({ radius_ft: 10001 })]), lightingJson({}, [lightJson({ radius_ft: NaN })]),
    lightingJson({}, [lightJson({ emission: "FIRE" })]), lightingJson({}, [lightJson({ grounded: "no" })]),
    lightingJson({}, [lightJson({ own_side: 1 })]), lightingJson({}, [lightJson({ label: "" })]),
    lightingJson({}, [lightJson({ source_id: "" })]), lightingJson({}, [lightJson({ position: null })]),
    lightingJson({}, [lightJson({ position: { x_ft: 0, y_ft: 0 } })]),
    lightingJson({}, [lightJson({ remaining_seconds: -3 })]), lightingJson({}, [lightJson({ bearer_id: 4 })]),
    lightingJson({}, [lightJson(), lightJson()]),
    lightingJson({}, Array.from({ length: Model.MAX_LIGHTS + 1 }, (_, i) => lightJson({ source_id: `s${i}` }))),
  ];
  for (const illumination of bad) {
    const parsed = Model.parseScene(sceneJson({ illumination }));
    assert.deepEqual(parsed, { ok: false, reason: "MALFORMED_SCENE" }, JSON.stringify(illumination)?.slice(0, 80));
  }
});

test("sight bases and the new relation states are understood; an unknown basis is refused", () => {
  const withTargets = (targets) => sceneJson({ relations: [{ actor_id: "alho", targets }] });
  const ok = Model.parseScene(withTargets([
    { ...target("orc-01", 5, "MELEE_IN_REACH"), sight: "INFRAVISION" },
    target("orc-02", 40, "NOT_SEEN"), target("orc-03", 50, "UNKNOWN_SIGHT")]));
  assert.equal(ok.ok, true);
  const rows = ok.scene.relations.get("alho");
  assert.deepEqual(rows.map((r) => r.sight), ["INFRAVISION", null, null]);
  assert.equal(Model.parseScene(withTargets([{ ...target("orc-01", 5, "MELEE_IN_REACH"), sight: "X-RAY" }])).ok, false);
  assert.equal(Model.parseScene(withTargets([target("orc-01", 5, "SEEN_BY_MAGIC")])).ok, false);
});

test("NOT_SEEN has its own colour, pattern and words, and unknown sight never passes for a confirmed state", () => {
  const seen = Model.LINE_STYLES.NOT_SEEN;
  assert.ok(seen.color && seen.dash && seen.short === "Not seen" && /not seen/.test(seen.words));
  const others = Object.entries(Model.LINE_STYLES).filter(([k]) => k !== "NOT_SEEN" && k !== "UNKNOWN_SIGHT");
  assert.ok(others.every(([, s]) => s.color !== seen.color), "colour is unique among confirmed states");
  assert.equal(Model.LINE_STYLES.UNKNOWN_SIGHT.key, "unknown");
  assert.match(Model.lineLabel({ state: "NOT_SEEN", distanceFt: 40 }), /^40\.0 ft · not seen by this combatant$/);
  assert.match(Model.lineLabel({ state: "UNKNOWN_SIGHT", distanceFt: 40 }), /sight unknown/);
  assert.equal(Model.lineLabel({ state: "MELEE_IN_REACH", distanceFt: 5, sight: "INFRAVISION" }), "5.0 ft · seen by infravision");
  assert.equal(Model.lineLabel({ state: "MELEE_IN_REACH", distanceFt: 5, sight: "LIGHT" }), "5.0 ft");
});

test("the caption states ambient light and how many lights are active, in the same words every time", () => {
  const caption = (lighting) => Model.captionFor(Model.parseScene(sceneJson({ illumination: lighting })).scene).at(-1);
  assert.equal(caption(lightingJson()), "Illumination: darkness; 1 active light source. Lit areas use the exact rule radius; the glow is decoration only.");
  assert.equal(caption(lightingJson({}, [])), "Illumination: darkness; 0 active light sources. Lit areas use the exact rule radius; the glow is decoration only.");
  assert.equal(caption(lightingJson({ ambient: "DAYLIGHT" }, [lightJson(), lightJson({ source_id: "t2" })])),
    "Illumination: daylight; 2 active light sources. No darkness is drawn.");
  assert.equal(caption(undefined), Model.ILLUMINATION_TEXT);
});

// ── Layer geometry: the rim is the exact rule radius ─────────────────────────

const viewport = { width: 800, height: 500 };
const planFor = (lighting, camera = Cam.createCamera()) => {
  const scene = Model.parseScene(sceneJson({ illumination: lighting })).scene;
  const project = (p) => Cam.project(camera, viewport, p);
  return { camera, scene, plan: Layer.planIllumination({ scene, project, viewport, anchors: new Map(), counterRadiusPx: 12 }) };
};

test("every rim vertex is exactly the rule radius from the source in world space, at any camera angle", () => {
  for (const [yaw, pitch] of [[0, 1.2], [0.7, 0.9], [2.4, 0.5], [-1.1, 1.45]]) {
    const camera = { ...Cam.createCamera(), yaw, pitch, target: { x: 4, y: -3, z: 0 } };
    const { plan } = planFor(lightingJson({}, [lightJson({ position: { x_ft: 12, y_ft: -7, z_ft: 0 } }),
      lightJson({ source_id: "spell", emission: "MAGICAL", radius_ft: 15, position: { x_ft: -9, y_ft: 20, z_ft: 0 } })]), camera);
    assert.equal(plan.lights.length, 2);
    for (const light of plan.lights) {
      const centre = light.source.point;
      for (const [index, fraction] of Layer.FALLOFF.entries()) {
        for (const vertex of light.rings[index]) {
          const world = Cam.unprojectToPlane(camera, viewport, vertex.x, vertex.y, centre.z);
          const d = Math.hypot(world.x - centre.x, world.y - centre.y);
          assert.ok(Math.abs(d - light.source.radiusFt * fraction) < 1e-6, `yaw ${yaw} pitch ${pitch}: ${d}`);
        }
      }
      assert.equal(light.rim, light.rings[0], "the crisp rim is the full-radius ring");
    }
  }
});

test("the torch is 30 ft and the Light spell 15 ft: the layer draws the radii it was sent, never its own", () => {
  const { plan } = planFor(lightingJson({}, [lightJson(), lightJson({ source_id: "spell", emission: "MAGICAL", radius_ft: 15 })]));
  assert.deepEqual(plan.lights.map((l) => [l.source.id, l.source.radiusFt]), [["torch-1", 30], ["spell", 15]]);
  const sized = (light) => Math.max(...light.rim.map((p) => p.x)) - Math.min(...light.rim.map((p) => p.x));
  assert.ok(sized(plan.lights[0]) > sized(plan.lights[1]) * 1.9 && sized(plan.lights[0]) < sized(plan.lights[1]) * 2.1,
    "twice the radius is twice the drawn width");
});

test("a plan is empty without an available lighting block; daylight plans lights but no darkness or halos", () => {
  assert.equal(planFor(undefined).plan.mode, "NONE");
  const none = Layer.planIllumination({ scene: null, project: (p) => p, viewport, anchors: new Map() });
  assert.deepEqual(none, { mode: "NONE", lights: [], halos: [] });
  const anchors = new Map([["alho", { centre: { x: 100, y: 100 } }]]);
  const dark = Layer.planIllumination({ scene: planFor(lightingJson()).scene, project: (p) => Cam.project(Cam.createCamera(), viewport, p),
    viewport, anchors, counterRadiusPx: 10 });
  assert.equal(dark.mode, "DARKNESS");
  assert.deepEqual(dark.halos, [{ id: "alho", x: 100, y: 100, r: 10 * Layer.HALO_FACTOR }]);
  const day = Layer.planIllumination({ scene: planFor(lightingJson({ ambient: "DAYLIGHT" })).scene,
    project: (p) => Cam.project(Cam.createCamera(), viewport, p), viewport, anchors, counterRadiusPx: 10 });
  assert.equal(day.mode, "DAYLIGHT");
  assert.equal(day.lights.length, 1);
  assert.deepEqual(day.halos, []);
});

test("a source that cannot be projected is skipped instead of drawn wrongly", () => {
  const scene = planFor(lightingJson()).scene;
  const plan = Layer.planIllumination({ scene, project: () => ({ x: NaN, y: 3 }), viewport, anchors: new Map() });
  assert.equal(plan.mode, "DARKNESS");
  assert.deepEqual(plan.lights, []);
});

test("the spoken description names the light, its kind, radius, bearer and remaining time", () => {
  const { scene } = planFor(lightingJson());
  const [torch] = scene.illumination.sources;
  assert.equal(Layer.describeSource(torch, scene), "Torch · physical light · 30 ft radius · carried by Alho · 60 min 0 s left");
  const ground = { ...torch, grounded: true, bearerId: null, remainingSeconds: 25.7, emission: "MAGICAL", radiusFt: 15 };
  assert.equal(Layer.describeSource(ground, scene), "Torch · magical light · 15 ft radius · burning on the ground · 0 min 25 s left");
  assert.equal(Layer.describeSource({ ...torch, remainingSeconds: null }, scene), "Torch · physical light · 30 ft radius · carried by Alho");
});

// ── The viewer: what is drawn follows the accepted scene ─────────────────────

test("a lit scene draws the dark mask, a lit hole, falloff rings, an exact rim and a flame for the torch", async () => {
  const { rig } = await started();
  const root = layerRoot(rig);
  assert.ok(root, "the lighting group exists inside the layer group");
  assert.equal(root.dataset.state, "darkness");
  assert.equal(root.dataset.lights, "1");
  assert.equal(root.dataset.ledgerVersion, "1");
  assert.equal(rig.findAll(".geo-lit-hole").length, 1);
  assert.equal(rig.find(".geo-light-glow").children.length, Layer.FALLOFF.length);
  const rim = rig.find(".geo-light-rim");
  assert.equal(rim.dataset.radiusFt, "30");
  assert.equal(rim.getAttribute("stroke"), Layer.PALETTE.PHYSICAL.rim);
  assert.equal(rig.find(".geo-darkness").getAttribute("display"), null, "darkness is visible");
  const flame = rig.find(".geo-light-flame");
  assert.equal(flame.dataset.emission, "PHYSICAL");
  assert.equal(flame.children[1].textContent, "Torch · physical light · 30 ft radius · carried by Alho · 60 min 0 s left");
  assert.equal(rig.root.dataset.illumination, "darkness");
  assert.equal(rig.root.dataset.lights, "1");
});

test("physical light is warm amber and magical light is visibly different, with a different mark", async () => {
  const lighting = lightingJson({}, [lightJson(), lightJson({ source_id: "spell", label: "Light spell", emission: "MAGICAL", radius_ft: 15,
    position: { x_ft: 0, y_ft: 10, z_ft: 0 }, bearer_id: "sho-rembo" })]);
  const { rig } = await started(litSceneJson(lighting));
  const rims = rig.findAll(".geo-light-rim");
  assert.deepEqual(rims.map((r) => [r.dataset.sourceId, r.dataset.emission, r.dataset.radiusFt, r.getAttribute("stroke")]), [
    ["torch-1", "PHYSICAL", "30", Layer.PALETTE.PHYSICAL.rim], ["spell", "MAGICAL", "15", Layer.PALETTE.MAGICAL.rim]]);
  assert.notEqual(Layer.PALETTE.PHYSICAL.glow, Layer.PALETTE.MAGICAL.glow);
  const shapes = rig.findAll(".geo-flame-shape");
  assert.equal(shapes[0].getAttribute("d"), Layer.FLAME_PATH);
  assert.equal(shapes[1].getAttribute("d"), Layer.SPARK_PATH);
  assert.equal(rig.findAll(".geo-lit-hole").length, 2, "overlapping lit areas are all holes in one mask");
});

test("daylight draws no darkness, holes or glow, but a burning torch keeps its flame mark", async () => {
  const { rig } = await started(litSceneJson(lightingJson({ ambient: "DAYLIGHT" })));
  assert.equal(layerRoot(rig).dataset.state, "daylight");
  assert.equal(rig.find(".geo-darkness").getAttribute("display"), "none");
  assert.equal(rig.findAll(".geo-lit-hole").length, 0);
  assert.equal(rig.findAll(".geo-light-glow").length, 0);
  assert.equal(rig.findAll(".geo-light-rim").length, 0);
  assert.equal(rig.findAll(".geo-counter-halo").length, 0);
  assert.equal(rig.findAll(".geo-light-flame").length, 1);
  assert.equal(rig.root.dataset.illumination, "daylight");
});

test("a scene without lighting draws nothing lit or dark, and the lighting key stays hidden", async () => {
  const { rig } = await started(sceneJson());
  const root = layerRoot(rig);
  assert.ok(root === null || root.dataset.state === "none");
  assert.equal(rig.findAll(".geo-lit-hole").length, 0);
  assert.equal(rig.root.dataset.illumination, "unavailable");
  assert.equal(rig.find(".geo-light-key").hidden, true);
  assert.equal(rig.find(".geo-light-key").children.length, 0);
});

test("the lighting key explains the colours and the not-seen line, only while lighting is available", async () => {
  const { rig } = await started();
  const key = rig.find(".geo-light-key");
  assert.equal(key.hidden, false);
  assert.deepEqual(key.children.map((li) => li.children[1].textContent), ["Physical light", "Magical light", "Unlit ground", "Not seen"]);
  const day = await started(litSceneJson(lightingJson({ ambient: "DAYLIGHT" })));
  assert.deepEqual(day.rig.find(".geo-light-key").children.map((li) => li.children[1].textContent), ["Physical light", "Magical light", "Not seen"]);
});

test("every counter keeps a soft halo so it stays readable in the dark, and halos are not lights", async () => {
  const { rig } = await started();
  const halos = rig.findAll(".geo-counter-halo");
  assert.deepEqual(halos.map((h) => h.dataset.actorId).sort(), ["alho", "evro", "orc-01", "orc-02", "orc-03", "sho-rembo"]);
  assert.equal(rig.findAll(".geo-lit-hole").length, 1, "only the torch makes a lit hole");
  assert.equal(rig.findAll(".geo-light-rim").length, 1, "halos have no rim");
});

test("a newer scene replaces the lighting: put out the torch and its hole, rim and flame go with it", async () => {
  const { rig, viewer } = await started();
  assert.equal(rig.findAll(".geo-light-flame").length, 1);
  viewer.update(combatView(newer(litSceneJson(lightingJson({ ledger_version: 2 }, [])), 4)));
  await rig.settle();
  assert.equal(layerRoot(rig).dataset.lights, "0");
  assert.equal(layerRoot(rig).dataset.ledgerVersion, "2");
  assert.equal(rig.findAll(".geo-lit-hole").length, 0);
  assert.equal(rig.findAll(".geo-light-rim").length, 0);
  assert.equal(rig.findAll(".geo-light-flame").length, 0);
  assert.equal(rig.findAll(".geo-darkness").length, 1, "everything is dark again");
  assert.equal(rig.find(".geo-darkness").getAttribute("display"), null);
});

test("the light follows its bearer: a new position redraws the rim and the flame from the server's point", async () => {
  const { rig, viewer } = await started();
  const before = { d: rig.find(".geo-light-rim").getAttribute("d"), x: rig.find(".geo-light-flame").dataset.centerX };
  viewer.update(combatView(newer(litSceneJson(lightingJson({ ledger_version: 2 }, [lightJson({ position: { x_ft: 15, y_ft: 5, z_ft: 0 } })])), 4)));
  await rig.settle();
  assert.notEqual(rig.find(".geo-light-rim").getAttribute("d"), before.d);
  assert.notEqual(rig.find(".geo-light-flame").dataset.centerX, before.x);
  assert.equal(rig.findAll(".geo-light-rim").length, 1, "still one source, redrawn in place");
});

test("the layer draws at the server's point and radius even where the browser could guess differently", async () => {
  // The bearer is far from the source point on purpose: nothing may be inferred from counters.
  const lighting = lightingJson({}, [lightJson({ position: { x_ft: 40, y_ft: 40, z_ft: 0 }, bearer_id: null, grounded: true })]);
  const { rig, viewer } = await started(litSceneJson(lighting));
  const flame = rig.find(".geo-light-flame");
  assert.equal(flame.dataset.grounded, "true");
  const camera = viewer.getState().camera;
  const expected = Cam.project(camera, { width: 800, height: 500 }, { x: 40, y: 40, z: 0 });
  assert.ok(Math.abs(Number(flame.dataset.centerX) - expected.x) < 0.06 && Math.abs(Number(flame.dataset.centerY) - expected.y) < 0.06);
});

test("a lighting-only change never moves the camera or drops the selection", async () => {
  const { rig, viewer } = await started();
  rig.click("alho");
  rig.press("Zoom in");
  const camera = viewer.getState().camera;
  const selected = viewer.getState().selectedId;
  assert.equal(selected, "alho");
  viewer.update(combatView(newer(litSceneJson(lightingJson({ ledger_version: 2 }, [lightJson({ position: { x_ft: 3, y_ft: 3, z_ft: 0 } })])), 4)));
  await rig.settle();
  assert.deepEqual(viewer.getState().camera, camera);
  assert.equal(viewer.getState().selectedId, selected);
  viewer.update(combatView(newer(litSceneJson(lightingJson({ ambient: "DAYLIGHT", ledger_version: 3 })), 5)));
  await rig.settle();
  assert.deepEqual(viewer.getState().camera, camera);
});

test("an older lighting reply can never repaint over a newer one", async () => {
  const { rig, viewer } = await started(newer(litSceneJson(lightingJson({ ledger_version: 5 })), 9));
  viewer.update(combatView(newer(litSceneJson(lightingJson({ ambient: "DAYLIGHT", ledger_version: 4 })), 8)));
  await rig.settle();
  assert.equal(layerRoot(rig).dataset.state, "darkness");
  assert.equal(layerRoot(rig).dataset.ledgerVersion, "5");
});

test("after lighting, a scene that no longer carries it clears the lighting instead of leaving a stale picture", async () => {
  const { rig, viewer } = await started();
  assert.equal(layerRoot(rig).dataset.state, "darkness");
  viewer.update(combatView(newer(sceneJson(), 4)));
  await rig.settle();
  assert.equal(layerRoot(rig).dataset.state, "none");
  assert.equal(rig.findAll(".geo-lit-hole").length, 0);
  assert.equal(rig.findAll(".geo-light-flame").length, 0);
  assert.equal(rig.find(".geo-darkness").getAttribute("display"), "none");
  assert.equal(rig.root.dataset.illumination, "unavailable");
});

test("an unavailable battlefield and an unverifiable lighting block both clear the lighting", async () => {
  const { rig, viewer } = await started();
  viewer.update(combatView({ contract: "aidm.geoviewer.v1", status: "UNAVAILABLE", reason: "SCENE_BUILD_FAILED",
    encounter_id: "enc-1", state_version: 4 }));
  await rig.settle();
  assert.equal(layerRoot(rig).dataset.state, "none");
  viewer.update(combatView(newer(litSceneJson(lightingJson({ ambient: "DUSK" })), 5)));
  await rig.settle();
  assert.equal(rig.root.dataset.state, "invalid");
  assert.equal(layerRoot(rig).dataset.state, "none");
  assert.equal(rig.find(".geo-light-key").hidden, true);
});

test("a different encounter starts from its own lighting, never the previous one", async () => {
  const { rig, viewer } = await started();
  viewer.update(combatView({ ...sceneJson({ encounter_id: "enc-2", state_version: 1 }) }));
  await rig.settle();
  assert.equal(layerRoot(rig).dataset.state, "none");
});

test("selecting an attacker shows the not-seen line in words and in its own style", async () => {
  const scene = litSceneJson(lightingJson({}, [lightJson()]), {
    relations: [{ actor_id: "alho", targets: [{ ...target("orc-01", 5, "MELEE_IN_REACH"), sight: "INFRAVISION" }, target("orc-02", 40, "NOT_SEEN")] }],
  });
  const { rig, viewer } = await started(scene);
  rig.click("alho");
  const lines = viewer.getState().lines;
  assert.deepEqual(lines.map((l) => [l.id, l.state, l.label]), [
    ["orc-01", "MELEE_IN_REACH", "5.0 ft · seen by infravision"], ["orc-02", "NOT_SEEN", "40.0 ft · not seen by this combatant"]]);
  assert.equal(lines[1].style.key, "not-seen");
  const card = rig.card().textContent;
  assert.match(card, /not seen by this combatant/);
});

test("lighting never takes a pointer event, and the layer sits under the lines and hit areas", async () => {
  const css = readFileSync(new URL("../static/geoviewer.css", import.meta.url), "utf8");
  assert.match(css, /\.geo-illumination, \.geo-illumination \* \{ pointer-events: none; \}/);
  const { rig } = await started();
  const overlay = rig.find(".geo-overlay");
  const order = overlay.children.map((c) => [...c._classes][0]);
  assert.ok(order.indexOf("geo-layers") < order.indexOf("geo-lines") && order.indexOf("geo-lines") < order.indexOf("geo-picks"), order.join(","));
  rig.click("orc-01");
  assert.equal(rig.root.dataset.selected, "orc-01", "clicking through the darkness still selects");
});

test("the built-in lighting layer is the one called illumination and a replacement can take its place", async () => {
  const { rig, viewer } = await started();
  assert.deepEqual(viewer.layers.list(), ["illumination"]);
  const seen = [];
  viewer.layers.register("illumination", { draw: (c) => seen.push(c) });
  rig.scheduler.flush();
  assert.ok(seen.at(-1).anchors instanceof Map && seen.at(-1).counterRadiusPx > 0, "layers also receive counter anchors and size");
});

test("drawing many lights stays well inside a frame budget on the fake DOM (recorded, generous bound)", async () => {
  const sources = Array.from({ length: 24 }, (_, i) => lightJson({ source_id: `t${i}`, position: { x_ft: i * 3, y_ft: (i % 5) * 4, z_ft: 0 } }));
  const { rig, viewer } = await started(litSceneJson(lightingJson({}, sources)));
  const started_ = performance.now();
  for (let i = 0; i < 50; i += 1) { viewer.commands?.zoomIn?.(); viewer.redraw(); }
  const perDraw = (performance.now() - started_) / 50;
  assert.ok(perDraw < 100, `average ${perDraw.toFixed(2)} ms per full redraw of 24 lights`);
  assert.equal(rig.findAll(".geo-light-flame").length, 24);
});

// ── The 3D floor carries the light where WebGL runs (25 Dec UAT) ─────────────

test("with a 3D renderer that lights its floor, no dark sheet is drawn over it: only the exact rim and the flame", async () => {
  const content = [];
  const { rig, viewer } = await started(litSceneJson(), { renderer: { lightsFloor: true, setContent: (c) => content.push(c) } });
  assert.equal(layerRoot(rig).dataset.floor, "webgl");
  assert.equal(rig.find(".geo-darkness").getAttribute("display"), "none");
  for (const gone of [".geo-lit-hole", ".geo-light-glow", ".geo-counter-halo"]) assert.equal(rig.findAll(gone).length, 0, gone);
  assert.equal(rig.findAll(".geo-light-rim").length, 1);
  assert.equal(rig.findAll(".geo-light-flame").length, 1);
  assert.equal(content.at(-1).illumination.sources.length, 1, "the renderer is given the accepted lighting");
  viewer.update(combatView(newer(litSceneJson(lightingJson({ ledger_version: 2 }, [])), 4)));
  await rig.settle();
  assert.equal(content.at(-1).illumination.sources.length, 0, "and the new lighting with the very next scene");
  assert.equal(rig.findAll(".geo-light-rim").length, 0);
});

test("a renderer that cannot light its floor keeps the dark sheet, so unlit ground is never shown bright", async () => {
  const { rig } = await started();
  assert.equal(layerRoot(rig).dataset.floor, "overlay");
  assert.equal(rig.find(".geo-darkness").getAttribute("display"), null);
});

test("the floor light is given exact circles: 30 ft at floor height, smaller when the light is held above it", () => {
  const source = (z, extra = {}) => ({ point: { x: 3, y: 4, z }, radiusFt: 30, emission: "PHYSICAL", ...extra });
  const lit = (sources, ambient = "DARKNESS") => floorLights({ status: "AVAILABLE", ambient, sources }, 0);
  assert.deepEqual(lit([source(0)]), { shown: true, lights: [[3, 4, 30, 0]] });
  assert.deepEqual(lit([source(18, { emission: "MAGICAL" })]), { shown: true, lights: [[3, 4, 24, 1]] }, "18-24-30 triangle");
  assert.deepEqual(lit([source(31)]), { shown: true, lights: [] }, "a light too high to reach the floor lights none of it");
  assert.deepEqual(lit([]), { shown: true, lights: [] }, "no light: everything is dark");
  assert.deepEqual(lit([source(0)], "DAYLIGHT"), { shown: false, lights: [] });
  assert.deepEqual(floorLights({ status: "UNAVAILABLE" }, 0), { shown: false, lights: [] });
  assert.deepEqual(floorLights(null, 0), { shown: false, lights: [] });
});

test("the drawn rim lies on the floor and every vertex is still exactly the rule radius from the raised light", () => {
  const scene = planFor(lightingJson({}, [lightJson({ position: { x_ft: 3, y_ft: 4, z_ft: 18 } })])).scene;
  const plan = Layer.planIllumination({ scene, project: (p) => ({ x: p.x, y: p.y, z: p.z }), viewport: { width: 1, height: 1 }, floorZ: 0 });
  for (const p of plan.lights[0].rim) assert.ok(Math.abs(Math.hypot(p.x - 3, p.y - 4, 18) - 30) < 1e-9);
});

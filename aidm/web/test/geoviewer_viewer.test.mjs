/* AIDM-DES-018.2.2 — GeoViewer behaviour tests: the real viewer module on a fake DOM (offline, no Three.js).
 *
 * Purpose: Prove selection, relationship lines, hover rules, camera controls, version handling, failure fallbacks and
 *          the "presentation only" boundary: the page draws server facts and adjudicates nothing.
 * Usage:   node --test aidm/web/test/geoviewer_viewer.test.mjs
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial tests.
 */
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import test from "node:test";

import * as Cam from "../static/geoviewer/camera.mjs";
import * as Model from "../static/geoviewer/model.mjs";
import { mountGeoViewer } from "../static/geoviewer/viewer.mjs";
import { mountChat } from "../static/chat.mjs";
import { combatView, details, foe, party, sceneJson, target } from "./geoviewer_fixtures.mjs";
import { makeRig } from "./geoviewer_fake_dom.mjs";

const TAU = Math.PI * 2;
const yawDelta = (from, to) => ((((to - from) + Math.PI) % TAU) + TAU) % TAU - Math.PI;
const near = (a, b, eps = 1e-9) => Math.abs(a - b) < eps;

async function started(over = {}, rigOptions = {}) {
  const rig = makeRig(rigOptions);
  const viewer = mountGeoViewer(rig.doc, rig.options);
  viewer.update(combatView(sceneJson(over)));
  await rig.settle();
  return { rig, viewer };
}

// ── Mounting and empty state ─────────────────────────────────────────────────

test("a page without the GeoViewer markup mounts nothing (the chat page keeps working)", () => {
  const rig = makeRig();
  rig.doc.byId.delete("geoviewer");
  assert.equal(mountGeoViewer(rig.doc, rig.options), null);
  const rig2 = makeRig();
  rig2.doc.byId.delete("geo-body");
  assert.equal(mountGeoViewer(rig2.doc, rig2.options), null);
});

test("before any battle the viewer says so and draws nothing", async () => {
  const rig = makeRig();
  const viewer = mountGeoViewer(rig.doc, rig.options);
  assert.equal(rig.root.dataset.state, "empty");
  assert.match(rig.notice().textContent, /Start a battle/);
  assert.equal(rig.status.textContent, "No encounter started");
  assert.equal(rig.findAll(".geo-pick").length, 0);
  viewer.update({});                              // an older server without the block
  viewer.update(null);
  viewer.update("nonsense");
  await rig.settle();
  assert.equal(rig.root.dataset.state, "empty");
  assert.equal(rig.loads.length, 0, "no renderer is loaded until there is something to draw");
});

// ── Drawing the authoritative scene ──────────────────────────────────────────

test("a scene draws one hit area and one name per combatant, using names and never counter numbers", async () => {
  const { rig } = await started();
  assert.equal(rig.root.dataset.state, "ready");
  assert.equal(rig.root.dataset.renderer, "ready");
  assert.equal(rig.root.dataset.encounter, "enc-1");
  assert.equal(rig.root.dataset.stateVersion, "3");
  assert.equal(rig.findAll(".geo-pick").length, 6);
  const names = rig.labels().map((l) => l.textContent).sort();
  assert.deepEqual(names, ["Alho", "Evro", "Orc 1", "Orc 2", "Orc 3", "Sho-Rembo"]);
  for (const text of names) assert.doesNotMatch(text, /orc-0\d|^\d+$/);
  assert.equal(rig.status.textContent, "Round 1 · state v3");
  assert.match(rig.find(".geo-caption").textContent, /Illumination: unavailable \(DES-018\.2\.3\)\. Nothing is shown as lit or dark\./);
});

test("the renderer is handed exactly the server's positions and lighting, and nothing else about the game", async () => {
  const { rig } = await started();
  const content = rig.renderer.calls.content.at(-1);
  assert.deepEqual(Object.keys(content).sort(), ["bounds", "combatants", "illumination"]);
  assert.ok(content.illumination === null || content.illumination.status === "UNAVAILABLE", "this battle models no light");
  const given = Object.fromEntries(content.combatants.map((c) => [c.id, [c.position.x, c.position.y, c.position.z]]));
  assert.deepEqual(given, {
    alho: [0, 0, 0], evro: [0, 5, 0], "sho-rembo": [0, 10, 0], "orc-01": [5, 0, 0], "orc-02": [5, 5, 0], "orc-03": [5, 10, 0],
  });
  assert.equal(rig.renderer.calls.render.length > 0, true);
  const last = rig.renderer.calls.render.at(-1);
  assert.equal(last.viewport.width, 800);
  assert.equal(last.ui.selectedId, null);
});

test("roles are marked by ring/name colour class and a shape glyph, in the legend too", async () => {
  const { rig } = await started();
  const byName = Object.fromEntries(rig.labels().map((l) => [l.textContent, l]));
  assert.ok(byName.Alho.classList.contains("geo-label--pc"));
  assert.ok(byName.Evro.classList.contains("geo-label--ally"));
  assert.ok(byName["Orc 1"].classList.contains("geo-label--hostile"));
  const legendText = rig.find(".geo-legend").textContent;
  for (const word of ["Melee · in reach", "Missile · clear", "Blocked", "Out of range", "Unknown", "Distance only", "Player", "Allied NPC", "Hostile"]) {
    assert.ok(legendText.includes(word), word);
  }
  const glyphs = rig.findAll(".geo-glyph").map((g) => g.textContent);
  assert.deepEqual(glyphs, ["\u25CF", "\u25C6", "\u25B2"]);
});

test("the viewer shows server distances and states as given; it never recomputes them from positions", async () => {
  // Orc 1 is drawn 45 ft away, yet the authoritative relation says 5 ft and MELEE_IN_REACH.
  const scene = sceneJson();
  scene.combatants[3] = foe("orc-01", "Orc 1", 50, 0);
  const { rig } = await started(scene);
  rig.click("alho");
  const toOrc1 = rig.lines().find((l) => l.dataset.target === "orc-01");
  assert.equal(toOrc1.dataset.distance, "5");
  assert.equal(toOrc1.children[3].textContent, "5.0 ft");
  assert.equal(toOrc1.dataset.state, "MELEE_IN_REACH");
  assert.equal(toOrc1.children[1].getAttribute("stroke"), "#d9822b");
});

// ── Selection and relationship lines ─────────────────────────────────────────

test("selecting a combatant draws lines only for that combatant, in the agreed colours and patterns", async () => {
  const { rig } = await started();
  assert.equal(rig.lines().length, 0, "no lines until something is selected");
  rig.click("alho");
  assert.equal(rig.root.dataset.selected, "alho");
  const rows = rig.lines().map((l) => ({
    to: l.dataset.target, from: l.dataset.from, state: l.dataset.state,
    colour: l.children[1].getAttribute("stroke"), dash: l.children[1].getAttribute("stroke-dasharray"), text: l.children[3].textContent,
  })).sort((a, b) => a.to.localeCompare(b.to));
  assert.deepEqual(rows, [
    { to: "orc-01", from: "alho", state: "MELEE_IN_REACH", colour: "#d9822b", dash: null, text: "5.0 ft" },
    { to: "orc-02", from: "alho", state: "OUT_OF_RANGE", colour: "#6f6f6f", dash: "2 5", text: "7.1 ft" },
    { to: "orc-03", from: "alho", state: "OUT_OF_RANGE", colour: "#6f6f6f", dash: "2 5", text: "11.2 ft" },
  ]);
});

test("distance-label toggle preserves authoritative lines, selection and display preference through redraws", async () => {
  const { rig, viewer } = await started();
  const toggle = rig.button("Distance labels");
  const linesHidden = () => rig.find(".geo-lines").classList.contains("is-distance-hidden");
  const facts = () => rig.lines().map((g) => [g.dataset.target, g.dataset.state, g.dataset.distance,
    g.children[1].getAttribute("stroke"), g.children[1].getAttribute("stroke-dasharray")]);
  assert.equal(toggle.getAttribute("aria-pressed"), "true");
  assert.equal(linesHidden(), false);
  rig.click("alho");
  const before = facts();
  const names = rig.labels().map((n) => n.textContent);
  const camera = viewer.getState().camera;
  const version = rig.root.dataset.stateVersion;
  rig.press("Distance labels");
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  assert.equal(linesHidden(), true);
  assert.deepEqual(facts(), before);
  assert.deepEqual(rig.labels().map((n) => n.textContent), names);
  assert.equal(rig.root.dataset.selected, "alho");
  assert.equal(rig.root.dataset.stateVersion, version);
  assert.ok(Cam.sameCamera(viewer.getState().camera, camera));
  assert.equal(viewer.getState().lines.find((l) => l.id === "orc-02").distanceFt, 7.0710678);
  assert.match(rig.find(".geo-card-targets").textContent, /7\.1 ft/);

  rig.press("Orbit camera right");
  rig.press("Zoom in");
  rig.press("Pan right");
  assert.equal(linesHidden(), true);
  assert.deepEqual(facts(), before);
  rig.click(null);
  rig.click("evro", { pointerType: "touch" });
  assert.equal(linesHidden(), true);
  assert.equal(rig.root.dataset.selected, "evro");
  assert.ok(rig.lines().every((g) => g.dataset.from === "evro"));

  const next = sceneJson({ state_version: 4, round: 2 });
  next.relations[1].targets = [
    target("orc-01", 25.04, "MISSILE_CLEAR", "CLEAR"),
    target("orc-02", 7.0710678, "OUT_OF_RANGE", "CLEAR"),
  ];
  viewer.update(combatView(next));
  await rig.settle();
  assert.equal(linesHidden(), true);
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  assert.equal(rig.root.dataset.stateVersion, "4");
  const updated = facts();
  rig.press("Distance labels");
  assert.equal(linesHidden(), false);
  assert.equal(toggle.getAttribute("aria-pressed"), "true");
  assert.deepEqual(facts(), updated);
  const labels = rig.lines().map((g) => [g.dataset.distance, g.children[3].textContent]);
  assert.ok(labels.some(([raw, text]) => raw === "25.04" && text === "25.0 ft"));
  assert.ok(labels.some(([raw, text]) => raw === "7.0710678" && text === "7.1 ft"));
});

test("clicking another combatant replaces the selection; clicking empty space clears it", async () => {
  const { rig } = await started();
  rig.click("alho");
  rig.click("evro");
  assert.equal(rig.root.dataset.selected, "evro");
  const lines = rig.lines();
  assert.equal(lines.length, 3);
  assert.ok(lines.every((l) => l.dataset.from === "evro"), "nothing left over from the previous selection");
  assert.equal(lines.find((l) => l.dataset.target === "orc-02").children[1].getAttribute("stroke"), "#d9822b");
  rig.click(null);
  assert.equal(rig.root.dataset.selected, "");
  assert.equal(rig.lines().length, 0);
  assert.equal(rig.card().hidden, true);
});

test("only the enemies the server lists get lines (a hidden or defeated enemy is simply not drawn)", async () => {
  const scene = sceneJson();
  scene.relations[0].targets = scene.relations[0].targets.filter((t) => t.actor_id !== "orc-03");
  const { rig } = await started(scene);
  rig.click("alho");
  assert.deepEqual(rig.lines().map((l) => l.dataset.target).sort(), ["orc-01", "orc-02"]);
});

test("a hostile selection shows distance-only lines, and its card shows no equipment or statistics", async () => {
  const { rig } = await started();
  rig.click("orc-01");
  const rows = rig.lines().map((l) => [l.dataset.target, l.dataset.state, l.children[3].textContent]).sort();
  assert.deepEqual(rows, [["alho", "NOT_DISCLOSED", "5.0 ft"], ["evro", "NOT_DISCLOSED", "7.1 ft"]]);
  const card = rig.card().textContent;
  assert.match(card, /Opponent statistics and equipment are private/);
  assert.doesNotMatch(card, /\bHP\b|\bAC\b|Weapon|Longsword/);
});

test("UNKNOWN is drawn as unknown, with words, and never as a confirmed colour", async () => {
  const scene = sceneJson();
  scene.relations[0].targets = [
    target("orc-01", 12, "UNKNOWN_LOS", "UNKNOWN"), target("orc-02", null, "UNKNOWN_RANGE", null), target("orc-03", 5, "UNKNOWN_WEAPON", null),
  ];
  const { rig } = await started(scene);
  rig.click("alho");
  const rows = Object.fromEntries(rig.lines().map((l) => [l.dataset.target, [l.children[1].getAttribute("stroke"), l.children[3].textContent]]));
  assert.deepEqual(rows, {
    "orc-01": ["#7a5aa6", "12.0 ft · LOS unknown"],
    "orc-02": ["#7a5aa6", "? ft · range unknown"],
    "orc-03": ["#7a5aa6", "5.0 ft · weapon unknown"],
  });
});

test("the selection card lists each distance as text, so nothing depends on colour", async () => {
  const { rig } = await started();
  rig.click("alho");
  const items = rig.findAll(".geo-card-targets li").map((li) => li.textContent);
  assert.deepEqual(items, ["Orc 1: 5.0 ft · melee in reach", "Orc 2: 7.1 ft · out of range", "Orc 3: 11.2 ft · out of range"]);
  assert.match(rig.find("[aria-live]").textContent, /^Alho: 3 living enemies\./);
});

test("a downed party member can be selected; the card says there are no lines", async () => {
  const scene = sceneJson();
  scene.combatants[1] = party("evro", "Evro", 0, 5, { role: "ALLIED_NPC", status: "DOWN", details: details({ hp_current: 0, conditions: ["UNCONSCIOUS"] }) });
  scene.relations = scene.relations.filter((r) => r.actor_id !== "evro");
  const { rig } = await started(scene);
  rig.click("evro");
  assert.equal(rig.lines().length, 0);
  assert.match(rig.find("[aria-live]").textContent, /Evro is down; no lines are shown\./);
  assert.ok(rig.labels().find((l) => l.textContent === "Evro (down)").classList.contains("is-down"));
});

test("card buttons and the Clear control work without clearing through the picture", async () => {
  const { rig } = await started();
  rig.click("alho");
  rig.view().dispatch("pointerdown", { target: rig.button("Show details"), pointerId: 2, pointerType: "mouse", button: 0 });
  rig.view().dispatch("pointerup", { target: rig.button("Show details"), pointerId: 2, pointerType: "mouse", button: 0 });
  assert.equal(rig.root.dataset.selected, "alho", "pressing a card control is not a click on empty space");
  rig.button("Show details").dispatch("click", {});
  assert.equal(rig.card().dataset.expanded, "true");
  assert.match(rig.card().textContent, /Class\s*Human Fighter 1/);
  rig.button("Clear selection").dispatch("click", {});
  assert.equal(rig.root.dataset.selected, "");
});

test("touch devices start with the selection details open; mouse devices keep the card compact", async () => {
  const before = globalThis.matchMedia;
  try {
    globalThis.matchMedia = (query) => ({ matches: query === "(pointer: coarse)" });
    const touch = await started();
    touch.rig.click("alho", { pointerType: "touch" });
    assert.equal(touch.rig.card().dataset.expanded, "true");
    delete globalThis.matchMedia;
    const mouse = await started();
    mouse.rig.click("alho");
    assert.equal(mouse.rig.card().dataset.expanded, "false");
  } finally {
    if (before === undefined) delete globalThis.matchMedia; else globalThis.matchMedia = before;
  }
});

test("the combatant list is a keyboard- and screen-reader-friendly way to select", async () => {
  const { rig } = await started();
  assert.match(rig.find(".geo-roster summary").textContent, /Combatants \(6\)/);
  const items = rig.findAll(".geo-roster-item");
  assert.equal(items.length, 6);
  assert.equal(items.find((b) => b.dataset.actorId === "sho-rembo").textContent, "Sho-Rembo · Player character · HP 3/9");
  assert.equal(items.find((b) => b.dataset.actorId === "orc-01").textContent, "Orc 1 · Hostile", "no opponent statistics in the list");
  items.find((b) => b.dataset.actorId === "alho").dispatch("click", {});
  assert.equal(rig.root.dataset.selected, "alho");
  assert.equal(items.find((b) => b.dataset.actorId === "alho").getAttribute("aria-pressed"), "true");
});

// ── Hover information ────────────────────────────────────────────────────────

test("hovering a PC or allied NPC shows authoritative details; opponents never get a tooltip", async () => {
  const { rig } = await started();
  rig.hover("sho-rembo");
  const tip = rig.tooltip();
  assert.equal(tip.hidden, false);
  for (const expected of ["Sho-Rembo", "Player character", "Human Fighter 1", "3 / 9", "Longsword", "Poisoned, Held down"]) {
    assert.ok(tip.textContent.includes(expected), expected);
  }
  rig.hover("evro");
  assert.match(rig.tooltip().textContent, /Allied NPC/);
  rig.hover("orc-01");
  assert.equal(rig.tooltip().hidden, true);
  assert.equal(rig.tooltip().textContent, "");
  rig.hover(null);
  assert.equal(rig.tooltip().hidden, true);
});

test("no tooltip for the selected combatant (its card already shows the facts), none for touch hover, none after leaving", async () => {
  const { rig } = await started();
  rig.click("alho");
  rig.hover("alho");
  assert.equal(rig.tooltip().hidden, true);
  rig.hover("evro", { pointerType: "touch" });
  assert.equal(rig.tooltip().hidden, true);
  rig.hover("evro");
  assert.equal(rig.tooltip().hidden, false);
  rig.view().dispatch("pointerleave", { pointerType: "mouse" });
  assert.equal(rig.tooltip().hidden, true);
});

// ── Camera ───────────────────────────────────────────────────────────────────

test("the first view frames the encounter at the isometric preset", async () => {
  const { viewer } = await started();
  const cam = viewer.getState().camera;
  assert.ok(near(cam.yaw, Cam.ISO_YAW) && near(cam.pitch, Cam.ISO_PITCH));
  assert.ok(near(cam.target.x, 2.5) && near(cam.target.y, 5), "centred on the combatants");
});

test("orbit buttons rotate a full 360° in either direction and return to the start", async () => {
  const { rig, viewer } = await started();
  const start = viewer.getState().camera;
  rig.press("Orbit camera left");
  assert.ok(near(yawDelta(start.yaw, viewer.getState().camera.yaw), -Cam.STEPS.rotate));
  rig.press("Orbit camera right");
  assert.ok(near(yawDelta(start.yaw, viewer.getState().camera.yaw), 0), "left then right is a no-op");

  const turns = Math.round(TAU / Cam.STEPS.rotate);
  assert.equal(turns, 36);
  for (let i = 0; i < turns / 2; i += 1) rig.press("Orbit camera right");
  assert.ok(near(Math.abs(yawDelta(start.yaw, viewer.getState().camera.yaw)), Math.PI, 1e-6), "half the steps is half a turn");
  for (let i = 0; i < turns / 2; i += 1) rig.press("Orbit camera right");
  assert.ok(near(yawDelta(start.yaw, viewer.getState().camera.yaw), 0, 1e-6), "36 steps of 10° is one full turn");
  for (let i = 0; i < turns; i += 1) rig.press("Orbit camera left");
  assert.ok(near(yawDelta(start.yaw, viewer.getState().camera.yaw), 0, 1e-6), "and a full turn the other way");
  assert.ok(Cam.sameCamera({ ...viewer.getState().camera, yaw: start.yaw }, start), "rotation changes nothing but the angle");
});

test("elevation changes the tilt and stops at the limits", async () => {
  const { rig, viewer } = await started();
  const start = viewer.getState().camera.pitch;
  rig.press("Raise camera");
  assert.ok(near(viewer.getState().camera.pitch, start + Cam.STEPS.tilt));
  for (let i = 0; i < 30; i += 1) rig.press("Raise camera");
  assert.ok(near(viewer.getState().camera.pitch, Cam.PITCH_MAX), "straight down is the ceiling");
  for (let i = 0; i < 40; i += 1) rig.press("Lower camera");
  assert.ok(near(viewer.getState().camera.pitch, Cam.PITCH_MIN), "never lower than the floor angle");
});

test("zoom in and out step by a fixed factor and stay within limits", async () => {
  const { rig, viewer } = await started();
  const start = viewer.getState().camera.viewHeightFt;
  rig.press("Zoom in");
  assert.ok(near(viewer.getState().camera.viewHeightFt, start / Cam.STEPS.zoom));
  rig.press("Zoom out");
  rig.press("Zoom out");
  assert.ok(near(viewer.getState().camera.viewHeightFt, start * Cam.STEPS.zoom));
  for (let i = 0; i < 40; i += 1) rig.press("Zoom in");
  assert.ok(viewer.getState().camera.viewHeightFt >= Cam.MIN_VIEW_FT - 1e-9);
  for (let i = 0; i < 60; i += 1) rig.press("Zoom out");
  assert.ok(viewer.getState().camera.viewHeightFt <= 400 + 1e-9);
});

test("pan moves the target, and Reset returns to the framed view", async () => {
  const { rig, viewer } = await started();
  const start = viewer.getState().camera;
  rig.press("Pan right");
  rig.press("Pan up");
  const panned = viewer.getState().camera;
  assert.ok(!near(panned.target.x, start.target.x) || !near(panned.target.y, start.target.y));
  rig.press("Reset view");
  assert.ok(Cam.sameCamera(viewer.getState().camera, start));
});

test("Top-down and Isometric presets change the angle only; zoom and target are kept", async () => {
  const { rig, viewer } = await started();
  rig.press("Zoom in");
  rig.press("Pan left");
  const before = viewer.getState().camera;
  rig.press("Top-down view");
  const top = viewer.getState().camera;
  assert.ok(near(top.pitch, Cam.PITCH_MAX) && near(top.yaw, 0));
  assert.ok(near(top.viewHeightFt, before.viewHeightFt) && near(top.target.x, before.target.x) && near(top.target.y, before.target.y));
  rig.press("Isometric view");
  const iso = viewer.getState().camera;
  assert.ok(near(iso.pitch, Cam.ISO_PITCH) && near(iso.yaw, Cam.ISO_YAW));
  assert.ok(near(iso.viewHeightFt, before.viewHeightFt));
});

test("the camera is preserved when an accepted state change repaints, and reset for a different encounter", async () => {
  const { rig, viewer } = await started();
  rig.press("Orbit camera right");
  rig.press("Zoom in");
  rig.press("Pan left");
  const mine = viewer.getState().camera;
  viewer.update(combatView(sceneJson({ state_version: 4, round: 2 })));
  await rig.settle();
  assert.equal(rig.root.dataset.stateVersion, "4");
  assert.ok(Cam.sameCamera(viewer.getState().camera, mine), "camera untouched across rounds");
  viewer.update(combatView(sceneJson({ encounter_id: "enc-2", state_version: 0 })));
  await rig.settle();
  assert.equal(rig.root.dataset.encounter, "enc-2");
  const refit = viewer.getState().camera;
  assert.ok(near(refit.yaw, Cam.ISO_YAW) && near(refit.pitch, Cam.ISO_PITCH), "a new encounter is framed afresh");
});

test("mouse wheel zooms about the pointer and the page does not scroll", async () => {
  const { rig, viewer } = await started();
  const start = viewer.getState().camera.viewHeightFt;
  const event = rig.view().dispatch("wheel", { deltaY: -120, deltaMode: 0, clientX: 400, clientY: 250 });
  assert.equal(event.defaultPrevented, true);
  assert.ok(viewer.getState().camera.viewHeightFt < start);
  rig.view().dispatch("wheel", { deltaY: 240, deltaMode: 0, clientX: 400, clientY: 250 });
  assert.ok(viewer.getState().camera.viewHeightFt > 0);
});

test("dragging rotates, shift-dragging pans, and a drag is never mistaken for a click", async () => {
  const { rig, viewer } = await started();
  const start = viewer.getState().camera;
  const view = rig.view();
  const base = { pointerId: 3, pointerType: "mouse", button: 0 };
  view.dispatch("pointerdown", { ...base, target: rig.pick("alho"), clientX: 100, clientY: 100 });
  view.dispatch("pointermove", { ...base, target: view, clientX: 160, clientY: 100 });
  view.dispatch("pointerup", { ...base, target: view, clientX: 160, clientY: 100 });
  rig.scheduler.flush();
  assert.equal(rig.root.dataset.selected, "", "dragging from a counter does not select it");
  assert.ok(!near(viewer.getState().camera.yaw, start.yaw), "the drag rotated the view");

  const rotated = viewer.getState().camera;
  view.dispatch("pointerdown", { ...base, pointerId: 4, shiftKey: true, target: view, clientX: 100, clientY: 100 });
  view.dispatch("pointermove", { ...base, pointerId: 4, shiftKey: true, target: view, clientX: 130, clientY: 120 });
  view.dispatch("pointerup", { ...base, pointerId: 4, target: view, clientX: 130, clientY: 120 });
  rig.scheduler.flush();
  const panned = viewer.getState().camera;
  assert.ok(near(panned.yaw, rotated.yaw), "shift-drag keeps the angle");
  assert.ok(!near(panned.target.x, rotated.target.x) || !near(panned.target.y, rotated.target.y));
});

test("only two genuine blank primary taps toggle drag mode; capture retargeting cannot turn counters into blank space", async () => {
  const { rig, viewer } = await started();
  const view = rig.view();
  const toggle = rig.button("Camera pan mode");
  const dbl = () => view.dispatch("dblclick", { button: 0, target: view });
  const mode = () => rig.root.dataset.dragMode;
  const camera = viewer.getState().camera;
  const version = rig.root.dataset.stateVersion;
  assert.equal(mode(), "orbit");
  assert.equal(toggle.textContent, "Orbit drag");
  assert.equal(toggle.getAttribute("aria-pressed"), "false");
  rig.click("alho");
  rig.click("alho");
  assert.equal(dbl().defaultPrevented, false);
  assert.equal(mode(), "orbit");
  assert.equal(rig.root.dataset.selected, "alho");

  rig.click(null);
  assert.equal(rig.root.dataset.selected, "");
  assert.equal(mode(), "orbit");
  rig.click(null);
  assert.equal(dbl().defaultPrevented, true);
  assert.equal(mode(), "pan");
  assert.equal(toggle.textContent, "Pan drag");
  assert.equal(toggle.getAttribute("aria-pressed"), "true");
  assert.match(view.getAttribute("aria-label"), /Drag mode: pan/);
  for (const other of ["alho", "evro"]) {
    rig.click(null);
    rig.click(other);
    assert.equal(dbl().defaultPrevented, false);
    assert.equal(mode(), "pan");
  }
  for (const init of [{ button: 2 }, { shiftKey: true }, { pointerType: "touch" }]) {
    rig.click(null, init);
    rig.click(null, init);
    assert.equal(dbl().defaultPrevented, false);
    assert.equal(mode(), "pan");
  }
  rig.click(null);
  view.dispatch("pointerdown", { pointerId: 7, pointerType: "mouse", button: 0, clientX: 50, clientY: 50 });
  view.dispatch("pointercancel", { pointerId: 7 });
  assert.equal(dbl().defaultPrevented, false);
  assert.equal(mode(), "pan");
  rig.click(null);
  rig.click(null);
  assert.equal(dbl().defaultPrevented, true);
  assert.equal(mode(), "orbit");
  assert.ok(Cam.sameCamera(viewer.getState().camera, camera), "mode switches never move the camera");
  assert.equal(rig.root.dataset.stateVersion, version);
});

test("toolbar mode controls primary drags, cursor state, touch and persists through camera commands and combat updates", async () => {
  const { rig, viewer } = await started();
  const view = rig.view();
  const base = { pointerId: 3, pointerType: "mouse", button: 0, target: view, clientX: 100, clientY: 100 };
  const mode = () => rig.root.dataset.dragMode;
  const camera = viewer.getState().camera;
  rig.press("Camera pan mode");
  assert.equal(mode(), "pan");
  assert.ok(Cam.sameCamera(viewer.getState().camera, camera));
  view.dispatch("pointerdown", base);
  assert.equal(view.dataset.activeGesture, "pan");
  view.dispatch("pointermove", { ...base, clientX: 145, clientY: 120 });
  view.dispatch("pointerup", { ...base, clientX: 145, clientY: 120 });
  assert.equal(view.dataset.activeGesture, "");
  const panned = viewer.getState().camera;
  assert.equal(panned.yaw, camera.yaw);
  assert.equal(panned.pitch, camera.pitch);
  assert.notDeepEqual(panned.target, camera.target);
  rig.click(null);
  assert.equal(view.dispatch("dblclick", { button: 0 }).defaultPrevented, false, "a drag is not a blank tap");
  view.dispatch("pointerdown", base);
  view.dispatch("lostpointercapture", { pointerId: 3 });
  assert.equal(view.dataset.activeGesture, "");
  const finger = { ...base, pointerId: 4, pointerType: "touch" };
  view.dispatch("pointerdown", finger);
  assert.equal(view.dataset.activeGesture, "pan");
  view.dispatch("pointermove", { ...finger, clientX: 130, clientY: 115 });
  view.dispatch("pointerup", { ...finger, clientX: 130, clientY: 115 });
  assert.equal(viewer.getState().camera.yaw, panned.yaw);
  assert.notDeepEqual(viewer.getState().camera.target, panned.target);

  rig.press("Zoom in");
  rig.press("Top-down view");
  rig.key("ArrowRight");
  rig.press("Reset view");
  assert.equal(mode(), "pan");
  rig.click("alho", { pointerType: "touch" });
  assert.equal(rig.root.dataset.selected, "alho");
  viewer.update(combatView(sceneJson({ state_version: 4, round: 2 })));
  await rig.settle();
  assert.equal(mode(), "pan");
  assert.equal(rig.root.dataset.stateVersion, "4");
  rig.press("Camera pan mode");
  const before = viewer.getState().camera;
  view.dispatch("pointerdown", base);
  assert.equal(view.dataset.activeGesture, "rotate");
  view.dispatch("pointermove", { ...base, clientX: 145, clientY: 120 });
  view.dispatch("pointerup", { ...base, clientX: 145, clientY: 120 });
  assert.equal(view.dataset.activeGesture, "");
  const rotated = viewer.getState().camera;
  assert.notEqual(rotated.yaw, before.yaw);
  assert.deepEqual(rotated.target, before.target);
  assert.equal(mode(), "orbit");
});

test("a tiny movement still counts as a click; a finger needs a slightly larger allowance", async () => {
  const { rig } = await started();
  const view = rig.view();
  const base = { pointerId: 5, pointerType: "mouse", button: 0, target: rig.pick("evro"), clientX: 100, clientY: 100 };
  view.dispatch("pointerdown", base);
  view.dispatch("pointermove", { ...base, clientX: 102, clientY: 101 });
  view.dispatch("pointerup", { ...base, clientX: 102, clientY: 101 });
  assert.equal(rig.root.dataset.selected, "evro");
  rig.click(null);
  const finger = { pointerId: 6, pointerType: "touch", button: 0, target: rig.pick("evro"), clientX: 100, clientY: 100 };
  view.dispatch("pointerdown", finger);
  view.dispatch("pointermove", { ...finger, clientX: 105, clientY: 104 });
  view.dispatch("pointerup", { ...finger, clientX: 105, clientY: 104 });
  assert.equal(rig.root.dataset.selected, "evro", "a 9px finger wobble is still a tap");
});

test("two fingers pinch-zoom and never select", async () => {
  const { rig, viewer } = await started();
  const view = rig.view();
  const start = viewer.getState().camera.viewHeightFt;
  const a = { pointerType: "touch", button: 0, target: view };
  view.dispatch("pointerdown", { ...a, pointerId: 11, clientX: 300, clientY: 250 });
  view.dispatch("pointerdown", { ...a, pointerId: 12, clientX: 400, clientY: 250 });
  view.dispatch("pointermove", { ...a, pointerId: 12, clientX: 500, clientY: 250 });        // fingers spread apart
  view.dispatch("pointerup", { ...a, pointerId: 12, clientX: 500, clientY: 250 });
  view.dispatch("pointerup", { ...a, pointerId: 11, clientX: 300, clientY: 250 });
  rig.scheduler.flush();
  assert.ok(viewer.getState().camera.viewHeightFt < start, "spreading fingers zooms in");
  assert.equal(rig.root.dataset.selected, "");
});

test("keyboard: arrows orbit and tilt, Shift+arrows pan, +/- zoom, Home resets, Escape clears", async () => {
  const { rig, viewer } = await started();
  const start = viewer.getState().camera;
  assert.equal(rig.key("ArrowLeft").defaultPrevented, true);
  rig.scheduler.flush();
  assert.ok(near(yawDelta(start.yaw, viewer.getState().camera.yaw), -Cam.STEPS.rotate));
  rig.key("ArrowUp");
  assert.ok(near(viewer.getState().camera.pitch, start.pitch + Cam.STEPS.tilt));
  rig.key("+");
  assert.ok(near(viewer.getState().camera.viewHeightFt, start.viewHeightFt / Cam.STEPS.zoom));
  rig.key("-");
  assert.ok(near(viewer.getState().camera.viewHeightFt, start.viewHeightFt));
  const beforePan = viewer.getState().camera.target;
  rig.key("ArrowRight", { shiftKey: true });
  const afterPan = viewer.getState().camera.target;
  assert.ok(!near(afterPan.x, beforePan.x) || !near(afterPan.y, beforePan.y));
  rig.key("Home");
  assert.ok(Cam.sameCamera(viewer.getState().camera, start));
  rig.click("alho");
  rig.key("Escape");
  assert.equal(rig.root.dataset.selected, "");
  assert.equal(rig.key("Tab").defaultPrevented, false, "unrelated keys are left alone");
  assert.equal(rig.key("ArrowLeft", { ctrlKey: true }).defaultPrevented, false, "browser shortcuts are left alone");
});

// ── Version handling and failure states ──────────────────────────────────────

test("a late, older reply never repaints over a newer picture", async () => {
  const { rig, viewer } = await started({ state_version: 5 });
  viewer.update(combatView(sceneJson({ state_version: 4, combatants: [party("alho", "Alho Old", 0, 0)], relations: [] })));
  await rig.settle();
  assert.equal(rig.root.dataset.stateVersion, "5");
  assert.ok(rig.labels().some((l) => l.textContent === "Orc 3"));
  assert.ok(!rig.labels().some((l) => l.textContent === "Alho Old"));
});

test("the selection survives a newer scene and shows its new lines; it is dropped if the combatant leaves", async () => {
  const { rig, viewer } = await started();
  rig.click("evro");
  const next = sceneJson({ state_version: 4 });
  next.relations[1].targets = [target("orc-01", 7.07, "MISSILE_CLEAR"), target("orc-02", 5, "MELEE_IN_REACH")];
  viewer.update(combatView(next));
  await rig.settle();
  assert.equal(rig.root.dataset.selected, "evro");
  assert.deepEqual(rig.lines().map((l) => l.dataset.target).sort(), ["orc-01", "orc-02"]);
  assert.equal(rig.lines().find((l) => l.dataset.target === "orc-01").children[1].getAttribute("stroke"), "#3f9b4b");
  const gone = sceneJson({ state_version: 5, combatants: next.combatants.filter((c) => c.actor_id !== "evro"), relations: [] });
  viewer.update(combatView(gone));
  await rig.settle();
  assert.equal(rig.root.dataset.selected, "");
});

test("an unverifiable payload is reported and not drawn; a good scene recovers the view", async () => {
  const { rig, viewer } = await started();
  viewer.update(combatView({ contract: "aidm.geoviewer.v9", encounter_id: "enc-1", state_version: 9 }));
  await rig.settle();
  assert.equal(rig.root.dataset.state, "invalid");
  assert.match(rig.notice().textContent, /could not be verified/);
  assert.equal(rig.findAll(".geo-pick").length, 0);
  assert.equal(rig.lines().length, 0);
  viewer.update(combatView(sceneJson({ state_version: 6 })));
  await rig.settle();
  assert.equal(rig.root.dataset.state, "ready");
  assert.equal(rig.findAll(".geo-pick").length, 6);
});

test("an unavailable scene is shown as unavailable, with the reason, and combat is unaffected", async () => {
  const rig = makeRig();
  const viewer = mountGeoViewer(rig.doc, rig.options);
  viewer.update(combatView({ contract: Model.CONTRACT, encounter_id: "enc-1", state_version: 1, status: "UNAVAILABLE", reason: "SCENE_BUILD_FAILED" }));
  await rig.settle();
  assert.equal(rig.root.dataset.state, "unavailable");
  assert.match(rig.notice().textContent, /Battlefield unavailable\. Combat is not affected\./);
  assert.match(rig.status.textContent, /SCENE_BUILD_FAILED/);
  assert.equal(rig.findAll(".geo-pick").length, 0);
});

test("combatants without positions are listed but not drawn, with an honest notice", async () => {
  const scene = sceneJson({ combatants: [party("alho", "Alho", 0, 0, { position: null }), foe("orc-01", "Orc 1", 5, 0, { position: null })], relations: [] });
  const { rig } = await started(scene);
  assert.equal(rig.findAll(".geo-pick").length, 0);
  assert.match(rig.notice().textContent, /Positions are not available for this encounter\./);
  assert.match(rig.findAll(".geo-roster-item")[0].textContent, /position not established/);
});

test("if the 3D renderer cannot start, a flat battlefield and the list keep every interaction working", async () => {
  const { rig } = await started({}, { rendererFails: true });
  assert.equal(rig.root.dataset.renderer, "failed");
  assert.match(rig.notice().textContent, /3D view is unavailable on this device/);
  assert.ok(rig.notice().classList.contains("geo-notice--banner"));
  assert.equal(rig.find(".geo-roster").open, true);
  assert.equal(rig.findAll(".geo-flat").length, 6);
  rig.click("alho");
  assert.equal(rig.lines().length, 3, "relationship lines still work");
});

test("losing and regaining the graphics context is reported, then cleared", async () => {
  const { rig } = await started();
  rig.loads[0].onContext("lost");
  assert.equal(rig.root.dataset.renderer, "lost");
  assert.match(rig.notice().textContent, /graphics context was lost/);
  assert.equal(rig.findAll(".geo-flat").length, 0, "flat stand-ins appear on the next frame");
  rig.scheduler.flush();
  assert.equal(rig.findAll(".geo-flat").length, 6);
  rig.loads[0].onContext("restored");
  rig.scheduler.flush();
  assert.equal(rig.root.dataset.renderer, "ready");
  assert.equal(rig.notice().hidden, true);
  assert.equal(rig.findAll(".geo-flat").length, 0);
});

test("the panel can be collapsed and expanded from its header button", async () => {
  const { rig } = await started();
  rig.collapse.dispatch("click", {});
  assert.equal(rig.root.dataset.collapsed, "true");
  assert.equal(rig.collapse.getAttribute("aria-expanded"), "false");
  assert.equal(rig.collapse.textContent, "Show");
  rig.collapse.dispatch("click", {});
  assert.equal(rig.root.dataset.collapsed, "false");
  assert.equal(rig.collapse.getAttribute("aria-expanded"), "true");
  assert.equal(rig.collapse.textContent, "Hide");
});

// ── Extension point for future layers (DES-018.2.3 illumination) ─────────────

test("a future layer can draw from the same scene and camera, and a faulty layer can never break the viewer", async () => {
  const { rig, viewer } = await started();
  const seen = [];
  viewer.layers.register("illumination", { draw: (context) => seen.push(context) });
  rig.scheduler.flush();
  assert.deepEqual(viewer.layers.list(), ["illumination"]);
  const context = seen.at(-1);
  assert.equal(context.scene.encounterId, "enc-1");
  assert.ok(context.camera && context.viewport && context.svg);
  const p = context.project({ x: 0, y: 0, z: 0 });
  assert.ok(Number.isFinite(p.x) && Number.isFinite(p.y));

  const before = viewer.getState().frames;
  viewer.layers.register("broken", { draw() { throw new Error("layer bug"); } });
  rig.scheduler.flush();
  assert.deepEqual(viewer.layers.list(), ["illumination"], "the faulty layer is dropped");
  rig.press("Zoom in");
  assert.ok(viewer.getState().frames > before, "frames keep drawing");
  viewer.layers.unregister("illumination");
  assert.deepEqual(viewer.layers.list(), []);
});

test("the viewer works without any lighting information, and says so", async () => {
  const { rig, viewer } = await started();
  assert.deepEqual(viewer.getState().scene.illumination, { status: "UNAVAILABLE", source: "DES-018.2.3" });
  assert.ok(rig.find(".geo-caption").textContent.includes("Nothing is shown as lit or dark."));
});

test("dispose stops drawing and ignores later updates", async () => {
  const { rig, viewer } = await started();
  viewer.dispose();
  assert.equal(rig.renderer.calls.disposed, 1);
  viewer.update(combatView(sceneJson({ state_version: 9 })));
  rig.scheduler.flush();
  assert.equal(rig.root.dataset.stateVersion, "3");
  assert.equal(rig.scheduler.pending(), 0);
});

// ── The chat page hook ───────────────────────────────────────────────────────

const CHAT_IDS = [
  "chat-form", "player-message", "player-message-label", "send-button", "transcript", "chat-panel",
  "service-status", "combat-start", "combat-reset", "combat-log", "combat-status", "combat-board", "combat-events",
  "party-outcome", "party-status", "journal-toggle", "journal-details", "game-clock",
];

class ChatNode {
  constructor() {
    this.listeners = {}; this.children = []; this.dataset = {}; this.value = ""; this.disabled = false; this.hidden = false;
    this.scrollHeight = 1; this.scrollTop = 0; this.textContent = ""; this.parentElement = null; this.className = ""; this.attributes = {};
  }
  addEventListener(kind, callback) { this.listeners[kind] = callback; }
  setAttribute(name, value) { this.attributes[name] = value; }
  appendChild(child) { this.children.push(child); }
  replaceChildren() { this.children = []; }
  focus() {}
  requestSubmit() { return this.listeners.submit?.({ preventDefault() {} }); }
}

function chatDom() {
  const controls = Object.fromEntries(CHAT_IDS.map((id) => [id, new ChatNode()]));
  controls["service-status"].parentElement = new ChatNode();
  controls.transcript.parentElement = controls["chat-panel"];
  controls["combat-events"].parentElement = controls["journal-details"];
  controls["journal-details"].parentElement = controls["combat-board"];
  controls["journal-details"].hidden = true;
  controls["combat-board"].hidden = true;
  return { controls, getElementById: (id) => controls[id], createElement: () => new ChatNode() };
}

const chatCombatView = (version = 0, geoviewer = sceneJson()) => ({
  encounter_id: "enc-1", fixture_id: "owner-canonical-3v3-fixture-v1", fixture_label: "Synthetic 3 vs 3", fixture_status: "TEST_ONLY",
  intent_mode: "OFFLINE_SCRIPTED", state_version: version, current_round: 1, phase_label: "MELEE", terminal: false, outcome: null,
  awaiting_player: true,
  next_decision: { actor_id: "alho", prompt: "Alho: attack Orc 1 or HOLD", decision_token: `t:${version}`, allowed_targets: ["orc-01"] },
  new_log_entries: [], log_next_cursor: 0,
  party_status: [{ actor_id: "alho", name: "Alho", hp_current: 8, hp_max: 8 }],
  surviving_party_summary: null, deferred_labels: [], geoviewer,
});

test("chat passes every accepted combat view to the viewer, and a viewer failure never breaks the chat", async () => {
  const seen = [];
  const dom = chatDom();
  const client = {
    combatState: null,
    async startCombat() { this.combatState = chatCombatView(0); return { status: "NEEDS_PLAYER_INPUT", message: "Begin", combat: this.combatState, simulated: false }; },
  };
  mountChat({ documentRef: dom, client, geoViewer: { update: (view) => seen.push(view) } });
  await dom.controls["combat-start"].listeners.click();
  assert.equal(seen.length, 1);
  assert.equal(seen[0].geoviewer.contract, "aidm.geoviewer.v1");
  assert.equal(seen[0].state_version, 0);

  const errors = [];
  const original = globalThis.console.error;
  globalThis.console.error = (...args) => errors.push(args.join(" "));
  try {
    const failingDom = chatDom();
    mountChat({ documentRef: failingDom, client, geoViewer: { update() { throw new Error("viewer bug"); } } });
    await failingDom.controls["combat-start"].listeners.click();
    assert.equal(failingDom.controls["combat-board"].hidden, false, "the combat board still renders");
    assert.match(failingDom.controls["party-status"].textContent, /Alho: 8\/8 HP/);
    assert.ok(errors.some((line) => line.includes("GeoViewer update failed")));
  } finally {
    globalThis.console.error = original;
  }
});

test("chat without a viewer (older page) behaves exactly as before", async () => {
  const dom = chatDom();
  const client = {
    combatState: null,
    async startCombat() { this.combatState = chatCombatView(0, undefined); return { status: "NEEDS_PLAYER_INPUT", message: "Begin", combat: this.combatState, simulated: false }; },
  };
  mountChat({ documentRef: dom, client });
  await dom.controls["combat-start"].listeners.click();
  assert.equal(dom.controls["combat-board"].hidden, false);
});

// ── Source hygiene: presentation only ────────────────────────────────────────

test("viewer modules never touch the network, storage, HTML parsing or dynamic code", () => {
  const dir = new URL("../static/geoviewer/", import.meta.url);
  const forbidden = /\bfetch\s*\(|XMLHttpRequest|WebSocket|sendBeacon|EventSource|innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\s*\(|new Function|localStorage|sessionStorage|indexedDB/;
  const files = readdirSync(dir).filter((name) => name.endsWith(".mjs"));
  assert.ok(files.length >= 5, files.join(","));
  const code = (name) => readFileSync(new URL(name, dir), "utf8").replace(/\/\*[\s\S]*?\*\//g, "").replace(/(^|[^:"'])\/\/.*$/gm, "$1");
  for (const name of files) {
    assert.doesNotMatch(code(name), forbidden, `${name} uses a forbidden API`);
    assert.doesNotMatch(code(name), /\/api\/|\bllm\b|openai|anthropic/i, `${name} must not reach a model or the API`);
  }
});

test("the viewer decides nothing: no distance, reach, range or line-of-sight arithmetic in the model or viewer", () => {
  const dir = new URL("../static/geoviewer/", import.meta.url);
  for (const name of ["model.mjs", "viewer.mjs"]) {
    const source = readFileSync(new URL(name, dir), "utf8");
    assert.doesNotMatch(source, /Math\.hypot\([^)]*position|Math\.sqrt\([^)]*position|\.position\.x\s*-\s*[a-z.]*position\.x/, `${name} must not compute distances between combatants`);
  }
});

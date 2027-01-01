/* AIDM-DES-018.2.2 — GeoViewer presentation model tests (offline, no DOM, no Three.js).
 *
 * Purpose: Prove the browser model only validates and maps server facts: allowlisted fields, newest-version-only,
 *          colour by relation STATE, UNKNOWN never shown as confirmed, no private opponent data.
 * Usage:   node --test aidm/web/test/geoviewer_model.test.mjs
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial tests.
 */
import assert from "node:assert/strict";
import test from "node:test";

import * as Model from "../static/geoviewer/model.mjs";
import { details, foe, party, sceneJson, target } from "./geoviewer_fixtures.mjs";

const parsed = (over) => {
  const result = Model.parseScene(sceneJson(over));
  assert.equal(result.ok, true, JSON.stringify(result));
  return result.scene;
};
const rejected = (raw) => {
  const result = Model.parseScene(raw);
  assert.equal(result.ok, false);
  return result.reason;
};

test("a valid scene is normalised into frozen, browser-shaped records", () => {
  const scene = parsed();
  assert.equal(scene.status, "AVAILABLE");
  assert.equal(scene.encounterId, "enc-1");
  assert.equal(scene.stateVersion, 3);
  assert.equal(scene.graphVersion, 2);
  assert.equal(scene.combatants.length, 6);
  assert.deepEqual(scene.combatants.map((c) => c.role), ["pc", "ally", "pc", "hostile", "hostile", "hostile"]);
  assert.deepEqual(scene.byId.get("evro").position, { x: 0, y: 5, z: 0 });
  assert.equal(Object.isFrozen(scene), true);
  assert.equal(Object.isFrozen(scene.combatants[0]), true);
  assert.deepEqual(scene.illumination, { status: "UNAVAILABLE", source: "DES-018.2.3" });
});

test("unknown fields never reach the page (allowlist)", () => {
  const raw = sceneJson();
  raw.secret_note = "dm only";
  raw.combatants[0].hidden_hp = 99;
  raw.combatants[0].details.spell_slots = [1, 2];
  raw.combatants[3].morale = 7;
  raw.relations[0].targets[0].roll = 17;
  const scene = Model.parseScene(raw).scene;
  const flat = JSON.stringify([...scene.combatants, ...scene.relations.values()]);
  for (const leaked of ["secret_note", "hidden_hp", "spell_slots", "morale", "roll", "dm only"]) {
    assert.equal(flat.includes(leaked), false, leaked);
  }
});

test("opponent statistics are refused even if a server sends them", () => {
  const raw = sceneJson();
  raw.combatants[3].details = details({ hp_current: 4, hp_max: 4 });
  assert.equal(rejected(raw), "MALFORMED_SCENE");
});

test("malformed or foreign payloads are rejected, never repaired", () => {
  assert.equal(rejected(null), "UNSUPPORTED_CONTRACT");
  assert.equal(rejected([]), "UNSUPPORTED_CONTRACT");
  assert.equal(rejected({ ...sceneJson(), contract: "aidm.geoviewer.v2" }), "UNSUPPORTED_CONTRACT");
  assert.equal(rejected({ ...sceneJson(), encounter_id: "" }), "MALFORMED_SCENE");
  assert.equal(rejected({ ...sceneJson(), state_version: -1 }), "MALFORMED_SCENE");
  assert.equal(rejected({ ...sceneJson(), state_version: 1.5 }), "MALFORMED_SCENE");
  assert.equal(rejected({ ...sceneJson(), graph_snapshot_version: 0 }), "MALFORMED_SCENE");
  assert.equal(rejected({ ...sceneJson(), combatants: "nope" }), "MALFORMED_SCENE");
  assert.equal(rejected({ ...sceneJson(), status: "SOMETHING_ELSE" }), "MALFORMED_SCENE");

  const bad = (mutate) => { const raw = sceneJson(); mutate(raw); return rejected(raw); };
  assert.equal(bad((r) => { r.combatants[0].role = "DM"; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.combatants[0].status = "SLEEPING"; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.combatants[0].name = ""; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.combatants[1].actor_id = "alho"; }), "MALFORMED_SCENE");   // duplicate id
  assert.equal(bad((r) => { r.combatants[0].position = { x_ft: "0", y_ft: 0, z_ft: 0 }; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.combatants[0].position = { x_ft: 1e9, y_ft: 0, z_ft: 0 }; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.combatants[0].counter = "../../etc/passwd"; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.combatants[0].counter = "ALHO.webp"; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.combatants[0].details.hp_current = -1; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.relations[0].actor_id = "ghost"; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.relations[0].targets[0].actor_id = "ghost"; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.relations[0].targets[0].state = "GREEN"; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.relations[0].targets[0].distance_ft = -3; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.relations[0].targets[0].distance_ft = Number.NaN; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.relations[0].targets[0].los = "MAYBE"; }), "MALFORMED_SCENE");
  assert.equal(bad((r) => { r.relations.push({ ...r.relations[0] }); }), "MALFORMED_SCENE");        // two rows, one actor
});

test("scene size is capped so a bad server cannot hang the page", () => {
  const many = Array.from({ length: Model.MAX_COMBATANTS + 1 }, (_, i) => party(`p${i}`, `P${i}`, i, 0));
  assert.equal(rejected({ ...sceneJson(), combatants: many, relations: [] }), "MALFORMED_SCENE");
  const atLimit = Array.from({ length: Model.MAX_COMBATANTS }, (_, i) => party(`p${i}`, `P${i}`, i, 0));
  assert.equal(Model.parseScene({ ...sceneJson(), combatants: atLimit, relations: [] }).ok, true);
});

test("an unavailable scene is accepted as a visible 'unavailable' state, with a bounded reason", () => {
  const result = Model.parseScene({ contract: Model.CONTRACT, encounter_id: "enc-1", state_version: 4, status: "UNAVAILABLE", reason: "SCENE_BUILD_FAILED" });
  assert.equal(result.ok, true);
  assert.equal(result.scene.status, "UNAVAILABLE");
  assert.equal(result.scene.reason, "SCENE_BUILD_FAILED");
  assert.deepEqual([...result.scene.combatants], []);
  const long = Model.parseScene({ contract: Model.CONTRACT, encounter_id: "e", state_version: 0, status: "UNAVAILABLE", reason: "x".repeat(500) });
  assert.equal(long.scene.reason.length, 120);
});

test("a combatant without a position is kept (listed) but is not drawable", () => {
  const scene = parsed({ combatants: [party("alho", "Alho", 0, 0, { position: null }), foe("orc-01", "Orc 1", 5, 0)],
    relations: [{ actor_id: "alho", targets: [target("orc-01", null, "UNKNOWN_RANGE", null)] }] });
  const lines = Model.linesFor(scene, "alho");
  assert.equal(lines.length, 1);
  assert.equal(lines[0].drawable, false);
  assert.equal(lines[0].distanceFt, null);
});

// ── Version handling ─────────────────────────────────────────────────────────

test("acceptScene: first scene replaces; same or older version is kept; newer replaces", () => {
  assert.equal(Model.acceptScene(null, undefined).action, "ignore");
  assert.equal(Model.acceptScene(null, null).action, "ignore");
  const first = Model.acceptScene(null, sceneJson());
  assert.equal(first.action, "replace");
  assert.equal(first.newEncounter, true);

  const same = Model.acceptScene(first.scene, sceneJson());
  assert.equal(same.action, "keep");
  assert.equal(same.scene, first.scene);
  assert.equal(Model.acceptScene(first.scene, sceneJson({ state_version: 2 })).action, "keep");

  const newer = Model.acceptScene(first.scene, sceneJson({ state_version: 4 }));
  assert.equal(newer.action, "replace");
  assert.equal(newer.newEncounter, false);
  assert.equal(newer.scene.stateVersion, 4);

  const graphOnly = Model.acceptScene(first.scene, sceneJson({ graph_snapshot_version: 3 }));
  assert.equal(graphOnly.action, "replace");
});

test("acceptScene: a late older reply can never repaint over a newer picture", () => {
  const v5 = Model.acceptScene(null, sceneJson({ state_version: 5 })).scene;
  const late = Model.acceptScene(v5, sceneJson({ state_version: 4, combatants: [party("alho", "Alho", 99, 99)], relations: [] }));
  assert.equal(late.action, "keep");
  assert.equal(late.scene.byId.get("alho").position.x, 0);
});

test("acceptScene: another encounter replaces everything; an invalid payload is reported, not drawn", () => {
  const current = Model.acceptScene(null, sceneJson()).scene;
  const other = Model.acceptScene(current, sceneJson({ encounter_id: "enc-2", state_version: 0 }));
  assert.equal(other.action, "replace");
  assert.equal(other.newEncounter, true);
  const bad = Model.acceptScene(current, { contract: "nope" });
  assert.equal(bad.action, "invalid");
  assert.equal(bad.scene, null);
});

test("acceptScene: a same-version AVAILABLE scene replaces an UNAVAILABLE placeholder (and not the reverse)", () => {
  const unavailable = Model.acceptScene(null, { contract: Model.CONTRACT, encounter_id: "enc-1", state_version: 3, status: "UNAVAILABLE", reason: "SCENE_BUILD_FAILED" }).scene;
  assert.equal(Model.acceptScene(unavailable, sceneJson()).action, "replace");
  const available = Model.acceptScene(null, sceneJson()).scene;
  const back = Model.acceptScene(available, { contract: Model.CONTRACT, encounter_id: "enc-1", state_version: 3, status: "UNAVAILABLE", reason: "X" });
  assert.equal(back.action, "replace", "a status change at the same version is shown, not hidden");
});

// ── Colour and wording by relation state ─────────────────────────────────────

test("line colour is chosen by relation STATE only, per the agreed palette", () => {
  const colour = (state) => Model.styleFor(state).color;
  assert.equal(colour("MELEE_IN_REACH"), "#d9822b", "orange = melee weapon, in legal reach");
  assert.equal(colour("MISSILE_CLEAR"), "#3f9b4b", "green = missile weapon, in range, clear LOS");
  assert.equal(colour("MISSILE_BLOCKED"), "#c0392b", "red = missile weapon, in range, LOS blocked");
  assert.equal(colour("OUT_OF_RANGE"), "#6f6f6f", "grey = outside the equipped weapon's range");
  const confirmed = new Set([colour("MELEE_IN_REACH"), colour("MISSILE_CLEAR"), colour("MISSILE_BLOCKED"), colour("OUT_OF_RANGE")]);
  for (const state of ["UNKNOWN_RANGE", "UNKNOWN_LOS", "UNKNOWN_WEAPON"]) {
    assert.equal(confirmed.has(colour(state)), false, `${state} must not borrow a confirmed colour`);
    assert.notEqual(Model.styleFor(state).dash, "", `${state} also differs by pattern, not colour alone`);
  }
  assert.equal(confirmed.has(colour("NOT_DISCLOSED")), false);
});

test("every server state has a style, and an unrecognised state falls back to 'unknown', never to a confirmed colour", () => {
  for (const state of Model.STATE_CODES) assert.ok(Model.LINE_STYLES[state].color);
  assert.equal(Model.styleFor("SOMETHING_NEW").key, "unknown");
});

test("every non-colour cue exists: pattern, short legend words and spoken words", () => {
  for (const [state, style] of Object.entries(Model.LINE_STYLES)) {
    assert.ok(style.short && style.words && style.legend, state);
  }
  assert.equal(Model.LINE_STYLES.OUT_OF_RANGE.dash, "2 5", "out of range is dotted");
  assert.equal(Model.LINE_STYLES.MISSILE_BLOCKED.dash, "8 4", "blocked is dashed");
  assert.equal(Model.LINE_STYLES.MELEE_IN_REACH.dash, "", "confirmed in-reach is solid");
});

test("distance labels: confirmed facts show the distance alone; unknowns always carry words", () => {
  const label = (state, distance) => Model.lineLabel({ state, distanceFt: distance });
  assert.equal(label("MELEE_IN_REACH", 5), "5.0 ft");
  assert.equal(label("MISSILE_CLEAR", 42), "42.0 ft");
  assert.equal(label("MISSILE_BLOCKED", 30), "30.0 ft");
  assert.equal(label("OUT_OF_RANGE", 7.0710678), "7.1 ft");
  assert.equal(label("NOT_DISCLOSED", 12.5), "12.5 ft");
  assert.equal(label("UNKNOWN_LOS", 12), "12.0 ft · LOS unknown");
  assert.equal(label("UNKNOWN_RANGE", null), "? ft · range unknown");
  assert.equal(label("UNKNOWN_WEAPON", 5), "5.0 ft · weapon unknown");
});

test("formatDistance displays one decimal including zeros and never invents a number", () => {
  assert.equal(Model.formatDistance(25), "25.0 ft");
  assert.equal(Model.formatDistance(25.04), "25.0 ft");
  assert.equal(Model.formatDistance(25.06), "25.1 ft");
  assert.equal(Model.formatDistance(7.049), "7.0 ft");
  assert.equal(Model.formatDistance(7.051), "7.1 ft");
  assert.equal(Model.formatDistance(5), "5.0 ft");
  assert.equal(Model.formatDistance(7.0710678), "7.1 ft");
  assert.equal(Model.formatDistance(0), "0.0 ft");
  assert.equal(Model.formatDistance(null), "? ft");
  assert.equal(Model.formatDistance(undefined), "? ft");
  assert.equal(Model.formatDistance(Number.POSITIVE_INFINITY), "? ft");
  assert.equal(Model.formatDistance("5"), "? ft");
});

// ── Lines for the selected combatant only ────────────────────────────────────

test("linesFor returns lines for the selected combatant only, using the server's distances unchanged", () => {
  const scene = parsed();
  const alho = Model.linesFor(scene, "alho");
  assert.deepEqual(alho.map((l) => [l.id, l.fromId, l.state, l.distanceFt, l.label]), [
    ["orc-01", "alho", "MELEE_IN_REACH", 5, "5.0 ft"],
    ["orc-02", "alho", "OUT_OF_RANGE", 7.0710678, "7.1 ft"],
    ["orc-03", "alho", "OUT_OF_RANGE", 11.18033989, "11.2 ft"],
  ]);
  assert.ok(alho.every((l) => l.drawable));
  assert.deepEqual(Model.linesFor(scene, "sho-rembo"), [], "no relation row, no lines");
  assert.deepEqual(Model.linesFor(scene, null), []);
  assert.deepEqual(Model.linesFor(scene, "ghost"), []);
  assert.deepEqual(Model.linesFor(null, "alho"), []);
});

test("selecting an opponent shows distance-only lines; it never reveals what it carries", () => {
  const scene = parsed();
  const lines = Model.linesFor(scene, "orc-01");
  assert.deepEqual(lines.map((l) => [l.id, l.state, l.label]), [
    ["alho", "NOT_DISCLOSED", "5.0 ft"], ["evro", "NOT_DISCLOSED", "7.1 ft"],
  ]);
  assert.equal(Model.describeSelection(scene, "orc-01").rows, null);
});

test("only the scene's own combatants can ever appear: a hidden enemy is simply absent from the model", () => {
  const scene = parsed({
    combatants: [party("alho", "Alho", 0, 0), foe("orc-01", "Orc 1", 5, 0)],
    relations: [{ actor_id: "alho", targets: [target("orc-01", 5, "MELEE_IN_REACH")] }],
  });
  assert.equal(scene.byId.has("orc-02"), false);
  assert.deepEqual(Model.linesFor(scene, "alho").map((l) => l.id), ["orc-01"]);
});

// ── Authoritative party details ──────────────────────────────────────────────

test("party tooltip rows: class, HP, AC, equipped weapon and conditions only", () => {
  const scene = parsed();
  const tip = Model.tooltipFor(scene.byId.get("sho-rembo"));
  assert.equal(tip.title, "Sho-Rembo");
  assert.equal(tip.role, "Player character");
  assert.deepEqual(tip.rows, [
    ["Class", "Human Fighter 1"], ["HP", "3 / 9"], ["AC", "2"], ["Weapon", "Longsword"], ["Conditions", "Poisoned, Held down"],
  ]);
  assert.equal(Model.tooltipFor(scene.byId.get("evro")).role, "Allied NPC");
});

test("missing facts are shown as 'not established', never guessed", () => {
  const scene = parsed();
  const alho = Model.tooltipFor(scene.byId.get("alho"));
  assert.deepEqual(alho.rows.find(([k]) => k === "AC"), ["AC", "not established"]);
  const bare = parsed({ combatants: [party("alho", "Alho", 0, 0, { details: details({ race: null, character_class: null, level: null, weapon: null, armor_class: null }) }), foe("orc-01", "Orc 1", 5, 0)],
    relations: [] });
  const rows = Model.tooltipFor(bare.byId.get("alho")).rows;
  assert.deepEqual(rows.find(([k]) => k === "Class"), ["Class", "Race, class and level not recorded"]);
  assert.deepEqual(rows.find(([k]) => k === "Weapon"), ["Weapon", "not established"]);
});

test("opponents never get a tooltip or detail rows", () => {
  const scene = parsed();
  for (const id of ["orc-01", "orc-02", "orc-03"]) {
    assert.equal(Model.tooltipFor(scene.byId.get(id)), null);
    assert.equal(Model.detailRows(scene.byId.get(id)), null);
  }
  assert.equal(Model.tooltipFor(undefined), null);
});

test("a downed party member shows Status first; conditions are humanised", () => {
  const scene = parsed({ combatants: [party("alho", "Alho", 0, 0, { status: "DOWN", details: details({ hp_current: 0, conditions: ["UNCONSCIOUS"] }) }), foe("orc-01", "Orc 1", 5, 0)], relations: [] });
  const rows = Model.detailRows(scene.byId.get("alho"));
  assert.deepEqual(rows[0], ["Status", "Down"]);
  assert.deepEqual(rows.at(-1), ["Conditions", "Unconscious"]);
});

test("describeSelection gives a plain-language sentence for the live text alternative", () => {
  const scene = parsed();
  const sentence = Model.describeSelection(scene, "alho").sentence;
  assert.equal(sentence, "Alho: 3 living enemies. Orc 1 5.0 ft (melee in reach); Orc 2 7.1 ft (out of range); Orc 3 11.2 ft (out of range).");
  assert.equal(Model.describeSelection(scene, "sho-rembo").sentence, "Sho-Rembo: no living, visible enemies.");
  assert.equal(Model.describeSelection(scene, "ghost"), null);
  const down = parsed({ combatants: [party("alho", "Alho", 0, 0, { status: "DOWN" })], relations: [] });
  assert.equal(Model.describeSelection(down, "alho").sentence, "Alho is down; no lines are shown.");
});

// ── Honest provenance ────────────────────────────────────────────────────────

test("caption states the geometry source, the distance basis and that illumination is unavailable", () => {
  const lines = Model.captionFor(parsed());
  assert.equal(lines[0], "Test fixture with computed geometry, not a dungeon map.");
  assert.equal(lines[1], "Distances are computed from the drawn positions.");
  assert.equal(lines.at(-1), Model.ILLUMINATION_TEXT);
  assert.match(Model.ILLUMINATION_TEXT, /unavailable \(DES-018\.2\.3\)\. Nothing is shown as lit or dark\./);

  const authored = Model.captionFor(parsed({ provenance: "SYNTHETIC_LEGACY_COMBAT_FIXTURE", distance_basis: "AUTHORED_RELATION" }));
  assert.match(authored[0], /authored placeholders, not a dungeon map/);
  assert.match(authored[1], /authored fixture facts and may differ from the drawn separation/);

  const novel = Model.captionFor(parsed({ provenance: "FUTURE_SOURCE", distance_basis: null }));
  assert.equal(novel[0], "Geometry source: FUTURE_SOURCE.");
  assert.equal(novel.length, 2, "no basis line when the server did not say");
  assert.deepEqual(Model.captionFor(null), []);
});

test("legend lists each colour once, in the order players learn them", () => {
  const items = Model.legendItems();
  assert.deepEqual(items.map((i) => i.short), ["Melee · in reach", "Missile · clear", "Blocked", "Out of range", "Unknown", "Distance only"]);
  assert.equal(new Set(items.map((i) => i.color)).size, items.length);
});

test("roles are distinguished by colour and by label", () => {
  assert.equal(new Set(Object.values(Model.ROLE_COLORS)).size, 3);
  assert.deepEqual(Object.values(Model.ROLE_LABEL), ["Player character", "Allied NPC", "Hostile"]);
});

test("details show what is left to shoot and who holds the character in melee (DES-001.3.2)", () => {
  const c = { role: "pc", down: false, details: { race: "Human", characterClass: "Magic-User", level: 1, hpCurrent: 4, hpMax: 4,
    armorClass: 8, weapon: "Dagger", weaponMode: "MELEE_OR_MISSILE", conditions: [],
    ammunition: [{ weapon: "Dagger", remaining: 0 }], engagedWith: ["Goblin 2"] } };
  const rows = Object.fromEntries(Model.detailRows(c));
  assert.equal(rows["Left to shoot or throw"], "Dagger 0");
  assert.match(rows["In melee with"], /^Goblin 2 \(cannot shoot or throw\)$/);
  const plain = Model.detailRows({ ...c, details: { ...c.details, ammunition: [], engagedWith: [] } });
  assert.equal(plain.length, 5, "nothing is added for a character with nothing to shoot");
});

test("the card shows the armour class of record and what an effect makes of it now, in the server's words (DES-001.4.2)", () => {
  const c = { role: "pc", down: false, details: { race: "Human", characterClass: "Magic-User", level: 1, hpCurrent: 4, hpMax: 4,
    armorClass: 9, weapon: "Dagger", weaponMode: "MELEE", conditions: [], ammunition: [], engagedWith: [] } };
  const ac = (details) => Object.fromEntries(Model.detailRows({ ...c, details: { ...c.details, ...details } })).AC;
  assert.equal(ac({}), "9");
  assert.equal(ac({ armorClassNow: "4 against hand-to-hand attacks, 2 against missiles (Shield)" }),
    "9 · now 4 against hand-to-hand attacks, 2 against missiles (Shield)");
});

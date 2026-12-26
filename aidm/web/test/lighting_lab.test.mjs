/* AIDM-DES-018.2.3 — Lighting lab panel tests (Node, fake DOM, fake server).
 *
 * Purpose: Prove the panel renders the server's referee state faithfully with textContent only, sends exactly the
 *          whitelisted controls, re-reads the player's view after an accepted control, refetches only when the
 *          encounter or its version moved, and fails safely (controls disabled, nothing invented) when the server is
 *          unreachable, answers 404, or answers out of order.
 * Usage:   node --test aidm/web/test/lighting_lab.test.mjs
 * Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial tests.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { cellMark, formatSeconds, mountLightingLab, sightMatrix } from "../static/lighting-lab.mjs";
import { FakeDocument } from "./geoviewer_fake_dom.mjs";

function labState(overrides = {}) {
  const base = {
    contract: "DES-018.2.3-lighting-lab-v1",
    scenario: { fixture_id: "lighting-lab-torch-rim-and-hands", title: "Lab 1 · Torch rim", purpose: "A torch and three foes.",
      uat_items: [1, 5, 6, 8, 9] },
    reference: { identity: "lighting-reference:x:MIGRATION_SEED_TEST_ONLY", origin: "MIGRATION_SEED_TEST_ONLY", reach_ft: 5,
      note: "Seed figures (TEST_ONLY)." },
    mode: { current: "COMBAT", modes: ["EXPLORATION", "ENCOUNTER", "COMBAT"], choosable: true, time_cost_seconds: 0,
      basis: "HOUSE_ASSUMPTION", summary: "One light action per actor per round, at the declaration boundary; dropping is free.",
      note: "Choose how light handling is ruled before the first round; the first round is always combat." },
    encounter: { round_index: 1, state_version: 3, awaiting_declaration: true, completed_rounds: 0, outcome: null },
    clock: { seconds: 4500, text: "1:15:00", round_seconds: 10, exploration_turn_seconds: 600, ledger_version: 2 },
    environment: { ambient: "DARKNESS", ambients: ["DARKNESS", "DAYLIGHT"], facts: { FULL_DAYLIGHT: false } },
    controls: { commands: ["DROP", "EXTINGUISH", "IGNITE", "PICK_UP", "REFUEL", "TRANSFER"], exploration_turn_enabled: true,
      exploration_turn_note: "Advances the GameClock by one 10-minute exploration turn." },
    fuel_flasks: {}, actions_used_this_round: {},
    sources: [{ source_id: "t1", label: "Torch", emission: "PHYSICAL", radius_ft: 30, state: "LIT", where: "carried by Explorer 1",
      point_ft: [40, 10], remaining_seconds: 3600, remaining_text: "1:00:00", remaining_turns: 6, known_to_party: true }],
    combatants: [
      { actor_id: "exp-0", name: "Explorer 0", side: "party", position_ft: [43, 14], vision_profile: "HUMAN", infravision_ft: null,
        standing_in_light: true, infravision_usable_now: false, hands: { available: 2, taken_by_equipment: 1, taken_by_carried_lights: 0, free: 1 },
        carried: [], light_action_used: false, visible_to_party: true, equipment: ["Longsword"], legal_now: [] },
      { actor_id: "exp-1", name: "Explorer 1", side: "party", position_ft: [40, 10], vision_profile: "HUMAN", infravision_ft: null,
        standing_in_light: true, infravision_usable_now: false, hands: { available: 2, taken_by_equipment: 1, taken_by_carried_lights: 1, free: 0 },
        carried: ["t1"], light_action_used: false, visible_to_party: true, equipment: ["Longsword"],
        legal_now: [{ command: "EXTINGUISH", source_id: "t1", label: "Torch", consumes_action: true },
                    { command: "DROP", source_id: "t1", label: "Torch", consumes_action: false },
                    { command: "TRANSFER", source_id: "t1", label: "Torch", consumes_action: true, to_actor_id: "exp-0" }] },
      { actor_id: "wild-0", name: "Creature 0", side: "foes", position_ft: [40, 18], vision_profile: "GOBLIN", infravision_ft: 60,
        standing_in_light: true, infravision_usable_now: false, hands: { available: 2, taken_by_equipment: 1, taken_by_carried_lights: 0, free: 1 },
        carried: [], light_action_used: false, visible_to_party: true, equipment: ["Handaxe"], legal_now: [] },
      { actor_id: "wild-1", name: "Creature 1", side: "foes", position_ft: [40, 40.0078125], vision_profile: "GOBLIN", infravision_ft: 60,
        standing_in_light: false, infravision_usable_now: true, hands: { available: 2, taken_by_equipment: 1, taken_by_carried_lights: 0, free: 1 },
        carried: [], light_action_used: false, visible_to_party: false, equipment: ["Handaxe"], legal_now: [] },
    ],
    sight: [
      { observer_id: "exp-0", target_id: "wild-0", visible: true, basis: "LIGHT", reason: "VISIBLE_LIT", explanation: "Lit", light_source_ids: ["t1"] },
      { observer_id: "exp-1", target_id: "wild-0", visible: true, basis: "LIGHT", reason: "VISIBLE_LIT", explanation: "Lit", light_source_ids: ["t1"] },
      { observer_id: "exp-0", target_id: "wild-1", visible: false, basis: null, reason: "NO_INFRAVISION", explanation: "Dark, no infravision", light_source_ids: [] },
      { observer_id: "exp-1", target_id: "wild-1", visible: null, basis: null, reason: "LOS_UNKNOWN", explanation: "Unknown", light_source_ids: [] },
      { observer_id: "wild-0", target_id: "exp-0", visible: true, basis: "LIGHT", reason: "VISIBLE_LIT", explanation: "Lit", light_source_ids: ["t1"] },
      { observer_id: "wild-1", target_id: "exp-1", visible: true, basis: "LIGHT", reason: "VISIBLE_LIT", explanation: "Lit", light_source_ids: ["t1"] },
    ],
    audit: { hidden_foes: ["wild-1"], surfaces: ["geoviewer_scene", "player_view"], leaks: [], clean: true },
    deferred: ["Free-text in-combat light actions (prompt registry release)"],
  };
  return { ...base, ...overrides };
}

/** A tiny fake server: records calls, answers state/command from the supplied handlers. */
function makeServer({ state = labState(), command = null, stateStatus = 200 } = {}) {
  const calls = [];
  const server = {
    calls, state, stateStatus,
    fetcher: async (url, options = {}) => {
      calls.push({ url, options });
      if (url.includes("/state")) {
        return server.stateStatus === 200
          ? { ok: true, status: 200, json: async () => ({ lab: server.state }) }
          : { ok: false, status: server.stateStatus, json: async () => ({ error: "NO_LIGHTING_LAB_ENCOUNTER" }) };
      }
      const body = JSON.parse(options.body);
      const result = command ? command(body) : { accepted: true, code: "OK", message: "Done", consumed_action: true, preview: body.preview };
      return { ok: true, status: 200, json: async () => ({ result, lab: server.state }) };
    },
  };
  return server;
}

function rig({ server = makeServer(), refreshView = async () => ({ status: "ok" }) } = {}) {
  const doc = new FakeDocument();
  const root = doc.register("lighting-lab", "section");
  root.hidden = true;
  const status = doc.register("lab-status", "p");
  const collapse = doc.register("lab-collapse", "button");
  collapse.setAttribute("aria-expanded", "true");
  const body = doc.register("lab-body");
  root.append(status, collapse, body);
  const refreshes = [];
  const lab = mountLightingLab({
    document: doc, endpoint: "/api/lighting-lab/", sessionId: () => "s1", fetcher: server.fetcher,
    refreshView: async () => { refreshes.push(1); return refreshView(); },
  });
  const all = (selector) => root.querySelectorAll(selector);
  const button = (text) => all("button").find((b) => b.textContent.includes(text));
  return { doc, root, status, collapse, body, lab, server, refreshes, all, button };
}

const settle = () => new Promise((resolve) => setImmediate(resolve));

test("formatting helpers show h:mm:ss and refuse nonsense instead of inventing a time", () => {
  assert.equal(formatSeconds(0), "0:00:00");
  assert.equal(formatSeconds(25), "0:00:25");
  assert.equal(formatSeconds(4500), "1:15:00");
  assert.equal(formatSeconds(14400), "4:00:00");
  assert.equal(formatSeconds(null), "unknown");
  assert.equal(formatSeconds(Number.NaN), "unknown");
  assert.equal(formatSeconds(-5), "0:00:00");
});

test("the sight matrix keeps each cell's reason and marks the unseen target", () => {
  const m = sightMatrix(labState(), "party");
  assert.deepEqual(m.observers.map((o) => o.id), ["exp-0", "exp-1"]);
  assert.deepEqual(m.rows.map((r) => [r.id, r.seenByAny]), [["wild-0", true], ["wild-1", false]]);
  assert.equal(m.rows[1].cells[0].reason, "NO_INFRAVISION");
  assert.equal(m.rows[1].cells[1].visible, null, "unknown stays unknown");
  const foes = sightMatrix(labState(), "foes");
  assert.deepEqual(foes.rows.map((r) => r.id), ["exp-0", "exp-1"]);
  assert.equal(sightMatrix(labState(), "foes").rows[0].cells[0].visible, true);
  assert.deepEqual([cellMark({ visible: true, basis: "INFRAVISION" }), cellMark({ visible: true, basis: "LIGHT" }),
    cellMark({ visible: true, basis: "DAYLIGHT" }), cellMark({ visible: false }), cellMark({ visible: null })],
  ["IR", "Lit", "Day", "–", "?"]);
});

test("the combatants table shows each character's spare oil flasks so a refuel can be seen to cost one", async () => {
  const state = labState({ fuel_flasks: { "exp-0": 2 } });
  const r = rig({ server: makeServer({ state }) });
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  const table = r.all("table.lab-combatants")[0];
  const rows = table.querySelectorAll("tr");
  const heading = rows[0].querySelectorAll("th").map((h) => h.textContent);
  const oil = heading.indexOf("Oil flasks");
  assert.ok(oil > 0, "an Oil flasks column exists");
  const oilOf = (name) => rows.slice(1).find((row) => row.textContent.startsWith(name)).querySelectorAll("td")[oil].textContent;
  assert.equal(oilOf("Explorer 0"), "2");
  assert.equal(oilOf("Explorer 1"), "0", "no stock row means no flask, never a blank or a guess");
  assert.equal(oilOf("Creature 0"), "0");
  // After a refuel the server drops the spent stock row; the panel follows it.
  r.server.state = labState({ fuel_flasks: { "exp-0": 1 } });
  await r.lab.onView({ encounter_id: "e1", state_version: 4 });
  const after = r.all("table.lab-combatants")[0].querySelectorAll("tr");
  assert.equal(after.slice(1).find((row) => row.textContent.startsWith("Explorer 0")).querySelectorAll("td")[oil].textContent, "1");
});

test("without the panel the module mounts nothing", () => {
  const doc = new FakeDocument();
  assert.equal(mountLightingLab({ document: doc, sessionId: () => "s1", fetcher: async () => { throw new Error("no"); } }), null);
});

test("it shows the panel, asks to start a battle that models lighting, and fetches nothing until a combat view arrives", async () => {
  const r = rig();
  assert.equal(r.root.hidden, false);
  assert.match(r.status.textContent, /Start a battle that models lighting/);
  assert.equal(r.server.calls.length, 0);
  assert.match(r.body.textContent, /a lighting lab or a reviewed battle/);
});

test("a combat view of a lab encounter fetches the referee state once and renders every table", async () => {
  const r = rig();
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  assert.equal(r.server.calls.length, 1);
  assert.match(r.server.calls[0].url, /^\/api\/lighting-lab\/state\?session_id=s1$/);
  assert.equal(r.status.textContent, "Lab 1 · Torch rim");
  assert.match(r.body.textContent, /BON UAT items: 1, 5, 6, 8, 9/);
  const captions = r.all("caption").map((c) => c.textContent);
  assert.ok(captions.some((c) => c.startsWith("Light sources")));
  assert.ok(captions.some((c) => c.startsWith("Combatants")));
  assert.equal(captions.filter((c) => c.startsWith("Who in the")).length, 2);
  const sources = r.all("table.lab-sources tr").slice(1);
  assert.equal(sources.length, 1);
  assert.match(sources[0].textContent, /Torch.*Physical · 30 ft.*LIT.*carried by Explorer 1.*1:00:00 \(3600 s · 6 turns\)/);
  assert.match(r.all("table.lab-combatants").map((t) => t.textContent).join(""), /Explorer 1.*0 free of 2 \(Longsword \+ Torch\)/);
  const unseen = r.all("td.lab-hidden");
  assert.equal(unseen.length, 1);
  assert.match(unseen[0].textContent, /Creature 1 \(unseen\)/);
  assert.match(r.all(".lab-audit")[0].textContent, /CLEAN — Creature 1 hidden from the party and absent from geoviewer_scene, player_view/);
  assert.equal(r.all(".lab-audit--clean").length, 1);
  const cell = r.all("td.lab-cell--no")[0];
  assert.match(cell.title, /NO_INFRAVISION: Dark, no infravision/);
  const unknown = r.all("td.lab-cell--unknown").map((c) => c.title);
  assert.equal(unknown.filter((t) => t.startsWith("LOS_UNKNOWN")).length, 1, "an unknown stays unknown, never 'no'");
  assert.equal(unknown.filter((t) => t.startsWith("NOT_REPORTED")).length, 2, "a pair the server did not report is shown as unknown");
});

test("the same encounter and version are not refetched; a moved version or a new encounter is", async () => {
  const r = rig();
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  assert.equal(r.lab.onView({ encounter_id: "e1", state_version: 3 }), null);
  assert.equal(r.server.calls.length, 1);
  r.server.state = labState({ encounter: { ...labState().encounter, state_version: 4 } });
  await r.lab.onView({ encounter_id: "e1", state_version: 4 });
  assert.equal(r.server.calls.length, 2);
  await r.lab.onView({ encounter_id: "e2", state_version: 0 });
  assert.equal(r.server.calls.length, 3, "a reset or new battle is looked at afresh");
  assert.equal(r.lab.onView(null), null);
  assert.equal(r.lab.onView({}), null);
  assert.equal(r.server.calls.length, 3);
});

test("a 404 means this is not a lab battle: the panel says so, keeps no old tables and does not keep asking", async () => {
  const r = rig();
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  assert.ok(r.all("table").length > 0);
  r.server.stateStatus = 404;
  await r.lab.onView({ encounter_id: "e2", state_version: 0 });
  assert.equal(r.all("table").length, 0, "no stale referee facts survive a different battle");
  assert.match(r.status.textContent, /Start a battle that models lighting/);
  assert.equal(r.lab.state(), null);
  assert.equal(r.lab.onView({ encounter_id: "e2", state_version: 1 }), null, "same non-lab encounter: no repeated fetch");
  assert.equal(r.server.calls.length, 2);
});

test("an unreachable server marks the panel stale and disables every control; nothing is invented", async () => {
  const server = makeServer();
  const r = rig({ server });
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  server.fetcher = async () => { throw new Error("offline"); };
  const fresh = rig({ server: { ...server, fetcher: async () => { throw new Error("offline"); }, calls: [] } });
  await fresh.lab.onView({ encounter_id: "e1", state_version: 3 });
  assert.match(fresh.status.textContent, /Referee view unavailable/);
  assert.equal(fresh.root.dataset.stale, "true");
  assert.equal(fresh.lab.state(), null);
});

test("a state that cannot be refreshed leaves the buttons disabled", async () => {
  let fail = false;
  const server = makeServer();
  const r = rig({ server });
  const real = server.fetcher;
  const r2 = rig({ server: { ...server, fetcher: async (url, options) => { if (fail) throw new Error("offline"); return real(url, options); } } });
  await r2.lab.onView({ encounter_id: "e1", state_version: 3 });
  assert.ok(r2.all("button.lab-btn").some((b) => !b.disabled), "controls are live while the view is fresh");
  fail = true;
  await r2.lab.refresh();
  assert.equal(r2.root.dataset.stale, "true");
  assert.ok(r2.all("button.lab-btn").every((b) => b.disabled), "stale view: every control is disabled");
  assert.ok(r.lab);
});

test("an older answer never overwrites a newer one", async () => {
  let release;
  const slow = new Promise((resolve) => { release = resolve; });
  const stale = labState({ scenario: { ...labState().scenario, title: "STALE" } });
  const fresh = labState({ scenario: { ...labState().scenario, title: "FRESH" } });
  let n = 0;
  const server = makeServer();
  server.fetcher = async () => {
    n += 1;
    if (n === 1) { await slow; return { ok: true, status: 200, json: async () => ({ lab: stale }) }; }
    return { ok: true, status: 200, json: async () => ({ lab: fresh }) };
  };
  const r = rig({ server });
  const first = r.lab.refresh();
  const second = r.lab.refresh();
  await second;
  release();
  await first;
  assert.equal(r.status.textContent, "FRESH");
  assert.equal(r.lab.state().scenario.title, "FRESH");
});

test("every shortcut button sends exactly its whitelisted control and the player's view is re-read after an accepted one", async () => {
  const r = rig();
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  const drop = r.button("Explorer 1: Drop Torch (free)");
  assert.ok(drop, "a free command is marked free");
  drop.dispatch("click");
  await settle();
  const sent = JSON.parse(r.server.calls.at(-1).options.body);
  assert.deepEqual(sent, { session_id: "s1", op: { op: "LIGHT", kind: "DROP", actor_id: "exp-1", source_id: "t1" }, preview: false });
  assert.equal(r.refreshes.length, 1, "the page re-read the player's view");
  assert.match(r.all(".lab-result")[0].textContent, /^Accepted \(OK\) · uses the action: Done/);
  const hand = r.button("Explorer 1: Transfer Torch → Explorer 0");
  hand.dispatch("click");
  await settle();
  assert.deepEqual(JSON.parse(r.server.calls.at(-1).options.body).op,
    { op: "LIGHT", kind: "TRANSFER", actor_id: "exp-1", source_id: "t1", to_actor_id: "exp-0" });
});

test("a refused control shows the engine's own code and words and does not refresh the player's view", async () => {
  const server = makeServer({ command: () => ({ accepted: false, code: "HANDS_FULL", message: "Hands are full", consumed_action: false, preview: false }) });
  const r = rig({ server });
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  r.button("Explorer 1: Extinguish Torch").dispatch("click");
  await settle();
  assert.match(r.all(".lab-result")[0].textContent, /^Refused \(HANDS_FULL\): Hands are full$/);
  assert.equal(r.all(".lab-result--no").length, 1);
  assert.equal(r.refreshes.length, 0);
});

test("the preview checkbox turns shortcuts into dry runs that never refresh the view", async () => {
  const r = rig();
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  const box = r.all("input").find((i) => i.id === "lab-preview");
  box.checked = true;
  box.dispatch("change");
  r.button("Explorer 1: Extinguish Torch").dispatch("click");
  await settle();
  assert.equal(JSON.parse(r.server.calls.at(-1).options.body).preview, true);
  assert.equal(r.refreshes.length, 0, "a preview changes nothing, so there is nothing to re-read");
  assert.match(r.all(".lab-result")[0].textContent, /^Preview · Accepted/);
});

test("the form sends a typed light command, adds a receiver only for a hand-over, and keeps its choices", async () => {
  const r = rig();
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  const pick = (id, value) => { const s = r.all("select").find((x) => x.id === id); s.value = value; s.dispatch("change"); };
  pick("lab-actor", "exp-1"); pick("lab-kind", "EXTINGUISH"); pick("lab-source", "t1");
  r.button("Run").dispatch("click");
  await settle();
  assert.deepEqual(JSON.parse(r.server.calls.at(-1).options.body).op, { op: "LIGHT", kind: "EXTINGUISH", actor_id: "exp-1", source_id: "t1" });
  pick("lab-kind", "TRANSFER"); pick("lab-to", "exp-0");
  r.button("Preview").dispatch("click");
  await settle();
  const sent = JSON.parse(r.server.calls.at(-1).options.body);
  assert.deepEqual(sent.op, { op: "LIGHT", kind: "TRANSFER", actor_id: "exp-1", source_id: "t1", to_actor_id: "exp-0" });
  assert.equal(sent.preview, true);
  assert.equal(r.all("select").find((x) => x.id === "lab-kind").value, "TRANSFER", "choices survive the re-render");
  assert.equal(r.all("select").find((x) => x.id === "lab-actor").value, "exp-1");
});

test("ambient and exploration controls send their own whitelisted bodies; the turn button follows the server's gate", async () => {
  const r = rig();
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  r.button("Daylight").dispatch("click");
  await settle();
  assert.deepEqual(JSON.parse(r.server.calls.at(-1).options.body), { session_id: "s1", op: { op: "AMBIENT", ambient: "DAYLIGHT" }, preview: false });
  assert.equal(r.button("Darkness").getAttribute("aria-pressed"), "true");
  assert.equal(r.button("Daylight").getAttribute("aria-pressed"), "false");
  r.button("Pass one exploration turn").dispatch("click");
  await settle();
  assert.deepEqual(JSON.parse(r.server.calls.at(-1).options.body).op, { op: "EXPLORATION_TURN" });
  r.server.state = labState({ controls: { ...labState().controls, exploration_turn_enabled: false,
    exploration_turn_note: "Only before the first combat round completes." } });
  await r.lab.refresh();
  const turn = r.button("Pass one exploration turn");
  assert.equal(turn.disabled, true);
  assert.match(turn.title, /Only before the first combat round/);
});

test("the game mode shows what the Bookkeeper rules by and the buttons send only the whitelisted MODE controls", async () => {
  const r = rig();
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  assert.match(r.body.textContent, /Game mode: COMBAT — One light action per actor per round/);
  assert.match(r.body.textContent, /The mode rules are HOUSE_ASSUMPTION/);
  assert.equal(r.button("Combat").getAttribute("aria-pressed"), "true");
  assert.equal(r.button("Exploration").getAttribute("aria-pressed"), "false");
  r.button("Exploration").dispatch("click");
  await settle();
  assert.deepEqual(JSON.parse(r.server.calls.at(-1).options.body), { session_id: "s1", op: { op: "MODE", mode: "EXPLORATION" }, preview: false });
  r.server.state = labState({ mode: { ...labState().mode, current: "COMBAT", choosable: false,
    note: "The mode is combat while rounds run, and exploration again once the fight is over." } });
  await r.lab.refresh();
  for (const name of ["Exploration", "Encounter", "Combat"]) assert.equal(r.button(name).disabled, true, `${name} is locked once rounds run`);
});

test("a reviewed battle has no lab scenario text; the panel says whose state this is and keeps every table", async () => {
  const server = makeServer();
  server.state = labState({ scenario: null });
  const r = rig({ server });
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  assert.equal(r.status.textContent, "Lighting lab");
  assert.match(r.body.textContent, /Reviewed battle with lighting: this is the Bookkeeper's authoritative state/);
  assert.doesNotMatch(r.body.textContent, /BON UAT items/);
  assert.ok(r.all("table").length >= 3, "the diagnostic tables stay");
});

test("a control that cannot reach the server says nothing is known to have changed and marks the view stale", async () => {
  const server = makeServer();
  const r = rig({ server });
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  const real = server.fetcher;
  server.fetcher = async (url, options) => { if (options?.method === "POST") throw new Error("offline"); return real(url, options); };
  const r2 = rig({ server: { ...server, fetcher: server.fetcher } });
  await r2.lab.onView({ encounter_id: "e1", state_version: 3 });
  r2.button("Explorer 1: Drop Torch").dispatch("click");
  await settle();
  assert.match(r2.all(".lab-result")[0].textContent, /^Refused \(UNAVAILABLE\).*nothing is known to have changed/);
  assert.equal(r2.root.dataset.stale, "true");
  assert.equal(r2.refreshes.length, 0);
});

test("hostile text in a server field is displayed as text and never becomes markup", async () => {
  const evil = "<img src=x onerror=alert(1)>";
  const state = labState({ scenario: { ...labState().scenario, purpose: evil } });
  state.sources[0].label = evil;
  const r = rig({ server: makeServer({ state }) });
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  assert.match(r.body.textContent, /<img src=x onerror=alert\(1\)>/);
  assert.equal(r.all("img").length, 0);
});

test("a leak in the audit is shown loudly, naming the surface", async () => {
  const state = labState({ audit: { hidden_foes: ["wild-1"], surfaces: ["player_view"], clean: false,
    leaks: [{ surface: "player_view", actor_id: "wild-1" }] } });
  const r = rig({ server: makeServer({ state }) });
  await r.lab.onView({ encounter_id: "e1", state_version: 3 });
  assert.match(r.all(".lab-audit--leak")[0].textContent, /LEAK — Creature 1 in player_view/);
  assert.equal(r.all(".lab-audit--clean").length, 0);
});

test("the collapse button hides and shows the body", async () => {
  const r = rig();
  r.collapse.dispatch("click");
  assert.equal(r.body.hidden, true);
  assert.equal(r.collapse.getAttribute("aria-expanded"), "false");
  r.collapse.dispatch("click");
  assert.equal(r.body.hidden, false);
  assert.equal(r.collapse.textContent, "Hide");
});

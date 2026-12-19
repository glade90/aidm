/* AIDM-DES-025.2 — offline Node tests for the additional typed combat UI.
 * Usage: node --test aidm/web/test/combat_client.test.mjs
 * No provider, browser, server, npm dependency or real network.
 */
import test from "node:test";
import assert from "node:assert/strict";
import { ChatApiClient } from "../static/client.mjs";
import { mountChat, formatGameClock } from "../static/chat.mjs";

const ids = () => {
  let n = 0;
  return (prefix) => `${prefix}-${++n}`;
};

function view(version = 0, { terminal = false, cursor = 4, events = [], encounterId = "enc-approved-one" } = {}) {
  return {
    encounter_id: encounterId,
    fixture_id: "owner-canonical-3v3-fixture-v1",
    fixture_label: "Owner-approved synthetic 3 vs 3",
    fixture_status: "TEST_ONLY",
    intent_mode: "OFFLINE_SCRIPTED",
    state_version: version,
    current_round: terminal ? 2 : 1,
    phase_label: terminal ? "TERMINAL" : "MELEE",
    terminal, outcome: terminal ? "PARTY_VICTORY" : null,
    awaiting_player: !terminal,
    next_decision: terminal ? null : {
      actor_id: "alho", prompt: "Alho: attack Orc 1 or HOLD",
      decision_token: `session-1:r1:v${version}:s3:alho`,
      allowed_targets: ["orc-01"],
    },
    new_log_entries: events,
    log_next_cursor: cursor,
    party_status: [
      { actor_id: "alho", name: "Alho", hp_current: 8, hp_max: 8 },
      { actor_id: "evro", name: "Evro", hp_current: 0, hp_max: 8 },
      { actor_id: "sho-rembo", name: "Sho-Rembo", hp_current: 7, hp_max: 9 },
    ],
    surviving_party_summary: terminal
      ? [{ actor_id: "alho", name: "Alho", hp_current: 8, hp_max: 8 }] : null,
    deferred_labels: ["Magic deferred"],
  };
}

function fakeReply(request, combat, status) {
  return {
    status: status === "ERROR" ? 504 : 200,
    ok: status !== "ERROR",
    json: async () => ({
      status, message: status === "ERROR"
        ? "The outcome is uncertain; inspect log before retry."
        : "Combat state from deterministic engine.",
      session_id: request.session_id, correlation_id: request.correlation_id,
      simulated: false, combat,
      error: status === "ERROR" ? {
        code: "TIMEOUT", message: "Outcome unknown.",
      } : null,
    }),
  };
}

test("typed combat START/ACTION/VIEW_LOG all use only Meta POST; no state invented", async () => {
  const network = [];
  const fetcher = async (url, options) => {
    const data = JSON.parse(options.body);
    network.push({ url, method: options.method, data });
    const kind = data.combat.kind;
    return fakeReply(data, kind === "START" ? view() : view(1), "NEEDS_PLAYER_INPUT");
  };
  const client = new ChatApiClient({ fetcher, idFactory: ids() });
  const first = await client.startCombat();
  assert.equal(first.status, "NEEDS_PLAYER_INPUT");
  assert.equal(first.combat.next_decision.actor_id, "alho");
  assert.equal(network[0].data.combat.kind, "START");
  assert.equal(Object.hasOwn(network[0].data, "message"), false);
  assert.equal(network[0].url, "/api/turn");

  const action = await client.send("I swing my sword at Orc 1");
  assert.equal(action.status, "NEEDS_PLAYER_INPUT");
  assert.equal(network[1].data.combat.kind, "ACTION");
  assert.equal(network[1].data.message, "I swing my sword at Orc 1");
  assert.equal(network[1].data.combat.actor_id, "alho");
  assert.equal(network[1].data.combat.decision_token, view().next_decision.decision_token);
  assert.equal(network[1].data.combat.expected_encounter_version, 0);
  assert.equal(network[1].data.combat.client_action_id, "action-3");
  assert.equal(network[1].data.combat.log_since_sequence, 4);

  const whole = await client.viewCombatLog();
  assert.equal(whole.status, "NEEDS_PLAYER_INPUT");
  assert.equal(network[2].data.combat.kind, "VIEW_LOG");
  assert.equal(network[2].data.combat.log_since_sequence, 0);
  assert.equal(Object.hasOwn(network[2].data, "message"), false);
  assert.deepEqual(network.map((entry) => entry.url),
    ["/api/turn", "/api/turn", "/api/turn"]);
  assert.deepEqual(network.map((entry) => entry.data.session_id),
    ["session-1", "session-1", "session-1"]);
  assert.equal(new Set(network.map((entry) => entry.data.correlation_id)).size, 3);
});

test("terminal combat blocks extra actions locally but permits log reading", async () => {
  let count = 0;
  const client = new ChatApiClient({
    idFactory: ids(),
    fetcher: async (url, options) => {
      count++;
      const data = JSON.parse(options.body);
      return fakeReply(data, view(9, { terminal: true, cursor: 45 }), "COMPLETED");
    },
  });
  await client.startCombat();
  const result = await client.send("attack again");
  assert.equal(result.status, "BLOCKED");
  assert.equal(count, 1, "No duplicate combat after terminal");
  assert.equal((await client.viewCombatLog()).combat.terminal, true);
  assert.equal(count, 2);
});

test("unknown timeout never retries a mutable ACTION; VIEW_LOG is allowed", async () => {
  const calls = [];
  const client = new ChatApiClient({
    idFactory: ids(),
    fetcher: async (url, options) => {
      const data = JSON.parse(options.body);
      calls.push(data);
      const status = data.combat.kind === "ACTION" ? "ERROR" : "NEEDS_PLAYER_INPUT";
      return fakeReply(data, view(0), status);
    },
  });
  await client.startCombat();
  const uncertain = await client.send("attack Orc 1");
  assert.equal(uncertain.status, "ERROR");
  assert.equal(calls.length, 2);
  assert.equal(client.combatState.state_version, 0);
  const blocked = await client.send("attack Orc 1");
  assert.equal(blocked.status, "BLOCKED");
  assert.match(blocked.message, /View the full combat log/i);
  assert.equal(calls.length, 2, "Do not blindly retry an uncertain action");
  await client.viewCombatLog();
  assert.equal(calls.length, 3);
  assert.equal(calls[2].combat.kind, "VIEW_LOG");
  assert.equal(calls.filter((x) => x.combat.kind === "ACTION").length, 1);
});

class FakeElement {
  constructor() {
    this.listeners = {}; this.children = []; this.dataset = {};
    this.value = ""; this.disabled = false; this.hidden = false;
    this.scrollHeight = 123; this.scrollTop = 0;
    this.textContent = ""; this.parentElement = null;
    this.className = ""; this.attributes = {};
  }
  addEventListener(kind, callback) { this.listeners[kind] = callback; }
  setAttribute(name, value) { this.attributes[name] = value; }
  appendChild(child) { this.children.push(child); }
  replaceChildren() { this.children = []; }
  focus() {}
  requestSubmit() { return this.listeners.submit?.({ preventDefault() {} }); }
  set innerHTML(_) { throw new Error("UNSAFE_HTML"); }
}

function makeDom({ withSelector = false } = {}) {
  const controls = {};
  const ids = [
    "chat-form", "player-message", "player-message-label", "send-button", "transcript", "chat-panel",
    "service-status", "combat-start", "combat-reset", "combat-log", "combat-status",
    "combat-board", "combat-events", "party-outcome", "party-status",
    "journal-toggle", "journal-details", "game-clock",
  ];
  if (withSelector) ids.push(
    "battle-select", "battle-selector", "battle-fixture", "battle-selection-status"
  );
  for (const key of ids) controls[key] = new FakeElement();
  if (withSelector) {
    controls["battle-selector"].hidden = true;
    controls["battle-fixture"].value = "owner-canonical-3v3-fixture-v1";
    controls["battle-fixture"].options = [
      {value: "owner-canonical-3v3-fixture-v1", disabled: false},
      {value: "b1.upper.wandering.01", disabled: true},
      {value: "ORC-T001-A", disabled: false},
    ];
  }
  controls["service-status"].parentElement = new FakeElement();
  controls["transcript"].parentElement = controls["chat-panel"];
  controls["combat-events"].parentElement = controls["journal-details"];
  controls["journal-details"].parentElement = controls["combat-board"];
  controls["journal-details"].hidden = true;
  controls["combat-board"].hidden = true;
  return {
    controls,
    getElementById: (key) => controls[key],
    createElement: () => new FakeElement(),
  };
}

test("journal renders only escaped text, ordered incremental entries and terminal own HP", async () => {
  const dom = makeDom();
  let calls = 0;
  const malicious = "<img src=x onerror=alert(1)>";
  const logs = [
    { seq: 1, round: 1, phase: "MELEE", kind: "MELEE_RESOLVED",
      cue: "HIT", text: malicious, roll: { attack_face: 12, attack_modifier: 3, attack_total: 15,
        damage_face: 5, damage_modifier: 3, damage_total: 8 } },
  ];
  const client = {
    combatState: null,
    async startCombat() {
      calls++;
      this.combatState = view(1, { terminal: true, cursor: 1, events: logs });
      return { status: "COMPLETED", message: "Combat over",
               combat: this.combatState, simulated: false };
    },
  };
  mountChat({ documentRef: dom, client });
  await dom.controls["combat-start"].listeners.click();
  assert.equal(calls, 1);
  assert.equal(dom.controls["combat-board"].hidden, false);
  const journal = dom.controls["combat-events"];
  assert.equal(journal.children.length, 1);
  assert.match(journal.children[0].textContent, /d20 12 \+ 3 = 15/);
  assert.match(journal.children[0].textContent, /damage die 5 \+ 3 = 8/);
  assert.ok(journal.children[0].textContent.includes(malicious));
  assert.match(journal.children[0].textContent, /^⚔️ R1/);
  assert.match(dom.controls["party-outcome"].textContent, /Alho: 8\/8 HP/);
  assert.match(dom.controls["party-outcome"].textContent, /^🏆 Outcome:/);
  assert.match(dom.controls["party-status"].textContent, /💀 Evro:/);
  assert.match(dom.controls["party-status"].textContent, /Evro: 0\/8 HP \(down\)/);
  assert.match(dom.controls["combat-status"].textContent, /Offline scripted intentions/);
  assert.match(dom.controls["party-status"].textContent, /Sho-Rembo: 7\/9 HP/);
});

test("miss, fall, hold, round, and victory cues render as safe text only", async () => {
  const dom = makeDom();
  const entries = [
    { seq: 1, round: 1, phase: "PRE_INITIATIVE", kind: "ROUND_STARTED", cue: "ROUND",
      text: "Round 1 begins" },
    { seq: 2, round: 1, phase: "INITIATIVE", kind: "SIDE_INITIATIVE", cue: "INITIATIVE",
      text: "Initiative rolled" },
    { seq: 3, round: 1, phase: "MELEE", kind: "MELEE_RESOLVED", cue: "MISS",
      text: "Orc 1 misses Evro" },
    { seq: 4, round: 1, phase: "MELEE", kind: "MELEE_RESOLVED", cue: "FALL",
      text: "Evro hits Orc 1 for 8 damage. Orc 1 falls" },
    { seq: 5, round: 1, phase: "MELEE", kind: "ACTION_HELD", cue: "HOLD",
      text: "Sho-Rembo holds position" },
    { seq: 6, round: 1, phase: "DM_SPECIAL_END", kind: "ENCOUNTER_TERMINAL",
      cue: "VICTORY", text: "Combat ends: PARTY_VICTORY" },
    { seq: 7, round: 1, phase: "MELEE", kind: "UNTRUSTED", cue: "ANY_HTML",
      text: "<script>not executed</script>" },
  ];
  const fake = {
    combatState: null,
    async startCombat() {
      this.combatState = view(5, { terminal: true, cursor: 7, events: entries });
      return { status: "COMPLETED", message: "Combat ended",
        combat: this.combatState, simulated: false };
    },
  };
  mountChat({ documentRef: dom, client: fake });
  await dom.controls["combat-start"].listeners.click();
  const journal = dom.controls["combat-events"].children;
  assert.equal(journal.length, entries.length);
  assert.match(journal[0].textContent, /^🔄 R1/);
  assert.match(journal[1].textContent, /^🎲 R1/);
  assert.match(journal[2].textContent, /^💨 R1/);
  assert.match(journal[3].textContent, /^💀 R1/);
  assert.match(journal[4].textContent, /^✋ R1/);
  assert.match(journal[5].textContent, /^🏆 R1/);
  assert.match(journal[6].textContent, /^R1/);
  assert.ok(journal[6].textContent.includes("<script>not executed</script>"));
});


test("DM multiline events keep carriage returns and auto-tail the real scroll containers", async () => {
  const dom = makeDom();
  const message = "🔄 Round 1 begins.\n🎲 Round 1 initiative: Party 6, Orcs 2 — Party wins initiative and acts first.\n⚔️ Alho hits Orc 1 for 4 damage.\n\nSho-Rembo: choose your action.";
  const event = { seq: 1, round: 1, phase: "INITIATIVE",
    kind: "SIDE_INITIATIVE", cue: "INITIATIVE",
    text: "Round 1 initiative: Party 6, Orcs 2 — Party wins initiative and acts first" };
  const fake = {
    combatState: null,
    async startCombat() {
      this.combatState = view(0, { cursor: 1, events: [event] });
      return { status: "NEEDS_PLAYER_INPUT", message,
        combat: this.combatState, simulated: false };
    },
    async send(playerText) {
      assert.equal(playerText, "Orc 1");
      this.combatState = view(1, { cursor: 2,
        events: [{ seq: 2, round: 1, phase: "MELEE",
          kind: "MELEE_RESOLVED", cue: "HIT",
          text: "Alho hits Orc 1 for 4 damage" }] });
      return { status: "NEEDS_PLAYER_INPUT",
        message: "⚔️ Alho hits Orc 1 for 4 damage.\n💨 Evro misses Orc 1.",
        combat: this.combatState, simulated: false };
    },
  };
  mountChat({ documentRef: dom, client: fake });
  const transcript = dom.controls["transcript"];
  const panel = dom.controls["chat-panel"];
  const board = dom.controls["journal-details"];
  assert.equal(panel.scrollTop, 0);
  assert.equal(board.scrollTop, 0);
  await dom.controls["combat-start"].listeners.click();
  assert.equal(panel.scrollTop, panel.scrollHeight, "Chat panel follows new DM reply");
  assert.equal(board.hidden, true, "New encounter stays collapsed");
  assert.equal(board.scrollTop, 0, "Collapsed journal does not auto-scroll");
  dom.controls["journal-toggle"].listeners.click();
  assert.equal(board.scrollTop, board.scrollHeight, "Explicit expansion follows latest journal item");
  assert.equal(transcript.scrollTop, 0, "Non-scrolling <ol> is not used");
  assert.ok(transcript.children.at(-1).children[1].textContent.startsWith(message));
  assert.doesNotMatch(transcript.children.at(-1).children[1].textContent, /Next decision:/);

  panel.scrollTop = 0;
  board.scrollTop = 0;
  dom.controls["player-message"].value = "Orc 1";
  await dom.controls["chat-form"].requestSubmit();
  assert.equal(panel.scrollTop, panel.scrollHeight,
    "Chat panel follows both player submission and subsequent DM reply");
  assert.equal(board.scrollTop, board.scrollHeight,
    "Combat board auto-tails new events");
  assert.match(transcript.children.at(-1).children[1].textContent,
    /Alho hits Orc 1 for 4 damage\.\n💨 Evro misses Orc 1\./);
});


test("RESET uses Meta turn and server-supplied new encounter, never local fake combat", async () => {
  const network = [];
  const oldId = "enc-original";
  const newerId = "enc-replacement";
  const client = new ChatApiClient({
    idFactory: ids(),
    fetcher: async (url, options) => {
      const data = JSON.parse(options.body);
      network.push({ url, data });
      const encountered = data.combat.kind === "RESET" ? newerId
        : data.combat.kind === "VIEW_LOG" ? data.combat.encounter_id : oldId;
      return fakeReply(data, view(0, { encounterId: encountered, cursor: 9 }), "NEEDS_PLAYER_INPUT");
    },
  });
  const started = await client.startCombat();
  assert.equal(started.combat.encounter_id, oldId);
  const reset = await client.resetCombat();
  assert.equal(reset.status, "NEEDS_PLAYER_INPUT");
  assert.equal(reset.combat.encounter_id, newerId);
  assert.equal(client.combatState.encounter_id, newerId);
  assert.equal(client.actionUncertain, false);
  assert.deepEqual(network.map(x => x.url), ["/api/turn", "/api/turn"]);
  assert.equal(network[1].data.combat.kind, "RESET");
  assert.equal(network[1].data.combat.encounter_id, oldId);
  assert.equal(network[1].data.combat.log_since_sequence, 0);
  assert.equal(Object.hasOwn(network[1].data, "message"), false);
  assert.equal(network[0].data.session_id, network[1].data.session_id);
  assert.notEqual(network[0].data.correlation_id, network[1].data.correlation_id);
  const restartedLog = await client.viewCombatLog();
  assert.equal(restartedLog.status, "NEEDS_PLAYER_INPUT");
  assert.equal(network[2].data.combat.encounter_id, newerId);
});

test("RESET timeout preserves the previous state until a verified START re-sync", async () => {
  const calls = [];
  let newEncounter = false;
  const client = new ChatApiClient({
    idFactory: ids(),
    fetcher: async (url, options) => {
      const data = JSON.parse(options.body);
      calls.push(data);
      if (data.combat.kind === "RESET") {
        newEncounter = true;
        throw Error("Private network exception");
      }
      const encounterId = newEncounter ? "enc-recovered" : "enc-original";
      return fakeReply(data, view(0, { encounterId }), "NEEDS_PLAYER_INPUT");
    },
  });
  await client.startCombat();
  const reset = await client.resetCombat();
  assert.equal(reset.status, "ERROR");
  assert.equal(client.combatState.encounter_id, "enc-original");
  assert.equal(client.actionUncertain, true);
  assert.equal((await client.send("Orc 1")).status, "BLOCKED");
  assert.equal(calls.length, 2, "No combat ACTION submitted after uncertain reset");
  const recovered = await client.startCombat();
  assert.equal(recovered.combat.encounter_id, "enc-recovered");
  assert.equal(client.actionUncertain, false);
  assert.equal((await client.send("Orc 1")).status, "NEEDS_PLAYER_INPUT");
  assert.equal(calls.at(-1).combat.encounter_id, "enc-recovered");
});

test("Reset combat button clears the prior transcript and journal only on confirmed new encounter", async () => {
  const dom = makeDom();
  const oldEvent = { seq: 1, round: 1, phase: "MELEE", kind: "MELEE_RESOLVED",
    cue: "HIT", text: "Alho hits Orc 1 for 4 damage" };
  const newEvent = { seq: 1, round: 1, phase: "INITIATIVE",
    kind: "SIDE_INITIATIVE", cue: "INITIATIVE",
    text: "Round 1 initiative: Party 6, Orcs 2 — Party wins initiative and acts first" };
  let shouldFail = true;
  const client = {
    combatState: null,
    async startCombat() {
      this.combatState = view(1, { cursor: 7, events: [oldEvent], encounterId: "enc-old" });
      return { status: "NEEDS_PLAYER_INPUT", message: "Old DM narration",
        combat: this.combatState, simulated: false };
    },
    async resetCombat() {
      if (shouldFail) return { status: "ERROR", message: "Reset uncertain",
        combat: null, simulated: false };
      this.combatState = view(0, { cursor: 1, events: [newEvent], encounterId: "enc-fresh" });
      return { status: "NEEDS_PLAYER_INPUT", message: "Combat reset. Fresh fight.",
        combat: this.combatState, simulated: false };
    },
  };
  mountChat({ documentRef: dom, client });
  const resetButton = dom.controls["combat-reset"];
  assert.equal(resetButton.disabled, false, "Fake DOM defaults can differ from real HTML");
  await dom.controls["combat-start"].listeners.click();
  assert.equal(resetButton.disabled, false);
  assert.equal(dom.controls["transcript"].children.length, 1);
  assert.equal(dom.controls["combat-events"].children.length, 1);
  assert.match(dom.controls["combat-events"].children[0].textContent, /Alho hits/);
  await resetButton.listeners.click();
  assert.equal(dom.controls["transcript"].children.length, 2,
    "Uncertain reset must not erase old transcript");
  assert.equal(dom.controls["combat-events"].children.length, 1);
  assert.match(dom.controls["combat-events"].children[0].textContent, /Alho hits/);

  shouldFail = false;
  dom.controls["player-message"].value = "old action draft";
  await resetButton.listeners.click();
  assert.equal(dom.controls["player-message"].value, "");
  assert.equal(dom.controls["transcript"].children.length, 1);
  assert.match(dom.controls["transcript"].children[0].children[1].textContent, /Combat reset/);
  assert.equal(dom.controls["combat-events"].children.length, 1);
  assert.match(dom.controls["combat-events"].children[0].textContent, /initiative/i);
  assert.equal(dom.controls["combat-status"].textContent.includes("Round 1"), true);
  assert.equal(dom.controls["party-outcome"].textContent, "");
  assert.equal(dom.controls["combat-reset"].disabled, false);
  assert.equal(dom.controls["chat-panel"].scrollTop, dom.controls["chat-panel"].scrollHeight);
  assert.equal(dom.controls["journal-details"].hidden, true);
  assert.equal(dom.controls["journal-toggle"].attributes["aria-expanded"], "false");
});


test("selected synthetic fixture is sent to Meta for START and RESET, not a combat endpoint", async () => {
  const requests = [];
  const client = new ChatApiClient({
    idFactory: ids(),
    fetcher: async (url, options) => {
      const request = JSON.parse(options.body);
      requests.push({ url, request });
      const id = requests.length === 1 ? "enc-selected-first" : "enc-selected-second";
      return fakeReply(request, view(0, { encounterId: id }), "NEEDS_PLAYER_INPUT");
    },
  });
  const fixture = "owner-canonical-3v3-fixture-v1";
  assert.equal((await client.startCombat(fixture)).status, "NEEDS_PLAYER_INPUT");
  assert.equal(requests[0].url, "/api/turn");
  assert.equal(requests[0].request.combat.fixture_id, fixture);
  assert.equal(requests[0].request.combat.kind, "START");

  assert.equal((await client.resetCombat(fixture)).status, "NEEDS_PLAYER_INPUT");
  assert.equal(requests[1].url, "/api/turn");
  assert.equal(requests[1].request.combat.kind, "RESET");
  assert.equal(requests[1].request.combat.fixture_id, fixture);
  assert.equal(requests[1].request.combat.encounter_id, "enc-selected-first");
  assert.equal(client.combatState.encounter_id, "enc-selected-second");
});


test("Select Battle is keyboard-native and cannot start unsupported B1 fixture", async () => {
  const dom = makeDom({ withSelector: true });
  let calls = 0;
  const fakeClient = {
    combatState: null,
    async startCombat(fixtureId) {
      calls++;
      assert.equal(fixtureId, "owner-canonical-3v3-fixture-v1");
      this.combatState = view(0, { encounterId: "enc-source-backed" });
      return { status: "NEEDS_PLAYER_INPUT", message: "Verified synthetic 3v3",
        combat: this.combatState, simulated: false };
    },
  };
  mountChat({ documentRef: dom, client: fakeClient });
  assert.equal(dom.controls["battle-selector"].hidden, true);
  dom.controls["battle-select"].listeners.click();
  assert.equal(dom.controls["battle-selector"].hidden, false);
  assert.equal(dom.controls["battle-select"].attributes["aria-expanded"], "true");
  dom.controls["battle-fixture"].value = "b1.upper.wandering.01";
  await dom.controls["combat-start"].listeners.click();
  assert.equal(calls, 0, "UI must not offer unsupported test scenario to Meta");
  assert.match(dom.controls["service-status"].textContent, /not verified or playable/);
  assert.equal(fakeClient.combatState, null);
  dom.controls["battle-fixture"].value = "owner-canonical-3v3-fixture-v1";
  await dom.controls["combat-start"].listeners.click();
  assert.equal(calls, 1);
  assert.equal(dom.controls["combat-board"].hidden, false);
  assert.match(dom.controls["battle-selection-status"].textContent,
    /TEST_ONLY · Owner-approved synthetic 3 vs 3 · owner-canonical-3v3-fixture-v1/);
});


test("Selector leaves running fight unchanged until explicit approved reset confirmation", async () => {
  const dom = makeDom({ withSelector: true });
  let approval = false, confirmations = 0, resets = 0;
  const fakeClient = {
    combatState: null,
    async startCombat(fixtureId) {
      assert.equal(fixtureId, "owner-canonical-3v3-fixture-v1");
      this.combatState = view(1, { encounterId: "enc-before" });
      return { status: "NEEDS_PLAYER_INPUT", message: "Battle begins",
        combat: this.combatState, simulated: false };
    },
    async resetCombat(fixtureId) {
      resets++;
      assert.equal(fixtureId, "owner-canonical-3v3-fixture-v1");
      this.combatState = view(0, { encounterId: "enc-after" });
      return { status: "NEEDS_PLAYER_INPUT", message: "Reset complete",
        combat: this.combatState, simulated: false };
    },
  };
  mountChat({
    documentRef: dom, client: fakeClient,
    confirmReset: () => { confirmations++; return approval; },
  });
  await dom.controls["combat-start"].listeners.click();
  dom.controls["battle-select"].listeners.click();
  assert.equal(fakeClient.combatState.encounter_id, "enc-before");
  await dom.controls["combat-reset"].listeners.click();
  assert.equal(confirmations, 1);
  assert.equal(resets, 0);
  assert.equal(fakeClient.combatState.encounter_id, "enc-before");
  approval = true;
  await dom.controls["combat-reset"].listeners.click();
  assert.equal(confirmations, 2);
  assert.equal(resets, 1);
  assert.equal(fakeClient.combatState.encounter_id, "enc-after");
  assert.equal(dom.controls["transcript"].children.length, 1);
});


test("server-rendered second fixture is selectable while disabled options remain blocked", async () => {
  const dom = makeDom({withSelector: true});
  const selected = [];
  const fakeClient = {
    combatState: null,
    async startCombat(fixtureId) {
      selected.push(fixtureId);
      return {status: "BLOCKED", message: "Test response", combat: null};
    },
  };
  mountChat({documentRef: dom, client: fakeClient});
  dom.controls["battle-fixture"].value = "ORC-T001-A";
  await dom.controls["combat-start"].listeners.click();
  assert.deepEqual(selected, ["ORC-T001-A"]);
  dom.controls["battle-fixture"].value = "b1.upper.wandering.01";
  await dom.controls["combat-start"].listeners.click();
  assert.deepEqual(selected, ["ORC-T001-A"]);
});


test("journal collapse persists through turns, full-log recovery is ordered and reset collapses", async () => {
  const dom = makeDom();
  const controls = dom.controls;
  const event = seq => ({seq, round: 1, phase: "MELEE", kind: "MELEE_RESOLVED", text: "event " + seq});
  const network = [];
  let failLog = false;
  const client = new ChatApiClient({idFactory: ids(), fetcher: async (url, options) => {
    const data = JSON.parse(options.body);
    network.push({url, data});
    const kind = data.combat.kind;
    if (kind === "VIEW_LOG" && failLog) throw Error("private outage");
    const events = kind === "START" ? [event(2)] : kind === "ACTION" ? [event(3)]
      : kind === "VIEW_LOG" ? [event(1),event(2),event(3)] : [event(1)];
    return fakeReply(data, view(kind === "START" || kind === "RESET" ? 0 : 1, {
      encounterId: kind === "RESET" ? "enc-fresh" : "enc-original",
      events, cursor: events.at(-1).seq,
    }), "NEEDS_PLAYER_INPUT");
  }});
  mountChat({documentRef: dom, client});
  const details = controls["journal-details"], toggle = controls["journal-toggle"];
  const journal = controls["combat-events"];
  assert.equal(details.hidden,true);
  assert.equal(toggle.attributes["aria-expanded"],"false");
  await controls["combat-start"].listeners.click();
  assert.equal(controls["combat-board"].hidden,false);
  assert.equal(details.hidden,true);
  assert.match(controls["party-status"].textContent,/Alho: 8\/8 HP/);
  assert.equal(journal.children.length,1);
  controls["player-message"].value = "HOLD";
  await controls["chat-form"].requestSubmit();
  assert.equal(details.hidden,true);
  assert.equal(journal.children.length,2);
  toggle.listeners.click();
  assert.equal(details.hidden,false);
  assert.equal(toggle.attributes["aria-expanded"],"true");
  assert.equal(network.length,2,"local disclosure never sends an action");
  toggle.listeners.click();
  assert.equal(details.hidden,true);
  let inputFocus = 0, toggleFocus = 0;
  controls["player-message"].focus = () => inputFocus++;
  toggle.focus = () => toggleFocus++;
  const beforeVersion = client.combatState.state_version;
  await controls["combat-log"].listeners.click();
  assert.equal(details.hidden,false);
  assert.equal(toggle.attributes["aria-expanded"],"true");
  assert.equal(inputFocus,0,"read-only log does not summon keyboard");
  assert.equal(toggleFocus,1);
  assert.equal(details.scrollTop,0);
  assert.equal(client.combatState.state_version,beforeVersion);
  assert.deepEqual(journal.children.map(x => x.textContent),[1,2,3].map(n => "R1 · MELEE: event "+n));
  assert.equal(network.at(-1).url,"/api/turn");
  assert.equal(network.at(-1).data.combat.kind,"VIEW_LOG");
  assert.equal(network.at(-1).data.combat.log_since_sequence,0);
  failLog = true;
  await controls["combat-log"].listeners.click();
  assert.equal(journal.children.length,3,"failed read never erases retained events");
  assert.equal(details.hidden,false);
  toggle.listeners.click();
  assert.equal(details.hidden,true);
  toggle.listeners.click();
  await controls["combat-reset"].listeners.click();
  assert.equal(details.hidden,true);
  assert.equal(toggle.attributes["aria-expanded"],"false");
  assert.deepEqual(journal.children.map(x => x.textContent),["R1 · MELEE: event 1"]);
});


test("round declaration sends no fake actor; focused clarification uses current actor and token", async () => {
  const network = [];
  const party = {...view(), phase_label: "PRE_INITIATIVE", next_decision: {
    actor_id: null, prompt: "Declare party actions", decision_token: "declare-one",
    allowed_targets: ["orc-01"], input_kind: "PARTY_DECLARATION", input_label: "Party:"
  }};
  const clarify = {...party, next_decision: {...party.next_decision,
    actor_id: "alho", decision_token: "declare-two", input_kind: "ACTOR_CLARIFICATION",
    input_label: "Alho:", prompt: "Which weapon?"}};
  const dom = makeDom();
  const client = new ChatApiClient({ idFactory: ids(), fetcher: async (_url, options) => {
    const data = JSON.parse(options.body);
    network.push(data);
    return fakeReply(data, network.length === 1 ? party : network.length === 2 ? clarify :
      {...party, state_version: 6, current_round: 2,
        next_decision: {...party.next_decision, decision_token:"declare-three"}},
      "NEEDS_PLAYER_INPUT");
  }});
  mountChat({documentRef:dom, client});
  await dom.controls["combat-start"].listeners.click();
  assert.equal(dom.controls["player-message-label"].textContent,"Party:");
  dom.controls["player-message"].value="Alho attacks and Sho holds";
  await dom.controls["chat-form"].requestSubmit();
  assert.equal(network[1].combat.kind,"DECLARE");
  assert.equal(Object.hasOwn(network[1].combat,"actor_id"),false);
  assert.equal(network[1].combat.decision_token,"declare-one");
  assert.equal(network[1].message,"Alho attacks and Sho holds");
  assert.equal(dom.controls["player-message-label"].textContent,"Alho:");
  dom.controls["player-message"].value="flail";
  await dom.controls["chat-form"].requestSubmit();
  assert.equal(network[2].combat.actor_id,"alho");
  assert.equal(network[2].combat.decision_token,"declare-two");
  assert.equal(dom.controls["player-message-label"].textContent,"Party:");
});


const clock = (elapsed, initial, rounds, version) => ({
  elapsed_game_seconds: elapsed, encounter_initial_game_seconds: initial,
  completed_combat_rounds: rounds, clock_version: version,
});
test("GameClock formatting uses only server integers and does not wrap hours", () => {
  assert.equal(formatGameClock(clock(4500,4500,0,0)),
    "Game time: 01:15:00 · Battle start: 01:15:00 · Battle elapsed: 00:00:00 · Rounds completed: 0");
  assert.equal(formatGameClock(clock(90061,86400,3,4)),
    "Game time: 25:01:01 · Battle start: 24:00:00 · Battle elapsed: 01:01:01 · Rounds completed: 3");
  assert.match(formatGameClock(clock(0,0,0,0)),/Game time: 00:00:00/);
  for (const bad of [null, undefined, [], {}, clock(-1,0,0,0), clock(4,5,0,0),
    clock(4500,4500,"0",0), clock(4500,4500,0,true),
    clock(4500,4500,0,NaN), clock(Number.MAX_SAFE_INTEGER+1,0,0,0),
    clock(1.5,0,0,0), { ...clock(4500,4500,0,0), clock_version: undefined }]) {
    assert.equal(formatGameClock(bad),
      "Game time: Unavailable · Battle start: Unavailable · Battle elapsed: Unavailable · Rounds completed: Unavailable");
  }
});

test("visible clock follows authoritative START, read/clarify, round, settlement, log and reset", async () => {
  const dom=makeDom({withSelector:true});
  const calls=[];
  const replies=[
    {...view(),clock:clock(4500,4500,0,0)},
    {...view(),clock:clock(4500,4500,0,0)},
    {...view(),clock:clock(4500,4500,0,0)},
    {...view(1),current_round:2,clock:clock(4510,4500,1,1)},
    {...view(1),current_round:2,clock:clock(4510,4500,1,1)},
    {...view(2,{terminal:true}),clock:clock(5100,4500,2,3)},
    {...view(2,{terminal:true}),clock:clock(5100,4500,2,3)},
    {...view(0,{encounterId:"enc-next"}),clock:clock(7200,7200,0,0)},
    {...view(0,{encounterId:"enc-next"}),clock:null},
    {...view(0,{encounterId:"enc-third"})},
  ];
  const client=new ChatApiClient({idFactory:ids(),fetcher:async (url, options)=>{
    const data=JSON.parse(options.body); calls.push(data);
    const next=replies.shift();
    return fakeReply(data,next,next.terminal?"COMPLETED":"NEEDS_PLAYER_INPUT");
  }});
  mountChat({documentRef:dom,client,confirmReset:()=>true});
  const display=dom.controls["game-clock"];
  const initial=formatGameClock(clock(4500,4500,0,0));
  const round=formatGameClock(clock(4510,4500,1,1));
  const terminal=formatGameClock(clock(5100,4500,2,3));
  assert.match(display.textContent,/Unavailable/);
  await dom.controls["combat-start"].listeners.click();
  assert.equal(display.textContent,initial);
  assert.equal(dom.controls["journal-details"].hidden,true);
  const send=async message=>{
    dom.controls["player-message"].value=message;
    await dom.controls["chat-form"].requestSubmit();
  };
  await send("Who is here?"); assert.equal(display.textContent,initial);
  await send("Clarify my action"); assert.equal(display.textContent,initial);
  await send("Finish round"); assert.equal(display.textContent,round);
  await dom.controls["combat-log"].listeners.click();
  assert.equal(display.textContent,round);
  await send("Finish encounter"); assert.equal(display.textContent,terminal);
  await dom.controls["combat-log"].listeners.click();
  assert.equal(display.textContent,terminal);
  dom.controls["battle-fixture"].value="ORC-T001-A";
  assert.equal(display.textContent,terminal,"Selection alone must not alter clock");
  await dom.controls["combat-reset"].listeners.click();
  assert.equal(display.textContent,formatGameClock(clock(7200,7200,0,0)));
  assert.equal(dom.controls["journal-details"].hidden,true);
  await dom.controls["combat-log"].listeners.click();
  assert.match(display.textContent,/Unavailable/);
  assert.doesNotMatch(display.textContent,/02:00:00/);
  await dom.controls["combat-reset"].listeners.click();
  assert.match(display.textContent,/Unavailable/);
  assert.equal(replies.length,0);
  assert.deepEqual(calls.map(x=>x.combat.kind),["START","ACTION","ACTION","ACTION","VIEW_LOG","ACTION","VIEW_LOG","RESET","VIEW_LOG","RESET"]);
  assert.ok(calls.every(x=>!Object.hasOwn(x.combat,"clock")&&!Object.hasOwn(x.combat,"elapsed_game_seconds")));
});

test("uncertain response retains explicitly stale clock until authoritative readback", async () => {
  const dom=makeDom();
  let n=0;
  const client=new ChatApiClient({idFactory:ids(),fetcher:async (url,options)=>{
    const data=JSON.parse(options.body); n++;
    // Unknown transport failure remains manual; only a correlated Meta
    // HTTP timeout initiates automatic read-only reconciliation.
    if (n === 2) throw Error("injected connection loss");
    return fakeReply(data,{...view(),clock:clock(4500,4500,0,0)},"NEEDS_PLAYER_INPUT");
  }});
  mountChat({documentRef:dom,client});
  await dom.controls["combat-start"].listeners.click();
  assert.match(dom.controls["game-clock"].textContent,/01:15:00/);
  dom.controls["player-message"].value="Attack";
  await dom.controls["chat-form"].requestSubmit();
  assert.match(dom.controls["game-clock"].textContent,/01:15:00.*Last verified — outcome uncertain/);
  await dom.controls["combat-log"].listeners.click();
  assert.match(dom.controls["game-clock"].textContent,/01:15:00/);
  assert.doesNotMatch(dom.controls["game-clock"].textContent,/uncertain/);
  assert.equal(n,3);
});

test("pending journal status retains uncertainty and forbids reset or replay", async () => {
  const calls = [];
  let reads = 0;
  const client = new ChatApiClient({idFactory:ids(), fetcher:async (url, options) => {
    const data = JSON.parse(options.body);
    calls.push(data.combat.kind);
    if (data.combat.kind === "ACTION") return fakeReply(data, null, "ERROR");
    if (data.combat.kind === "VIEW_LOG" && ++reads === 1)
      return fakeReply(data, null, "BLOCKED");
    return fakeReply(data, view(reads >= 2 ? 1 : 0), "NEEDS_PLAYER_INPUT");
  }});
  await client.startCombat();
  await client.send("attack");
  assert.equal((await client.viewCombatLog()).status, "BLOCKED");
  assert.equal(client.actionUncertain, true);
  assert.equal((await client.send("attack")).status, "BLOCKED");
  assert.equal((await client.resetCombat()).status, "BLOCKED");
  assert.equal((await client.startCombat()).status, "BLOCKED");
  assert.deepEqual(calls, ["START","ACTION","VIEW_LOG"]);
  const resolved = await client.viewCombatLog();
  assert.equal(resolved.combat.state_version, 1);
  assert.equal(client.actionUncertain, false);
  assert.equal(client.uncertainAction, false);
  assert.deepEqual(calls, ["START","ACTION","VIEW_LOG","VIEW_LOG"]);
});


function pendingReply(data) {
  return {status: 200, ok: true, json: async () => ({
    status: "BLOCKED", message: "A combat request is still running.",
    session_id: data.session_id, correlation_id: data.correlation_id,
    combat: null, simulated: false, error: {code: "TIMEOUT", message: "Pending"},
  })};
}

for (const traceEnabled of [false, true]) {
  test(`late DECLARE recovers journal, HP, clock, version and token without replay (trace ${traceEnabled})`, async () => {
    const dom = makeDom();
    const controls = dom.controls;
    const calls = [], traceCalls = [], finished = [];
    const event = (seq, text) => ({seq, round: 1, phase: "MELEE", kind: "MELEE_RESOLVED", text});
    const initial = {...view(1, {cursor: 1, events: [event(1, "Round started")]}),
      clock: clock(4500,4500,0,0)};
    initial.next_decision = {...initial.next_decision, actor_id: null, input_kind: "PARTY_DECLARATION"};
    const completed = {...view(2, {cursor: 3, events: [
      event(1,"Round started"),event(2,"Alho attacks"),event(3,"Alho suffers 3 damage")]}),
      current_round: 2, clock: clock(4510,4500,1,1)};
    completed.next_decision = {...completed.next_decision, actor_id: null, input_kind: "PARTY_DECLARATION"};
    completed.party_status[0].hp_current = 5;
    let reads = 0, declarations = 0, releaseRead, enterRead;
    const readEntered = new Promise(resolve => { enterRead = resolve; });
    const blockedRead = new Promise(resolve => { releaseRead = resolve; });
    const client = new ChatApiClient({
      idFactory: ids(), recovery: {pollMs: 0, maxPolls: 3},
      traceObserver: traceEnabled ? (id, text) => {
        traceCalls.push([id,text]);
        return {key: "a".repeat(32), finish() { finished.push(id); }};
      } : null,
      fetcher: async (url, options) => {
        const data = JSON.parse(options.body);
        calls.push({data, headers: options.headers, url});
        if (data.combat.kind === "START") return fakeReply(data, initial, "NEEDS_PLAYER_INPUT");
        if (data.combat.kind === "DECLARE") {
          if (++declarations === 1) return fakeReply(data, null, "ERROR");
          return fakeReply(data, completed, "NEEDS_PLAYER_INPUT");
        }
        assert.equal(data.combat.kind, "VIEW_LOG");
        if (++reads === 1) return pendingReply(data);
        enterRead();
        await blockedRead;
        return fakeReply(data, completed, "NEEDS_PLAYER_INPUT");
      },
    });
    const mounted = mountChat({documentRef: dom, client});
    await controls["combat-start"].listeners.click();
    controls["player-message"].value = "Attack the orcs.";
    const submission = controls["chat-form"].requestSubmit();
    await readEntered;
    assert.equal(mounted.isPending(), true);
    assert.match(controls["service-status"].textContent, /still processing/);
    assert.match(controls["game-clock"].textContent, /01:15:00.*combat pending/);
    assert.match(controls["party-status"].textContent, /Alho: 8\/8 HP/);
    assert.equal(controls["combat-events"].children.length, 1);
    for (const key of ["send-button","player-message","combat-start","combat-reset","combat-log"])
      assert.equal(controls[key].disabled, true);
    controls["player-message"].value = "Do not send this while pending";
    await controls["chat-form"].requestSubmit();
    await controls["combat-reset"].listeners.click();
    await controls["combat-start"].listeners.click();
    assert.equal((await client.send("Duplicate")).status, "BLOCKED");
    assert.equal((await client.resetCombat()).status, "BLOCKED");
    assert.equal((await client.viewCombatLog()).status, "BLOCKED");
    assert.deepEqual(calls.map(x=>x.data.combat.kind), ["START","DECLARE","VIEW_LOG","VIEW_LOG"]);
    assert.equal(controls["transcript"].children.length, 2);
    releaseRead();
    await submission;
    assert.equal(mounted.isPending(), false);
    assert.equal(client.actionUncertain, false);
    assert.equal(client.combatState, completed);
    assert.match(controls["game-clock"].textContent, /01:15:10.*Rounds completed: 1/);
    assert.doesNotMatch(controls["game-clock"].textContent, /pending|uncertain/);
    assert.match(controls["party-status"].textContent, /Alho: 5\/8 HP/);
    assert.equal(controls["combat-events"].children.length, 3);
    assert.deepEqual(controls["combat-events"].children.map(x=>x.textContent), [
      "R1 · MELEE: Round started","R1 · MELEE: Alho attacks","R1 · MELEE: Alho suffers 3 damage",
    ]);
    assert.equal(controls["journal-details"].hidden, false);
    assert.equal(controls["send-button"].disabled, false);
    assert.equal(controls["transcript"].children.length, 3);
    assert.match(controls["transcript"].children.at(-1).children[1].textContent, /Authoritative combat state recovered/);
    assert.ok(calls.filter(x=>x.data.combat.kind==="VIEW_LOG").every(x=>
      x.data.combat.log_since_sequence===0 && !Object.hasOwn(x.data,"message")
      && !Object.hasOwn(x.headers,"X-AIDM-Trace-Key")));
    assert.equal(traceCalls.length, traceEnabled ? 2 : 0);
    assert.equal(finished.length, traceCalls.length);
    assert.ok(calls.every(x=>x.url==="/api/turn" && x.data.session_id==="session-1"));
    assert.equal(new Set(calls.map(x=>x.data.correlation_id)).size, calls.length);
    controls["player-message"].value = "New round declaration.";
    await controls["chat-form"].requestSubmit();
    assert.equal(declarations, 2);
    assert.equal(calls.at(-1).data.combat.decision_token, completed.next_decision.decision_token);
    assert.equal(calls.at(-1).data.combat.expected_encounter_version, completed.state_version);
    assert.equal(calls.at(-1).data.combat.log_since_sequence, completed.log_next_cursor);
    assert.notEqual(calls[1].data.combat.client_action_id, calls.at(-1).data.combat.client_action_id);
  });
}

test("bounded pending polls retain last verified state and manual readback is the only unlock", async () => {
  const dom = makeDom(), calls = [];
  let ready = false;
  const initial = {...view(4),clock:clock(4500,4500,0,0)};
  const client = new ChatApiClient({idFactory:ids(), recovery:{pollMs:0,maxPolls:2},
    fetcher: async (url,options) => {
      const data=JSON.parse(options.body); calls.push(data.combat.kind);
      if(data.combat.kind==="START") return fakeReply(data,initial,"NEEDS_PLAYER_INPUT");
      if(data.combat.kind==="ACTION") return fakeReply(data,null,"ERROR");
      return ready ? fakeReply(data,initial,"NEEDS_PLAYER_INPUT") : pendingReply(data);
    },
  });
  mountChat({documentRef:dom,client});
  await dom.controls["combat-start"].listeners.click();
  dom.controls["player-message"].value="Attack";
  await dom.controls["chat-form"].requestSubmit();
  assert.deepEqual(calls,["START","ACTION","VIEW_LOG","VIEW_LOG"]);
  assert.equal(client.combatState,initial);
  assert.equal(client.actionUncertain,true);
  assert.match(dom.controls["game-clock"].textContent,/Last verified — outcome uncertain/);
  assert.match(dom.controls["transcript"].children.at(-1).children[1].textContent,/Automatic combat recovery stopped/);
  for(const key of ["send-button","combat-reset","combat-start"]) assert.equal(dom.controls[key].disabled,true);
  assert.equal(dom.controls["combat-log"].disabled,false);
  await dom.controls["combat-reset"].listeners.click();
  await dom.controls["combat-start"].listeners.click();
  await dom.controls["chat-form"].requestSubmit();
  assert.equal(calls.length,4);
  ready=true;
  await dom.controls["combat-log"].listeners.click();
  assert.deepEqual(calls,["START","ACTION","VIEW_LOG","VIEW_LOG","VIEW_LOG"]);
  assert.equal(client.actionUncertain,false);
  assert.equal(dom.controls["send-button"].disabled,false);
  assert.doesNotMatch(dom.controls["game-clock"].textContent,/uncertain/);
  // Successful readback can truthfully be unchanged: no round is inferred.
  assert.equal(client.combatState.clock.completed_combat_rounds,0);
});

for (const defect of ["wrong encounter","old version","old cursor","old clock","missing clock","wrong correlation","rejected read"]) {
  test(`recovery fails closed on ${defect}`, async () => {
    const initial = {...view(5,{cursor:10}),current_round:2,clock:clock(4510,4500,1,1)};
    const candidate = {...view(6,{cursor:11}),current_round:3,clock:clock(4520,4500,2,2)};
    if(defect==="wrong encounter") candidate.encounter_id="enc-other";
    if(defect==="old version") candidate.state_version=4;
    if(defect==="old cursor") candidate.log_next_cursor=9;
    if(defect==="old clock") candidate.clock=clock(4500,4500,0,0);
    if(defect==="missing clock") candidate.clock=null;
    let reads=0;
    const client=new ChatApiClient({idFactory:ids(),recovery:{pollMs:0,maxPolls:2},
      fetcher: async (url,options)=>{
        const data=JSON.parse(options.body);
        if(data.combat.kind==="START")return fakeReply(data,initial,"NEEDS_PLAYER_INPUT");
        if(data.combat.kind==="ACTION")return fakeReply(data,null,"ERROR");
        reads++;
        if(defect==="rejected read")return fakeReply(data,null,"BLOCKED");
        if(defect==="wrong correlation")data.correlation_id="different-turn";
        return fakeReply(data,candidate,"NEEDS_PLAYER_INPUT");
      }});
    await client.startCombat();
    assert.equal((await client.send("Attack")).recoverableTimeout,true);
    assert.equal((await client.recoverCombatOutcome()).status,"ERROR");
    assert.equal(reads,1);
    assert.equal(client.combatState,initial);
    assert.equal(client.actionUncertain,true);
    assert.equal((await client.send("Attack")).status,"BLOCKED");
  });
}

test("a verified late rules pause is displayed without authorising another attack", async () => {
  const initial={...view(),clock:clock(4500,4500,0,0)};
  const paused={...view(1),awaiting_player:false,next_decision:null,phase_label:"PAUSED_FOR_INVESTIGATION",
    clock:clock(4500,4500,0,0)};
  const calls=[];
  const client=new ChatApiClient({idFactory:ids(),recovery:{pollMs:0},
    fetcher:async(url,options)=>{
      const data=JSON.parse(options.body);calls.push(data.combat.kind);
      if(data.combat.kind==="START")return fakeReply(data,initial,"NEEDS_PLAYER_INPUT");
      if(data.combat.kind==="ACTION")return fakeReply(data,null,"ERROR");
      return fakeReply(data,paused,"NEEDS_RULING");
    }});
  await client.startCombat();
  await client.send("Attack");
  const result=await client.recoverCombatOutcome();
  assert.equal(result.reconciled,true);
  assert.equal(result.status,"NEEDS_RULING");
  assert.equal(client.combatState,paused);
  assert.equal((await client.send("Retry")).status,"NEEDS_PLAYER_INPUT");
  assert.deepEqual(calls,["START","ACTION","VIEW_LOG"]);
});

test("a hung automatic read is bounded and a late reply cannot overwrite retained state", async () => {
  let release, readSignal;
  const initial=view(1), late=view(2);
  const client=new ChatApiClient({idFactory:ids(),recovery:{maxPolls:1,readTimeoutMs:5,maxMs:1000},
    fetcher:async(url,options)=>{
      const data=JSON.parse(options.body);
      if(data.combat.kind==="START")return fakeReply(data,initial,"NEEDS_PLAYER_INPUT");
      if(data.combat.kind==="ACTION")return fakeReply(data,null,"ERROR");
      readSignal=options.signal;
      return new Promise(resolve=>{release=()=>resolve(fakeReply(data,late,"NEEDS_PLAYER_INPUT"));});
    }});
  await client.startCombat();
  await client.send("Attack");
  assert.equal((await client.recoverCombatOutcome()).status,"ERROR");
  assert.equal(readSignal.aborted,true);
  release();
  await new Promise(setImmediate);
  assert.equal(client.combatState,initial);
  assert.equal(client.actionUncertain,true);
});

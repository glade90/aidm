/* AIDM-DES-018.2.2 — GeoViewer presentation model. Pure: no DOM, no Three.js.
 *
 * Purpose: Turn the server's versioned `combat.geoviewer` scene into exactly what
 *          the browser may draw. The server (Python Geometry Engine) decides every
 *          fact: position, distance, melee reach, line of sight, weapon range and
 *          the resulting relation STATE. This module only validates shape, keeps
 *          the newest coherent scene, and maps a STATE to a colour and wording.
 * Usage:   import { parseScene, acceptScene, linesFor, tooltipFor } from "./model.mjs";
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial model.
 *             2026-12-22 COSTA — AIDM-DES-018.2.3 illumination block, NOT_SEEN / UNKNOWN_SIGHT, sight basis.
 *
 * Rules kept here on purpose:
 *   - Allowlist: unknown fields are dropped, so a future server addition can
 *     never reach the page by accident. Strings are only ever shown with
 *     textContent by the caller.
 *   - Nothing is adjudicated: no distance, reach, LOS or range is computed.
 *   - UNKNOWN is never coerced into a confirmed colour.
 */

export const CONTRACT = "aidm.geoviewer.v1";
export const MAX_COMBATANTS = 120;
export const MAX_NAME = 160;

export const ROLE = Object.freeze({
  PLAYER_CHARACTER: "pc", ALLIED_NPC: "ally", HOSTILE: "hostile",
});
export const ROLE_LABEL = Object.freeze({
  pc: "Player character", ally: "Allied NPC", hostile: "Hostile",
});

// Colour by *state* only. Colour is never the only cue: each also has a dash
// pattern and wording, and UNKNOWN carries a "?" in its label.
export const LINE_STYLES = Object.freeze({
  MELEE_IN_REACH: { key: "melee", color: "#d9822b", dash: "", width: 3,
    legend: "Melee weapon · target in reach", short: "Melee · in reach", words: "melee in reach" },
  MISSILE_CLEAR: { key: "missile", color: "#3f9b4b", dash: "", width: 3,
    legend: "Missile weapon · in range, line of sight clear", short: "Missile · clear", words: "in range, clear" },
  MISSILE_BLOCKED: { key: "blocked", color: "#c0392b", dash: "8 4", width: 3,
    legend: "In range · line of sight blocked", short: "Blocked", words: "in range, blocked" },
  MELEE_BLOCKED: { key: "blocked", color: "#c0392b", dash: "8 4", width: 3,
    legend: "In range · line of sight blocked", short: "Blocked", words: "in reach, blocked" },
  OUT_OF_RANGE: { key: "out", color: "#6f6f6f", dash: "2 5", width: 2.5,
    legend: "Outside the weapon's range", short: "Out of range", words: "out of range" },
  UNKNOWN_RANGE: { key: "unknown", color: "#7a5aa6", dash: "10 4 2 4", width: 2,
    legend: "Not established (unknown)", short: "Unknown", words: "range unknown" },
  UNKNOWN_LOS: { key: "unknown", color: "#7a5aa6", dash: "10 4 2 4", width: 2,
    legend: "Not established (unknown)", short: "Unknown", words: "line of sight unknown" },
  UNKNOWN_WEAPON: { key: "unknown", color: "#7a5aa6", dash: "10 4 2 4", width: 2,
    legend: "Not established (unknown)", short: "Unknown", words: "weapon unknown" },
  NOT_DISCLOSED: { key: "distance", color: "#4a3f35", dash: "", width: 1.5,
    legend: "Distance only (opponent equipment is private)", short: "Distance only", words: "distance only" },
  // DES-018.2.3: the server says this attacker cannot see the target, so it has no legal attack on it.
  NOT_SEEN: { key: "not-seen", color: "#3b4a8a", dash: "12 3 3 3", width: 2.5,
    legend: "Opponent this combatant cannot see (no attack possible)", short: "Not seen", words: "not seen by this combatant" },
  UNKNOWN_SIGHT: { key: "unknown", color: "#7a5aa6", dash: "10 4 2 4", width: 2,
    legend: "Not established (unknown)", short: "Unknown", words: "sight unknown" },
});
export const SIGHT_BASES = Object.freeze(["LIGHT", "DAYLIGHT", "INFRAVISION"]);
const SIGHT_WORDS = Object.freeze({ LIGHT: "by light", DAYLIGHT: "by daylight", INFRAVISION: "by infravision" });
export const MAX_LIGHTS = 64;
export const STATE_CODES = Object.freeze(Object.keys(LINE_STYLES));
const LOS_VALUES = new Set(["CLEAR", "BLOCKED", "UNKNOWN"]);
const COUNTER_KEY = /^[a-z0-9][a-z0-9-]*$/;

// Provenance codes -> plain wording. Unknown codes are shown verbatim, never
// presented as a dungeon map.
const PROVENANCE_TEXT = Object.freeze({
  SYNTHETIC_LEGACY_COMBAT_FIXTURE: "Test fixture: positions are authored placeholders, not a dungeon map.",
  SYNTHETIC_MISSILE_FIXTURE: "Test fixture: positions are authored placeholders, not a dungeon map.",
  SYNTHETIC_COMPUTED_TEST: "Test fixture with computed geometry, not a dungeon map.",
  REVIEWED_DATABASE_COMPUTED: "Reviewed computed geometry.",
});
const BASIS_TEXT = Object.freeze({
  AUTHORED_RELATION: "Distances are authored fixture facts and may differ from the drawn separation.",
  COMPUTED_GEOMETRY: "Distances are computed from the drawn positions.",
});
export const ILLUMINATION_TEXT = "Illumination: unavailable (DES-018.2.3). Nothing is shown as lit or dark.";
export const UNAVAILABLE_ILLUMINATION = Object.freeze({ status: "UNAVAILABLE", source: "DES-018.2.3" });
const EMISSIONS = new Set(["PHYSICAL", "MAGICAL"]);
const AMBIENTS = new Set(["DARKNESS", "DAYLIGHT"]);

const isObject = (v) => v !== null && typeof v === "object" && !Array.isArray(v);
const isCount = (v) => Number.isSafeInteger(v) && v >= 0;
const finite = (v) => typeof v === "number" && Number.isFinite(v);
const text = (v, max = MAX_NAME) => (typeof v === "string" ? v.slice(0, max) : "");

function parsePosition(raw) {
  if (raw === null || raw === undefined) return null;
  if (!isObject(raw) || !finite(raw.x_ft) || !finite(raw.y_ft) || !finite(raw.z_ft)) return undefined;
  if ([raw.x_ft, raw.y_ft, raw.z_ft].some((n) => Math.abs(n) > 1e6)) return undefined;
  return Object.freeze({ x: raw.x_ft, y: raw.y_ft, z: raw.z_ft });
}

function parseDetails(raw) {
  if (raw === null || raw === undefined) return null;
  if (!isObject(raw) || !isCount(raw.hp_current) || !isCount(raw.hp_max)) return undefined;
  const maybe = (v, kind) => (kind === "int" ? (Number.isSafeInteger(v) ? v : null) : (typeof v === "string" && v ? v.slice(0, 160) : null));
  const modes = new Set(["MELEE", "MISSILE", "MELEE_OR_MISSILE"]);
  return Object.freeze({
    race: maybe(raw.race, "str"), characterClass: maybe(raw.character_class, "str"),
    level: maybe(raw.level, "int"), hpCurrent: raw.hp_current, hpMax: raw.hp_max,
    armorClass: maybe(raw.armor_class, "int"), armorClassNow: maybe(raw.armor_class_now, "str"), weapon: maybe(raw.weapon, "str"),
    weaponMode: modes.has(raw.weapon_mode) ? raw.weapon_mode : null,
    conditions: Object.freeze(Array.isArray(raw.conditions)
      ? raw.conditions.filter((c) => typeof c === "string" && c).slice(0, 32).map((c) => c.slice(0, 60)) : []),
    ammunition: Object.freeze((Array.isArray(raw.ammunition) ? raw.ammunition : [])
      .filter((r) => isObject(r) && typeof r.weapon === "string" && r.weapon && isCount(r.remaining)).slice(0, 16)
      .map((r) => Object.freeze({ weapon: r.weapon.slice(0, 60), remaining: r.remaining }))),
    engagedWith: Object.freeze((Array.isArray(raw.engaged_with) ? raw.engaged_with : [])
      .filter((n) => typeof n === "string" && n).slice(0, 32).map((n) => n.slice(0, 60))),
  });
}

/**
 * The lighting block. Absent or UNAVAILABLE means nothing is ever shown as lit or dark. An AVAILABLE block that
 * is malformed makes the whole scene unverifiable (undefined), so a half-understood lighting state is never drawn.
 */
function parseIllumination(raw) {
  if (raw === undefined || raw === null) return UNAVAILABLE_ILLUMINATION;
  if (!isObject(raw)) return undefined;
  if (raw.status === "UNAVAILABLE") return UNAVAILABLE_ILLUMINATION;
  if (raw.status !== "AVAILABLE" || !AMBIENTS.has(raw.ambient) || !finite(raw.clock_seconds) || raw.clock_seconds < 0
      || !isCount(raw.ledger_version) || !Array.isArray(raw.sources) || raw.sources.length > MAX_LIGHTS) return undefined;
  const sources = [];
  const ids = new Set();
  for (const s of raw.sources) {
    const point = isObject(s) ? parsePosition(s.position) : undefined;
    if (!isObject(s) || typeof s.source_id !== "string" || !s.source_id || ids.has(s.source_id)
        || !text(s.label, 80) || !EMISSIONS.has(s.emission) || !finite(s.radius_ft) || s.radius_ft <= 0
        || s.radius_ft > 10000 || !point || typeof s.grounded !== "boolean" || typeof s.own_side !== "boolean"
        || !(s.bearer_id === null || s.bearer_id === undefined || typeof s.bearer_id === "string")
        || !(s.remaining_seconds === null || s.remaining_seconds === undefined
             || (finite(s.remaining_seconds) && s.remaining_seconds >= 0))) return undefined;
    ids.add(s.source_id);
    sources.push(Object.freeze({
      id: s.source_id, label: text(s.label, 80), emission: s.emission, radiusFt: s.radius_ft, point,
      bearerId: s.bearer_id ?? null, grounded: s.grounded, ownSide: s.own_side,
      remainingSeconds: s.remaining_seconds ?? null,
    }));
  }
  return Object.freeze({
    status: "AVAILABLE", source: text(raw.source, 40) || "DES-018.2.3", ambient: raw.ambient,
    clockSeconds: raw.clock_seconds, ledgerVersion: raw.ledger_version, sources: Object.freeze(sources),
  });
}

/** Validate and normalise one server scene. Never throws; never trusts the input. */
export function parseScene(raw) {
  if (!isObject(raw) || raw.contract !== CONTRACT) return { ok: false, reason: "UNSUPPORTED_CONTRACT" };
  if (typeof raw.encounter_id !== "string" || !raw.encounter_id || !isCount(raw.state_version)) {
    return { ok: false, reason: "MALFORMED_SCENE" };
  }
  const base = { encounterId: raw.encounter_id, stateVersion: raw.state_version };
  if (raw.status === "UNAVAILABLE") {
    return { ok: true, scene: Object.freeze({ ...base, status: "UNAVAILABLE",
      reason: text(raw.reason, 120) || "UNAVAILABLE", combatants: Object.freeze([]) }) };
  }
  if (raw.status !== "AVAILABLE" || !Array.isArray(raw.combatants) || !Array.isArray(raw.relations)
      || raw.combatants.length > MAX_COMBATANTS || raw.relations.length > MAX_COMBATANTS
      || !isCount(raw.graph_snapshot_version) || raw.graph_snapshot_version < 1) {
    return { ok: false, reason: "MALFORMED_SCENE" };
  }
  const combatants = [];
  const seen = new Set();
  for (const c of raw.combatants) {
    const role = isObject(c) ? ROLE[c.role] : undefined;
    const position = isObject(c) ? parsePosition(c.position) : undefined;
    const details = isObject(c) ? parseDetails(c.details) : undefined;
    if (!isObject(c) || typeof c.actor_id !== "string" || !c.actor_id || seen.has(c.actor_id)
        || !text(c.name) || !role || (c.status !== "ACTIVE" && c.status !== "DOWN")
        || position === undefined || details === undefined
        || (c.counter !== null && c.counter !== undefined
            && (typeof c.counter !== "string" || !COUNTER_KEY.test(c.counter)))) {
      return { ok: false, reason: "MALFORMED_SCENE" };
    }
    // Opponent statistics are never part of the contract: refuse them if sent.
    if (role === "hostile" && details !== null) return { ok: false, reason: "MALFORMED_SCENE" };
    seen.add(c.actor_id);
    combatants.push(Object.freeze({
      id: c.actor_id, name: text(c.name), role, down: c.status === "DOWN",
      position, counter: c.counter ?? null, details,
    }));
  }
  const relations = new Map();
  for (const r of raw.relations) {
    if (!isObject(r) || !seen.has(r.actor_id) || !Array.isArray(r.targets) || relations.has(r.actor_id)) {
      return { ok: false, reason: "MALFORMED_SCENE" };
    }
    const row = [];
    for (const t of r.targets) {
      if (!isObject(t) || !seen.has(t.actor_id) || !Object.hasOwn(LINE_STYLES, t.state)
          || !(t.distance_ft === null || t.distance_ft === undefined
               || (finite(t.distance_ft) && t.distance_ft >= 0))
          || !(t.los === null || t.los === undefined || LOS_VALUES.has(t.los))
          || !(t.sight === null || t.sight === undefined || SIGHT_BASES.includes(t.sight))) {
        return { ok: false, reason: "MALFORMED_SCENE" };
      }
      row.push(Object.freeze({ id: t.actor_id, distanceFt: t.distance_ft ?? null,
        los: t.los ?? null, state: t.state, sight: t.sight ?? null }));
    }
    relations.set(r.actor_id, Object.freeze(row));
  }
  const illumination = parseIllumination(raw.illumination);
  if (illumination === undefined) return { ok: false, reason: "MALFORMED_SCENE" };
  const byId = new Map(combatants.map((c) => [c.id, c]));
  return { ok: true, scene: Object.freeze({
    ...base, status: "AVAILABLE", graphVersion: raw.graph_snapshot_version,
    round: isCount(raw.round) ? raw.round : null,
    provenance: text(raw.provenance, 80) || null,
    distanceBasis: raw.distance_basis === "AUTHORED_RELATION" || raw.distance_basis === "COMPUTED_GEOMETRY"
      ? raw.distance_basis : null,
    combatants: Object.freeze(combatants), byId, relations,
    illumination,
  }) };
}

/**
 * Decide what the viewer shows after a new combat view arrives.
 *   - another encounter replaces everything (camera and selection reset);
 *   - the same encounter accepts only a NEWER version, so a late older reply
 *     can never repaint over a newer picture (no mixing of versions);
 *   - an unverifiable payload is reported, never drawn as if current.
 */
export function acceptScene(current, raw) {
  if (raw === undefined || raw === null) return { action: "ignore", scene: current };
  const parsed = parseScene(raw);
  if (!parsed.ok) return { action: "invalid", scene: null, reason: parsed.reason };
  const next = parsed.scene;
  if (!current || current.encounterId !== next.encounterId) {
    return { action: "replace", scene: next, newEncounter: true };
  }
  const newer = next.stateVersion > current.stateVersion
    || (next.stateVersion === current.stateVersion
        && (next.graphVersion ?? 0) > (current.graphVersion ?? 0))
    // A same-version scene replaces only an unavailable placeholder.
    || (next.stateVersion === current.stateVersion && current.status !== next.status);
  return newer ? { action: "replace", scene: next, newEncounter: false }
    : { action: "keep", scene: current };
}

// ── Presentation helpers ─────────────────────────────────────────────────────
export function formatDistance(feet) {
  if (typeof feet !== "number" || !Number.isFinite(feet)) return "? ft";
  return `${feet.toFixed(1)} ft`;
}

export function styleFor(state) {
  return LINE_STYLES[state] ?? LINE_STYLES.UNKNOWN_RANGE;
}

/**
 * Short line label. Confirmed facts show the authoritative distance only (the
 * colour and pattern say the rest, and the selection card spells it out).
 * UNKNOWN states always carry words, so they can never pass for a confirmed one.
 */
export function lineLabel(target) {
  const dist = formatDistance(target.distanceFt);
  switch (target.state) {
    case "MELEE_IN_REACH": case "MISSILE_CLEAR": case "MISSILE_BLOCKED": case "MELEE_BLOCKED":
    case "OUT_OF_RANGE": case "NOT_DISCLOSED":
      return target.sight === "INFRAVISION" ? `${dist} · seen ${SIGHT_WORDS.INFRAVISION}` : dist;
    case "UNKNOWN_LOS": return `${dist} · LOS unknown`;
    default: return `${dist} · ${styleFor(target.state).words}`;
  }
}

/** Lines for the selected combatant only, with both endpoints that can be drawn. */
export function linesFor(scene, selectedId) {
  if (!scene || scene.status !== "AVAILABLE" || !selectedId || !scene.byId.has(selectedId)) return [];
  const from = scene.byId.get(selectedId);
  const out = [];
  for (const t of scene.relations.get(selectedId) ?? []) {
    const to = scene.byId.get(t.id);
    out.push(Object.freeze({
      id: t.id, name: to.name, fromId: selectedId, state: t.state, los: t.los, sight: t.sight ?? null,
      distanceFt: t.distanceFt, style: styleFor(t.state), label: lineLabel(t),
      drawable: Boolean(from.position && to.position),
      from: from.position, to: to.position,
    }));
  }
  return out;
}

const humanise = (code) => {
  const s = code.replaceAll("_", " ").toLowerCase();
  return s.charAt(0).toUpperCase() + s.slice(1);
};

function classLine(d) {
  const { race, characterClass: klass, level } = d;
  const lvl = level === null ? "" : ` ${level}`;
  if (race && klass) return race === klass ? `${race}${lvl}` : `${race} ${klass}${lvl}`;
  if (race || klass) return `${race ?? klass}${lvl}`;
  return "Race, class and level not recorded";
}

/** Authoritative party-side facts as [label, value] rows; null for opponents. */
export function detailRows(combatant) {
  const d = combatant?.details;
  if (!combatant || combatant.role === "hostile" || !d) return null;
  const rows = [
    ["Class", classLine(d)],
    ["HP", `${d.hpCurrent} / ${d.hpMax}`],
    ["AC", (d.armorClass === null ? "not established" : String(d.armorClass)) + (d.armorClassNow ? ` · now ${d.armorClassNow}` : "")],
    ["Weapon", d.weapon ?? "not established"],
    ["Conditions", d.conditions.length ? d.conditions.map(humanise).join(", ") : "none"],
  ];
  if (d.ammunition?.length) rows.push(["Left to shoot or throw", d.ammunition.map((r) => `${r.weapon} ${r.remaining}`).join(", ")]);
  if (d.engagedWith?.length) rows.push(["In melee with", `${d.engagedWith.join(", ")} (cannot shoot or throw)`]);
  if (combatant.down) rows.unshift(["Status", "Down"]);
  return rows;
}

/** Hover content: PCs and allies only. Opponents never get a tooltip. */
export function tooltipFor(combatant) {
  const rows = detailRows(combatant);
  return rows ? { title: combatant.name, role: ROLE_LABEL[combatant.role], rows } : null;
}

/** Selection summary for the card and the live text alternative. */
export function describeSelection(scene, selectedId) {
  const c = scene?.byId?.get(selectedId);
  if (!c) return null;
  const lines = linesFor(scene, selectedId);
  const noun = lines.length === 1 ? "enemy" : "enemies";
  const sentence = c.down
    ? `${c.name} is down; no lines are shown.`
    : lines.length === 0 ? `${c.name}: no living, visible enemies.`
      : `${c.name}: ${lines.length} living ${noun}. ${lines.map((l) => `${l.name} ${formatDistance(l.distanceFt)} (${styleFor(l.state).words})`).join("; ")}.`;
  return { combatant: c, lines, rows: detailRows(c), sentence };
}

export function captionFor(scene) {
  if (!scene || scene.status !== "AVAILABLE") return [];
  const out = [];
  if (scene.provenance) out.push(PROVENANCE_TEXT[scene.provenance] ?? `Geometry source: ${scene.provenance}.`);
  if (scene.distanceBasis) out.push(BASIS_TEXT[scene.distanceBasis]);
  out.push(illuminationCaption(scene.illumination));
  return out;
}

/** One plain sentence on lighting, in the same words whether it is shown or read aloud. */
export function illuminationCaption(illumination) {
  if (!illumination || illumination.status !== "AVAILABLE") return ILLUMINATION_TEXT;
  const n = illumination.sources.length;
  const lights = `${n} active light source${n === 1 ? "" : "s"}`;
  return illumination.ambient === "DAYLIGHT"
    ? `Illumination: daylight; ${lights}. No darkness is drawn.`
    : `Illumination: darkness; ${lights}. Lit areas use the exact rule radius; the glow is decoration only.`;
}

/** One legend entry per colour/pattern, in the order they are explained to players. */
export function legendItems() {
  const order = ["MELEE_IN_REACH", "MISSILE_CLEAR", "MISSILE_BLOCKED", "OUT_OF_RANGE", "UNKNOWN_RANGE", "NOT_DISCLOSED"];
  return order.map((state) => ({ state, ...styleFor(state) }));
}

export const ROLE_COLORS = Object.freeze({ pc: "#2d5f9a", ally: "#2a8277", hostile: "#7b2d26" });

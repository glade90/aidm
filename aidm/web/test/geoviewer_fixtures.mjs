/* AIDM-DES-018.2.2 — Shared offline fixtures for the GeoViewer Node tests.
 *
 * Purpose: Build wire-format `combat.geoviewer` scenes (aidm.geoviewer.v1) without a server.
 * Usage:   import { sceneJson, party, foe } from "./geoviewer_fixtures.mjs";
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial fixtures.
 *
 * These mirror the JSON the Python service sends; they are test data, not game facts.
 */

export const details = (over = {}) => ({
  race: "Human", character_class: "Fighter", level: 1, hp_current: 8, hp_max: 8,
  armor_class: 2, weapon: "Longsword", weapon_mode: "MELEE", conditions: [], ...over,
});

export const party = (id, name, x, y, over = {}) => ({
  actor_id: id, name, role: "PLAYER_CHARACTER", status: "ACTIVE",
  position: { x_ft: x, y_ft: y, z_ft: 0 }, counter: id, details: details(), ...over,
});

export const foe = (id, name, x, y, over = {}) => ({
  actor_id: id, name, role: "HOSTILE", status: "ACTIVE",
  position: { x_ft: x, y_ft: y, z_ft: 0 }, counter: null, details: null, ...over,
});

export const target = (id, distance, state, los = "CLEAR") => ({
  actor_id: id, distance_ft: distance, los, state,
});

/** Three heroes (one an ally) against three orcs: the same shape as the canonical computed encounter. */
export function sceneJson(over = {}) {
  return {
    contract: "aidm.geoviewer.v1", encounter_id: "enc-1", state_version: 3, graph_snapshot_version: 2,
    status: "AVAILABLE", round: 1, provenance: "SYNTHETIC_COMPUTED_TEST", distance_basis: "COMPUTED_GEOMETRY",
    combatants: [
      party("alho", "Alho", 0, 0, { details: details({ weapon: "Flail", armor_class: null }) }),
      party("evro", "Evro", 0, 5, { role: "ALLIED_NPC" }),
      party("sho-rembo", "Sho-Rembo", 0, 10, { details: details({ hp_current: 3, hp_max: 9, conditions: ["POISONED", "HELD_DOWN"] }) }),
      foe("orc-01", "Orc 1", 5, 0),
      foe("orc-02", "Orc 2", 5, 5),
      foe("orc-03", "Orc 3", 5, 10),
    ],
    relations: [
      { actor_id: "alho", targets: [
        target("orc-01", 5, "MELEE_IN_REACH"), target("orc-02", 7.0710678, "OUT_OF_RANGE"), target("orc-03", 11.18033989, "OUT_OF_RANGE"),
      ] },
      { actor_id: "evro", targets: [
        target("orc-01", 7.07, "OUT_OF_RANGE"), target("orc-02", 5, "MELEE_IN_REACH"), target("orc-03", 7.07, "OUT_OF_RANGE"),
      ] },
      { actor_id: "orc-01", targets: [target("alho", 5, "NOT_DISCLOSED"), target("evro", 7.07, "NOT_DISCLOSED")] },
    ],
    ...over,
  };
}

/** A viewer-level combat view as chat.mjs passes it on. */
export const combatView = (geoviewer = sceneJson()) => ({ round: geoviewer?.round ?? 1, geoviewer });

// ── DES-018.2.3 lighting (wire format of the `illumination` block) ───────────

/** One active light as the server sends it. Test data, not game facts. */
export const lightJson = (over = {}) => ({
  source_id: "torch-1", label: "Torch", emission: "PHYSICAL", radius_ft: 30,
  position: { x_ft: 0, y_ft: 0, z_ft: 0 }, bearer_id: "alho", grounded: false, own_side: true,
  remaining_seconds: 3600, ...over,
});

export const lightingJson = (over = {}, sources = [lightJson()]) => ({
  status: "AVAILABLE", source: "DES-018.2.3", ambient: "DARKNESS", clock_seconds: 4500, ledger_version: 1,
  sources, ...over,
});

/** The standard scene plus a lighting block. */
export const litSceneJson = (lighting = lightingJson(), over = {}) => sceneJson({ illumination: lighting, ...over });

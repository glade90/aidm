"""AIDM-DES-018.2.2 — player-safe battlefield facts for the browser GeoViewer.

Purpose: Project the engine's authoritative positions, distances, melee
         eligibility, line of sight and weapon range into one versioned,
         allowlisted scene. The browser only draws it.
Usage:   scene = engine.geoviewer_scene()   # called under the engine lock
Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 GeoViewer v1.
            2026-12-22 COSTA — AIDM-DES-018.2.3 illumination block and per-attacker sight.

Authority: this module reads existing facts and decides nothing new. Distance,
LOS and reach come from the engine's spatial provider (pinned to ONE graph
version); weapon identity comes from the same player-safe selection used by
player_query_actors(); weapon range comes from the rule provider. It never
mutates state, rolls dice, calls a model or adjudicates an attack: Combat still
owns legality (for example close-range minimums and ammunition).

Privacy: the roster is exactly engine.player_view() (party plus publicly
visible opponents). Hidden or withdrawn opponents never appear in nodes or
relations. Opponent equipment and statistics are never projected, so lines
from an opponent carry distance only (NOT_DISCLOSED).

Unknown is never coerced: a missing distance, reach, LOS, weapon or range
yields an explicit UNKNOWN_* state, never a confirmed colour.

DES-018.2.3 illumination: when the encounter models light, the scene carries the
party-side light sources (exact rule radius and position, copied from the engine's
authoritative state) and each party attacker's own sight of each visible opponent.
A target an attacker cannot see is drawn NOT_SEEN, whatever its distance. The browser
still adjudicates nothing: radii, positions and sight all arrive from Python, and
opponents the party cannot see never appear in the payload at all.
"""
from __future__ import annotations

from math import isfinite
from typing import Any

from aidm.counter_assets import counter_metadata
from aidm.geometry import SpatialError

from .calculation import armour_now
from .missile import RANGES as LEGACY_MISSILE_RANGES, declared_actor
from .rules_reference import UnsupportedRule, class_level_parts, resolve_wielded_weapon
from .state import Controller, Origin

CONTRACT = "aidm.geoviewer.v1"
# Bounded presentation payload (complete cross-side relation set is O(n^2)).
MAX_COMBATANTS = 120

# Relation states. Exactly one applies to each ordered attacker -> target pair.
MELEE_IN_REACH = "MELEE_IN_REACH"        # melee weapon, legal reach, clear LOS
MELEE_BLOCKED = "MELEE_BLOCKED"          # melee weapon, in reach, LOS blocked
MISSILE_CLEAR = "MISSILE_CLEAR"          # missile weapon, in range, clear LOS
MISSILE_BLOCKED = "MISSILE_BLOCKED"      # missile weapon, in range, LOS blocked
OUT_OF_RANGE = "OUT_OF_RANGE"            # confirmed outside the weapon's range
UNKNOWN_RANGE = "UNKNOWN_RANGE"          # distance, reach or range not established
UNKNOWN_LOS = "UNKNOWN_LOS"              # in range, but LOS not established
UNKNOWN_WEAPON = "UNKNOWN_WEAPON"        # equipped weapon not established
NOT_DISCLOSED = "NOT_DISCLOSED"          # opponent weapon is private: distance only
NOT_SEEN = "NOT_SEEN"                    # the attacker cannot see this opponent (DES-018.2.3)
UNKNOWN_SIGHT = "UNKNOWN_SIGHT"          # whether the attacker sees it is not established (fails closed)
STATES = (MELEE_IN_REACH, MELEE_BLOCKED, MISSILE_CLEAR, MISSILE_BLOCKED, OUT_OF_RANGE,
          UNKNOWN_RANGE, UNKNOWN_LOS, UNKNOWN_WEAPON, NOT_DISCLOSED, NOT_SEEN, UNKNOWN_SIGHT)

PLAYER_CHARACTER = "PLAYER_CHARACTER"
ALLIED_NPC = "ALLIED_NPC"
HOSTILE = "HOSTILE"

# Where the displayed distances come from (see build_scene).
DISTANCE_COMPUTED = "COMPUTED_GEOMETRY"   # Euclidean separation of the drawn positions
DISTANCE_AUTHORED = "AUTHORED_RELATION"   # authored pair facts; may differ from the drawing

_MODES = {"melee": "MELEE", "missile": "MISSILE", "both": "MELEE_OR_MISSILE"}


def describe_class_level(ref: str | None) -> dict[str, Any]:
    """Race/class/level for display, from the rules' own class_level_parts parser.

    "human.fighter.1" -> Human Fighter 1; "halfling.1" -> the demi-human race
    class Halfling 1. Whatever the rules parser rejects, and any blank part, is
    unknown (all None), never guessed.
    """
    unknown = {"race": None, "character_class": None, "level": None}
    try:
        race, klass, level = class_level_parts(ref)
    except UnsupportedRule:
        return unknown
    if not race or not klass:  # "human..1" has no class
        return unknown
    return {"race": race, "character_class": klass, "level": level}


def _number(value: Any) -> float | None:
    if type(value) not in (int, float) or not isfinite(value):
        return None
    return round(float(value), 6)


def _los(value: Any) -> str | None:
    return "CLEAR" if value is True else "BLOCKED" if value is False else "UNKNOWN"


def _missile_ranges(provider: Any, weapon_id: str) -> tuple[float, float, float] | None:
    """Recorded (short, medium, long) feet, or None when not established."""
    getter = getattr(provider, "missile_ranges", None)
    try:
        ranges = getter(weapon_id) if callable(getter) else LEGACY_MISSILE_RANGES.get(weapon_id)
    except UnsupportedRule:
        return None
    if (not isinstance(ranges, tuple) or len(ranges) != 3
            or not all(type(r) in (int, float) and isfinite(r) and r > 0 for r in ranges)
            or not ranges[0] < ranges[1] < ranges[2]):
        return None
    return ranges


def classify(mode: str | None, distance: float | None, los: bool | None,
             reach: bool | None, ranges: tuple[float, float, float] | None) -> str:
    """One state for an attacker holding a weapon of `mode` against a target.

    Precedence (documented; first match wins):
      1. No established weapon mode             -> UNKNOWN_WEAPON
      2. Melee-capable and reach confirmed      -> MELEE_IN_REACH / MELEE_BLOCKED /
         (LOS clear / blocked)                     UNKNOWN_LOS
      3. Missile-capable and range established  -> OUT_OF_RANGE beyond the longest
         range band; otherwise MISSILE_CLEAR / MISSILE_BLOCKED / UNKNOWN_LOS
      4. Otherwise confirmed out of reach       -> OUT_OF_RANGE
         (melee-only: reach is False; both: reach False and missile out of range)
      5. Anything not established               -> UNKNOWN_RANGE
    Melee therefore wins for weapons that can do both whenever the target is
    within confirmed legal reach; a missile reading is used only otherwise.
    Range and LOS only: Combat decides whether the attack is actually legal.
    """
    if mode not in ("melee", "missile", "both"):
        return UNKNOWN_WEAPON
    melee, missile = mode in ("melee", "both"), mode in ("missile", "both")
    if melee and reach is True:
        return MELEE_IN_REACH if los is True else MELEE_BLOCKED if los is False else UNKNOWN_LOS
    in_missile_range: bool | None = None
    if missile:
        if distance is not None and ranges is not None:
            in_missile_range = distance <= ranges[2]
        if in_missile_range:
            return MISSILE_CLEAR if los is True else MISSILE_BLOCKED if los is False else UNKNOWN_LOS
    # Not provably in range by either capability.
    melee_out = (not melee) or reach is False
    missile_out = (not missile) or in_missile_range is False
    return OUT_OF_RANGE if melee_out and missile_out else UNKNOWN_RANGE


def _pair_facts(engine: Any, version: int, a: str, b: str) -> tuple[float | None, bool | None, bool | None]:
    """Ordered (distance, LOS, reach) read at the pinned graph version."""
    provider = engine.spatial_provider
    try:
        if engine.definition.battleground.computed_scene is not None:
            fact = provider.get_facts(a, b, expected_version=version)
        else:
            fact = provider.get_relation(a, b, expected_version=version)
    except SpatialError:
        return None, None, None
    return _number(fact.distance_ft), fact.has_line_of_sight, fact.melee_eligible


def _weapon(engine: Any, actor: Any, row: dict[str, Any] | None):
    """(label, WeaponRule) for a party member, or (None, None) when unknown.

    Uses the identical selected-weapon rule and the identical availability
    gate as player_query_actors(): no label means the loadout is not
    authorised for player display, so the weapon is not established.
    """
    if row is None or not row.get("wielded_weapon"):
        return None, None
    ref = engine._selected_weapon_ref(actor)
    try:
        selected = (declared_actor(actor, ref)
                    if engine._missile_scene is not None or engine._managed_rounds else actor)
        rule = resolve_wielded_weapon(engine.provider, selected, engine.profile)
    except UnsupportedRule:
        return None, None
    return row["wielded_weapon"], rule


def _unavailable(engine: Any, reason: str) -> dict[str, Any]:
    return {"contract": CONTRACT, "status": "UNAVAILABLE", "reason": reason,
            "encounter_id": engine.definition.encounter_id, "state_version": engine._version}


ILLUMINATION_SOURCE = "DES-018.2.3"


def _illumination(engine: Any) -> dict[str, Any]:
    """The party-safe lighting block, copied from the engine's single authoritative lighting state.

    Never "lit" or "dark" unless the engine models light for this encounter (the same graph and state version as
    the rest of the scene, because the caller holds the engine lock).
    """
    state = engine.lighting_state(scope="player")
    if state is None:
        return {"status": "UNAVAILABLE", "source": ILLUMINATION_SOURCE}
    sources = []
    for row in state["sources"]:
        x, y, z = row["point_ft"]
        sources.append({
            "source_id": row["source_id"], "label": row["label"], "emission": row["emission"],
            "radius_ft": _number(row["radius_ft"]),
            "position": {"x_ft": _number(x), "y_ft": _number(y), "z_ft": _number(z)},
            "bearer_id": row["bearer_id"], "grounded": bool(row["grounded"]),
            "own_side": bool(row["own_side"]), "remaining_seconds": _number(row["remaining_seconds"]),
        })
    return {"status": "AVAILABLE", "source": ILLUMINATION_SOURCE, "ambient": state["ambient"],
            "clock_seconds": _number(state["clock_seconds"]), "ledger_version": state["ledger_version"],
            "sources": sources}


def build_scene(engine: Any) -> dict[str, Any]:
    """Versioned player-safe scene. Caller holds the engine lock."""
    visible = engine.player_view()["actors"]
    if len(visible) > MAX_COMBATANTS:
        return _unavailable(engine, f"TOO_MANY_COMBATANTS:{len(visible)}>{MAX_COMBATANTS}")
    party_side = engine.definition.party.side.side_id
    snapshot = engine.spatial_provider.snapshot()
    version = snapshot.graph_snapshot_version
    nodes = {n.entity_id: n for n in snapshot.nodes if n.kind == "actor"}
    rows = {r["actor_id"]: r for r in engine.player_query_actors()}
    counters = counter_metadata(engine.definition.members)

    combatants: list[dict[str, Any]] = []
    party_active: list[str] = []
    hostile_active: list[str] = []
    weapons: dict[str, Any] = {}
    for entry in visible:
        actor_id = entry["actor_id"]
        actor = engine._actors[actor_id]
        party = entry["side_id"] == party_side
        if not party and entry.get("withdrawn"):
            continue  # Left the encounter: its recorded position is no longer on the field.
        down = engine._is_dead(actor_id)
        role = (HOSTILE if not party else PLAYER_CHARACTER
                if actor.origin is Origin.CHARACTER and actor.controller is Controller.HUMAN
                else ALLIED_NPC)
        node = nodes.get(actor_id)
        details = None
        if party:
            label, rule = _weapon(engine, actor, rows.get(actor_id))
            weapons[actor_id] = rule
            stats = rows.get(actor_id, {})
            recorded = stats.get("armor_class") or {}
            ac = recorded.get("value")
            details = {
                **describe_class_level(actor.class_level_ref),
                "hp_current": entry["hp_current"], "hp_max": entry["hp_max"],
                "armor_class": ac if type(ac) is int else None,
                # DES-001.4.2: what an active effect makes of it now, in words. None while nothing does.
                "armor_class_now": armour_now(recorded["in_effect"]) if "in_effect" in recorded else None,
                "weapon": label,
                "weapon_mode": _MODES.get(rule.attack_mode) if rule is not None else None,
                "conditions": [str(c) for c in entry.get("conditions", ())],
            }
            # DES-001.3.2: what is left to shoot or throw, and the visible opponents that hold this combatant in melee
            # (then it can do neither). Both are None where the battle models no missile attacks.
            stock = stats.get("ammunition")
            details["ammunition"] = [{"weapon": r["weapon"], "remaining": r["remaining"]} for r in stock] if stock else None
            details["engaged_with"] = (None if engine._missile_scene is None or down else
                                       [engine._actors[t].display_name
                                        for t in engine._engaging_opponents(actor_id, known_only=True)])
        if not down:
            (party_active if party else hostile_active).append(actor_id)
        combatants.append({
            "actor_id": actor_id, "name": entry["name"], "role": role,
            "status": "DOWN" if down else "ACTIVE",
            "position": None if node is None else {
                "x_ft": _number(node.x_ft), "y_ft": _number(node.y_ft), "z_ft": _number(node.z_ft)},
            "counter": counters.get(actor_id, {}).get("counter"),
            "details": details,
        })

    relations: list[dict[str, Any]] = []
    for attackers, targets in ((party_active, hostile_active), (hostile_active, party_active)):
        for attacker in attackers:
            if attacker not in nodes:
                continue
            rule = weapons.get(attacker)
            row = []
            for target in targets:
                if target not in nodes:
                    continue
                distance, los, reach = _pair_facts(engine, version, attacker, target)
                basis = None
                if attacker in weapons:  # party-side attacker: weapon is player-visible
                    mode = rule.attack_mode if rule is not None else None
                    ranges = (_missile_ranges(engine.provider, rule.weapon_id)
                              if rule is not None and mode in ("missile", "both") else None)
                    state, shown_los = classify(mode, distance, los, reach, ranges), _los(los)
                    sight = engine.sight_of(attacker, target)      # None when light is not modelled
                    if sight is not None:
                        if sight.visible is True:
                            basis = sight.basis
                        else:       # An attacker that cannot see its target has no legal attack on it.
                            state = NOT_SEEN if sight.visible is False else UNKNOWN_SIGHT
                else:  # opponent: positions and distance only, never gear
                    state, shown_los = NOT_DISCLOSED, None
                entry = {"actor_id": target, "distance_ft": distance, "los": shown_los, "state": state}
                if basis is not None:       # present only when light is modelled and the attacker sees it
                    entry["sight"] = basis
                row.append(entry)
            if row:
                relations.append({"actor_id": attacker, "targets": row})

    # Computed scenes derive every distance from the drawn positions. Legacy and
    # mock scenes carry authored per-pair distances that need not equal the drawn
    # separation, so the browser must say so instead of implying a measured map.
    basis = (DISTANCE_COMPUTED if engine.definition.battleground.computed_scene is not None
             else DISTANCE_AUTHORED)
    return {
        "contract": CONTRACT, "status": "AVAILABLE", "reason": None,
        "encounter_id": engine.definition.encounter_id,
        "state_version": engine._version, "graph_snapshot_version": version,
        "round": engine._round, "provenance": snapshot.provenance,
        "distance_basis": basis, "unit": "ft",
        "combatants": combatants, "relations": relations,
        "illumination": _illumination(engine),
    }

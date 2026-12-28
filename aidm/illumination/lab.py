"""AIDM-DES-018.2.3 — lighting UAT lab: reviewed fixtures and referee controls for BON's functional UAT.

Purpose: Give functional UAT short, deterministic, selectable lighting scenarios (no long random battles) and a
         referee view of the authoritative state behind ANY lighting-enabled encounter (the lab fixtures and the
         reviewed battles alike), driven ONLY through the same entry points the game uses: Bookkeeper light
         commands, the Bookkeeper's game mode, the ambient-light boundary and GameClock exploration turns.
         The lab decides nothing: every rule, refusal and number comes from the Bookkeeper, Geometry or the engine.
Usage:   fixtures = lighting_lab_fixtures()                      # selectable BattleFixture snapshots (TEST_ONLY)
         lab = LightingLab(engine, exploration_host)             # engine of any lit encounter + its trusted time host
         lab.state()                                             # referee tables + player-payload audit
         lab.execute({"op": "LIGHT", "kind": "DROP", "actor_id": "exp-1", "source_id": "t1"})
         lab.execute({"op": "AMBIENT", "ambient": "DAYLIGHT"})
         lab.execute({"op": "MODE", "mode": "EXPLORATION"})     # exploration / encounter / combat, before the first round
         lab.execute({"op": "EXPLORATION_TURN"})                # exploration mode only (and again after the fight)
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial lab.
            2026-12-22 COSTA — AIDM-DES-018.2.3 integration: drives any lit encounter; the Bookkeeper's game mode is a
                               control; exploration time goes through the trusted stand-in, no private clock access;
                               after the fight the same controls keep working on the Bookkeeper's exploration state.
            2026-12-22 COSTA — AIDM-DES-018.2.3 integration: Lab 5, an S25-shaped movement-enabled encounter with named
                               characters, a lit lantern with a spare flask of oil and a reviewed flail-hands assumption.

Scope and honesty notes
  * These are UAT FIXTURES, not content. Rosters are generic ("Explorer N", "Creature N"); positions are exact
    on purpose (30.0 ft, 30.0078 ft, 15.0 ft ...) so a boundary can be checked by eye and by number.
  * Light definitions come from the reviewed migration seed (origin TEST_ONLY) unless a reference read from SQL is
    passed in. Vision/infravision numbers are the owner-approved HOUSE ASSUMPTIONS recorded in that seed.
  * Free-text light actions in combat ("Explorer 1 puts out the torch") run through the live conversation as typed,
    quoted Bookkeeper calls (needs a configured model; the offline demo has none). The lab's command form is the
    deterministic way to drive the same operations, and Lab 5 is the S25-shaped encounter for that natural-language UAT.
  * The referee tables show authority-only facts (foe lights, every sight line). They are labelled "not shown to
    players" and never feed a player payload; the audit line proves the player surfaces stayed clean.
"""
from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import uuid4

from aidm.battle_registry import BattleFixture
from aidm.combat.dice import Die
from aidm.combat.engine import DiceKit
from aidm.combat.rules_reference import FLAIL_RULE, RuleProfile
from aidm.combat.state import (AbilityValue, ActorPlacement, AreaRef, BattlegroundDefinition, Combatant, CombatSide,
                               Controller, EncounterDefinition, EncounterParty, EquipmentRef, MonsterGroup,
                               OpposingForce, Origin, PositionRef)
from aidm.computed_geometry import PROVENANCE, ActorFootprint, ComputedScene
from aidm.geometry import SpatialNode, SpatialSnapshot
from aidm.movement import MovementAllowance

from aidm.bookkeeper.modes import MODE_RULES, GameMode
from aidm.bookkeeper.service import LightFacts

from .geometry import AMBIENT_DARKNESS, AMBIENT_DAYLIGHT, AMBIENTS
from .ledger import CommandKind, LightCommand, LightSeed, LightState
from .reference import ORIGIN_SQL, LightingReference, migration_seed_reference
from .runtime import ActorLightFacts, LightingScene, LightingSetup

__all__ = ["LAB_PREFIX", "LAB_SCENARIOS", "LabError", "LabScenario", "LightingLab", "lighting_lab_fixtures",
           "is_lab_fixture_id"]

LAB_PREFIX = "lighting-lab-"
PARTY_SIDE, FOE_SIDE = "expedition", "wild-force"
MOBILE_FEET_PER_ROUND = 30          # provisional lab allowance for the one movement-capable scenario (not a rule source)

FLAIL = EquipmentRef("flail", "Flail", "test.review")
SWORD = EquipmentRef("longsword", "Longsword", "test.review")
SHIELD = EquipmentRef("ordinary-shield", "Ordinary shield", "test.review")
AXE = EquipmentRef("battleaxe", "Battleaxe", "test.review")
HANDAXE = EquipmentRef("handaxe", "Handaxe", "test.review")


@dataclass(frozen=True, slots=True)
class LabScenario:
    fixture_id: str
    title: str
    purpose: str
    uat_items: tuple[int | str, ...]
    party: tuple[tuple, ...]                 # (x, y, vision profile, equipment...) in id order exp-0, exp-1, ...
    foes: tuple[tuple[float, float], ...]    # positions in id order wild-0, wild-1, ...
    sources: tuple[LightSeed, ...] = ()
    fuel: tuple[tuple[str, int], ...] = ()
    ambient: str = AMBIENT_DARKNESS
    mobile: bool = False
    # Optional naming and set-up (Labs 1-4 leave these empty and stay exactly as they were): ids and display names for
    # the party and the foes, which party members are human-controlled, their class-level references, the game clock at
    # the start, house-rule overlays and the lighting scene's reviewed hands for a weapon whose rules give none.
    party_ids: tuple[str, ...] = ()
    party_names: tuple[str, ...] = ()
    foe_ids: tuple[str, ...] = ()
    foe_names: tuple[str, ...] = ()
    human: tuple[int, ...] = (0,)
    class_refs: tuple[str, ...] = ()
    clock_seconds: int | None = None
    overlays: tuple[str, ...] = ()
    weapon_hands: tuple[tuple[str, int], ...] = ()
    bounds: tuple[tuple[float, float], tuple[float, float]] = ((-10, -10), (90, 90))     # corners of the open floor, feet

    @property
    def label(self) -> str:
        return f"{self.title} (lighting lab, UAT only)"


def _seed(code, source_id, label, *, holder=None, anchor=None, position=None, lit=True, remaining=None, spent=False):
    state = LightState.EXHAUSTED if spent else LightState.LIT if lit else LightState.UNLIT
    return LightSeed(source_id, code, label, state, 0 if spent else remaining, holder, anchor, position,
                     frozenset({PARTY_SIDE}))


def _party(x, y, vision="HUMAN", *items):
    return (x, y, vision, *(items or (SWORD,)))


def _scenarios() -> tuple[LabScenario, ...]:
    just_outside = 30.0078125            # an exactly representable distance a hair beyond the 30 ft rim
    return (
        LabScenario(
            "lighting-lab-torch-rim-and-hands", "Lab 1 · Torch rim, hands and hand-over",
            "A lit torch (30 ft) carried by Explorer 1. One foe stands 8 ft from it, one exactly 30.0 ft and one "
            f"{just_outside:.4f} ft from it. Explorer 3 holds a two-handed axe and Explorer 4 a sword and shield, so "
            "neither can take a torch; Explorers 0 and 2 each have a free hand. Spare torches lie on the ground: try "
            "picking them up, handing the burning torch over, putting it down or out.",
            (1, 5, 6, 8, 9),
            party=(_party(43, 14), _party(40, 10), _party(70, 15), _party(40, 10 + just_outside - 5, "HUMAN", AXE),
                   _party(37, 14, "HUMAN", SWORD, SHIELD)),
            foes=((40, 18), (70, 10), (40, 10 + just_outside)),
            sources=(_seed("TORCH", "t1", "Torch", holder="exp-1"),
                     _seed("TORCH", "spare-a", "Spare torch A", position=(70.0, 18.0, 0.0), lit=False),
                     _seed("TORCH", "spare-b", "Spare torch B", position=(43.0, 32.0, 0.0), lit=False))),
        LabScenario(
            "lighting-lab-magic-and-daylight", "Lab 2 · Light spell (15 ft), torch (30 ft) and daylight",
            "A Light spell on one fighter (radius 15 ft, NOT 30), a torch on another, and foes at exactly 15.0 ft and "
            "15.0078 ft from the spell and 20 ft from the torch. Switch to daylight and back.",
            (3, 4, 8, 9),
            party=(_party(30, 30), _party(70, 30), _party(39, 47), _party(30, 15 + 30 + 5.0078125), _party(70, 55)),
            foes=((39, 42), (30, 15 + 30.0078125), (70, 50)),
            sources=(_seed("LIGHT_SPELL_CLERIC", "s1", "Light spell", anchor="exp-0"),
                     _seed("TORCH", "t1", "Torch", holder="exp-1"))),
        LabScenario(
            "lighting-lab-time-fuel-and-sources", "Lab 3 · Burn time, fuel and overlapping lights",
            "A torch with 25 s left, a full lantern, a burning torch lying on the ground, an empty lantern with a flask of "
            "oil beside its carrier, and foes in one light, the other, or both. A round burns 10 s; an exploration turn "
            "burns 600 s. Movement-capable (30 ft a round): the lantern's carrier is 18 ft from one foe, so a round carries "
            "the lit lantern across the floor.",
            (2, 4, 9),
            party=(_party(30, 30), _party(60, 30), _party(45, 40), _party(45, 20)),
            foes=((30, 35), (70, 45), (45, 25)),
            sources=(_seed("TORCH", "short", "Short torch", holder="exp-0", remaining=25),
                     _seed("LANTERN", "lantern", "Lantern", holder="exp-1"),
                     _seed("TORCH", "ground-torch", "Burning torch on the ground", position=(10.0, 60.0, 0.0)),
                     _seed("LANTERN", "empty", "Empty lantern", position=(45.0, 43.0, 0.0), spent=True)),
            fuel=(("exp-2", 1),), mobile=True),
        LabScenario(
            "lighting-lab-infravision", "Lab 4 · Infravision, range and light suppression",
            "A dwarf, two humans and an elf in the dark with an unlit torch. Warm foes stand beside the dwarf and a human, "
            "and two more at exactly 60.0 ft and 60.0078 ft from the dwarf. Lighting the torch puts the dwarf in light, "
            "which switches its infravision off; putting it out restores it.",
            (7, 6, 8, 9),
            party=(_party(75, 40, "DWARF"), _party(75, 25), _party(65, 32), _party(85, 15, "ELF")),
            foes=((80, 40), (80, 25), (15, 40), (75 - 36.0046875, 40 + 48.00625)),
            sources=(_seed("TORCH", "t1", "Torch", holder="exp-2", lit=False),)),
        LabScenario(
            "lighting-lab-s25-lantern-and-movement", "Lab 5 · S25 shape: three fighters, six goblins, one lantern",
            "The S25 line-up in the dark, with the party's names and weapons: Alho (flail, one free hand) carries a lit "
            "lantern with 2 hours of oil and one spare flask; Evro and Sho-Rembo hold a shield each, so neither can take "
            "it. Goblins 1 and 2 stand inside the lantern's 30 ft; Goblins 3 to 6 stand outside it and cannot be seen or "
            "attacked. Movement-capable (30 ft a round): carry the light forward and more goblins come into view. Use "
            "this one for natural-language UAT. In combat: \"Alho drops the lantern\" is free and the dropped lantern "
            "lights the same ground; \"Alho puts out the lantern\" uses his action and the goblins leave the party's view; "
            "a second light action the same round is refused; \"Evro picks up the lantern\" is refused; \"Alho attacks "
            "Goblin 4\" is refused while Goblin 4 stands in the dark. To watch the oil spent, choose Exploration before "
            "the first round: \"Alho fills the lantern\" is refused while it burns; once he has put it out it is accepted, "
            "the Oil flasks column goes from 1 to 0 and the lantern shows 4:00:00. The flail takes one hand here because "
            "the flail rule gives no hands requirement (a reviewed house assumption).",
            (1, 2, 5, 6, 8, 9),
            party=(_party(4, 0, "HUMAN", FLAIL), _party(-2, 14, "HUMAN", SWORD, SHIELD),
                   _party(4, 28, "HALFLING", HANDAXE, SHIELD)),
            foes=((29, 0), (27, 14), (29, 28), (40, 7), (44, 20), (40, 35)),
            sources=(_seed("LANTERN", "alho-lantern", "Lantern", holder="alho", remaining=7200),),
            fuel=(("alho", 1),), mobile=True,
            party_ids=("alho", "evro", "sho-rembo"), party_names=("Alho", "Evro", "Sho-Rembo"),
            foe_ids=tuple(f"goblin-{n}" for n in range(1, 7)), foe_names=tuple(f"Goblin {n}" for n in range(1, 7)),
            human=(0, 2), class_refs=("human.fighter.1", "human.fighter.1", "halfling.1"), clock_seconds=12600,
            overlays=(FLAIL_RULE,), weapon_hands=(("flail", 1),)),
    )


# Plain wording for the referee table. The code stays beside it: the codes are the evidence, the words are a guide.
REASON_TEXT = {
    "VISIBLE_LIT": "Target is inside a lit area and the line of sight is clear",
    "VISIBLE_DAYLIGHT": "Daylight: target seen with a clear line of sight",
    "VISIBLE_INFRAVISION": "Not lit, but seen by infravision (warm target, in range, observer not in light)",
    "NO_LINE_OF_SIGHT": "Line of sight blocked by a creature in the way",
    "LOS_UNKNOWN": "Line of sight not established: fails closed (not visible)",
    "POSITION_UNKNOWN": "A position is not established: fails closed (not visible)",
    "OBSERVER_UNABLE": "Observer cannot act (down or removed)",
    "DARK": "Target is in the dark",
    "NO_INFRAVISION": "Target is in the dark and the observer has no infravision",
    "INFRAVISION_OUT_OF_RANGE": "Target is in the dark and beyond the observer's infravision range",
    "INFRAVISION_BLOCKED_BY_LIGHT": "Target is in the dark, but the observer stands in light so infravision does not work",
    "TARGET_COLD": "Target is not warm enough for infravision",
    "TARGET_HEAT_UNKNOWN": "Target's heat is not established: no automatic reveal",
    "LIGHT_STATE_UNKNOWN": "Light state not established: fails closed (not visible)",
}

LAB_SCENARIOS = _scenarios()
_BY_ID = {s.fixture_id: s for s in LAB_SCENARIOS}


def is_lab_fixture_id(fixture_id: object) -> bool:
    return isinstance(fixture_id, str) and fixture_id in _BY_ID


def build_lab_fixture(scenario: LabScenario, reference: LightingReference) -> BattleFixture:
    """One test battle from its description. The spell lab (DES-001.4.2) builds its scenes here too; the panel names both."""
    _BY_ID[scenario.fixture_id] = scenario
    profile = RuleProfile(stationary_fixture=not scenario.mobile, fixture_loadout_confirmed=True,
                          house_rule_overlays=scenario.overlays)
    abilities = tuple(AbilityValue(k, 12) for k in ("STR", "INT", "WIS", "CON", "DEX", "CHA"))
    party, vision = [], {}
    for i, (x, y, kind, *items) in enumerate(scenario.party):
        ident = scenario.party_ids[i] if scenario.party_ids else f"exp-{i}"
        name = scenario.party_names[i] if scenario.party_names else f"Explorer {i}"
        wielded = next(item.item_ref for item in items if item is not SHIELD)
        party.append(Combatant(ident, name, PARTY_SIDE, Origin.CHARACTER, f"character.reference.{i}",
                               Controller.HUMAN if i in scenario.human else Controller.AGENT, 8, 8,
                               class_level_ref=scenario.class_refs[i] if scenario.class_refs else "human.fighter.1",
                               armor_class_source=4, ability_scores=abilities, equipped_items=tuple(items),
                               wielded_weapon_ref=wielded))
        vision[ident] = kind
    group, creature = "independent-group", "synthetic.reference.beast"
    foes = []
    for i, _ in enumerate(scenario.foes):
        ident = scenario.foe_ids[i] if scenario.foe_ids else f"wild-{i}"
        name = scenario.foe_names[i] if scenario.foe_names else f"Creature {i}"
        foes.append(Combatant(ident, name, FOE_SIDE, Origin.CREATURE, creature, Controller.AGENT, 6, 6,
                              group_id=group, armor_class_source=6, monster_hd_ref="owner.HD1",
                              save_profile_ref="owner.SaveF1", equipped_items=(HANDAXE,), publicly_visible=True))
        vision[ident] = "GOBLIN"
    members = (*party, *foes)
    spots = [(p[0], p[1]) for p in scenario.party] + list(scenario.foes)
    area = AreaRef("generic-room", ("open",))
    nodes = tuple(SpatialNode(a.encounter_actor_id, "actor", area.area_id, "local", float(x), float(y), 0)
                  for a, (x, y) in zip(members, spots))
    shapes = tuple(ActorFootprint(a.encounter_actor_id, "test.occupancy", 5, 5, 0, 6, False) for a in members)
    low, high = scenario.bounds
    computed = ComputedScene((*low, -1), (*high, 10), True, profile.profile_id, "lighting.lab.scene",
                             actors=shapes, contact_melee=True, open_space_no_cover=True)
    ground = BattlegroundDefinition(area, tuple(ActorPlacement(a.encounter_actor_id, PositionRef("open")) for a in members),
                                    spatial_snapshot=SpatialSnapshot(1, nodes, (), PROVENANCE), computed_scene=computed)
    definition = EncounterDefinition(
        "generic-combat", EncounterParty("expedition-fixture", CombatSide(PARTY_SIDE, "PARTY", tuple(party))),
        (OpposingForce("wild-fixture", CombatSide(FOE_SIDE, "OPPONENTS", tuple(foes), default_controller=Controller.AGENT),
                       (MonsterGroup(group, tuple(a.encounter_actor_id for a in foes), creature),)),),
        ground, profile.profile_id)
    dice = DiceKit({s.side_id: Die(s.side_id + "-initiative", 6, "white") for s in definition.sides},
                   {a.encounter_actor_id: Die(a.encounter_actor_id + "-attack", 20, "gold") for a in members},
                   {a.encounter_actor_id: Die(a.encounter_actor_id + "-damage", 8 if a.origin is Origin.CHARACTER else 6, "red")
                    for a in members})
    facts = tuple(ActorLightFacts(a.encounter_actor_id, vision[a.encounter_actor_id], 2) for a in members)
    scene = LightingScene(scenario.fixture_id, scenario.ambient, scenario.sources, scenario.fuel, facts, "UAT_FIXTURE",
                          weapon_hands_assumed=scenario.weapon_hands)

    def allowance(definition):
        return lambda r: tuple(MovementAllowance(a.encounter_actor_id, r, MOBILE_FEET_PER_ROUND, "lab.allowance",
                                                 profile.profile_id) for a in definition.members)

    return BattleFixture(scenario.fixture_id, definition, dice, profile, lighting=LightingSetup(scene, reference),
                         movement_allowances=allowance if scenario.mobile else None, display_label=scenario.label,
                         **({"initial_game_seconds": scenario.clock_seconds} if scenario.clock_seconds else {}))


def lighting_lab_fixtures(reference: LightingReference | None = None) -> tuple[BattleFixture, ...]:
    """Selectable UAT fixtures. The reference defaults to the reviewed migration seed (origin TEST_ONLY)."""
    reference = reference or migration_seed_reference()
    return tuple(build_lab_fixture(s, reference) for s in LAB_SCENARIOS)


# ── The referee controls ─────────────────────────────────────────────────────

def _mentions(payload: object, ident: str, name: str) -> bool:
    text = json.dumps(payload, default=str)
    return bool(re.search(rf"(?<![\w-]){re.escape(ident)}(?![\w-])", text) or re.search(rf"\b{re.escape(name)}\b", text))


def _clock_text(seconds: object) -> str:
    """h:mm:ss for display only; the authoritative number is always sent beside it."""
    if type(seconds) is not int and not isinstance(seconds, float):
        return "unknown"
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}"


class LabError(ValueError):
    """The lab was asked to drive an encounter that does not model lighting."""


class LightingLab:
    """Whitelisted referee view and controls over ONE lit encounter's engine. Holds no state of its own.

    `exploration` is the trusted host that can pass exploration time for this encounter's Bookkeeper (the session
    builds it); without one, time controls are simply unavailable.
    """

    def __init__(self, engine: object, exploration: object | None = None) -> None:
        if getattr(engine, "bookkeeper", None) is None or not getattr(engine, "lighting_enabled", False):
            raise LabError("The lighting lab drives encounters that model lighting")
        self.engine = engine
        self.exploration = exploration
        self._kinds = frozenset(k.value for k in CommandKind)

    # ---- the read-only referee state -------------------------------------------------------------------------
    def state(self) -> dict:
        engine = self.engine
        auth = engine.lighting_state(scope="authority")
        scenario = _BY_ID.get(auth["scene_ref"])
        members = engine.definition.members
        names = {m.encounter_actor_id: m.display_name for m in members}
        party_side = engine.definition.party.side.side_id
        positions = {n.entity_id: [n.x_ft, n.y_ft] for n in engine.spatial_provider.snapshot().nodes}
        clock = engine.clock_runtime.player_clock()
        contexts = {m.encounter_actor_id: engine.lighting_actor_context(m.encounter_actor_id) for m in members}
        facts = {a["actor_id"]: a for a in auth["actors"]}
        combatants = []
        for m in members:
            ident = m.encounter_actor_id
            ctx, fact = contexts[ident], facts[ident]
            combatants.append({
                "actor_id": ident, "name": m.display_name, "side": "party" if m.side_id == party_side else "foes",
                "position_ft": positions.get(ident), "vision_profile": ctx["own_vision"]["profile"],
                "infravision_ft": ctx["own_vision"]["infravision_ft"],
                "standing_in_light": ctx["own_vision"]["standing_in_light"],
                "infravision_usable_now": ctx["own_vision"]["infravision_usable_now"],
                "hands": ctx["hands"], "carried": [c["source_id"] for c in ctx["carried_lights"]],
                "light_action_used": ctx["light_action_used_this_round"],
                "legal_now": [dict(row) for row in ctx["legal_light_actions"]],
                "visible_to_party": m.side_id == party_side or engine.player_can_see(ident),
                "equipment": [i.label for i in m.equipped_items], "vision_basis": fact["vision_profile"]})
        sources = []
        for row in auth["sources"]:
            where = row["bearer_id"] and f"carried by {names.get(row['bearer_id'], row['bearer_id'])}" or "on the ground"
            sources.append({"source_id": row["source_id"], "label": row["label"], "emission": row["emission"],
                            "radius_ft": row["radius_ft"], "state": row["state"], "where": where,
                            "point_ft": row["point_ft"][:2] if row["point_ft"] else None,
                            "remaining_seconds": row["remaining_seconds"],
                            "remaining_text": _clock_text(row["remaining_seconds"]),
                            "remaining_turns": (None if row["remaining_seconds"] is None
                                                else round(row["remaining_seconds"] / 600, 2)),
                            "known_to_party": party_side in row["known_to_sides"]})
        sight = [{"observer_id": r["observer_id"], "target_id": r["target_id"], "visible": r["visible"],
                  "basis": r["basis"], "reason": r["reason"], "explanation": REASON_TEXT.get(r["reason"], r["reason"]),
                  "light_source_ids": r["light_source_ids"]}
                 for r in auth["sight"]]
        bookkeeper = engine.bookkeeper
        turn = (self.exploration.pass_turn(preview=True) if self.exploration is not None else None)
        rules = MODE_RULES[bookkeeper.mode]
        mode_choosable = (engine.outcome is None and engine.round_index == 1 and clock["completed_combat_rounds"] == 0
                          and engine.awaiting_round_declaration())
        return {
            "contract": "DES-018.2.3-lighting-lab-v1",
            "scenario": None if scenario is None else {"fixture_id": scenario.fixture_id, "title": scenario.title,
                                                       "purpose": scenario.purpose, "uat_items": list(scenario.uat_items)},
            "encounter": {"round_index": engine.round_index, "state_version": engine.version,
                          "awaiting_declaration": bool(engine.awaiting_round_declaration()),
                          "completed_rounds": clock["completed_combat_rounds"], "outcome": engine.outcome},
            "clock": {"seconds": auth["clock_seconds"], "text": _clock_text(auth["clock_seconds"]),
                      "round_seconds": 10, "exploration_turn_seconds": 600, "ledger_version": auth["ledger_version"]},
            "reference": {"identity": auth["reference_identity"], "origin": auth["reference_origin"],
                          "reach_ft": auth["reach_ft"],
                          "note": ("Light, vision and hand figures come from the reviewed migration seed (TEST_ONLY), "
                                   "not from a live database read." if auth["reference_origin"] != ORIGIN_SQL else
                                   "Light, vision and hand figures were read from the SQL reference tables.")},
            "mode": {"current": bookkeeper.mode.value, "modes": [m.value for m in GameMode],
                     "choosable": mode_choosable, "summary": rules.summary, "time_cost_seconds": rules.time_cost_seconds,
                     "basis": rules.basis,
                     "note": ("Choose how light handling is ruled before the first round; the first round is always combat."
                              if mode_choosable else
                              "The mode is combat while rounds run, and exploration again once the fight is over.")},
            "fuel_flasks": {k: v for k, v in auth["fuel_flasks"].items() if v},
            "actions_used_this_round": dict(auth["actions_used"]),
            "environment": {"ambient": auth["ambient"], "ambients": sorted(AMBIENTS),
                            "facts": dict(engine.lighting_environment_facts())},
            "controls": {"commands": sorted(self._kinds),
                         "exploration_turn_enabled": bool(turn is not None and turn.accepted),
                         "exploration_turn_note": ("Advances the GameClock by one 10-minute exploration turn."
                                                   if turn is not None and turn.accepted else
                                                   "Exploration time is not available here." if turn is None else turn.message)},
            "sources": sources, "combatants": combatants, "sight": sight, "audit": self._audit(names, party_side),
            "deferred": ["Free-text in-combat light actions (prompt registry release)",
                         "Inventory persistence, tinderbox and flask carrying beyond the fixture",
                         "Wall, door and furniture occlusion (planar open space only)"],
        }

    def _audit(self, names: Mapping[str, str], party_side: str) -> dict:
        """Search every player-facing engine surface for any foe the party cannot see. Data, not styling."""
        engine = self.engine
        hidden = [m for m in engine.definition.members
                  if m.side_id != party_side and not engine.player_can_see(m.encounter_actor_id)]
        surfaces = {"player_view": engine.player_view(), "player_query_actors": engine.player_query_actors(),
                    "geoviewer_scene": engine.geoviewer_scene(), "public_transcript": list(engine.public_transcript())}
        leaks = [{"surface": name, "actor_id": m.encounter_actor_id} for m in hidden for name, payload in surfaces.items()
                 if _mentions(payload, m.encounter_actor_id, names[m.encounter_actor_id])]
        return {"hidden_foes": [m.encounter_actor_id for m in hidden], "surfaces": sorted(surfaces),
                "leaks": leaks, "clean": not leaks}

    # ---- the whitelisted controls ----------------------------------------------------------------------------
    def execute(self, op: object, *, preview: bool = False) -> dict:
        """Run (or dry-run) one control. Refusals are results with the engine's own code and words."""
        if not isinstance(op, Mapping) or not isinstance(op.get("op"), str):
            return self._result(False, "INVALID_CONTROL", "Unknown control")
        kind = op["op"]
        if kind == "LIGHT":
            return self._light(op, preview)
        if kind == "AMBIENT":
            return self._ambient(op, preview)
        if kind == "MODE":
            return self._mode(op, preview)
        if kind == "EXPLORATION_TURN":
            return self._exploration_turn(preview)
        return self._result(False, "INVALID_CONTROL", "Unknown control")

    def _fighting(self) -> bool:
        """True while the combat engine is the one taking light commands (before it ends)."""
        return self.engine.outcome is None

    def _ambient(self, op: Mapping, preview: bool) -> dict:
        ambient = op.get("ambient")
        if ambient not in AMBIENTS:
            return self._result(False, "INVALID_CONTROL", "Unknown ambient light")
        if preview:
            return self._result(True, "OK", f"Ambient light would become {ambient}", preview=True)
        try:
            if self._fighting():
                changed = self.engine.set_ambient_light(ambient)
            else:
                changed = self.engine.bookkeeper.set_ambient(ambient)       # the fight is over: exploration rules
        except ValueError as exc:                                           # CombatError / BookkeeperError
            return self._result(False, "AMBIENT_REFUSED", str(exc)[:160])
        return self._result(True, "OK" if changed else "UNCHANGED",
                            f"Ambient light is {ambient}" + ("" if changed else " (already)"))

    def _mode(self, op: Mapping, preview: bool) -> dict:
        mode = op.get("mode")
        if mode not in {m.value for m in GameMode}:
            return self._result(False, "INVALID_CONTROL", "Unknown game mode")
        if preview:
            return self._result(True, "OK", f"The mode would become {mode}", preview=True)
        try:
            self.engine.set_lighting_mode(mode)
        except ValueError as exc:                                           # CombatError
            return self._result(False, "MODE_REFUSED", str(exc)[:160])
        return self._result(True, "OK", f"Light handling is now ruled as {mode.lower()}")

    def _light(self, op: Mapping, preview: bool) -> dict:
        try:
            command = LightCommand(CommandKind(op.get("kind")), f"lab-{uuid4().hex}", op.get("actor_id"),
                                   op.get("source_id"), op.get("to_actor_id"))
        except ValueError as exc:
            return self._result(False, "INVALID_CONTROL", str(exc)[:160])
        if self._fighting():
            result = (self.engine.preview_light_command if preview else self.engine.light_command)(command)
        else:
            # The fight is over: the same Bookkeeper keeps ruling light handling, now as exploration.
            bookkeeper = self.engine.bookkeeper
            result = (bookkeeper.preview_light if preview else bookkeeper.light)(command, LightFacts())
        return self._result(result.accepted, result.code, result.message, consumed_action=result.consumed_action,
                            preview=preview)

    def _exploration_turn(self, preview: bool) -> dict:
        if self.exploration is None:
            return self._result(False, "NO_TIME_HOST", "Exploration time is not available for this encounter")
        # The trusted stand-in for the Expedition orchestrator mints the verified event; the GameClock (not the lab)
        # decides whether the turn may pass, and the Bookkeeper's mode decides whether time may pass at all.
        receipt = self.exploration.pass_turn(preview=preview)
        if receipt.accepted and not preview and self._fighting():
            self.engine.sync_lighting()                                      # the engine narrates what burnt out
        return self._result(receipt.accepted, receipt.code, receipt.message, preview=preview)

    def _result(self, accepted: bool, code: str, message: str, *, consumed_action: bool = False, preview: bool = False) -> dict:
        return {"accepted": accepted, "code": code, "message": message, "consumed_action": consumed_action,
                "preview": preview}

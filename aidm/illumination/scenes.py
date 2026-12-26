"""AIDM-DES-018.2.3 — reviewed lighting for the playable battles: who carries which light and how each combatant sees.

Purpose: "Wire lighting into all the battles" as ONE table of reviewed choices instead of code per battle. Every battle
         that has Geometry (positions) gets a reviewed starting light state built from its own roster, equipment and
         reviewed environment facts. Nothing here decides a rule: SQL owns the light and vision definitions, the
         Bookkeeper owns every source once the combat opens, Geometry decides who sees what.
Usage:   plan = plan_lighting(fixture, reference)                  # one battle: the scene (or None) and the reasons
         attached = attach_lighting(fixtures, reference)           # many: fixtures with lighting attached
         fixtures, report = attach_reviewed_lighting(reader, fixtures)   # trusted startup: reads the SQL reference
                                                                         # (read-only) and fails closed
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 integration: initial reviewed scenes.

Reviewed choices (each is a HOUSE_ASSUMPTION until the owner or BON replaces it with a sourced value):
  * The battle is underground: ambient darkness, unless its own reviewed environment facts say FULL_DAYLIGHT (then
    ambient daylight and nobody needs a light). The modifier layer keeps reading those reviewed facts unchanged.
  * The party carries ONE lit lantern. The bearer is the first party member, in roster order, who has a free hand
    beside the wielded weapon and any shield (the hands rule the engine itself applies). With the reviewed loadouts that
    is Alho: a one-handed flail and no shield. Evro and Sho-Rembo carry shields, so they cannot hold a light.
  * The lantern was lit at the dungeon entrance and has 7200 s (12 turns) of oil left, and its bearer has ONE spare
    flask: enough to try a refuel in words and see exactly one flask spent, without a free refill.
  * A foe kind WITHOUT infravision (the bandits) carries one lit torch in its first free hand. Foes that see in the
    dark carry no light. The torch is not known to the party until it sees its bearer.
  * Vision comes from the party's class-level reference (human, halfling, dwarf or elf) and from the foe's source
    species. A class or species with no reviewed vision profile makes the whole battle fall back to its exact unlit
    behaviour, and the reason is recorded: nothing is guessed.
  * Every combatant has two hands.
  * A flail takes one hand for the hands rule: the owner-approved flail rule has no hands requirement, so without this
    reviewed assumption nobody could carry a light beside it. Every other weapon uses its reviewed value.

A battle with no computed geometry (the stationary selectors and the canonical 3 v 3) has no positions, so distance
based light and sight cannot be modelled: it keeps playing exactly as before and says so.
"""
from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace

from .geometry import AMBIENT_DARKNESS, AMBIENT_DAYLIGHT
from .ledger import LightSeed, LightState
from .reference import LightingReference, read_lighting_reference
from .runtime import ActorLightFacts, LightingScene, LightingSetup

__all__ = ["LightingPlan", "Attachment", "plan_lighting", "attach_lighting", "attach_reviewed_lighting",
           "SPECIES_VISION", "RACE_VISION", "PARTY_LANTERN_SECONDS", "PARTY_FLASKS", "REVIEWED_WEAPON_HANDS"]

HANDS = 2                                        # every combatant has two hands (HOUSE_ASSUMPTION)
# HOUSE_ASSUMPTION for the hands rule only: the owner-approved flail rule (HR-002) gives damage and allowance and no hands
# requirement, so the rules reference cannot say how many hands a flail takes. Lighting treats it as a one-handed weapon,
# as the 5e table that rule borrows its damage from does. An established value always wins; remove this row to undo it.
REVIEWED_WEAPON_HANDS = (("flail", 1),)
PARTY_LANTERN_SECONDS = 7200                     # 12 of the lantern's 24 turns of oil are left (HOUSE_ASSUMPTION)
PARTY_FLASKS = 1                                 # one spare flask of oil with the bearer (HOUSE_ASSUMPTION)
RACE_VISION = {"Human": "HUMAN", "Halfling": "HALFLING", "Dwarf": "DWARF", "Elf": "ELF"}
SPECIES_VISION = {"GOBLIN": "GOBLIN", "GNOLL": "NONHUMAN_MONSTER", "HOBGOBLIN": "NONHUMAN_MONSTER",
                  "ORC": "NONHUMAN_MONSTER", "BANDIT": "HUMAN"}


@dataclass(frozen=True, slots=True)
class LightingPlan:
    """What reviewed lighting one battle gets: the scene (None = the battle stays unlit) and the plain reasons."""
    fixture_id: str
    scene: LightingScene | None
    notes: tuple[str, ...]

    @property
    def attached(self) -> bool:
        return self.scene is not None


@dataclass(frozen=True, slots=True)
class Attachment:
    fixtures: tuple
    plans: tuple[LightingPlan, ...]

    @property
    def lines(self) -> tuple[str, ...]:
        out = []
        for plan in self.plans:
            head = "LIGHTING " + plan.fixture_id + (" attached" if plan.attached else " not attached")
            out.append(head + ": " + "; ".join(plan.notes))
        return tuple(out)


def _skip(fixture_id: str, why: str) -> LightingPlan:
    return LightingPlan(fixture_id, None, (why,))


def _species(actor) -> str | None:
    parts = (actor.source_ref or "").split(":")
    return parts[2].upper() if len(parts) == 4 and parts[0] == "Rules.Monster" and parts[2] else None


def _party_vision(actor) -> str | None:
    from aidm.combat.rules_reference import UnsupportedRule, class_level_parts
    try:
        race, _, _ = class_level_parts(actor.class_level_ref)
    except UnsupportedRule:
        return None
    return RACE_VISION.get(race)


def _provider(fixture):
    from aidm.combat.rules_reference import PrototypeReferenceProvider
    if fixture.rules_snapshot is not None:
        return fixture.rules_snapshot
    return PrototypeReferenceProvider(fixture.hit_chart) if fixture.hit_chart is not None else PrototypeReferenceProvider()


def _free_hand(fixture, provider, actor) -> bool:
    """True when the hands rule leaves this combatant a hand for a light: the engine's own arithmetic, nothing new."""
    from aidm.combat.engine import equipment_hands
    used = equipment_hands(provider, fixture.profile, actor, actor.selected_weapon_ref, dict(REVIEWED_WEAPON_HANDS))
    return used is not None and used + 1 <= HANDS


def _assumed_hands_used(fixture, provider, actor) -> str | None:
    """The weapon whose hands came from the reviewed assumption rather than the rules reference, else None."""
    from aidm.combat.engine import equipment_hands
    ref = actor.selected_weapon_ref
    if ref is None or equipment_hands(provider, fixture.profile, actor, ref) is not None:
        return None
    return ref if equipment_hands(provider, fixture.profile, actor, ref, dict(REVIEWED_WEAPON_HANDS)) is not None else None


def plan_lighting(fixture, reference: LightingReference) -> LightingPlan:
    """The reviewed lighting for one battle, proven admissible by the Bookkeeper itself, or the reason it gets none."""
    fid = fixture.fixture_id
    if getattr(fixture, "lighting", None) is not None:
        return _skip(fid, "already has a reviewed lighting scene")
    definition = fixture.definition
    ground = definition.battleground
    if ground.computed_scene is None or ground.spatial_snapshot is None:
        return _skip(fid, "no computed geometry, so distance-based light and sight cannot be modelled; "
                          "it plays exactly as before")
    members = definition.members
    party_side = definition.party.side.side_id
    party = list(definition.party.members)
    facts, vision = [], {}
    for actor in members:
        if actor.side_id == party_side:
            code, source = _party_vision(actor), "class-level reference"
        else:
            species = _species(actor)
            code, source = SPECIES_VISION.get(species) if species else None, f"species {species or 'unknown'}"
        try:
            if code is None:
                raise ValueError
            reference.vision(code)
        except ValueError:
            return _skip(fid, f"no reviewed vision profile for {actor.encounter_actor_id} ({source}); left unlit")
        vision[actor.encounter_actor_id] = code
        facts.append(ActorLightFacts(actor.encounter_actor_id, code, HANDS))
    reviewed = dict(fixture.melee_plan.facts) if fixture.melee_plan is not None else {}
    daylight = reviewed.get("FULL_DAYLIGHT") is True
    notes = [f"ambient {'DAYLIGHT (reviewed fact FULL_DAYLIGHT)' if daylight else 'DARKNESS (underground, house assumption)'}"]
    sources, fuel = [], []
    provider = _provider(fixture)
    if not daylight:
        bearer = next((a for a in party if _free_hand(fixture, provider, a)), None)
        if bearer is None:
            return _skip(fid, "no party member has a free hand for a light beside weapon and shield; left unlit")
        try:
            lantern = reference.light("LANTERN")
        except ValueError:
            return _skip(fid, "the lighting reference has no lantern; left unlit")
        sources.append(LightSeed(f"{bearer.encounter_actor_id}-lantern", lantern.profile_code, "Lantern", LightState.LIT,
                                 PARTY_LANTERN_SECONDS, holder_id=bearer.encounter_actor_id,
                                 known_to_sides=frozenset({party_side})))
        fuel.append((bearer.encounter_actor_id, PARTY_FLASKS))
        notes.append(f"{bearer.display_name} carries a lit lantern ({PARTY_LANTERN_SECONDS} s of oil left, "
                     f"{PARTY_FLASKS} spare flask)")
        assumed = _assumed_hands_used(fixture, provider, bearer)
        if assumed is not None:
            notes.append(f"HOUSE_ASSUMPTION: the {assumed} takes one hand (the rules reference gives it no hands requirement)")
        dark_sighted = [a for a in members if a.side_id != party_side
                        and reference.vision(vision[a.encounter_actor_id]).infravision_ft == 0]
        torch_bearer = next((a for a in dark_sighted if _free_hand(fixture, provider, a)), None)
        if torch_bearer is not None:
            sources.append(LightSeed(f"{torch_bearer.encounter_actor_id}-torch", "TORCH", "Torch", LightState.LIT, None,
                                     holder_id=torch_bearer.encounter_actor_id))
            notes.append(f"{torch_bearer.display_name} carries a lit torch (its kind cannot see in the dark)")
        elif dark_sighted:
            notes.append("no foe that needs light has a free hand for a torch: they fight in the party's light")
        else:
            notes.append("no foe carries a light: every foe here sees in the dark")
    kinds = sorted({vision[a.encounter_actor_id] for a in members if a.side_id != party_side})
    notes.append("vision: party " + ", ".join(f"{a.display_name} {vision[a.encounter_actor_id]}" for a in party)
                 + "; foes " + ", ".join(kinds))
    scene = LightingScene(f"{fid}:lighting:v1", AMBIENT_DAYLIGHT if daylight else AMBIENT_DARKNESS, tuple(sources),
                          tuple(fuel), tuple(facts), "REVIEWED_FIXTURE", weapon_hands_assumed=REVIEWED_WEAPON_HANDS)
    problem = _refused_by_bookkeeper(fixture, scene, reference, provider)
    if problem is not None:
        return _skip(fid, f"the Bookkeeper refused the scene ({problem}); left unlit")
    return LightingPlan(fid, scene, tuple(notes))


def _refused_by_bookkeeper(fixture, scene, reference, provider) -> str | None:
    """Admit the scene to a throwaway Bookkeeper exactly as the engine will; the reason it refuses, or None."""
    from aidm.bookkeeper.service import Bookkeeper
    from aidm.combat.engine import equipment_hands
    from aidm.timekeeping.clock import ClockEventAuthority, GameClock, MENTZER_BASIC_1983
    definition = fixture.definition
    sides = {a.encounter_actor_id: a.side_id for a in definition.members}
    nodes = definition.battleground.spatial_snapshot.nodes
    try:
        clock = GameClock.create_clock("lighting-scene-check", MENTZER_BASIC_1983, ClockEventAuthority(),
                                       initial_game_seconds=fixture.initial_game_seconds)
        bookkeeper = Bookkeeper.open(LightingSetup(scene, reference), clock=clock, actor_sides=sides,
                                     party_side=definition.party.side.side_id)
        bookkeeper.begin_combat(
            "lighting-scene-check", sides=sides, scene=scene,
            equipment_hands={a.encounter_actor_id: equipment_hands(provider, fixture.profile, a, a.selected_weapon_ref,
                                                                   dict(scene.weapon_hands_assumed))
                             for a in definition.members},
            positions={n.entity_id: (n.x_ft, n.y_ft, n.z_ft) for n in nodes if n.kind != "area_origin"})
    except ValueError as exc:
        return str(exc)
    return None


def attach_lighting(fixtures: Iterable, reference: LightingReference) -> Attachment:
    """Each battle that can carry reviewed lighting gets it; every other battle is returned untouched."""
    out, plans = [], []
    for fixture in fixtures:
        plan, lit = plan_lighting(fixture, reference), fixture
        if plan.attached:
            try:
                lit = replace(fixture, lighting=LightingSetup(plan.scene, reference))   # re-runs the fixture's own checks
            except ValueError as exc:                                                    # NotPlayable is a ValueError
                plan = _skip(fixture.fixture_id, f"the battle refused the scene ({exc}); left unlit")
        plans.append(plan)
        out.append(lit)
    return Attachment(tuple(out), tuple(plans))


def attach_reviewed_lighting(reader: Callable, fixtures: Iterable) -> tuple[tuple, tuple[str, ...]]:
    """Trusted startup step: read the SQL lighting reference (read-only) and attach reviewed lighting to the battles.

    Fails closed and never raises: when the reference is not active in the database (the reviewed migration has not
    been applied and approved) or any row is malformed, every battle is returned unchanged and one line says why.
    Returns (fixtures, console lines).
    """
    fixtures = tuple(fixtures)
    try:
        reference = read_lighting_reference(reader)
    except Exception as exc:       # a missing table, a pre-migration schema or a bad row: all the same answer
        return fixtures, (f"LIGHTING NOT ACTIVE: the reviewed reference could not be read ({type(exc).__name__}); "
                          "battles play without light. Apply the reviewed migration after owner approval, then restart.",)
    done = attach_lighting(fixtures, reference)
    count = sum(plan.attached for plan in done.plans)
    head = f"LIGHTING ACTIVE ({reference.identity}): reviewed light attached to {count} of {len(done.plans)} battles"
    return done.fixtures, (head, *done.lines)

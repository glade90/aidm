"""Original synthetic missile fixtures; not B1 map facts or persistent loadouts."""
from dataclasses import replace
from itertools import combinations

from aidm.battle_registry import BattleFixture, prepare_dice
from aidm.geometry import SpatialEdge, SpatialNode, SpatialSnapshot
from .fixtures import canonical_three_vs_three
from .initiative import AttackIntent, melee_intent
from .missile import CoverFact, MissileScene, declared_actor, missile_intent
from .rules_reference import FLAIL_RULE, PrototypeReferenceProvider, RuleProfile
from .state import AbilityValue, ActorPlacement, Combatant, Controller, EquipmentRef, Origin

PROFILE = RuleProfile(house_rule_overlays=(FLAIL_RULE,), fixture_loadout_confirmed=True,
                      missile_enabled=True, profile_id="prototype.mentzer-basic-1983.missile.v1")


def missile_test_battle(*, extended=False):
    """New loadout; the accepted canonical fixture remains unchanged."""
    base = canonical_three_vs_three().encounter
    players = list(base.party.members)
    sho = players[2]
    players[2] = replace(sho, equipped_items=(
        EquipmentRef("shortbow", "Shortbow", "synthetic.missile.loadout"),
        *(i for i in sho.equipped_items if i.item_ref not in ("ordinary-shield", "plus-one-shield"))),
        wielded_weapon_ref="shortbow", armor_class_source=3)
    if extended:
        players.append(Combatant("ralt", "Ralt", base.party.side.side_id, Origin.CHARACTER,
            "synthetic.ralt.HP4.owner;other-facts-synthetic", Controller.HUMAN, 4, 4,
            class_level_ref="human.magic-user.1", armor_class_source=9,
            ability_scores=(AbilityValue("DEX", 12), AbilityValue("STR", 12)),
            equipped_items=(EquipmentRef("dagger", "Dagger", "synthetic.ralt.loadout"),),
            wielded_weapon_ref="dagger"))
    foes = base.opposing_forces[0].side.members
    party = replace(base.party, side=replace(base.party.side, members=tuple(players)))
    placements = tuple(ActorPlacement(a.encounter_actor_id, base.battleground.initial_placements[0].position)
                       for a in (*players, *foes))
    nodes = tuple(SpatialNode(a.encounter_actor_id, "actor", base.battleground.area.area_id,
                             "synthetic-missile", 0, i * 5, 0)
                  for i, a in enumerate((*players, *foes)))
    edges = []
    cover = []
    for a, b in combinations((*players, *foes), 2):
        opposing = a.side_id != b.side_id
        distance, melee = 5, opposing
        if opposing and a.encounter_actor_id in ("sho-rembo", "ralt"):
            distance = ((10, 50, 120) if a.encounter_actor_id == "sho-rembo" else (10, 20, 30))[
                [f.encounter_actor_id for f in foes].index(b.encounter_actor_id)]
            # Authored melee flag independent of distance (for switching test).
            melee = b.encounter_actor_id == "orc-01" and a.encounter_actor_id == "sho-rembo"
        edges.append(SpatialEdge(a.encounter_actor_id, b.encounter_actor_id, distance, True, melee))
        if opposing:
            cover.extend((CoverFact(a.encounter_actor_id,b.encounter_actor_id,0),
                          CoverFact(b.encounter_actor_id,a.encounter_actor_id,0)))
    ground = replace(base.battleground, initial_placements=placements, melee_relations=(),
                     spatial_snapshot=SpatialSnapshot(1,nodes,tuple(edges),"SYNTHETIC_MISSILE_FIXTURE"))
    ident = "synthetic-missile-dagger" if extended else "synthetic-missile-shortbow"
    definition = replace(base, encounter_id=ident, party=party, battleground=ground)
    ammo = (("sho-rembo","shortbow",4),) + ((("ralt","dagger",2),) if extended else ())
    scene = MissileScene(ammo, tuple(cover))
    return BattleFixture(ident, definition, prepare_dice(definition, PROFILE), PROFILE,
                         initial_game_seconds=9000 if extended else 7200), scene


def test_intentions(definition, profile, round_index, *, switch=False):
    """Trusted deterministic adapter, never a player-language parser."""
    provider = PrototypeReferenceProvider()
    intents = []
    for actor in definition.members:
        ident = actor.encounter_actor_id
        if ident == "sho-rembo":
            if switch and round_index > 1:
                intent = melee_intent(provider, declared_actor(actor,"handaxe"), profile, "ATTACK_MELEE")
            elif round_index <= 4:
                intent = missile_intent(provider, actor, profile,"shortbow")
            else:
                intent = AttackIntent(ident,actor.side_id,"HOLD")
        elif ident == "ralt" and round_index <= 2:
            intent = missile_intent(provider,actor,profile,"dagger")
        else:
            intent = AttackIntent(ident,actor.side_id,"HOLD")
        intents.append(replace(intent, provenance="AGENT" if actor.controller is not Controller.HUMAN
                               else "INHERITED" if round_index > 1 and not switch
                               and ((ident == "sho-rembo" and round_index <= 4) or
                                    (ident == "ralt" and round_index <= 2) or
                                    ident not in ("sho-rembo", "ralt")) else "EXPLICIT"))
    return tuple(intents)


def missile_test_context(definition, fixture_id):
    """Inject into CombatSessionService for the two explicit test fixtures."""
    fixture, scene = missile_test_battle(extended=fixture_id=="synthetic-missile-dagger")
    if fixture.fixture_id != fixture_id:
        raise ValueError("Unknown missile test fixture")
    return lambda round_index: test_intentions(definition, fixture.profile, round_index), scene

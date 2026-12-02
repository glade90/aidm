"""DES-001.6.2 deterministic scheduling and injected round declaration tests."""
from dataclasses import replace

import pytest

from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat.engine import (CombatCommand, CombatEngine, CombatError,
                                SurpriseKind, SurpriseResult, canonical_dice_kit)
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.initiative import AttackIntent, melee_intent, schedule_attack_phase
from aidm.combat.rules_reference import FLAIL_RULE, PrototypeReferenceProvider, RuleProfile, UnsupportedRule
from aidm.combat.state import EquipmentRef


def attack(actor, side, *, missile=False, hands=1, inherent=None):
    return AttackIntent(actor, side, "ATTACK_MISSILE" if missile else "ATTACK_MELEE",
                        "fixture.weapon", hands, inherent)


@pytest.mark.parametrize("faces,expected", [
    ((5, 3), (("a", "b"), ("aa", "bb"))),
    ((3, 5), (("b", "a"), ("bb", "aa"))),
    ((4, 4), (("a", "b"), ("aa", "bb"))),
])
@pytest.mark.parametrize("phase", ["MELEE", "MISSILE"])
def test_lanes_original_side_roll_and_ties(faces, expected, phase):
    missile = phase == "MISSILE"
    intents = (attack("a", "A", missile=missile),
               attack("aa", "A", missile=missile, hands=2),
               attack("b", "B", missile=missile),
               attack("bb", "B", missile=missile, hands=2, inherent="verified.creature.trait"))
    lanes = schedule_attack_phase(intents, dict(zip(("A", "B"), faces)), phase)
    assert tuple(x.actor_ids for x in lanes) == expected
    assert [x.delayed for x in lanes] == [False, True]
    assert all(x.simultaneous == (faces[0] == faces[1]) for x in lanes)
    assert schedule_attack_phase(intents, {"A": 5, "B": 3},
                                 "MELEE" if missile else "MISSILE") == ()
    assert len(intents[-1].delay_sources) == 2


def test_inherent_only_and_hold_and_invalid_inputs():
    intents = (attack("a", "A", hands=2),
               attack("b", "B", inherent="verified.trait"),
               AttackIntent("hold", "A", "HOLD"))
    lanes = schedule_attack_phase(intents, {"A": 3, "B": 5}, "MELEE")
    assert [x.actor_ids for x in lanes] == [("hold",), ("b", "a")]
    with pytest.raises(UnsupportedRule):
        schedule_attack_phase(intents, {"A": 3, "B": 7}, "MELEE")
    with pytest.raises(UnsupportedRule):
        schedule_attack_phase((*intents, intents[0]), {"A": 3, "B": 5}, "MELEE")


PROFILE = RuleProfile(house_rule_overlays=(FLAIL_RULE,), fixture_loadout_confirmed=True)
PROVIDER = PrototypeReferenceProvider()


def scenario(*, shield=False):
    scene = canonical_three_vs_three().encounter
    actor = scene.party.members[0]
    items = (EquipmentRef("battleaxe", "Battle axe", "test.fixture"),)
    if shield:
        items += (EquipmentRef("ordinary-shield", "Shield", "test.fixture"),)
    actor = replace(actor, equipped_items=items, wielded_weapon_ref="battleaxe", armor_class_source=3)
    return replace(scene, party=replace(scene.party, side=replace(
        scene.party.side, members=(actor, *scene.party.members[1:]))))


def declarations(scene):
    return tuple(melee_intent(PROVIDER, a, PROFILE,
                              "ATTACK_MELEE" if a.encounter_actor_id == "alho" else "HOLD")
                 for a in scene.members)


def engine(scene, faces, intents):
    src = FixedRollSource(faces)
    e = CombatEngine(scene, surprise=SurpriseResult(
        SurpriseKind.NONE, scene.encounter_id, "ENCOUNTER_AGENT", "test.surprise",
        PROFILE.profile_id), roller=DiceRoller(src), dice=canonical_dice_kit(scene),
        profile=PROFILE, session_id="test-lanes", round_intentions=lambda _: intents)
    return e, src


def submit(e, decision, kind, target=None):
    return e.submit(CombatCommand("action." + decision.actor_id, e.session_id,
                                  decision.actor_id, decision.version, decision.token, kind, target))


@pytest.mark.parametrize("rolls,normal", [
    ((5, 3), ["evro", "sho-rembo", "orc-01", "orc-02", "orc-03"]),
    ((3, 5), ["orc-01", "orc-02", "orc-03", "evro", "sho-rembo"]),
    ((4, 4), ["evro", "sho-rembo", "orc-01", "orc-02", "orc-03"]),
])
def test_engine_delays_only_declared_two_handed_actor(rolls, normal):
    scene = scenario()
    e, src = engine(scene, (*rolls, 20, 8), declarations(scene))
    for ident in normal:
        decision = e.next_decision()
        assert decision.actor_id == ident
        submit(e, decision, "HOLD")
    decision = e.next_decision()
    assert decision.actor_id == "alho" and src.cursor == 2
    if rolls[0] == rolls[1]:
        assert any(x.kind == "SIMULTANEOUS_EXCHANGE_COMMITTED" for x in e.journal())
    with pytest.raises(CombatError, match="verified round intention"):
        submit(e, decision, "HOLD")
    assert src.cursor == 2
    submit(e, decision, "ATTACK_MELEE", "orc-01")
    assert src.cursor == 4
    lanes = [x.details for x in e.journal() if x.kind == "INITIATIVE_LANE_STARTED"]
    assert [x["delayed"] for x in lanes] == [False, True]


def test_illegal_shield_blocks_before_any_initiative_roll():
    scene = scenario(shield=True)
    actor = scene.party.members[0]
    with pytest.raises(UnsupportedRule, match="shield"):
        melee_intent(PROVIDER, actor, PROFILE, "ATTACK_MELEE")
    # Even a caller-supplied declaration cannot bypass the engine preflight.
    intents = declarations(scenario())
    e, src = engine(scene, [5, 3], intents)
    assert e.next_decision() is None and src.cursor == 0 and e.version == 0
    assert any(x.kind == "ROUND_INTENTIONS_REJECTED" for x in e.journal())

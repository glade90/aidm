"""AIDM-DES-006.3 technical acceptance E01 to E10: synthetic effects with invented names, administered from their text."""
from dataclasses import replace
import json
from pathlib import Path
import re

import pytest

from aidm.bookkeeper.effects import EffectDesk
from aidm.bookkeeper.exploration import Expedition, ExplorationStandIn
from aidm.bookkeeper.test.effect_support import POINTS, Reader, effect, events, fight
from aidm.combat.conditions import (ConditionLedgerSnapshot, ConditionStateService, ConditionStatus, EffectSubject,
                                    EncounterActorIndex, Overlap)
from aidm.combat.effect_rules import EffectError, EffectUnavailable, parse
from aidm.combat.engine import CombatError
from aidm.combat.party_plan import plan_context
from aidm.combat.rules_reference import UnsupportedRule
from aidm.combat.save_agent import CombatSaveResolver, SaveDecision, parse_save
from aidm.evaluation import active_effects as evaluation
from aidm.evaluation.active_effects import SAMPLES, VOCABULARY, criteria, rule, sample_text
from aidm.illumination.test.lighting_support import declare, play_round, settle
from aidm.movement import MoveIntent
from aidm.prompt_registry import PromptResourceError, instructions_for, proposed_instructions
from aidm.saving_throws import SaveCategory, SaveGuidance

ROUND = 10
START = 4500                 # the generic battle's authored opening time on the GameClock
MISS = 1


def state(engine):
    """Everything a refused change must leave alone."""
    return (engine.snapshot(), len(engine.journal()), engine.effects.now, engine.condition_runtime.conditions.snapshot())


# ---- E01 provenance, one authority, replay ------------------------------------------------------------------------------
def test_e01_the_model_receives_the_rule_text_and_the_effect_keeps_it():
    engine, desk, reader, dice = fight()
    change, = engine.apply_effect(effect("WARD-OF-SALT", duration_seconds=3600, source_actor_id="exp-1"), "ev-1")
    wire, packet = reader.requests[0]
    assert packet["effects"][0]["rule_text"] == criteria("WARD-OF-SALT").text
    assert wire["instructions"] == proposed_instructions("CB-10") and wire["text"]["format"]["strict"] is True
    assert {f["fact"] for f in packet["facts"]} >= {"ATTACK.MISSILE", "OTHER.ASHBORN", "OTHER.IS_EFFECT_SOURCE"}
    assert [c["id"] for c in packet["circumstances"]["combatants"]] == list(POINTS)
    held = desk.conditions.find(change.effect_id)
    assert held.criteria == criteria("WARD-OF-SALT") and held.source_actor_id == "exp-1"
    assert (held.applied_at_game_seconds, held.expiry_at_game_seconds) == (START, START + 3600)
    assert dice.cursor == 0 and desk.now == START
    applied, = events(engine, "EFFECT_APPLIED")
    assert applied.public_message.endswith(": Ward of salt takes effect")


@pytest.mark.parametrize("bad, why", [
    (dict(criteria=replace(criteria("GLOAMHUSK"), text="It does whatever the caller would like it to do.")), "approved text"),
    (dict(criteria=replace(criteria("GLOAMHUSK"), source_version="other")), "approved text"),
    (dict(subject="nobody"), "Unknown affected"), (dict(source_actor_id="nobody"), "Unknown source"),
    (dict(duration_seconds=0), "whole game seconds"), (dict(duration_seconds=True), "whole game seconds"),
    (dict(expected_version=3), "has changed"), (dict(uses=0), "INVALID"),
    (dict(light_radius_ft=15, duration_seconds=60), "does not model light"),
    (dict(subject=EffectSubject("spot", "POINT", position=(9999.0, 0.0, 0.0))), "bounds"),
])
def test_e01_an_unfounded_proposal_changes_nothing(bad, why):
    engine, _, _, dice = fight()
    before = state(engine)
    with pytest.raises(UnsupportedRule, match=why):
        engine.apply_effect(effect("GLOAMHUSK", **bad), "ev-1")
    assert state(engine) == before and dice.cursor == 0


def test_e01_a_replay_returns_the_first_result_even_after_time_passed_and_a_changed_payload_is_refused():
    engine, desk, reader, _ = fight(dice=(6, 3) * 5)
    first = engine.apply_effect(effect("TIN-SAINTS-COAT", duration_seconds=600), "ev-1")
    play_round(engine, {})
    before = state(engine)
    assert engine.apply_effect(effect("TIN-SAINTS-COAT", duration_seconds=600), "ev-1") == first
    with pytest.raises(EffectError, match="already used"):
        engine.apply_effect(effect("TIN-SAINTS-COAT", duration_seconds=601), "ev-1")
    assert state(engine) == before and len(reader.requests) == 1


def test_e01_only_the_shared_runtime_can_be_composed():
    engine, desk, reader, _ = fight()
    with pytest.raises(EffectError, match="already serves"):
        desk.attach(desk._world)
    with pytest.raises(EffectError):
        EffectDesk(object(), reader.interpreter(), sources={})
    assert engine.effects is desk


# ---- E02 independent instances and overlap --------------------------------------------------------------------------------
def test_e02_effects_stand_and_fall_alone_and_one_source_counts_once():
    engine, desk, reader, _ = fight()
    twice = dict(overlap=Overlap.INDEPENDENT, duration_seconds=100)
    engine.apply_effect((effect("WARD-OF-SALT", ident="a", **twice), effect("WARD-OF-SALT", ident="b", **twice),
                         effect("TIN-SAINTS-COAT")), "ev-1")
    assert len(reader.requests) == 1 and len(reader.requests[0][1]["effects"]) == 2      # one text is read once
    assert [a.amount for a in desk.adjustments("wild-0", "exp-0", "ATTACK_MELEE")] == [-1]
    engine.end_effect("a", "DISPELLED", "ev-2")
    assert [a.amount for a in desk.adjustments("wild-0", "exp-0", "ATTACK_MELEE")] == [-1]
    engine.end_effect("b", "DISPELLED", "ev-3")
    assert desk.adjustments("wild-0", "exp-0", "ATTACK_MELEE") == ()
    assert desk.armour_class("exp-0", "wild-0", "ATTACK_MELEE")[0] == 4
    assert [e["effect_id"] for e in desk.open_effects()] == ["fx-tin-saints-coat"]


def test_e02_overlap_is_refused_unless_chosen_and_replacement_is_one_step():
    engine, desk, _, _ = fight()
    engine.apply_effect(effect("TIN-SAINTS-COAT", ident="a", overlap=Overlap.REPLACE, duration_seconds=50), "ev-1")
    before = state(engine)
    with pytest.raises(EffectError, match="UNSUPPORTED_STACKING"):
        engine.apply_effect((effect("GLOAMHUSK"), effect("TIN-SAINTS-COAT", ident="b")), "ev-2")
    assert state(engine) == before                       # the first of the two was not applied either
    engine.apply_effect(effect("TIN-SAINTS-COAT", ident="c", overlap=Overlap.REPLACE, duration_seconds=90), "ev-3")
    assert desk.conditions.find("a").status is ConditionStatus.REMOVED
    assert [e["effect_id"] for e in desk.open_effects()] == ["c"]
    with pytest.raises(EffectError, match="independent"):
        engine.apply_effect((effect("GLOAMHUSK", ident="x"), effect("GLOAMHUSK", ident="y")), "ev-4")
    with pytest.raises(EffectError, match="already in use"):
        engine.apply_effect(effect("GLOAMHUSK", ident="c"), "ev-5")


# ---- E03 the GameClock and nothing else --------------------------------------------------------------------------------------
@pytest.mark.parametrize("lit", [False, True])
def test_e03_exact_deadline_once_in_lit_and_unlit_encounters(lit):
    engine, desk, reader, _ = fight(lit=lit, dice=(6, 3) * 5)
    engine.apply_effect((effect("TIN-SAINTS-COAT", duration_seconds=2 * ROUND),
                         effect("WARD-OF-SALT", duration_seconds=2 * ROUND + 1)), "ev-1")
    play_round(engine, {})
    for _ in range(3):
        engine.next_decision(), desk.reconcile(), engine.player_view()
    assert desk.now == START + ROUND and len(desk.open_effects()) == 2
    play_round(engine, {})                               # now == the first deadline exactly
    assert [e["effect_id"] for e in desk.open_effects()] == ["fx-ward-of-salt"]
    assert desk.conditions.find("fx-tin-saints-coat").status is ConditionStatus.EXPIRED
    play_round(engine, {})
    assert desk.open_effects() == () and len(events(engine, "CONDITION_EXPIRY_COMMITTED")) == 2
    assert len(reader.requests) == 1                     # time never asks the model anything


def test_e03_closing_a_combat_crosses_deadlines_in_one_settlement_and_reports_what_remains():
    engine, desk, _, _ = fight(dice=(6, 3, 20, 8, 20, 8, 1, 1), hp={"wild-0": 1, "wild-1": 1})
    engine.apply_effect((effect("TIN-SAINTS-COAT", duration_seconds=300), effect("WARD-OF-SALT", duration_seconds=900),
                         effect("THREE-EMBERS", subject="exp-1", uses=3, duration_seconds=5000)), "ev-1")
    play_round(engine, {"exp-0": "wild-0", "exp-1": "wild-1"})
    assert engine.next_decision() is None and engine.outcome
    assert desk.now == START + 600                               # the approved minimum combat time, one exploration turn
    assert {e["effect_id"] for e in desk.open_effects()} == {"fx-ward-of-salt", "fx-three-embers"}
    left, = events(engine, "EFFECTS_STILL_ACTIVE")
    assert left.public_message is None and {e["expires_at"] for e in left.details["effects"]} == {START + 900, START + 5000}


# ---- E04 restrictions come from the text ------------------------------------------------------------------------------------
def test_e04_no_action_at_all_and_no_sight_until_a_blow_lands():
    engine, desk, _, dice = fight(dice=(6, 3, 20, 1, 20, 4, *([10] * 20)))
    engine.apply_effect(effect("GLOAMHUSK", subject="wild-0"), "ev-1")
    assert not engine.can_declare("wild-0") and not engine.actor_observes("wild-0", "exp-0")
    assert engine.can_declare("wild-1") and engine.actor_observes("wild-1", "exp-1")
    with pytest.raises(UnsupportedRule):
        engine.preflight_attack("wild-0", "ATTACK_MELEE", engine._actors["wild-0"].selected_weapon_ref)
    play_round(engine, {"exp-0": "wild-0"})
    ended, = events(engine, "EFFECT_ENDED")
    assert ended.details["reason"] == "IS_HIT" and engine.can_declare("wild-0")
    assert engine.actor_observes("wild-0", "exp-0")


def test_e04_planner_and_execution_agree_and_other_actions_remain():
    slow = "The ankles of the marked one are bound: the marked one cannot take a step, but may otherwise act."
    reader = Reader(extra={slow: ([rule("PREVENT", "the marked one cannot take a step", action="MOVE")], [])})
    engine, desk, _, _ = fight(reader=reader, sources={("synthetic.gloamhusk", "bound-1"): slow},
                               points={**POINTS, "wild-1": (30.0, 40.0)})
    bound = effect("GLOAMHUSK", subject="wild-1", criteria=replace(criteria("GLOAMHUSK"), source_version="bound-1", text=slow))
    engine.apply_effect(bound, "ev-1")
    row = next(a for a in plan_context(engine, ("wild-1",), human=False)["actors"] if a["actor_id"] == "wild-1")
    assert row["active_effects"][0]["rule_text"] == slow and row["active_effects"][0]["prevented_actions"] == ["MOVE"]
    assert row["movement"]["allowance_ft"] is None and row["movement"]["maneuvers"] == []
    step = MoveIntent("wild-1", (25.0, 40.0, 0.0))
    with pytest.raises(CombatError, match="prevents movement"):
        engine.preflight_move(step, engine.preflight_attack("wild-1", "HOLD", None, provenance="AGENT"),
                              engine.current_movement_grants())
    assert engine.can_declare("wild-1")
    engine.end_effect("fx-gloamhusk", "DISPELLED", "ev-2")
    row = next(a for a in plan_context(engine, ("wild-1",), human=False)["actors"] if a["actor_id"] == "wild-1")
    assert "active_effects" not in row and row["movement"]["allowance_ft"] == 15


def test_e04_an_effect_that_arrives_after_the_order_stops_the_attack_without_dice():
    engine, desk, _, dice = fight(dice=(6, 3, *([MISS] * 20)))
    declare(engine, {"wild-0": "exp-0"})
    pending = engine.next_decision()                     # the party acts first; wild-0's order is already frozen
    engine.apply_effect(effect("GLOAMHUSK", subject="wild-0"), "ev-1")
    again = engine.next_decision()
    assert again.actor_id == pending.actor_id and again.token != pending.token      # the open decision was re-offered
    rolled = dice.cursor
    settle(engine, {"wild-0": "exp-0"})
    skipped = next(e for e in events(engine, "INCAPACITATED_SKIP") if e.actor_id == "wild-0")
    assert "GLOAMHUSK" in skipped.details["verified_conditions"] and dice.cursor == rolled


def test_e04_a_scene_rule_reaches_everyone_and_a_name_decides_nothing():
    engine, desk, _, _ = fight()
    engine.apply_effect(effect("HOLLOW-BELL", subject=EffectSubject("chamber", "SCENE")), "ev-1")
    assert all(engine.effect_denial(a, "CAST").passage == "no magic can be worked by anyone" for a in POINTS)
    assert all(engine.can_declare(a) for a in POINTS)
    # A frightening name with a harmless rule does nothing; the registered condition of that name still would.
    engine.apply_effect(effect("COLD-LANTERN-STONE", label="ASLEEP", ident="calm"), "ev-2")
    engine.apply_effect(effect("COLD-LANTERN-STONE", label="DEAD", ident="calmer"), "ev-3")
    assert engine.can_declare("exp-0") and not engine._is_dead("exp-0")


def custom(version, text, *rules, subject="exp-0", **changes):
    """(reader with that reading, approved sources, proposal) for a one-off synthetic rule."""
    source = ("synthetic.gloamhusk", version)
    return (Reader(extra={text: (list(rules), [])}), {source: text}, effect(
        "GLOAMHUSK", subject=subject, criteria=replace(criteria("GLOAMHUSK"), source_version=version, text=text), **changes))


def test_e04_blindness_alone_stops_sight_and_so_the_attack_even_without_a_light_model():
    reader, sources, blind = custom("blind-1", "A grey film lies over the eyes of the marked one, who sees nothing.",
                                    rule("PREVENT", "who sees nothing", action="OBSERVE"), subject="wild-0")
    engine, _, _, _ = fight(reader=reader, sources=sources)
    engine.apply_effect(blind, "ev-1")
    assert engine.can_declare("wild-0") and not engine.actor_observes("wild-0", "exp-0")
    assert not engine._melee_eligible("wild-0", "exp-0") and engine._melee_eligible("exp-0", "wild-0")
    engine, desk, _, _ = fight()
    engine.apply_effect(effect("GLOAMHUSK"), "ev-1")     # its two passages are separate rules, not one implying the other
    assert engine.effect_denial("exp-0", "OBSERVE").passage == "is blind to everything around it"


def test_e04_a_late_bond_stops_the_feet_and_walking_can_end_an_effect():
    step = MoveIntent("wild-1", (25.0, 40.0, 0.0))
    points = {**POINTS, "wild-1": (30.0, 40.0)}
    reader, sources, bound = custom("bound-2", "The marked one is rooted: it cannot take a single step from here.",
                                    rule("PREVENT", "it cannot take a single step from here", action="MOVE"), subject="wild-1")
    engine, _, _, _ = fight(reader=reader, sources=sources, points=points, dice=(6, 3) * 3)
    declare(engine, {}, moves=(step,))
    engine.apply_effect(bound, "ev-1")
    settle(engine, {})
    assert [e.actor_id for e in events(engine, "MOVEMENT_INCAPACITATED_SKIP")] == ["wild-1"]
    assert engine._light_positions()["wild-1"] == (30.0, 40.0, 0.0)
    reader, sources, frail = custom("frail-1", "The quiet around the marked one lasts until it takes a step.", rule(
        "WHEN", "lasts until it takes a step", event="MOVES", outcome="END_EFFECT"), subject="wild-1")
    engine, desk, _, _ = fight(reader=reader, sources=sources, points=points, dice=(6, 3) * 3)
    engine.apply_effect(frail, "ev-1")
    play_round(engine, {})
    assert desk.open_effects()
    play_round(engine, {}, moves=(step,))
    assert desk.open_effects() == () and events(engine, "EFFECT_ENDED")[0].details["reason"] == "MOVES"


def test_e04_the_hostile_group_planner_and_morale_are_told_the_same():
    from aidm.combat.collective import collective_context
    reader, sources, bound = custom("bound-3", "The marked one is rooted: it cannot take a single step from here.",
                                    rule("PREVENT", "it cannot take a single step from here", action="MOVE"), subject="wild-1")
    engine, _, _, _ = fight(reader=reader, sources=sources)
    engine.apply_effect((bound, effect("GLOAMHUSK", subject="wild-0", ident="still")), "ev-1")
    context = {"target_names": {a: a for a in POINTS}}
    grants = {g.actor_id: g for g in engine.current_movement_grants()}
    rows = {a["actor_id"]: a for a in collective_context(engine, ("wild-0", "wild-1"), context, grants)["collective_tactics"]["actors"]}
    assert rows["wild-1"]["allowance_ft"] is None and rows["wild-1"]["can_declare"] and not rows["wild-0"]["can_declare"]
    assert {f.actor_id: f.statuses for f in engine._morale_facts()} == {
        "exp-0": (), "exp-1": (), "wild-0": ("CONTROLLED",), "wild-1": ()}


def test_e06_the_other_modifier_specialist_never_judges_these_effects_too():
    from types import SimpleNamespace
    from aidm.combat.batch_modifiers import BatchModifierLedger
    engine, _, _, _ = fight()
    engine.apply_effect(effect("WARD-OF-SALT"), "ev-1")
    plan = SimpleNamespace(bundles=(SimpleNamespace(source_id="s", source_version="1", actor_ids=("exp-0",)),), facts=(),
                           roles=(), scene="A room")
    row = BatchModifierLedger(engine, plan, None)._subject("exp-0", "STANDING")
    assert row.state["actor_conditions"] == []


# ---- E05 armour class for this attack ------------------------------------------------------------------------------------------
@pytest.mark.parametrize("base, missile, other", [(9, 2, 4), (3, 2, 3), (1, 1, 1)])
def test_e05_the_better_armour_class_applies_per_attack_and_is_never_stored(base, missile, other):
    engine, desk, _, _ = fight(dice=(6, 3) * 3)
    target = replace(engine._actors["exp-0"], armor_class_source=base)
    engine._actors["exp-0"] = target
    engine.apply_effect(effect("TIN-SAINTS-COAT", duration_seconds=ROUND), "ev-1")
    found = {k: engine.defence_against(target, "wild-0", k) for k in ("ATTACK_MISSILE", "ATTACK_MELEE")}
    assert (found["ATTACK_MISSILE"][0], found["ATTACK_MELEE"][0]) == (missile, other)
    assert all(base + sum(e.amount for e in rows[1:]) == ac for ac, rows in found.values())
    play_round(engine, {})
    assert engine.defence_against(target, "wild-0", "ATTACK_MISSILE")[0] == base == target.armor_class_source


def test_e05_e06_the_real_attack_uses_them_with_exact_dice():
    def swing(*names):
        engine, _, _, _ = fight(dice=(3, 6, 10, 4, *([MISS] * 10)))
        for i, name in enumerate(names):
            engine.apply_effect(effect(name), f"ev-{i}")
        play_round(engine, {"wild-0": "exp-0"})
        return events(engine, "MELEE_RESOLVED")[0].details
    plain, coat = swing(), swing("TIN-SAINTS-COAT")
    assert "effect_adjustments" not in plain
    assert coat["defender_ac"] == min(4, plain["defender_ac"])
    assert coat["needed_hit"] - plain["needed_hit"] == plain["defender_ac"] - coat["defender_ac"]
    assert coat["modified_hit"] == plain["modified_hit"]


def test_e05_two_defences_give_the_better_one_and_a_rooted_target_is_an_easy_shot(monkeypatch):
    reader, sources, coat = custom("coat-1", "The marked one is as hard to strike as armour class 3 makes it.",
                                   rule("ARMOUR_CLASS", "as hard to strike as armour class 3", amount=3), ident="late")
    engine, desk, _, _ = fight(reader=reader, sources=sources)
    engine.apply_effect(effect("TIN-SAINTS-COAT"), "ev-1")
    engine.apply_effect(coat, "ev-2")
    assert desk.armour_class("exp-0", "wild-0", "ATTACK_MELEE")[0] == 3
    assert desk.armour_class("exp-0", "wild-0", "ATTACK_MISSILE")[0] == 2
    from aidm.combat import engine as module
    seen = []
    monkeypatch.setattr(module, "shot_facts", lambda *a, target_immobile, **k: seen.append(target_immobile))
    engine._reviewed_movement = object()
    engine._current_shot_facts("wild-0", "exp-1", "shortbow")
    engine.apply_effect(effect("GLOAMHUSK", subject="exp-1", ident="held"), "ev-3")
    engine._current_shot_facts("wild-0", "exp-1", "shortbow")
    assert seen == [False, True]


# ---- E06 signed adjustments in the right place only --------------------------------------------------------------------------------
def test_e06_enemies_are_hindered_allies_are_not_and_a_barrier_names_its_kind():
    engine, desk, _, _ = fight(dice=(3, 6, 10, 4, *([MISS] * 10)))
    engine.apply_effect(effect("WARD-OF-SALT", subject="exp-1"), "ev-1")
    assert [(a.roll, a.amount) for a in desk.adjustments("wild-1", "exp-1", "ATTACK_MISSILE")] == [("TO_HIT", -1)]
    assert desk.adjustments("exp-0", "exp-1", "ATTACK_MELEE") == desk.adjustments("exp-1", "wild-1", "ATTACK_MELEE") == ()
    assert engine.effect_denial("wild-0", "ATTACK_MELEE", "exp-1") and not engine.effect_denial("wild-1", "ATTACK_MELEE", "exp-1")
    assert not engine.effect_denial("wild-0", "ATTACK_MISSILE", "exp-1")
    play_round(engine, {"wild-1": "exp-1"})
    hit, = events(engine, "MELEE_RESOLVED")
    assert hit.details["modified_hit"] == 10 + hit.details["hit_modifier"]["amount"] - 1
    assert [a["amount"] for a in hit.details["effect_adjustments"]] == [-1]


@pytest.mark.parametrize("model_adds", [[], [{"amount": 3, "source_id": "synthetic.ward-of-salt", "reason": "again"}]])
def test_e06_the_existing_saving_throw_gets_the_text_and_the_adjustment_exactly_once(model_adds):
    engine, desk, _, dice = fight(dice=(6, 3, 10, 10))
    engine.apply_effect(effect("WARD-OF-SALT"), "ev-1")
    seen = []

    class Policy:
        def propose_saving_throw(self, context) -> SaveDecision:
            seen.append(context)
            return parse_save(json.dumps({"status": "SAVE", "actor_id": "exp-0", "category": "RODS_STAVES_SPELLS",
                                          "source_rule_ref": "synthetic.event", "reason": "Exposed", "modifiers": model_adds}), context)
    resolver = CombatSaveResolver(engine, Policy())
    ask = dict(request_id="s-1", correlation_id="c-1", event="Synthetic exposure", allowed_actor_ids=("exp-0",),
               guidance=(SaveGuidance("synthetic.event", "Verified exposure requires a save."),))
    result = resolver.resolve(**ask)
    assert criteria("WARD-OF-SALT").text in [g.text for g in seen[0].guidance]
    assert [(m.source_id, m.amount) for m in result.receipt.request.modifiers] == [("synthetic.ward-of-salt", 1)]
    assert result.receipt.modified_total == result.receipt.raw_roll.face + 1
    assert resolver.resolve(**ask) is result and len(seen) == 1


# ---- E07 events, scheduled checks and limited uses -----------------------------------------------------------------------------------
def test_e07_attacking_drops_one_passage_and_leaves_the_rest():
    engine, desk, _, _ = fight(dice=(6, 3, MISS, 6, 3, MISS))
    engine.apply_effect(effect("WARD-OF-SALT", duration_seconds=3600), "ev-1")
    assert engine.effect_denial("wild-0", "ATTACK_MELEE", "exp-0")
    order = engine.preflight_attack("wild-0", "ATTACK_MELEE", engine._actors["wild-0"].selected_weapon_ref, provenance="AGENT")
    assert "exp-0" not in engine.legal_intent_targets(order)
    assert "exp-0" not in engine.legal_intent_targets(order, prospective=True)
    play_round(engine, {"exp-0": "wild-0"})
    assert not engine.effect_denial("wild-0", "ATTACK_MELEE", "exp-0")
    assert [a.amount for a in desk.adjustments("wild-0", "exp-0", "ATTACK_MELEE")] == [-1]
    assert desk.save_adjustments("exp-0", SaveCategory.DRAGON_BREATH.value)[0].amount == 1
    play_round(engine, {"exp-0": "wild-0"})
    assert len(events(engine, "EFFECT_PASSAGE_SUSPENDED")) == 1


@pytest.mark.parametrize("attacker, ends", [("wild-0", True), ("wild-1", False)])
def test_e07_only_the_named_party_breaks_it_and_only_that_instance_ends(attacker, ends):
    engine, desk, _, _ = fight(dice=(3, 6, *([MISS] * 20)), points={**POINTS, "exp-1": (0.0, 5.0), "wild-1": (0.0, -5.0)})
    engine.apply_effect((effect("HONEYED-NAME", source_actor_id="wild-0", first_check_seconds=86400),
                         effect("TIN-SAINTS-COAT")), "ev-1")
    assert engine.effect_denial("exp-0", "ATTACK_MELEE", "wild-0") and not engine.effect_denial("exp-0", "ATTACK_MELEE", "wild-1")
    assert desk.briefing("exp-0")[0]["conduct_to_follow"] == ["takes the one who spoke for a trusted friend"]
    play_round(engine, {attacker: "exp-0"})
    assert {e["effect_id"] for e in desk.open_effects()} == (
        {"fx-tin-saints-coat"} if ends else {"fx-tin-saints-coat", "fx-honeyed-name"})
    assert engine._actors["exp-0"].side_id == "expedition"        # no change of side, ever


def test_e07_a_due_check_is_reported_made_once_and_its_outcome_decides():
    engine, desk, _, _ = fight(dice=(6, 3) * 6)
    engine.apply_effect(effect("HONEYED-NAME", source_actor_id="wild-0", first_check_seconds=ROUND), "ev-1")
    assert desk.checks_due() == ()
    with pytest.raises(EffectError, match="not due"):
        engine.record_effect_check("fx-honeyed-name", START + ROUND, True, "too-early")
    play_round(engine, {})
    assert desk.checks_due() == (("exp-0", "fx-honeyed-name", START + ROUND),) and desk.open_effects()    # due is not over
    first = engine.record_effect_check("fx-honeyed-name", START + ROUND, False, "chk-1", next_check_seconds=ROUND)
    assert engine.record_effect_check("fx-honeyed-name", START + ROUND, False, "chk-1", next_check_seconds=ROUND) == first
    with pytest.raises(EffectError):
        engine.record_effect_check("fx-honeyed-name", START + ROUND, True, "chk-again")
    assert desk.checks_due() == () and desk.open_effects()
    play_round(engine, {})
    done = engine.record_effect_check("fx-honeyed-name", START + 2 * ROUND, True, "chk-2")
    assert [c.kind for c in done] == ["CHECK_RECORDED", "ENDED"] and desk.open_effects() == ()


def test_e07_uses_are_spent_once_by_event_or_caller_and_expiry_voids_the_rest():
    engine, desk, _, dice = fight(dice=(6, 3) * 4)
    engine.apply_effect((effect("THREE-EMBERS", uses=3, duration_seconds=ROUND),
                         effect("THREE-EMBERS", subject="exp-1", ident="other", uses=1)), "ev-1")
    engine.spend_effect_use("fx-three-embers", 1, "rel-1")
    engine.spend_effect_use("fx-three-embers", 1, "rel-1")
    assert desk.conditions.find("fx-three-embers").remaining_uses == 2
    before = state(engine)
    with pytest.raises(EffectError, match="Not enough"):
        engine.spend_effect_use("fx-three-embers", 3, "rel-2")
    assert state(engine) == before
    engine.spend_effect_use("other", 1, "rel-3")
    assert desk.conditions.find("other").status is ConditionStatus.CONSUMED
    play_round(engine, {})
    with pytest.raises(EffectError, match="not active"):
        engine.spend_effect_use("fx-three-embers", 1, "rel-4")
    assert desk.conditions.find("fx-three-embers").remaining_uses == 2


def test_e07_damage_spends_a_use_through_the_effects_own_text():
    engine, desk, _, _ = fight(dice=(3, 6, 20, 1, *([MISS] * 20)), hp={"exp-0": 8})
    engine.apply_effect(effect("THREE-EMBERS", uses=3), "ev-1")
    play_round(engine, {"wild-0": "exp-0"})
    assert events(engine, "MELEE_RESOLVED")[0].details["damage"] > 0
    assert desk.conditions.find("fx-three-embers").remaining_uses == 2


def _melee_only():
    text = "The left hand of the marked one is numb and no blade can be swung with it, though all else is as before."
    return text, Reader(extra={text: ([rule("PREVENT", "no blade can be swung with it", action="ATTACK_MELEE")], [])})


def test_e04_a_late_partial_restriction_says_so_and_rolls_nothing():
    text, reader = _melee_only()
    engine, _, _, dice = fight(reader=reader, sources={("synthetic.gloamhusk", "numb-1"): text}, dice=(6, 3, *([MISS] * 9)))
    declare(engine, {"exp-1": "wild-1"})
    numb = effect("GLOAMHUSK", subject="exp-1", criteria=replace(criteria("GLOAMHUSK"), source_version="numb-1", text=text))
    engine.next_decision()
    engine.apply_effect(numb, "ev-1")
    settle(engine, {})
    stopped, = events(engine, "ACTION_PREVENTED_BY_EFFECT")
    assert stopped.actor_id == "exp-1" and "can no longer attack" in stopped.public_message and dice.cursor == 2
    assert engine.can_declare("exp-1")


def test_e06_a_protected_target_is_named_as_such_when_the_order_was_already_given():
    engine, _, _, dice = fight(dice=(6, 3, *([MISS] * 9)))
    declare(engine, {"wild-0": "exp-0"})
    engine.next_decision()
    engine.apply_effect(effect("WARD-OF-SALT"), "ev-1")
    settle(engine, {})
    lost, = events(engine, "NO_LEGAL_MELEE_TARGET")
    assert lost.details["private_unavailable_reason"] == "TARGET_PROTECTED_BY_EFFECT" and dice.cursor == 2


def test_e07_e09_a_tied_exchange_commits_every_roll_before_any_effect_reacts():
    engine, desk, _, _ = fight(dice=(4, 4, 20, 1, 20, 1, *([MISS] * 9)))
    engine.apply_effect((effect("THREE-EMBERS", uses=1), effect("THREE-EMBERS", subject="wild-0", ident="w", uses=2)), "ev-1")
    play_round(engine, {"exp-0": "wild-0", "wild-0": "exp-0"})
    hits = events(engine, "MELEE_RESOLVED")
    spent = events(engine, "EFFECT_USE_SPENT")
    assert len(hits) == 2 and max(e.seq for e in hits) < min(e.seq for e in spent) and len(spent) == 2
    assert desk.conditions.find("fx-three-embers").status is ConditionStatus.CONSUMED
    assert desk.conditions.find("w").remaining_uses == 1


def test_e03_time_spent_outside_a_round_ends_effects_and_their_light_once():
    engine, desk, _, _ = fight(lit=True, dice=(6, 3) * 3)
    engine.apply_effect(effect("COLD-LANTERN-STONE", light_radius_ft=15, duration_seconds=600), "ev-1")
    engine.set_lighting_mode("EXPLORATION")
    assert ExplorationStandIn(Expedition(engine.bookkeeper, engine.clock_runtime.clock_authority)).pass_turn().accepted
    engine.sync_lighting(), engine.sync_lighting()
    ended, = events(engine, "EFFECT_EXPIRED")
    assert ended.public_message.endswith(": Cold lantern stone ends") and desk.open_effects() == ()
    assert not engine.bookkeeper.ledger.lit_sources() and events(engine, "LIGHT_SOURCE_EXPIRED") == []


@pytest.mark.parametrize("name, face, changed", [
    ("GLASS-OATH", MISS, True), ("BRITTLE-CALM", MISS, False), ("BRITTLE-CALM", 20, True)])
def test_e07_an_attack_a_hit_and_an_injury_are_different_events(name, face, changed):
    engine, desk, _, _ = fight(dice=(3, 6, face, 1, *([MISS] * 9)))
    engine.apply_effect(effect(name), "ev-1")
    assert (engine.effect_denial("wild-1", "ATTACK_MISSILE", "exp-0") is not None) == (name == "GLASS-OATH")
    play_round(engine, {"wild-0": "exp-0"})
    if name == "GLASS-OATH":
        assert engine.effect_denial("wild-1", "ATTACK_MISSILE", "exp-0") is None
        assert [a.amount for a in desk.adjustments("wild-1", "exp-0", "ATTACK_MELEE")] == [-2]     # the rest stands
    else:
        assert (desk.open_effects() == ()) is changed


def test_e07_a_hit_that_does_no_harm_is_a_hit_but_not_an_injury():
    reader, sources, soft = custom("soft-1", "Blows against the marked one do 5 less damage than they should.", rule(
        "ADJUST", "do 5 less damage than they should", "AGAINST_SUBJECT", roll="DAMAGE", amount=-5))
    engine, desk, _, _ = fight(reader=reader, sources=sources, dice=(3, 6, 20, 1, *([MISS] * 9)))
    engine.apply_effect((soft, effect("BRITTLE-CALM"), effect("GLOAMHUSK", ident="husk", stacking_group="husk")), "ev-1")
    play_round(engine, {"wild-0": "exp-0"})
    blow, = events(engine, "MELEE_RESOLVED")
    assert blow.details["hit"] and blow.details["damage"] == 0
    assert {e["effect_id"] for e in desk.open_effects()} == {"fx-gloamhusk", "fx-brittle-calm"}     # only the husk went


def test_e09_what_cannot_be_expressed_is_refused_unless_the_caller_handles_that_exact_passage():
    engine, _, reader, _ = fight()
    before = state(engine)
    with pytest.raises(EffectError, match="Shared wounds cannot be expressed"):
        engine.apply_effect(effect("MIRROR-DEBT"), "ev-1")
    assert state(engine) == before and len(reader.requests) == 1
    with pytest.raises(EffectError, match="quoted exactly"):
        engine.apply_effect(effect("COLD-LANTERN-STONE", handled_elsewhere=("It also sings.....",)), "ev-2")
    engine.apply_effect(effect("COLD-LANTERN-STONE", handled_elsewhere=("glows with a pale steady light",)), "ev-3")
    assert reader.requests[-1][1]["effects"][0]["handled_elsewhere"] == ["glows with a pale steady light"]


def test_a_combatant_that_cannot_act_cannot_change_weapons_either():
    """DES-004.3.14 added a weapon change before initiative. It takes no time, but it is still something one does."""
    engine, _, _, _ = fight()
    held = engine._wielded_refs["exp-0"]
    assert engine.equip_player_weapon(actor_id="exp-0", weapon_ref=held)
    engine.apply_effect(effect("GLOAMHUSK"), "ev-1")
    with pytest.raises(CombatError):
        engine.equip_player_weapon(actor_id="exp-0", weapon_ref=held)


def test_the_caller_says_which_words_of_the_text_mean_the_effects_source():
    """BON's v0.4.0 run: nothing told the model that "the one who spoke" had created the effect."""
    engine, _, reader, _ = fight()
    engine.apply_effect(effect("HONEYED-NAME", subject="wild-0", source_actor_id="exp-0", first_check_seconds=600), "ev-1")
    assert reader.requests[-1][1]["effects"][0]["source_described_as"] == ["the one who spoke"]
    told, = plan_context(engine, ("wild-0",), human=False)["actors"][0]["active_effects"]
    assert (told["created_by"], told["source_described_as"]) == ("exp-0", ["the one who spoke"])
    # The same text with other words declared is a different question, so it is read again, never answered from memory.
    engine.apply_effect(effect("HONEYED-NAME", subject="wild-1", ident="fx-2", source_actor_id="exp-0",
                               first_check_seconds=600, source_described_as=()), "ev-2")
    assert len(reader.requests) == 2 and reader.requests[-1][1]["effects"][0]["source_described_as"] == []


@pytest.mark.parametrize("source, words, reason", [
    ("exp-0", ("the wizard",), "quoted exactly"), ("exp-0", ("  ",), "quoted exactly"),
    ("exp-0", "the one who spoke", "quoted exactly"), (None, ("the one who spoke",), "source that the effect does not have")])
def test_words_for_the_source_must_be_in_the_text_and_mean_a_real_combatant(source, words, reason):
    engine, _, reader, _ = fight()
    before = state(engine)
    with pytest.raises(EffectError, match=reason):
        engine.apply_effect(effect("HONEYED-NAME", source_actor_id=source, source_described_as=words), "ev-1")
    assert state(engine) == before and not reader.requests


def test_an_opponent_that_an_effect_stops_from_acting_holds_nobody_in_melee():
    engine, _, _, _ = fight()
    assert engine._engaging_opponents("exp-0") == ("wild-0",)
    engine.apply_effect(effect("GLOAMHUSK", subject="wild-0"), "ev-1")
    assert engine._engaging_opponents("exp-0") == ()


# ---- E08 places, areas and light -----------------------------------------------------------------------------------------------------
def test_e08_light_has_an_exact_edge_follows_its_object_and_goes_out_on_time():
    points = {**POINTS, "wild-0": (20.0, 0.0), "wild-1": (35.0, 0.0), "exp-1": (0.0, 60.0)}
    engine, desk, _, _ = fight(lit=True, points=points, dice=(6, 3) * 6)
    assert not engine.actor_observes("exp-0", "wild-0")
    stone = EffectSubject("stone", "POINT", position=(5.0, 0.0, 0.0))
    engine.apply_effect(effect("COLD-LANTERN-STONE", subject=stone, light_radius_ft=15, duration_seconds=2 * ROUND,
                               source_actor_id="exp-0"), "ev-1")
    assert engine.actor_observes("exp-0", "wild-0") and not engine.actor_observes("exp-0", "wild-1")     # 15 ft in, 30 out
    assert engine.point_facts("exp-0", (20.0, 0.0, 0.0))["visible"] and not engine.point_facts("exp-0", (20.1, 0.0, 0.0))["visible"]
    ledger = engine.bookkeeper.ledger
    light, = [s for s in ledger.sources() if s.source_id.startswith("effect-")]
    assert ledger.hands_required(light) == 0 and ledger.profile(light).source_reference == "synthetic.cold-lantern-stone"
    assert dict(engine.lighting_environment_facts()) == {"FULL_DAYLIGHT": False}
    assert engine._legal_light_actions(engine._actors["exp-0"]) == []
    play_round(engine, {}), play_round(engine, {})
    assert not engine.actor_observes("exp-0", "wild-0")
    assert not [s for s in ledger.sources() if s.source_id.startswith("effect-")]
    assert events(engine, "LIGHT_SOURCE_EXPIRED") == []                                     # one end, reported once


def test_e08_a_carried_light_moves_with_its_bearer_and_ends_early_with_its_effect():
    engine, desk, _, _ = fight(lit=True, points={**POINTS, "wild-0": (30.0, 0.0)}, dice=(6, 3) * 6)
    ring = EffectSubject("ring", "OBJECT", anchor_id="exp-0")
    engine.apply_effect(effect("COLD-LANTERN-STONE", subject=ring, light_radius_ft=15, duration_seconds=4200), "ev-1")
    assert not engine.actor_observes("exp-0", "wild-0")
    play_round(engine, {}, moves=(MoveIntent("exp-0", (18.0, 0.0, 0.0)),))
    assert engine.actor_observes("exp-0", "wild-0")
    engine.end_effect("fx-cold-lantern-stone", "DISPELLED", "ev-2")
    assert not engine.actor_observes("exp-0", "wild-0")
    with pytest.raises(EffectError, match="duration"):
        engine.apply_effect(effect("COLD-LANTERN-STONE", ident="z", light_radius_ft=15), "ev-3")


def test_e08_an_area_holds_whoever_stands_in_it_now_and_membership_is_inclusive():
    engine, desk, _, _ = fight(points={**POINTS, "wild-0": (20.0, 0.0), "wild-1": (22.5, 40.0)}, dice=(6, 3) * 4)
    assert engine.area_members((0.0, 40.0, 0.0), 22.5) == ("exp-1", "wild-1")
    assert engine.area_members((0.0, 40.0, 0.0), 22.49) == ("exp-1",)
    spot = EffectSubject("ring-of-ash", "POINT", position=(0.0, 0.0, 0.0))
    engine.apply_effect(effect("GLOAMHUSK", subject=spot, area_radius_ft=20), "ev-1")
    assert [engine.can_declare(a) for a in POINTS] == [False, True, False, True]
    engine.end_effect("fx-gloamhusk", "DISPELLED", "ev-2")
    engine.apply_effect(effect("HOLLOW-BELL", subject="exp-1", ident="near", area_radius_ft=10), "ev-3")
    assert engine.effect_denial("exp-1", "CAST") and not engine.effect_denial("wild-1", "CAST")
    play_round(engine, {}, moves=(MoveIntent("wild-1", (9.0, 40.0, 0.0)),))
    assert engine.effect_denial("wild-1", "CAST")


# ---- E09 bad replies, outages, changing facts, privacy -----------------------------------------------------------------------------------
def _reply(name, *rules, status="OK", ident=None):
    return {"effects": [{"effect_id": ident or f"fx-{name.lower()}", "status": status, "reason": "No basis",
                         "rules": list(rules), "reassess_on": []}]}


HUSK = SAMPLES["GLOAMHUSK"][3]


@pytest.mark.parametrize("fault", [
    "not json", {"effects": []}, _reply("GLOAMHUSK"), _reply("GLOAMHUSK", *HUSK, ident="other"),
    _reply("GLOAMHUSK", {**HUSK[0], "passage": "something it never said"}),
    _reply("GLOAMHUSK", {**HUSK[0], "requires": [{"fact": "OTHER.IS_DRAGON", "value": True}]}),
    _reply("GLOAMHUSK", {**HUSK[0], "amount": 4}), _reply("GLOAMHUSK", {**HUSK[0], "action": "EXPLODE"}),
    _reply("GLOAMHUSK", {**HUSK[2], "outcome": "SPEND_USE"}), _reply("GLOAMHUSK", {**HUSK[2], "event": "CHECK_FAILS"}),
    _reply("GLOAMHUSK", {**HUSK[2], "outcome": "SUSPEND_PASSAGE"}), _reply("GLOAMHUSK", HUSK[0], HUSK[0]),
    _reply("GLOAMHUSK", rule("ADJUST", "The first blow that lands", roll="TO_HIT", amount=9)),
    _reply("GLOAMHUSK", rule("ARMOUR_CLASS", "The first blow that lands", amount=-40)),
    _reply("GLOAMHUSK", {**HUSK[0], "damage": 40}),
    _reply("GLOAMHUSK", HUSK[0], rule("NONE", "is blind to everything around it")),
    _reply("GLOAMHUSK", *HUSK[:2], {**HUSK[2], "outcome": "SUSPEND_PASSAGE", "outcome_passage": "the effect is over."}),
    _reply("GLOAMHUSK", *HUSK[:2], {**HUSK[2], "outcome": "SUSPEND_PASSAGE",
                                    "outcome_passage": HUSK[0]["passage"] + " and " + HUSK[1]["passage"]}),
])
def test_e09_a_bad_reply_is_corrected_once_or_refused_without_a_trace(fault):
    engine, _, reader, _ = fight(reader=Reader(fault))
    engine.apply_effect(effect("GLOAMHUSK"), "ev-1")
    assert len(reader.requests) == 2 and reader.requests[1][1]["corrections_needed"]
    engine, _, reader, dice = fight(reader=Reader(fault, fault))
    before = state(engine)
    with pytest.raises(EffectError):
        engine.apply_effect(effect("GLOAMHUSK"), "ev-1")
    assert state(engine) == before and dice.cursor == 0 and len(reader.requests) == 2
    engine.apply_effect(effect("GLOAMHUSK"), "ev-1")     # the refused event was never used up


def test_e09_needs_ruling_is_not_argued_with_and_an_outage_is_not_a_ruling():
    engine, _, reader, _ = fight(reader=Reader(_reply("GLOAMHUSK", status="NEEDS_RULING")))
    with pytest.raises(EffectError, match="NEEDS_RULING: No basis"):
        engine.apply_effect(effect("GLOAMHUSK"), "ev-1")
    assert len(reader.requests) == 1
    engine, _, _, _ = fight(reader=Reader(RuntimeError("PRIVATE"), RuntimeError("PRIVATE")))
    with pytest.raises(EffectUnavailable) as caught:
        engine.apply_effect(effect("GLOAMHUSK"), "ev-1")
    assert "PRIVATE" not in str(caught.value)


def test_e09_a_reading_is_renewed_only_when_what_it_depends_on_changes_and_a_failure_pauses_safely():
    text = "While any other magic rests on the bearer, the bearer strikes 1 worse than usual."
    source = ("synthetic.gloamhusk", "jealous-1")
    reader = Reader(extra={text: ([rule("ADJUST", "the bearer strikes 1 worse than usual", roll="TO_HIT", amount=-1)],
                                  ["OTHER_EFFECTS"])})
    engine, desk, _, _ = fight(reader=reader, sources={source: text}, dice=(6, 3) * 5)
    engine.apply_effect(effect("GLOAMHUSK", criteria=replace(criteria("GLOAMHUSK"), source_version=source[1], text=text)), "ev-1")
    play_round(engine, {})
    assert len(reader.requests) == 1
    engine.apply_effect(effect("TIN-SAINTS-COAT"), "ev-2")
    assert len(reader.requests) == 2
    reader.faults = [RuntimeError("down")]
    declare(engine, {})
    assert engine.next_decision() is None and engine._blocked_reason
    held = engine.snapshot()["hp"]
    assert engine.retry_effects() and engine.next_decision() is not None and engine.snapshot()["hp"] == held
    assert "other_effects" in reader.requests[-1][1]["circumstances"]["combatants"][0]


def test_e09_an_unestablished_classification_is_never_offered_so_it_cannot_be_guessed():
    engine, desk, reader, _ = fight(classes={"wild-0": {"ASHBORN": True}})
    assert not [f for f in desk.vocabulary() if "ASHBORN" in f]
    with pytest.raises(EffectError, match="supplied facts"):
        engine.apply_effect(effect("WARD-OF-SALT"), "ev-1")


def test_e09_effects_on_an_unseen_opponent_stay_private():
    engine, desk, _, _ = fight(lit=True)
    engine.apply_effect(effect("GLOAMHUSK", subject="wild-0"), "ev-1")
    applied, = events(engine, "EFFECT_APPLIED")
    assert applied.public_message is None and applied.details["player_visible"] is False
    assert not [line for line in engine.public_transcript() if "Gloam" in line or "wild" in line.lower()]


# ---- E10 nothing else moved, and nothing knows a name -------------------------------------------------------------------------------------
def test_e10_a_desk_without_effects_changes_neither_the_journal_nor_the_dice():
    from aidm.illumination.test.lighting_support import lit_engine, lit_fixture
    dice = (6, 3, 15, 4, 12, 3, 9, 5, *([7] * 20))
    orders = {"exp-0": "wild-0", "exp-1": "wild-1", "wild-0": "exp-0", "wild-1": "exp-1"}
    fixture, allowance = lit_fixture(POINTS)
    plain, a = lit_engine(replace(fixture, lighting=None), allowance, dice=dice, session="effect-test")
    served, _, reader, b = fight(dice=dice)
    for engine in (plain, served):
        play_round(engine, orders)
    private = ("private_original_player_text", "private_correlation_id")

    def rows(engine):
        return [(e.kind, e.actor_id, e.public_message, {k: v for k, v in e.details.items() if k not in private})
                if e.kind != "GAMECLOCK_ADVANCED" else e.kind for e in engine.journal()]
    assert rows(plain) == rows(served) and a.cursor == b.cursor and reader.requests == []
    assert plain.snapshot()["hp"] == served.snapshot()["hp"]


def test_e10_the_state_survives_a_snapshot_with_its_text_uses_and_passages():
    engine, desk, _, _ = fight()
    engine.apply_effect((effect("THREE-EMBERS", uses=2), effect("WARD-OF-SALT")), "ev-1")
    engine.spend_effect_use("fx-three-embers", 1, "u")
    service, runtime = desk.conditions, engine.condition_runtime
    snap = service.snapshot()
    index = EncounterActorIndex(tuple(engine.definition.members))
    again = ConditionStateService.restore(snap, index, runtime.condition_authority)
    assert again.snapshot() == snap and isinstance(snap, ConditionLedgerSnapshot)
    assert again.find("fx-three-embers").remaining_uses == 1


def test_no_python_in_the_engine_names_a_spell_or_an_effect():
    names = r"sleep spell|charm person|magic missile|protection from evil|\bshield spell|light spell|" + "|".join(SAMPLES)
    for path in ("bookkeeper/effects.py", "combat/effect_rules.py"):
        text = (Path(__file__).parents[2] / path).read_text(encoding="utf-8")
        assert not re.findall(names + "|ASLEEP|CHARMED|BLINDED|SHIELDED", text, re.I), path
    prompt = proposed_instructions("CB-10")
    assert not re.findall(names, prompt, re.I)


def test_the_prompt_cannot_go_live_before_the_owner_approves_it():
    with pytest.raises(PromptResourceError, match="PROMPT_NOT_APPROVED"):
        instructions_for("CB-10")


def test_the_live_evaluation_reads_every_sample_and_notices_a_wrong_reading():
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    reader = Reader()
    policy = OpenAIResponsesPolicy(api_key="offline", model="offline", transport=reader)
    report = evaluation.evaluate(policy, proposed_instructions("CB-10"))
    assert {r["result"] for r in report["samples"].values()} == {"PASS"} and report["calls"] == len(SAMPLES)
    ward = [dict(r) for r in SAMPLES["WARD-OF-SALT"][3]]
    ward[-1]["outcome_passage"] = "The salted one adds 1 to every saving throw."          # stops the wrong protection
    named = SAMPLES["HONEYED-NAME"][3]
    calm = [dict(r) for r in SAMPLES["BRITTLE-CALM"][3]]
    calm[-1]["event"] = "IS_HIT"
    for name, rules in {"HOLLOW-BELL": [rule("NONE", "no magic can be worked by anyone")], "GLOAMHUSK": [],
                        "WARD-OF-SALT": ward, "HONEYED-NAME": named[1:], "BRITTLE-CALM": calm, "THREE-EMBERS": None,
                        "MIRROR-DEBT": [rule("ADJUST", "The bearer adds 1 to rolls to hit.", roll="TO_HIT", amount=1)]}.items():
        reader.answers[criteria(name).text] = (rules, [])
    report = evaluation.evaluate(policy, proposed_instructions("CB-10"))
    assert {n: r["result"] for n, r in report["samples"].items() if r["result"] != "PASS"} == {
        "HOLLOW-BELL": "DIFFERENT", "GLOAMHUSK": "REFUSED", "WARD-OF-SALT": "DIFFERENT", "HONEYED-NAME": "DIFFERENT",
        "BRITTLE-CALM": "DIFFERENT", "THREE-EMBERS": "ASKED FOR A RULING", "MIRROR-DEBT": "DIFFERENT"}
    shown = evaluation.report_text(report)
    assert 'SUSPENDS: "The salted one adds 1 to every saving throw."' in shown and "NONE: no ongoing combat rule" in shown
    reader.answers[criteria("HOLLOW-BELL").text] = (SAMPLES["HOLLOW-BELL"][3], ["ENVIRONMENT"])
    assert "Read again if these change: ENVIRONMENT" in evaluation.report_text(
        evaluation.evaluate(policy, proposed_instructions("CB-10")))
    assert "part of the text was dropped" in shown and "Shared wounds cannot be expressed" in shown
    assert f"{len(SAMPLES) - 7} of {len(SAMPLES)} PASS" in shown


def test_every_sample_reading_passes_the_contract():
    for name, (_, _, _, rules) in SAMPLES.items():
        if rules is evaluation.RULING:
            continue
        text = sample_text(name)
        raw = json.dumps({"effects": [{"effect_id": text.effect_id, "status": "OK", "reason": "", "rules": rules,
                                       "reassess_on": []}]})
        good, bad = parse(raw, (text,), VOCABULARY)
        assert not bad and len(good[text.effect_id][0]) == len(rules), (name, bad)


def _oath_with(fact):
    rows = [json.loads(json.dumps(r)) for r in SAMPLES["GLASS-OATH"][3]]
    rows[0]["requires"] = [{"fact": fact, "value": True}]
    return _reply("GLASS-OATH", *rows)


def test_an_attack_fact_on_a_prevented_attack_is_refused_explained_and_mended():
    """BON's v0.3.0 run: the refusal named neither the rule nor the fact, so the one correction repeated the fault."""
    engine, _, reader, _ = fight(reader=Reader(_oath_with("ATTACK.MISSILE")))
    engine.apply_effect(effect("GLASS-OATH"), "ev-1")
    first, second = (packet for _, packet in reader.requests)
    fault = second["corrections_needed"]["fx-glass-oath"]
    assert fault.startswith("Rule 1 (PREVENT ATTACK_MISSILE): the fact ATTACK.MISSILE cannot be used")
    assert "already names the kind of attack, so remove the fact" in fault
    assert second["refused_rules"]["fx-glass-oath"] == _oath_with("ATTACK.MISSILE")["effects"][0]["rules"]
    assert first["refused_rules"] == {} and first["corrections_needed"] == {}
    uses = {f["fact"]: f["use_in"] for f in first["facts"]}
    assert "PREVENT ATTACK_MISSILE" not in uses["ATTACK.MISSILE"] and "PREVENT ATTACK_MISSILE" in uses["OTHER.ASHBORN"]
    assert uses["SOURCE.IS_ACTIVE"] == ["ANY RULE"]


def test_a_refusal_keeps_every_reply_for_review_and_names_every_fault():
    bad = _oath_with("ATTACK.MISSILE")
    bad["effects"][0]["rules"][2]["event"] = "MOVES"
    bad["effects"][0]["rules"][2]["requires"] = [{"fact": "ATTACK.MELEE", "value": True}]
    engine, _, _, _ = fight(reader=Reader(bad, bad))
    with pytest.raises(EffectError) as caught:
        engine.apply_effect(effect("GLASS-OATH"), "ev-1")
    assert "Rule 1 (PREVENT" in str(caught.value) and "Rule 3 (WHEN MOVES)" in str(caught.value)
    assert [r.attempt for r in caught.value.rejections] == [1, 2]
    assert json.loads(caught.value.rejections[1].reply) == bad


@pytest.mark.parametrize("dead", [
    rule("BEHAVIOUR", HUSK[0]["passage"], OTHER__IS_EFFECT_SOURCE=True),
    rule("PREVENT", HUSK[0]["passage"], action="MOVE", OTHER__IS_OPPONENT=True),
    rule("PREVENT", HUSK[0]["passage"], action="ANY", ATTACK__MELEE=True),
    rule("WHEN", HUSK[0]["passage"], event="CHECK_FAILS", outcome="END_EFFECT", OTHER__IS_OPPONENT=True),
    rule("WHEN", HUSK[0]["passage"], event="MOVES", outcome="END_EFFECT", ATTACK__MELEE=True),
    rule("ADJUST", HUSK[0]["passage"], roll="SAVING_THROW", amount=1, ATTACK__MELEE=True),
    rule("ADJUST", HUSK[0]["passage"], roll="TO_HIT", amount=1, SAVE__DEATH_RAY_POISON=True)])
def test_a_rule_that_could_never_apply_is_refused_not_accepted_and_forgotten(dead):
    text = replace(sample_text("GLOAMHUSK"), effect_id="fx-gloamhusk", scheduled_check=True)
    good, bad = parse(json.dumps(_reply("GLOAMHUSK", dead)), (text,), VOCABULARY)
    assert not good and "cannot be used in this kind of rule" in bad["fx-gloamhusk"]


@pytest.mark.parametrize("human", [False, True])
def test_conduct_reaches_the_request_that_plans_the_affected_combatant(human):
    from aidm.combat.party_plan import tactical_projection
    subject, source = ("exp-0", "wild-0") if human else ("wild-0", "exp-0")
    engine, _, _, _ = fight()
    engine.apply_effect(effect("OATH-OF-THE-GATE", subject=subject, source_actor_id=source), "ev-1")
    context = plan_context(engine, (subject,), human=human)
    sent = json.loads(json.dumps(context if human else tactical_projection(context)))     # what goes on the wire
    row, = (a for a in sent["actors"] if a["actor_id"] == subject)
    told, = row["active_effects"]
    assert told["conduct_to_follow"] == ["looks on the one who took its oath as its rightful captain"]
    assert told["prevented_actions"] == ["MOVE"] and told["created_by"] == source
    assert told["rule_text"] == criteria("OATH-OF-THE-GATE").text


def test_a_planner_is_never_told_of_a_source_its_combatant_cannot_see():
    engine, _, _, _ = fight(lit=True, vision={"wild-0": "HUMAN", "wild-1": "HUMAN"})    # dark, and no foe has infravision
    assert not engine.side_observes("wild-0", "exp-1")
    engine.apply_effect(effect("OATH-OF-THE-GATE", subject="wild-0", source_actor_id="exp-1"), "ev-1")
    row = plan_context(engine, ("wild-0",), human=False)["actors"][0]
    assert row["active_effects"][0]["conduct_to_follow"] and row["active_effects"][0]["created_by"] is None
    assert "exp-1" not in json.dumps(row)


@pytest.mark.parametrize("trigger", ["ATTACKS", "CASTS"])
def test_each_independent_trigger_ends_the_effect_by_itself(trigger):
    engine, desk, _, _ = fight(dice=(6, 3, *([MISS] * 9)))
    engine.apply_effect(effect("TWIN-LATCH"), "ev-1")
    assert [(a.roll, a.amount) for a in desk.adjustments("wild-0", "exp-0", "ATTACK_MELEE")] == [("DAMAGE", -1)]
    if trigger == "ATTACKS":
        play_round(engine, {"exp-0": "wild-0"})
    else:
        desk.react("CASTS", "exp-0", None, "a-verified-casting")      # the call DES-001.4.2 will make
    assert desk.open_effects() == ()


def test_the_evaluation_shows_what_was_refused_even_when_the_correction_worked():
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    reader = Reader()
    answer = reader.__call__

    def transport(body, key, timeout):
        packet = json.loads(json.loads(body)["input"])
        if packet["effects"][0]["label"] == "GLASS-OATH" and not packet["corrections_needed"]:
            reader.faults = [{"effects": [{**_oath_with("ATTACK.MISSILE")["effects"][0], "effect_id": "eval-glass-oath"}]}]
        return answer(body, key, timeout)
    report = evaluation.evaluate(OpenAIResponsesPolicy(api_key="offline", model="offline", transport=transport),
                                 proposed_instructions("CB-10"))
    shown = evaluation.report_text(report)
    assert report["samples"]["GLASS-OATH"]["result"] == "PASS" and report["calls"] == len(SAMPLES) + 1
    assert "Reply 1 was not accepted: Rule 1 (PREVENT ATTACK_MISSILE)" in shown and "the model sent: {" in shown


def test_the_evaluation_sends_nothing_without_a_key(monkeypatch, capsys):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert evaluation.main(["--live"]) == 2 and "Nothing was sent" in capsys.readouterr().out

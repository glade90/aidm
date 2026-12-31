"""DES-001.3.2: BON's 27 Dec missile UAT — COMBAT-012, COMBAT-013 and the party of four. SQL and model doubles only."""
from copy import deepcopy
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.b1_live import prepare_reviewed_battles
from aidm.catalogue import CatalogueError, NotPlayable
from aidm.combat.dice import FixedRollSource
from aidm.combat.party_plan import PlanError, ask_plan, plan_context, validate_order
from aidm.combat.test.ralt_support import (G, battles, engine_for, journal, play_round, ralt_battle, ralt_inputs, service)
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.test_party_plan import declare, start
from aidm.combat.test.test_read_only_queries import Transport as DMTransport
from aidm.combat.test.test_sensible_intentions import Planning, dm_action, proposal, row, update
from aidm.combat.rules_reference import UnsupportedRule
from aidm.character_identity import CharacterSex
from aidm.config import load_config
from aidm.counter_assets import counter_image
from aidm.movement import MoveIntent
from aidm.movement_live import RALT_FIXTURE_ID, prepare_playable_fixtures
from aidm.movement_review_draft import draft_ralt_review, main as draft_main
from aidm.web.app import create_chat_app

BOW, DAGGER = ("alho", "shortbow"), ("ralt", "dagger")
# Goblin 1 stands beside Alho, as at the start of BON's round 2; Goblin 2 stands beside Ralt.
CONTACT = {"alho": (4, 0), G[0]: (9, 0), "ralt": (4, 25), G[1]: (9, 25), "evro": (-6, 12), "sho-rembo": (-6, 34),
           G[2]: (26, 14), G[3]: (30, 0)}


@pytest.fixture(scope="module")
def contact():
    return ralt_battle(at=CONTACT)


@pytest.fixture(scope="module")
def apart():
    return ralt_battle()


def untouched(engine, source, ammo):
    assert engine.ammunition_snapshot() == ammo and not journal(engine, "MISSILE_RESOLVED")
    assert not any(k in e.details for e in engine.journal() for k in ("hit_roll", "damage_roll"))


# --- COMBAT-013: engaged in melee, no shot --------------------------------------------------------------------------

@pytest.mark.parametrize("shooter,weapon,engaged_by", [("alho", "shortbow", G[0]), ("ralt", "dagger", G[1])])
def test_an_engaged_character_cannot_declare_a_shot_or_throw_at_anyone(contact, shooter, weapon, engaged_by):
    engine, source = engine_for(contact)
    ammo = engine.ammunition_snapshot()
    with pytest.raises(UnsupportedRule, match="engaged in melee"):
        engine.preflight_attack(shooter, "ATTACK_MISSILE", weapon)
    refusal = engine.attack_refusal(shooter, "ATTACK_MISSILE", weapon)
    assert refusal.code == "SHOOTER_ENGAGED_IN_MELEE"
    assert engine._actors[engaged_by].display_name in refusal.text
    # The same for a complete round assembled without the preflight (nothing may slip past acceptance).
    probe, _ = engine_for(ralt_battle())
    shot = probe.preflight_attack(shooter, "ATTACK_MISSILE", weapon)
    intents = tuple(shot if a.encounter_actor_id == shooter else engine.preflight_attack(
        a.encounter_actor_id, "HOLD", None, provenance="EXPLICIT" if a.controller.value == "HUMAN" else "AGENT")
        for a in engine.definition.members)
    for target in (engaged_by, G[3]):
        with pytest.raises(UnsupportedRule, match="engaged in melee"):
            engine.accept_managed_round(intents, {a.encounter_actor_id: target if a.encounter_actor_id == shooter else None
                                                  for a in engine.definition.members}, original_text="x", correlation_id="x")
    untouched(engine, source, ammo)
    assert source.cursor == 0
    engine._declared[shooter] = shot        # even a declaration that somehow stood has no eligible target now
    assert not any(engine._missile_eligible(shooter, t) for t in G)
    del engine._declared[shooter]
    # Melee and withdrawal stay legal.
    melee = "flail" if shooter == "alho" else "dagger"
    assert engaged_by in engine.legal_intent_targets(engine.preflight_attack(shooter, "ATTACK_MELEE", melee))
    hold = engine.preflight_attack(shooter, "HOLD", None)
    x, y = CONTACT[shooter]
    assert engine.preflight_move(MoveIntent(shooter, (x - 5, y, 0), "FIGHTING_WITHDRAWAL"), hold,
                                 engine.current_movement_grants())


def test_a_legal_declaration_is_checked_again_at_the_moment_of_the_shot(apart):
    # The goblins win initiative and Goblin 1 reaches Alho before her shot at Goblin 2.
    engine, source = engine_for(apart, faces=(3, 6))
    start_ammo = engine.ammunition_snapshot()
    play_round(engine, {"alho": ("ATTACK_MISSILE", "shortbow", G[1])}, moves=[MoveIntent(G[0], (2, 9, 0))])
    (lost,) = journal(engine, "NO_LEGAL_MISSILE_TARGET")
    assert lost.details["reason"] == "SHOOTER_ENGAGED_IN_MELEE" and lost.actor_id == "alho"
    assert lost.details["dice_consumed"] is lost.details["ammo_spent"] is False
    assert "is engaged in melee with" in lost.public_message
    untouched(engine, source, start_ammo)
    assert source.cursor == 2, "initiative only"


def test_the_same_shot_is_legal_when_it_comes_before_the_opponent_arrives(apart):
    engine, source = engine_for(apart, faces=(6, 3))
    play_round(engine, {"alho": ("ATTACK_MISSILE", "shortbow", G[1])}, moves=[MoveIntent(G[0], (2, 9, 0))])
    (shot,) = journal(engine, "MISSILE_RESOLVED")
    assert (shot.details["ammunition"]["before"], shot.details["ammunition"]["after"]) == (4, 3)
    assert engine.ammunition_snapshot()[BOW] == 3
    # Goblin 1 has now reached her: the next round's shot is refused.
    assert engine._engaging_opponents("alho") == (G[0],)
    with pytest.raises(UnsupportedRule):
        engine.preflight_attack("alho", "ATTACK_MISSILE", "shortbow")


def test_being_in_an_opponents_reach_is_enough(apart, monkeypatch):
    engine, _ = engine_for(apart)
    assert engine._engaging_opponents("alho") == ()
    monkeypatch.setattr(engine, "_melee_contact", lambda a, b: (a, b) == (G[3], "alho"))
    assert engine._engaging_opponents("alho") == (G[3],)


@pytest.mark.parametrize("why", ["dead", "withdrawn", "asleep"])
def test_an_opponent_that_cannot_fight_holds_nobody_in_melee(contact, why, monkeypatch):
    from types import SimpleNamespace
    engine, _ = engine_for(contact)
    assert engine._engaging_opponents("alho") == (G[0],)
    if why == "dead":
        engine._hp[G[0]] = 0
    elif why == "withdrawn":
        monkeypatch.setattr(engine, "_morale", SimpleNamespace(escaped_actor_ids=frozenset({G[0]})))
    else:
        rows = lambda ident: SimpleNamespace(active=[SimpleNamespace(code="ASLEEP")] if ident == G[0] else [])
        monkeypatch.setattr(engine, "_condition_state", SimpleNamespace(
            get_active=rows, named=lambda ident, *codes: tuple(c.code for c in rows(ident).active if c.code in codes)))
    assert engine._engaging_opponents("alho") == ()
    assert engine.preflight_attack("alho", "ATTACK_MISSILE", "shortbow").action == "ATTACK_MISSILE"


def test_an_allied_npc_follows_the_same_rule_and_is_told_why():
    fixture = ralt_battle(at={**CONTACT, "evro": (21, 14)}, equip=[("evro", "dagger", "Dagger")],
                          ammunition=[("evro", "dagger", 2)])
    engine, _ = engine_for(fixture)
    assert engine._engaging_opponents("evro") == (G[2],)
    (actor,) = plan_context(engine, ("evro",), human=False)["actors"]
    assert not [o for o in actor["options"] if o["action"] == "ATTACK_MISSILE"]
    assert [r["code"] for r in actor["attacks_refused_now"]] == ["SHOOTER_ENGAGED_IN_MELEE"]
    order = replace(row("evro", G[3], weapon="dagger", action="ATTACK_MISSILE", approach=False), provenance="AGENT")
    with pytest.raises(PlanError) as refused:
        validate_order(engine, order, allowed=("evro",), human=False)
    assert refused.value.code == "SHOOTER_ENGAGED_IN_MELEE"


def test_a_monster_archer_in_melee_cannot_shoot_either():
    from aidm.battle_registry import prepare_dice
    from aidm.combat.missile import missile_intent
    from aidm.combat.missile_fixtures import test_intentions as plans
    from aidm.combat.rules_reference import PrototypeReferenceProvider
    from aidm.combat.state import EquipmentRef
    from aidm.combat.test.test_missile import make

    def edit(f, scene):     # Orc 1, with a crossbow, stands 5 ft from Alho and Evro in this authored fixture
        force = f.definition.opposing_forces[0]
        foe = replace(force.side.members[0], equipped_items=(EquipmentRef("crossbow", "Crossbow", "synthetic"),),
                      wielded_weapon_ref="crossbow")
        d = replace(f.definition, opposing_forces=(replace(force, side=replace(
            force.side, members=(foe, *force.side.members[1:]))),))
        return (replace(f, definition=d, dice=prepare_dice(d, f.profile)),
                replace(scene, ammunition=(*scene.ammunition, ("orc-01", "crossbow", 2))))
    from aidm.combat.missile_fixtures import missile_test_battle
    f, _ = edit(*missile_test_battle())

    def intentions(rnd):
        foe = f.definition.opposing_forces[0].side.members[0]
        bolt = replace(missile_intent(PrototypeReferenceProvider(), foe, f.profile, "crossbow"), provenance="AGENT")
        return tuple(bolt if i.actor_id == "orc-01" else i for i in plans(f.definition, f.profile, rnd))
    engine, _ = make((3, 6, *([1] * 20)), edit=edit, plan=intentions)
    engine.next_decision()
    lost = [e for e in journal(engine, "NO_LEGAL_MISSILE_TARGET") if e.actor_id == "orc-01"]
    assert lost and lost[0].details["reason"] == "SHOOTER_ENGAGED_IN_MELEE"
    assert engine.ammunition_snapshot()[("orc-01", "crossbow")] == 2


def test_an_unseen_opponent_is_never_revealed_by_a_refused_declaration():
    fixture = ralt_battle(at=CONTACT, lit=True)
    engine, _ = engine_for(fixture)
    # The lantern is the only light: without it the party sees nothing.
    from aidm.bookkeeper.light_tools import LightToolbox, ToolRole, LightProposal
    report = LightToolbox(engine, role=ToolRole.PLAYER, actors=("alho",), namespace="t").run(
        (LightProposal("EXTINGUISH", "alho", "alho-lantern", None, "out"),), text="out")
    assert report.refusal is None, report
    assert engine._engaging_opponents("ralt") == (G[1],) and engine._engaging_opponents("ralt", known_only=True) == ()
    assert engine.attack_refusal("ralt", "ATTACK_MISSILE", "dagger") is None
    text = engine._engaged_text(engine._actors["ralt"], (G[1],))
    assert text == "Ralt is engaged in melee and cannot shoot or throw a weapon"


# --- the conversation: what the player is told ----------------------------------------------------------------------

class Table:
    """The real web app on one battle, with a scripted DM-01 and CB-01 and holding NPCs."""

    def __init__(self, fixture, replies, plans=(), faces=(6, 3)):
        lit = fixture.lighting is not None
        self.dm = DMTransport([{**r, **({"light_commands": r.get("light_commands", [])} if lit else {})} for r in replies])
        self.plan = Planning(plans)
        self.svc, self.dice = service(fixture, faces=faces, conversation_agent=self.dm.agent(),
                                      party_plan_agent=self.plan.agent())
        self.app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                                   combat_session_handler=self.svc)
        self.fixture, self.turn = fixture, 0

    def __enter__(self):
        self.http = TestClient(self.app)
        self.client = self.http.__enter__()
        self.view = start(self.client, self.fixture)
        return self

    def __exit__(self, *exc):
        self.http.__exit__(*exc)

    def say(self, text):
        self.turn += 1
        reply = declare(self.client, self.view, text, ident=f"say-{self.turn}")
        self.view = reply["combat"]
        return reply

    @property
    def engine(self):
        return self.svc._sessions["s1"].engine

    def facts(self, call):
        return json.loads(self.dm.calls[call]["input"])["facts"]

    @property
    def question(self):
        return (self.view["next_decision"] or {}).get("prompt")


SWITCH = "Alho switches to her shortbow and shoots Goblin 1. Sho-Rembo holds position. Ralt holds."
HOLDS = (row("sho-rembo", None, action="HOLD", approach=False), row("ralt", None, action="HOLD", approach=False))


def switch_and_shoot():
    return dm_action(update("alho", "Alho switches to her shortbow and shoots Goblin 1", weapon="shortbow",
                            weapon_quote="shortbow", ordinary=True, target=G[0]),
                     update("sho-rembo", "Sho-Rembo holds position"), update("ralt", "Ralt holds"))


def lights(reply, command, quote):
    return {**reply, "light_commands": [{"command": command, "actor_id": "alho", "source_id": "alho-lantern",
                                         "to_actor_id": None, "quote": quote}]}


@pytest.fixture(scope="module")
def lit():
    return ralt_battle(lit=True)


def test_combat_012_the_order_stands_and_goes_ahead_when_the_lantern_is_dropped(lit):
    drop = "Alho drops the lantern."
    # CB-01 answers the second message with the very sentence BON received; it can no longer reach the player.
    stale = proposal(status="CLARIFY", focus="alho",
                     message="Alho has already dropped the lantern, but her flail still occupies one hand.")
    with Table(lit, [switch_and_shoot(), lights(dm_action(update("alho", "Alho drops the lantern")), "DROP", drop[:-1])],
               [proposal(*HOLDS, status="CLARIFY", focus="alho", message="made-up reason"), stale]) as table:
        first = table.say(SWITCH)
        assert first["combat"]["current_round"] == 1 and table.dice.cursor == 0
        assert table.question == ("Alho needs both hands for the Shortbow and is carrying: Lantern. "
                                  "What does Alho do instead?"), "the genuine conflict, in the host's words"
        assert {o.actor_id for o in table.svc._sessions["s1"].round_draft} == {"sho-rembo", "ralt"}, "others are kept"
        done = table.say(drop)
        assert done["combat"]["current_round"] == 2, done
        assert table.plan.calls[1]["clarification"]["question"] is None, "the old question is not argued with again"
        accepted = {o.actor_id: o for o in table.svc._sessions["s1"].round_history[0][1]}
        assert (accepted["alho"].action, accepted["alho"].weapon_ref, accepted["alho"].target_id) == (
            "ATTACK_MISSILE", "shortbow", G[0])
        assert accepted["ralt"].action == accepted["sho-rembo"].action == "HOLD"
        assert len(journal(table.engine, "MISSILE_RESOLVED")) == 1 and table.engine.ammunition_snapshot()[BOW] == 3
        assert "flail" not in json.dumps(done["message"] if "message" in done else "")
        assert table.engine._wielded_refs["alho"] == "shortbow", "the choice persists into the next round"
        assert table.engine.preflight_attack("alho", "ATTACK_MISSILE", "shortbow").hands_required == 2


def test_combat_012_facts_count_the_hands_with_the_chosen_weapon(lit):
    with Table(lit, [lights(dm_action(update("alho", "Alho drops the lantern and holds"),
                                      update("sho-rembo", "Sho holds"), update("ralt", "Ralt holds")),
                            "DROP", "Alho drops the lantern"), switch_and_shoot()],
               [proposal(row("alho", None, action="HOLD", approach=False), *HOLDS), proposal(*HOLDS)],
               faces=(6, 3, 6, 3)) as table:
        table.say("Alho drops the lantern and holds. Sho holds. Ralt holds.")
        assert table.say(SWITCH)["combat"]["current_round"] == 3
        before, after = table.facts(0), table.facts(1)
        weapons = lambda facts: {e["weapon_ref"]: e for e in facts["intent_scope"]["actors"][0]["equipped"]}
        assert weapons(before)["shortbow"] == {"weapon_ref": "shortbow", "label": "Shortbow", "hands_needed": 2,
                                               "fits_hands_now": False}
        assert weapons(after)["shortbow"]["fits_hands_now"] is True, "the flail she holds never counts against the bow"
        assert "hands_needed" not in weapons(after)["plate"]
        assert after["lighting"]["actors"]["alho"]["hands_counted_with_weapon"] == "flail"
        packet = table.plan.calls[1]["actors"][0]
        assert packet["replaces_wielded_ref"] == "flail" and packet["authorized_weapon_ref"] == "shortbow"
        assert packet["lighting"]["hands"] == {"available": 2, "taken_by_equipment": 2, "taken_by_carried_lights": 0,
                                               "free": 0}


def test_a_new_instruction_with_the_light_command_replaces_the_refused_order(lit):
    words = "Alho drops the lantern and holds."
    with Table(lit, [switch_and_shoot(),
                     lights(dm_action(update("alho", "Alho drops the lantern and holds")), "DROP", "Alho drops the lantern")],
               [proposal(*HOLDS), proposal(row("alho", None, action="HOLD", approach=False))]) as table:
        table.say(SWITCH)
        assert table.say(words)["combat"]["current_round"] == 2
        assert not journal(table.engine, "MISSILE_RESOLVED") and table.engine.ammunition_snapshot()[BOW] == 4


@pytest.mark.parametrize("target", [G[0], G[3]])
def test_combat_013_the_player_is_asked_with_the_true_reason_and_the_others_keep_their_orders(contact, target):
    name = {G[0]: "Goblin 1", G[3]: "Goblin 4"}[target]
    text = f"Alho shoots {name} with her shortbow. Sho-Rembo holds. Ralt holds."
    again = "Alho fights Goblin 1 with her flail."
    with Table(contact, [dm_action(update("alho", f"Alho shoots {name} with her shortbow", weapon="shortbow",
                                          weapon_quote="shortbow", ordinary=True, target=target),
                                   update("sho-rembo", "Sho-Rembo holds"), update("ralt", "Ralt holds")),
                         dm_action(update("alho", again[:-1], weapon="flail", weapon_quote="flail", ordinary=True,
                                          target=G[0]))],
               # The planner invents a substitute attack; it is not accepted in place of the refused one.
               [proposal(row("alho", G[0]), *HOLDS), proposal()]) as table:
        engine = table.engine
        foe = engine._actors[G[0]].display_name
        table.say(text)
        assert table.question == (f"Alho is engaged in melee with {foe} and cannot shoot or throw a weapon. "
                                  "What does Alho do instead?")
        assert table.dice.cursor == 0 and engine.ammunition_snapshot()[BOW] == 4
        assert table.say(again)["combat"]["current_round"] == 2
        assert [e.actor_id for e in journal(engine, "MELEE_RESOLVED")] == ["alho"]


def test_when_everybody_else_is_settled_the_refusal_needs_no_model_call(contact):
    engine, _ = engine_for(contact)

    class NoModel:
        def propose_plan(self, **kwargs):
            raise AssertionError("Python already knows the reason")
    held = HOLDS
    p = ask_plan(NoModel(), engine, text="Alho shoots.", required=("alho", "sho-rembo", "ralt"), draft=held,
                 authorized_weapons={"alho": "shortbow"}, ordinary_attacks={"alho": G[3]}, addressed_actors={"alho"})
    assert p.status == "CLARIFY" and p.clarify_actor == "alho" and p.orders == held
    # Nor when nobody spoke for the others and the DM found an order in every word.
    asked = dict(text="Alho shoots.", required=("alho", "sho-rembo", "ralt"), authorized_weapons={"alho": "shortbow"},
                 ordinary_attacks={"alho": G[3]}, addressed_actors={"alho"})
    p = ask_plan(NoModel(), engine, **asked, fully_read=True)
    assert (p.status, p.clarify_actor, p.orders) == ("CLARIFY", "alho", ()) and "instead?" in p.message
    with pytest.raises(AssertionError, match="already knows"):              # some words are left: the planner has to read them
        ask_plan(NoModel(), engine, **asked)


def test_repeating_last_rounds_shot_from_inside_a_melee_is_refused_with_the_reason(apart):
    from aidm.combat.test.test_sensible_intentions import continuation
    with Table(apart, [dm_action(update("alho", "Alho shoots Goblin 1 with her shortbow", weapon="shortbow",
                                        weapon_quote="shortbow", ordinary=True, target=G[0]),
                                 update("sho-rembo", "Sho holds"), update("ralt", "Ralt holds")),
                       dm_action(*(continuation(a, "Same again") for a in ("alho", "sho-rembo", "ralt")))],
               [proposal(*HOLDS)]) as table:
        table.say("Alho shoots Goblin 1 with her shortbow. Sho holds. Ralt holds.")
        engine = table.engine
        graph = engine.spatial_provider         # between the rounds Goblin 1 has come up to her
        now = graph.snapshot()
        graph.replace_scene(replace(now, graph_snapshot_version=now.graph_snapshot_version + 1, nodes=tuple(
            replace(n, x_ft=2, y_ft=9) if n.entity_id == G[0] else n for n in now.nodes)), graph._scene,
            expected_version=now.graph_snapshot_version)
        table.say("Same again")
        assert "is engaged in melee with" in table.question and engine.ammunition_snapshot()[BOW] == 3


# --- Ralt -----------------------------------------------------------------------------------------------------------

def test_the_party_of_four_is_an_extra_battle_and_the_others_are_unchanged():
    query, base, config = ralt_inputs()
    without = {k: v for k, v in config.items() if k != "movement_review_ralt"}
    _, results = prepare_reviewed_battles(query, config)
    sources = tuple(r.fixture for r in results)
    before, after = (prepare_playable_fixtures(query, c, sources) for c in (without, config))
    assert after[:-1] == before and [f.fixture_id for f in after[-1:]] == [RALT_FIXTURE_ID]
    assert all(len(f.definition.party.members) == 3 for f in before)
    fixture = after[-1]
    assert fixture.status == "READY" and "Ralt" in fixture.display_label
    ralt = fixture.definition.party.members[3]
    assert {a.name: a.source_value for a in ralt.ability_scores} == dict(STR=11, INT=18, WIS=7, CON=9, DEX=14, CHA=10)
    assert (ralt.hp_current, ralt.hp_max, ralt.class_level_ref, ralt.sex.value, ralt.source_ref) == (
        4, 4, "human.magic-user.1", CharacterSex.MALE.value,
        "characters.Character:Ralt:2026-10-18")
    assert (ralt.unarmoured_base_ac, ralt.prepared_spells, ralt.controller.value) == (9, ("MAGIC_MISSILE",), "HUMAN")
    ac, parts = fixture.rules_snapshot.effective_ac(ralt, fixture.profile)
    assert ac == 8 and [p.amount for p in parts] == [9, -1], "base AC 9, Dexterity 14"
    # Dagger proficiency is narrative only: nothing beyond Dexterity, range and cover ever reaches a throw.
    assert fixture.rules_snapshot.missile_modifier(ralt).amount == 1
    assert fixture.rules_snapshot.strength_modifier(ralt, "MELEE_TO_HIT").amount == 0


def test_every_committed_throw_uses_one_dagger_hit_or_miss_until_none_is_left(apart):
    # rounds: initiative 6-3 then one d20 per throw and, on a hit, one d4; the goblins stand still
    faces = (6, 3, 2, 6, 3, 19, 1, 6, 3, 2, 6, 3, 2)
    engine, source = engine_for(apart, faces=faces)
    seen = []
    for n, left in enumerate((3, 2, 1, 0)):
        play_round(engine, {"ralt": ("ATTACK_MISSILE", "dagger", G[1])}, ident=f"throw{n}")
        seen.append(journal(engine, "MISSILE_RESOLVED")[-1].details)
        assert engine.ammunition_snapshot()[DAGGER] == left
    assert [d["hit"] for d in seen] == [False, True, False, False]
    assert [(d["ammunition"]["before"], d["ammunition"]["after"]) for d in seen] == [(4, 3), (3, 2), (2, 1), (1, 0)]
    shot = seen[0]
    assert (shot["range_band"], shot["line_of_sight"], shot["cover_penalty"], shot["target_immobile"],
            shot["shooter_engaged_in_melee"]) == ("LONG", True, 0, False, False)
    assert [c["amount"] for c in shot["hit_components"]] == [1, -1, 0], "Dexterity, long range, cover"
    # The last dagger is thrown: he can neither throw nor stab, and nothing pretends he still holds one.
    for action in ("ATTACK_MISSILE", "ATTACK_MELEE"):
        with pytest.raises(UnsupportedRule):
            engine.preflight_attack("ralt", action, "dagger")
        assert engine.attack_refusal("ralt", action, "dagger").code == "OUT_OF_AMMUNITION"
    me = next(r for r in engine.player_query_actors() if r["actor_id"] == "ralt")
    assert me["ammunition"] == [{"weapon": "Dagger", "remaining": 0, "thrown": True}]
    assert "wielded_weapon" not in me and me["known_equipped_items"] == []


def test_a_dagger_used_in_melee_is_not_spent_and_an_impossible_throw_costs_nothing(contact, apart):
    stab = row("ralt", G[1], weapon="dagger", approach=False)
    with Table(contact, [dm_action(update("ralt", "Ralt stabs Goblin 2", ordinary=True, target=G[1]))],
               [proposal(row("alho", None, action="HOLD", approach=False), HOLDS[0], stab)]) as table:
        assert table.say("Ralt stabs Goblin 2.")["combat"]["current_round"] == 2
        assert [e.actor_id for e in journal(table.engine, "MELEE_RESOLVED")] == ["ralt"]
        assert table.engine.ammunition_snapshot()[DAGGER] == 4
    engine, source = engine_for(apart)
    legal = engine.legal_intent_targets(engine.preflight_attack("ralt", "ATTACK_MISSILE", "dagger"))
    assert G[1] in legal and G[0] not in legal and G[2] not in legal, "in range; 30.4 ft; Evro is in the way"
    assert source.cursor == 0 and engine.ammunition_snapshot()[DAGGER] == 4


def test_the_start_positions_serve_bons_line_of_sight_cases(apart):
    engine, _ = engine_for(apart)
    facts = engine.spatial_provider.get_facts
    over_sho, behind_evro = facts("alho", G[1]), facts("ralt", G[2])
    assert over_sho.has_line_of_sight is True and over_sho.cover_classification == "NONE"
    assert behind_evro.has_line_of_sight is False
    y = {n.entity_id: (n.x_ft, n.y_ft) for n in engine.spatial_provider.snapshot().nodes}
    assert y["alho"][1] == y["sho-rembo"][1] == y[G[1]][1] and y["alho"][0] < y["sho-rembo"][0] < y[G[1]][0]
    assert facts(G[1], "alho").has_line_of_sight is not None, "the reverse direction is its own fact"


def test_words_decide_between_throwing_and_stabbing(contact, apart):
    def one(fixture, planned, text="Ralt throws a dagger at Goblin 2."):
        holds = (row("alho", None, action="HOLD", approach=False), HOLDS[0])
        return Table(fixture, [dm_action(update("ralt", text[:-1], ordinary=True, target=G[1]))], [proposal(planned, *holds)])
    throw = row("ralt", G[1], weapon="dagger", action="ATTACK_MISSILE", approach=False)
    with one(apart, throw) as table:
        assert table.say("Ralt throws a dagger at Goblin 2.")["combat"]["current_round"] == 2
        assert table.engine.ammunition_snapshot()[DAGGER] == 3
    with one(contact, throw) as table:      # in melee: asked, never turned into a stab
        table.say("Ralt throws a dagger at Goblin 2.")
        assert table.question.startswith("Ralt is engaged in melee with") and table.dice.cursor == 0
        assert table.engine.ammunition_snapshot()[DAGGER] == 4


def test_the_player_can_see_what_is_left_and_that_no_spell_can_be_cast(lit):
    with Table(lit, [], []) as table:
        ralt = next(c for c in table.view["geoviewer"]["combatants"] if c["actor_id"] == "ralt")
        assert ralt["counter"] == "ralt" and counter_image("ralt") is not None
        assert ralt["details"]["ammunition"] == [{"weapon": "Dagger", "remaining": 4}]
        assert ralt["details"]["engaged_with"] == []
        assert ralt["details"]["armor_class"] == 8 and ralt["details"]["character_class"] == "Magic-User"
        assert table.engine.sight_of("ralt", G[1]).visible is True, "he is in the lighting model"
    from aidm.dm.combat_queries import facts_for
    engine, _ = engine_for(lit)
    facts = facts_for(engine.player_query_actors(), party_side=engine.definition.party.side.side_id, pending_actor=None,
                      allowed_targets=(), round_index=1)
    assert facts["actor:ralt"]["prepared_spells"] == ["MAGIC_MISSILE"]
    assert facts["actor:ralt"]["spells_can_be_cast_now"] is False
    assert "ammunition_left" not in facts["actor:evro"] and "prepared_spells" not in facts["actor:alho"]


def test_the_bookkeeper_keeps_the_count_and_never_refills_it(lit):
    engine, _ = engine_for(lit, faces=(6, 3, 2))
    play_round(engine, {"ralt": ("ATTACK_MISSILE", "dagger", G[1])})
    keeper = engine.bookkeeper
    assert keeper.munitions() == {BOW: 4, DAGGER: 3}
    with pytest.raises(ValueError):
        keeper.record_munitions({DAGGER: 4})
    keeper.record_munitions({DAGGER: 1})
    # A later fight of the same expedition starts from what is left, not from the review's stock.
    engine._ammo = {BOW: 4, DAGGER: 4}
    carried = keeper.munitions()
    assert {k: carried.get(k, n) for k, n in engine._ammo.items()} == {BOW: 4, DAGGER: 1}


def test_the_private_trace_records_the_evidence_bon_needs(apart, contact, monkeypatch):
    from aidm.combat.engine import CombatEngine
    rows = []
    original = CombatEngine._shot_record
    monkeypatch.setattr(CombatEngine, "_shot_record", lambda self, *a: rows.append(original(self, *a)))
    engine, _ = engine_for(apart, faces=(6, 3, 2))
    play_round(engine, {"ralt": ("ATTACK_MISSILE", "dagger", G[1])})
    engine, _ = engine_for(apart, faces=(3, 6))
    play_round(engine, {"alho": ("ATTACK_MISSILE", "shortbow", G[1])}, moves=[MoveIntent(G[0], (2, 9, 0))])
    shot, refused = rows
    assert shot["outcome"] == "RESOLVED" and shot["ammunition"]["before"] == 4 and shot["ammunition"]["after"] == 3
    assert {"distance_ft", "range_band", "hit_components", "hit_roll", "target_immobile", "line_of_sight", "graph_version",
            "rules_profile", "positions_ft", "remaining_ammunition"} <= set(shot)
    assert shot["positions_ft"]["ralt"] == [4, 25, 0]
    assert refused["outcome"] == "REFUSED" and refused["ammo_spent"] is refused["dice_consumed"] is False
    assert refused["remaining_ammunition"] == {"shortbow": 4}


# --- Ralt's review file ---------------------------------------------------------------------------------------------

def test_ralt_is_not_playable_until_his_dimensions_are_approved_in_the_database():
    query, _, config = ralt_inputs(fault="no approved height")
    with pytest.raises(CatalogueError):
        battles(config, reader=query)


@pytest.mark.parametrize("fault", ["no scene receipt", "no date", "unknown spell", "no spells", "armour", "monster ammo",
                                   "no position", "other source", "no review of shots"])
def test_an_incomplete_or_wrong_ralt_review_is_refused(fault):
    def edit(r):
        ralt = r["actors"]["ralt"]
        if fault == "no scene receipt": r["scene_review_ref"] = None
        if fault == "no date": ralt["appearance_record_date"] = None
        if fault == "unknown spell": ralt["prepared_spells"] = ["SLEEP"]
        if fault == "no spells": ralt.pop("prepared_spells")
        if fault == "armour": ralt["equipment"].append({"item_ref": "plate", "label": "Plate mail"})
        if fault == "monster ammo": r["missile"]["ammunition"][0]["actor_id"] = G[0]
        if fault == "no position": r["positions"].pop("ralt")
        if fault == "other source": r["source_id"] = "S12"
        if fault == "no review of shots": r["missile"]["ordinary_character_shot_review_ref"] = None
    with pytest.raises((ValueError, TypeError)):
        battles(edit=edit)


def test_the_draft_approves_nothing_and_changes_nothing_else(tmp_path, capsys):
    _, _, config = ralt_inputs()
    config.pop("movement_review_ralt")
    before = deepcopy(config)
    draft = draft_ralt_review(config)
    review = draft.pop("movement_review_ralt")
    assert draft == before == config
    assert review["scene_review_ref"] is review["party_review_ref"] is None
    assert review["missile"]["ordinary_character_shot_review_ref"] is None
    assert review["actors"]["ralt"]["appearance_record_date"] is review["actors"]["ralt"]["mock_encumbrance_ref"] is None
    assert {"actor_id": "ralt", "weapon_ref": "dagger", "count": 4} in review["missile"]["ammunition"]
    source, out = tmp_path / "r.json", tmp_path / "o.json"
    source.write_text(json.dumps(config), encoding="utf-8")
    assert draft_main(["--review", str(source), "--output", str(out), "--ralt"]) == 0
    assert "movement_review_ralt" in json.loads(out.read_text(encoding="utf-8"))
    assert draft_main(["--review", str(out), "--output", str(tmp_path / "p.json"), "--ralt"]) == 1
    with pytest.raises(NotPlayable):
        draft_ralt_review({"movement_review": None})


def test_the_mandatory_spatial_check_covers_ralt_once_his_review_is_present():
    from aidm.spatial_config import SpatialDataRequired, spatial_issues
    query, base, config = ralt_inputs()
    assert spatial_issues(config) == ()
    assert spatial_issues({k: v for k, v in config.items() if k != "movement_review_ralt"}) == ()
    _, results = prepare_reviewed_battles(query, config)
    sources = tuple(r.fixture for r in results)
    for edit, expected in (
            (lambda r: r.update(scene_review_ref=None), "SPATIAL_APPROVAL_MISSING movement_review_ralt.scene_review_ref"),
            (lambda r: r["positions"].pop("ralt"), "SPATIAL_POSITION_MISSING movement_review_ralt.positions.ralt"),
            (lambda r: r["actors"]["ralt"].update(appearance_record_date=None),
             "SPATIAL_REVIEW_REJECTED movement_review_ralt")):
        broken = deepcopy(config)
        edit(broken["movement_review_ralt"])
        with pytest.raises(SpatialDataRequired) as caught:
            prepare_playable_fixtures(query, broken, sources)
        assert str(caught.value) == expected


def test_the_chat_page_offers_ralts_battle_beside_the_six_and_starts_it():
    fixtures = battles()
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(),
                          combat_session_handler=service(*fixtures)[0])
    with TestClient(app) as client:
        page = client.get("/chat")
        assert page.status_code == 200
        for fixture in fixtures:
            assert page.text.count(f'<option value="{fixture.fixture_id}">') == 1
        assert "B1 S25 with Ralt (party of four)" in page.text
        ralt = next(f for f in fixtures if f.fixture_id == RALT_FIXTURE_ID)
        view = start(client, ralt)
        assert "ralt" in {c["actor_id"] for c in view["geoviewer"]["combatants"]}

"""DES-004.3.11: intra-round target reassessment and player replacement decision.

Offline and deterministic. Dice, geometry and rules are real; the plan model is
a scripted double that names targets exactly as a player or the model would.
Nothing here encodes a character, species or coordinate: every scene is built
from generic actors so the same rule is exercised on both sides.
"""
from contextlib import contextmanager
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat.engine import (CombatCommand, CombatEngine, CombatError, SurpriseKind,
                                SurpriseResult)
from aidm.combat.fixtures import canonical_computed_scene
from aidm.combat.missile import MissileScene
from aidm.combat.missile_fixtures import missile_test_battle
from aidm.combat.party_plan import MovementOrder, order_dict
from aidm.combat.session import CombatSessionService, parse_replacement_reply
from aidm.combat.state import Controller, EquipmentRef
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.combat.test.test_movement_generality import (
    OfferedOptionsTransport, SemanticTransport, general_battle)
from aidm.combat.test.test_party_plan import NarrationPolicy, declare, start
from aidm.config import load_config
from aidm.movement import MoveIntent, MovementAllowance
from aidm.web.app import create_chat_app

# Initiative: first die is the party's side. (6,3) party acts first, (3,6) the foes.
PARTY_FIRST, FOES_FIRST, TIE = (6, 3), (3, 6), (4, 4)
HIT, DMG1, MISS = 20, 1, 1


def melee_scene(n_party, n_foes, points, *, hp=None, human=("exp-0",), diameters=None, rates=(20, 15)):
    """Generic open room: exact positions, HP and controllers, no names baked in."""
    fixture, allowance = general_battle(n_party, n_foes, 5, (5, 5), rates)
    d = fixture.definition
    hp = hp or {}
    party = replace(d.party, side=replace(d.party.side, members=tuple(
        replace(a, hp_current=hp.get(a.encounter_actor_id, a.hp_current),
                controller=Controller.HUMAN if a.encounter_actor_id in human else Controller.AGENT)
        for a in d.party.members)))
    force = d.opposing_forces[0]
    force = replace(force, side=replace(force.side, members=tuple(
        replace(a, hp_current=hp.get(a.encounter_actor_id, a.hp_current))
        for a in force.side.members)))
    ground = d.battleground
    snapshot = replace(ground.spatial_snapshot, nodes=tuple(
        replace(n, x_ft=points[n.entity_id][0], y_ft=points[n.entity_id][1])
        for n in ground.spatial_snapshot.nodes))
    diameters = diameters or {}
    scene = replace(ground.computed_scene, actors=tuple(
        replace(f, d1_ft=diameters[f.actor_id], d2_ft=diameters[f.actor_id])
        if f.actor_id in diameters else f for f in ground.computed_scene.actors))
    fixture = replace(fixture, definition=replace(d, party=party, opposing_forces=(force,),
        battleground=replace(ground, spatial_snapshot=snapshot, computed_scene=scene)))
    return fixture, allowance


class NamedOrders(OfferedOptionsTransport):
    """Scripted plan: each actor attacks the target named in `targets` (melee)."""

    def __init__(self, targets, *, target_only=()):
        super().__init__()
        self.targets = targets
        self.target_only = set(target_only)

    def __call__(self, body, key, timeout):
        ctx = json.loads(json.loads(body)["input"])
        self.contexts.append(ctx)
        human = ctx["request"]["operation"] == "HUMAN"
        orders = []
        for row in ctx["actors"]:
            ident = row["actor_id"]
            chosen = self.targets[ident]
            if chosen is None:
                orders.append(order_dict(MovementOrder(ident, "HOLD", None, None,
                    "EXPLICIT" if human else "AGENT", None, None,
                    tactical_reason="Guard current position."), movement_enabled=True))
                continue
            opt = next(o for o in row["options"] if o["action"] == "ATTACK_MELEE")
            assert chosen in opt["currently_legal_targets" if human else "attack_eligible_pre_move_ids"]
            orders.append(order_dict(MovementOrder(ident, "ATTACK_MELEE", opt["weapon_ref"], chosen,
                "EXPLICIT" if human else "AGENT", None, None,
                target_only=ident in self.target_only), movement_enabled=True))
        response = {"status": "PLAN", "orders": orders, "clarify_actor": None, "message": None}
        return {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(response)}]}]}


class Play:
    def __init__(self, client, svc, dice, policy, transport, fixture):
        self.client, self.svc, self.dice, self.policy = client, svc, dice, policy
        self.transport, self.fixture = transport, fixture
        self.view = None
        self.reply = None
        self.n = 0

    @property
    def engine(self):
        return self.svc._sessions["s1"].engine

    @property
    def active(self):
        return self.svc._sessions["s1"]

    def begin(self):
        self.view = start(self.client, self.fixture)
        return self.view

    def say(self, text, *, speaker=None, **changes):
        self.n += 1
        if speaker is None:
            self.reply = declare(self.client, self.view, text, ident=f"a{self.n}", **changes)
        else:
            d = self.view["next_decision"]
            response = self.client.post("/api/turn", json={"session_id": "s1", "message": text,
                "speaker_actor_id": speaker, "correlation_id": f"corr-a{self.n}",
                "combat": {"kind": "DECLARE", "encounter_id": self.view["encounter_id"],
                    "actor_id": d["actor_id"], "decision_token": d["decision_token"],
                    "expected_encounter_version": self.view["state_version"],
                    "client_action_id": f"a{self.n}", "log_since_sequence": self.view["log_next_cursor"]}})
            assert response.status_code == 200, response.text
            self.reply = response.json()
        if self.reply.get("combat"):
            self.view = self.reply["combat"]
        return self.reply

    def kinds(self, kind):
        return [x for x in self.engine.journal() if x.kind == kind]

    @property
    def prompt(self):
        return self.view.get("next_decision")

    def frozen(self):
        e = self.engine
        return (e.snapshot(), len(e.journal()), self.dice.cursor, e.version,
                e.pending_replacement(), set(self.active.seen_actions))


@contextmanager
def play(fixture, allowance, transport, dice, **service_options):
    source = FixedRollSource(dice)
    policy = NarrationPolicy()
    svc = CombatSessionService(whole_party=True, party_plan_agent=transport.agent(),
        intent_policy=policy, roll_source_factory=lambda: source, battle_fixtures=(fixture,),
        movement_allowance_factory=allowance, **service_options)
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}),
        logger=FakeLogger(), combat_session_handler=svc)
    with TestClient(app) as client:
        session = Play(client, svc, source, policy, transport, fixture)
        session.begin()
        yield session


# Two PCs against two foes, everyone in exact footprint contact with the actor
# it will face; exp-0 kills the 1 HP creature that both PCs named.
ROOM = {"exp-0": (0, 0), "exp-1": (0, 6), "wild-0": (4, 3), "wild-1": (-4, 3)}
KILL_FIRST = (*PARTY_FIRST, HIT, DMG1, *([MISS] * 8))


def casualty_room(**kw):
    kw.setdefault("hp", {"wild-0": 1, "exp-1": 1})
    kw.setdefault("human", ("exp-0", "exp-1"))
    return melee_scene(2, 2, ROOM, **kw)


PC_TARGETS = {"exp-0": "wild-0", "exp-1": "wild-0", "wild-0": "exp-1", "wild-1": "exp-1"}


# ---------------------------------------------------------------------------
# The player is asked, answers, and the SAME phase, actor and cursor resume.
# ---------------------------------------------------------------------------
REPLIES = [
    ("Creature 1", "TARGET", "wild-1"),
    ("wild-1", "TARGET", "wild-1"),
    ("Attack Creature 1 instead.", "TARGET", "wild-1"),
    ("1", "TARGET", "wild-1"),
    ("nearest", "NEAREST", "wild-1"),
    ("Attack the closest enemy please", "NEAREST", "wild-1"),
    ("forfeit", "FORFEIT", None),
    ("skip the attack", "FORFEIT", None),
]


@pytest.mark.parametrize("text,choice,selected", REPLIES)
def test_pc_with_a_lost_target_is_asked_then_resumes_at_the_same_cursor(text, choice, selected):
    fixture, allowance = casualty_room()
    transport = NamedOrders(PC_TARGETS)
    with play(fixture, allowance, transport, KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        e = p.engine
        calls = len(transport.contexts)
        # Paused at the checkpoint: nothing was rolled, moved or re-declared.
        assert p.view["current_round"] == 1 and not e._blocked_reason
        assert p.reply["status"] == "NEEDS_PLAYER_INPUT"
        d = p.prompt
        assert d["input_kind"] == "REPLACEMENT_TARGET" and d["actor_id"] == "exp-1"
        assert d["allowed_targets"] == ["wild-1"] and d["input_label"] == "Explorer 1:"
        assert "Creature 0" in d["prompt"] and "Creature 1 (5 ft)" in d["prompt"]
        assert [x.actor_id for x in p.kinds("MELEE_RESOLVED")] == ["exp-0"]
        assert p.dice.cursor == 4 and e.status().value == "NEEDS_PLAYER_INPUT"
        required = p.kinds("REPLACEMENT_TARGET_REQUIRED")
        assert len(required) == 1 and required[0].actor_id == "exp-1" and required[0].phase == "MELEE"
        assert required[0].details["reason"] == "TARGET_DEFEATED"
        assert required[0].details["original_target_id"] == "wild-0"
        assert required[0].details["candidates"] == [{"target_id": "wild-1", "distance_ft": 5.0}]
        assert required[0].details["dice_consumed"] is False
        assert "Creature 0 has fallen" in required[0].public_message
        assert not p.kinds("MOVEMENT_RESOLVED")
        pending = e.pending_replacement()
        assert pending.token == d["decision_token"] and pending.actor_id == "exp-1"

        p.say(text)
        assert p.view["current_round"] == 2 and not e._blocked_reason, p.reply
        assert e.pending_replacement() is None
        resolved = p.kinds("REPLACEMENT_TARGET_RESOLVED")
        assert len(resolved) == 1 and resolved[0].details["choice"] == choice
        assert resolved[0].details["selected_target_id"] == selected
        assert resolved[0].details["private_original_player_text"] == text
        hits = {x.actor_id: x.details["target_id"] for x in p.kinds("MELEE_RESOLVED")}
        assert hits["exp-0"] == "wild-0"
        if selected is None:
            assert "exp-1" not in hits and p.dice.cursor == 5
            forfeit = p.kinds("ATTACK_FORFEITED")
            assert len(forfeit) == 1 and forfeit[0].details["dice_consumed"] is False
            assert forfeit[0].details["reason"] == "PLAYER_CHOSE_FORFEIT"
        else:
            assert hits["exp-1"] == selected and p.dice.cursor == 6
            assert not p.kinds("ATTACK_FORFEITED")
        # The creature-1 attack on the surviving PC still happens exactly once.
        assert [x.actor_id for x in p.kinds("MELEE_RESOLVED")].count("wild-1") == 1
        assert len(p.kinds("MELEE_RESOLVED")) == len(hits)
        # No second plan, new movement or re-declaration.
        assert len(transport.contexts) == calls == 2
        assert not p.kinds("MOVEMENT_RESOLVED")
        assert p.view["clock"]["completed_combat_rounds"] == 1


def test_replacement_attack_uses_the_chosen_targets_own_rules_and_hp():
    """The substituted attack is a real attack on the chosen target: hit, damage and death."""
    fixture, allowance = casualty_room(hp={"wild-0": 1, "wild-1": 1, "exp-1": 8})
    # exp-0 kills creature 0; exp-1 (asked) hits and kills creature 1; creature 1
    # is gone before it acts, so the foes' phase has no attacker left.
    dice = (*PARTY_FIRST, HIT, DMG1, HIT, DMG1, *([MISS] * 4))
    with play(fixture, allowance, NamedOrders(PC_TARGETS), dice) as p:
        p.say("Attack the named opponent.")
        p.say("Creature 1")
        e = p.engine
        assert e._is_dead("wild-1") and e._is_dead("wild-0")
        assert p.view["outcome"] is not None or p.view["current_round"] in (1, 2)
        assert [x.actor_id for x in p.kinds("MELEE_RESOLVED")] == ["exp-0", "exp-1"]
        assert p.dice.cursor == 6


# ---------------------------------------------------------------------------
# Invalid replies change nothing and ask the very same decision again.
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "banana", "Creature 0", "attack the dead one", "Explorer 0", "both of them",
    "hit Creature 1 with the flail and then retreat", "7", "wild-9"])
def test_invalid_reply_keeps_the_same_pending_decision_and_changes_nothing(text):
    fixture, allowance = casualty_room()
    with play(fixture, allowance, NamedOrders(PC_TARGETS), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        before, prompt = p.frozen(), dict(p.prompt)
        p.say(text)
        assert p.reply["status"] == "NEEDS_PLAYER_INPUT"
        assert p.prompt["decision_token"] == prompt["decision_token"]
        assert p.prompt["actor_id"] == "exp-1" and p.prompt["input_kind"] == "REPLACEMENT_TARGET"
        assert p.prompt["allowed_targets"] == ["wild-1"]
        assert p.frozen() == before
        assert "No attack was resolved" in p.reply["message"] or "Name a replacement" in p.reply["message"]
        # And the right answer still works afterwards, once.
        p.say("nearest")
        assert p.view["current_round"] == 2 and p.dice.cursor == 6


def test_defeated_visible_opponent_gets_a_specific_message():
    fixture, allowance = casualty_room()
    with play(fixture, allowance, NamedOrders(PC_TARGETS), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        p.say("Creature 0")
        assert "Creature 0 is not an eligible replacement right now" in p.reply["message"]


# ---------------------------------------------------------------------------
# Retry, duplicate and stale submissions cannot duplicate an attack or dice.
# ---------------------------------------------------------------------------
def test_duplicate_stale_and_wrong_actor_submissions_cannot_repeat_the_attack():
    fixture, allowance = casualty_room()
    with play(fixture, allowance, NamedOrders(PC_TARGETS), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        stale_view = dict(p.view)
        wrong = {**p.view, "next_decision": {**p.prompt, "actor_id": "exp-0"}}
        denied = declare(p.client, wrong, "nearest", ident="wrong-actor")
        assert denied["status"] == "BLOCKED"
        p.say("nearest")
        done = p.frozen()
        attacks = len(p.kinds("MELEE_RESOLVED"))
        # Same client action id replayed, and the stale token replayed afresh.
        for ident in ("a2", "fresh-id"):
            again = declare(p.client, stale_view, "nearest", ident=ident)
            assert again["status"] == "BLOCKED"
            assert p.frozen() == done
        assert len(p.kinds("MELEE_RESOLVED")) == attacks
        assert len(p.kinds("REPLACEMENT_TARGET_RESOLVED")) == 1


def test_tampered_token_or_version_is_refused_even_for_the_right_actor():
    fixture, allowance = casualty_room()
    with play(fixture, allowance, NamedOrders(PC_TARGETS), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        before = p.frozen()
        for index, change in enumerate(({"decision_token": "not-the-token"},
                                        {"expected_encounter_version": p.view["state_version"] + 1},
                                        {"actor_id": "exp-0"})):
            denied = declare(p.client, p.view, "nearest", ident=f"tamper-{index}", **change)
            assert denied["status"] == "BLOCKED"
            assert p.frozen() == before
        p.say("nearest")
        assert p.view["current_round"] == 2


def test_a_command_id_can_never_be_reused_for_a_later_replacement_decision():
    points = {"wild-0": (0, 0), "exp-0": (5, 0), "exp-1": (0, 5), "exp-2": (-5, 0), "wild-1": (-5, 5)}
    fixture, allowance = melee_scene(3, 2, points, hp={"wild-0": 1}, human=("exp-0", "exp-1", "exp-2"))
    targets = {"exp-0": "wild-0", "exp-1": "wild-0", "exp-2": "wild-0", "wild-0": "exp-0", "wild-1": "exp-1"}
    e, source = melee_engine(fixture, allowance, targets, KILL_FIRST)
    settle(e, targets)
    first = e.pending_replacement()
    e.resolve_replacement(command_id="same-id", token=first.token, actor_id=first.actor_id, choice="NEAREST")
    settle(e, targets)
    second = e.pending_replacement()
    assert second.actor_id != first.actor_id and second.token != first.token
    before = (e.version, len(e.journal()), source.cursor)
    with pytest.raises(CombatError, match="Duplicate"):
        e.resolve_replacement(command_id="same-id", token=second.token, actor_id=second.actor_id,
                              choice="NEAREST")
    # The id of an ordinary attack command is in the same namespace.
    with pytest.raises(CombatError, match="Duplicate"):
        e.resolve_replacement(command_id="c0-exp-0", token=second.token, actor_id=second.actor_id,
                              choice="NEAREST")
    assert (e.version, len(e.journal()), source.cursor) == before and e.pending_replacement() is second


def test_engine_rejects_bad_replacement_submissions_without_any_effect():
    fixture, allowance = casualty_room()
    with play(fixture, allowance, NamedOrders(PC_TARGETS), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        e = p.engine
        token = e.pending_replacement().token
        before = p.frozen()
        bad = [
            dict(command_id="c1", token="stale", actor_id="exp-1", choice="NEAREST"),
            dict(command_id="c2", token=token, actor_id="exp-0", choice="NEAREST"),
            dict(command_id="c3", token=token, actor_id="exp-1", choice="TARGET", target_id="wild-0"),
            dict(command_id="c4", token=token, actor_id="exp-1", choice="TARGET", target_id="exp-0"),
            dict(command_id="c5", token=token, actor_id="exp-1", choice="TARGET"),
            dict(command_id="c6", token=token, actor_id="exp-1", choice="TELEPORT"),
            dict(command_id="bad id", token=token, actor_id="exp-1", choice="NEAREST"),
        ]
        for kwargs in bad:
            with pytest.raises(CombatError):
                e.resolve_replacement(**kwargs)
            assert p.frozen() == before
        e.resolve_replacement(command_id="ok-1", token=token, actor_id="exp-1", choice="NEAREST")
        with pytest.raises(CombatError):
            e.resolve_replacement(command_id="ok-2", token=token, actor_id="exp-1", choice="NEAREST")
        with pytest.raises(CombatError):          # replay of an applied id
            e.resolve_replacement(command_id="ok-1", token=token, actor_id="exp-1", choice="FORFEIT")


# ---------------------------------------------------------------------------
# Several alternatives: nearest first, equal distance by encounter order.
# ---------------------------------------------------------------------------
def test_several_alternatives_are_listed_nearest_first_and_ties_follow_encounter_order():
    # exp-1 at the origin. wild-1 and wild-2 both touch from 5 ft (an exact
    # tie); wild-3 has a larger footprint and touches from 7 ft.
    points = {"exp-1": (0, 0), "wild-0": (5, 0), "exp-0": (10, 0),
              "wild-1": (0, 5), "wild-2": (0, -5), "wild-3": (-7, 0)}
    fixture, allowance = melee_scene(2, 4, points, hp={"wild-0": 1},
        human=("exp-0", "exp-1"), diameters={"wild-3": 9})
    targets = {"exp-0": "wild-0", "exp-1": "wild-0", "wild-0": "exp-1",
               "wild-1": "exp-1", "wild-2": "exp-1", "wild-3": "exp-1"}
    with play(fixture, allowance, NamedOrders(targets), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        d = p.prompt
        assert d["actor_id"] == "exp-1" and d["input_kind"] == "REPLACEMENT_TARGET"
        assert d["allowed_targets"] == ["wild-1", "wild-2", "wild-3"]
        required = p.kinds("REPLACEMENT_TARGET_REQUIRED")[0]
        assert required.details["candidates"] == [
            {"target_id": "wild-1", "distance_ft": 5.0}, {"target_id": "wild-2", "distance_ft": 5.0},
            {"target_id": "wild-3", "distance_ft": 7.0}]
        assert d["prompt"].index("Creature 1 (5 ft)") < d["prompt"].index("Creature 2 (5 ft)") \
            < d["prompt"].index("Creature 3 (7 ft)")
        p.say("nearest")
        chosen = next(x for x in p.kinds("MELEE_RESOLVED") if x.actor_id == "exp-1")
        assert chosen.details["target_id"] == "wild-1"


def test_a_farther_alternative_can_be_chosen_by_name_and_a_withdrawn_roster_order_is_irrelevant():
    points = {"exp-1": (0, 0), "wild-0": (5, 0), "exp-0": (10, 0),
              "wild-1": (0, 5), "wild-2": (0, -5), "wild-3": (-7, 0)}
    fixture, allowance = melee_scene(2, 4, points, hp={"wild-0": 1},
        human=("exp-0", "exp-1"), diameters={"wild-3": 9})
    targets = {"exp-0": "wild-0", "exp-1": "wild-0", "wild-0": "exp-1",
               "wild-1": "exp-1", "wild-2": "exp-1", "wild-3": "exp-1"}
    with play(fixture, allowance, NamedOrders(targets), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        p.say("Creature 3")
        chosen = next(x for x in p.kinds("MELEE_RESOLVED") if x.actor_id == "exp-1")
        assert chosen.details["target_id"] == "wild-3"
        resolved = p.kinds("REPLACEMENT_TARGET_RESOLVED")[0]
        assert resolved.details["choice"] == "TARGET" and resolved.details["selected_target_id"] == "wild-3"
        assert "Explorer 1 chooses Creature 3 instead of Creature 0" in resolved.public_message


# ---------------------------------------------------------------------------
# Autonomous attackers (either side): nearest eligible living opponent, no
# prompt, no model call, fully traced.
# ---------------------------------------------------------------------------
def plan_calls(fixture, allowance, targets, dice):
    """Model calls made by an otherwise identical round, to compare against."""
    transport = NamedOrders(targets)
    with play(fixture, allowance, transport, dice) as p:
        p.say("Attack the named opponent.")
    return len(transport.contexts)


def test_autonomous_party_follower_substitutes_nearest_without_prompt_or_model_call():
    fixture, allowance = melee_scene(2, 2, ROOM, hp={"wild-0": 1}, human=("exp-0",))
    transport = NamedOrders(PC_TARGETS)
    with play(fixture, allowance, transport, KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        assert p.view["current_round"] == 2 and not p.engine._blocked_reason
        # Same planning calls as a round in which nobody fell (control: exp-0 misses).
        control = plan_calls(fixture, allowance, PC_TARGETS, (*PARTY_FIRST, *([MISS] * 8)))
        assert len(transport.contexts) == control
        assert {c["request"]["operation"] for c in transport.contexts} <= {"HUMAN", "INDEPENDENT"}
        swaps = p.kinds("TARGET_REASSESSED")
        assert len(swaps) == 1
        s = swaps[0]
        assert s.actor_id == "exp-1" and s.phase == "MELEE"
        assert s.details["original_target_id"] == "wild-0" and s.details["replacement_target_id"] == "wild-1"
        assert s.details["reason"] == "TARGET_DEFEATED" and s.details["policy"] == "NEAREST_ELIGIBLE_LIVING_OPPONENT"
        assert s.details["tie_break"] == "ENCOUNTER_ORDER" and s.details["target_only"] is False
        assert s.details["model_call"] is False and s.details["dice_consumed"] is False
        assert s.details["candidates"] == [{"target_id": "wild-1", "distance_ft": 5.0}]
        assert "Creature 0 has fallen" in s.public_message and "Creature 1" in s.public_message
        assert not p.kinds("REPLACEMENT_TARGET_REQUIRED") and not p.kinds("REPLACEMENT_TARGET_RESOLVED")
        hits = {x.actor_id: x.details["target_id"] for x in p.kinds("MELEE_RESOLVED")}
        assert hits["exp-1"] == "wild-1" and p.dice.cursor == 6


# wild-1 faces three PCs: exp-1 (named, killed first by wild-0), and exp-0 and
# exp-2 at an exactly equal 5 ft -> roster order must pick exp-0.
FOE_ROOM = {"wild-1": (0, 0), "exp-1": (5, 0), "wild-0": (10, 0), "exp-0": (0, 5), "exp-2": (0, -5)}
FOE_TARGETS = {"exp-0": "wild-1", "exp-1": "wild-0", "exp-2": "wild-1", "wild-0": "exp-1", "wild-1": "exp-1"}


def test_autonomous_foe_follower_substitutes_nearest_pc_and_ties_follow_encounter_order():
    fixture, allowance = melee_scene(3, 2, FOE_ROOM, hp={"exp-1": 1}, human=("exp-0",))
    transport = NamedOrders(FOE_TARGETS)
    with play(fixture, allowance, transport, (*FOES_FIRST, HIT, DMG1, *([MISS] * 10))) as p:
        p.say("Attack the named opponent.")
        assert p.view["current_round"] == 2 and not p.engine._blocked_reason
        swaps = p.kinds("TARGET_REASSESSED")
        assert len(swaps) == 1 and swaps[0].actor_id == "wild-1"
        s = swaps[0]
        assert s.details["replacement_target_id"] == "exp-0"
        assert s.details["candidates"] == [{"target_id": "exp-0", "distance_ft": 5.0},
                                           {"target_id": "exp-2", "distance_ft": 5.0}]
        assert s.details["reason"] == "TARGET_DEFEATED"
        assert not p.kinds("REPLACEMENT_TARGET_REQUIRED")
        control = plan_calls(fixture, allowance, FOE_TARGETS, (*FOES_FIRST, *([MISS] * 10)))
        assert len(transport.contexts) == control
        foe_hits = {x.actor_id: x.details["target_id"] for x in p.kinds("MELEE_RESOLVED")
                    if x.actor_id.startswith("wild-")}
        assert foe_hits == {"wild-0": "exp-1", "wild-1": "exp-0"}


def test_a_hidden_attacker_is_traced_but_never_named_in_the_public_message():
    fixture, allowance = melee_scene(3, 2, FOE_ROOM, hp={"exp-1": 1}, human=("exp-0",))
    d = fixture.definition
    force = d.opposing_forces[0]
    force = replace(force, side=replace(force.side, members=tuple(
        replace(a, publicly_visible=False) if a.encounter_actor_id == "wild-1" else a
        for a in force.side.members)))
    fixture = replace(fixture, definition=replace(d, opposing_forces=(force,)))
    targets = {**FOE_TARGETS, "exp-0": None, "exp-2": None}
    with play(fixture, allowance, NamedOrders(targets), (*FOES_FIRST, HIT, DMG1, *([MISS] * 10))) as p:
        p.say("Hold position.")
        swap = p.kinds("TARGET_REASSESSED")[0]
        assert swap.actor_id == "wild-1" and swap.details["replacement_target_id"] == "exp-0"
        assert swap.public_message is None


# ---------------------------------------------------------------------------
# No eligible alternative, target-only, original still eligible.
# ---------------------------------------------------------------------------
def test_no_eligible_alternative_logs_the_loss_without_prompt_or_movement():
    points = {**ROOM, "wild-1": (35, 3)}
    fixture, allowance = melee_scene(2, 2, points, hp={"wild-0": 1, "exp-1": 1}, human=("exp-0", "exp-1"))
    with play(fixture, allowance, NamedOrders({**PC_TARGETS, "wild-1": None}), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        assert p.view["current_round"] == 2 and p.prompt["input_kind"] != "REPLACEMENT_TARGET"
        skip = [x for x in p.kinds("NO_LEGAL_MELEE_TARGET") if x.actor_id == "exp-1"]
        assert len(skip) == 1
        assert skip[0].details["reason"] == "FALLEN_TARGET_NO_ELIGIBLE_REPLACEMENT"
        assert skip[0].details["policy"] == "NO_ELIGIBLE_ALTERNATIVE"
        assert skip[0].details["private_unavailable_reason"] == "TARGET_DEFEATED"
        assert skip[0].details["dice_consumed"] is False
        assert "no legal melee target" in skip[0].public_message
        assert not p.kinds("REPLACEMENT_TARGET_REQUIRED") and not p.kinds("MOVEMENT_RESOLVED")
        assert p.dice.cursor == 4            # two initiative dice + exp-0's attack and damage only


@pytest.mark.parametrize("human", [("exp-0", "exp-1"), ("exp-0",)])
def test_target_only_order_forfeits_without_substitution_or_prompt(human):
    fixture, allowance = casualty_room(human=human)
    with play(fixture, allowance, NamedOrders(PC_TARGETS, target_only={"exp-1"}), KILL_FIRST) as p:
        p.say("Attack the named opponent only.")
        assert p.view["current_round"] == 2
        skip = [x for x in p.kinds("NO_LEGAL_MELEE_TARGET") if x.actor_id == "exp-1"]
        assert len(skip) == 1 and skip[0].details["policy"] == "TARGET_ONLY_FORFEIT"
        assert not p.kinds("TARGET_REASSESSED") and not p.kinds("REPLACEMENT_TARGET_REQUIRED")
        assert "exp-1" not in {x.actor_id for x in p.kinds("MELEE_RESOLVED")}
        assert p.dice.cursor == 5


def test_original_target_still_eligible_is_preserved_even_when_another_is_nearer():
    # wild-1 is smaller and therefore nearer, but exp-0's named wild-0 is still in reach.
    points = {"exp-0": (0, 0), "wild-0": (5, 0), "wild-1": (0, 4)}
    fixture, allowance = melee_scene(1, 2, points, diameters={"wild-1": 3})
    targets = {"exp-0": "wild-0", "wild-0": "exp-0", "wild-1": "exp-0"}
    with play(fixture, allowance, NamedOrders(targets), (*PARTY_FIRST, MISS, MISS, MISS)) as p:
        p.say("Attack the named opponent.")
        first = next(x for x in p.kinds("MELEE_RESOLVED") if x.actor_id == "exp-0")
        assert first.details["target_id"] == "wild-0"
        assert not p.kinds("TARGET_REASSESSED") and not p.kinds("REPLACEMENT_TARGET_REQUIRED")
        assert not p.kinds("NO_LEGAL_MELEE_TARGET")


# ---------------------------------------------------------------------------
# Several PCs: one decision at a time, in initiative (roster) order.
# ---------------------------------------------------------------------------
def test_several_pcs_are_asked_one_at_a_time_in_initiative_order():
    # wild-0 touches all three PCs' side of the room; wild-1 touches exp-1 and exp-2.
    points = {"wild-0": (0, 0), "exp-0": (5, 0), "exp-1": (0, 5), "exp-2": (-5, 0), "wild-1": (-5, 5)}
    fixture, allowance = melee_scene(3, 2, points, hp={"wild-0": 1}, human=("exp-0", "exp-1", "exp-2"))
    targets = {"exp-0": "wild-0", "exp-1": "wild-0", "exp-2": "wild-0",
               "wild-0": "exp-0", "wild-1": "exp-1"}
    with play(fixture, allowance, NamedOrders(targets), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        first = dict(p.prompt)
        assert first["actor_id"] == "exp-1" and first["input_kind"] == "REPLACEMENT_TARGET"
        assert len(p.kinds("REPLACEMENT_TARGET_REQUIRED")) == 1
        p.say("nearest")
        second = dict(p.prompt)
        assert second["actor_id"] == "exp-2" and second["decision_token"] != first["decision_token"]
        assert p.view["current_round"] == 1
        assert [x.actor_id for x in p.kinds("REPLACEMENT_TARGET_REQUIRED")] == ["exp-1", "exp-2"]
        assert [x.actor_id for x in p.kinds("REPLACEMENT_TARGET_RESOLVED")] == ["exp-1"]
        p.say("forfeit")
        assert p.view["current_round"] == 2 and not p.engine._blocked_reason
        assert [x.actor_id for x in p.kinds("REPLACEMENT_TARGET_RESOLVED")] == ["exp-1", "exp-2"]
        assert [x.actor_id for x in p.kinds("ATTACK_FORFEITED")] == ["exp-2"]
        attackers = [x.actor_id for x in p.kinds("MELEE_RESOLVED")]
        assert attackers.index("exp-0") < attackers.index("exp-1") and "exp-2" not in attackers
        # initiative 2 + exp-0 attack/damage 2 + exp-1 attack 1 + wild-1 attack 1; exp-2 forfeits, wild-0 fell.
        assert p.dice.cursor == 6


def test_a_reply_scoped_to_another_speaker_is_refused_without_changing_state():
    fixture, allowance = casualty_room()
    with play(fixture, allowance, NamedOrders(PC_TARGETS), KILL_FIRST) as p:
        p.say("Attack the named opponent.")
        before = p.frozen()
        p.say("nearest", speaker="exp-0")
        assert p.reply["status"] == "NEEDS_PLAYER_INPUT"
        assert "belongs to Explorer 1" in p.reply["message"]
        assert p.frozen() == before and p.prompt["actor_id"] == "exp-1"
        p.say("nearest", speaker="exp-1")
        assert p.view["current_round"] == 2


# ---------------------------------------------------------------------------
# Movement-driven loss (the target stepped out of reach), including ties.
# ---------------------------------------------------------------------------
def retreat_scene():
    fixture, allowance = general_battle(1, 2, 3, (4, 2), (20, 15))
    ground = fixture.definition.battleground
    snapshot = replace(ground.spatial_snapshot, nodes=tuple(
        replace(n, x_ft=0, y_ft=3) if n.entity_id == "wild-1" else n for n in ground.spatial_snapshot.nodes))
    return replace(fixture, definition=replace(fixture.definition,
        battleground=replace(ground, spatial_snapshot=snapshot))), allowance


@pytest.mark.parametrize("faces", [FOES_FIRST, TIE])
def test_target_that_left_reach_prompts_the_pc_and_resumes_after_the_answer(faces):
    fixture, allowance = retreat_scene()
    transport = SemanticTransport(human_target="wild-0", retreat_actor="wild-0", deliberately_hold=True)
    with play(fixture, allowance, transport, (*faces, *([MISS] * 8))) as p:
        p.say("Explorer 0 attacks Creature 0.")
        d = p.prompt
        assert d["input_kind"] == "REPLACEMENT_TARGET" and d["actor_id"] == "exp-0"
        assert d["allowed_targets"] == ["wild-1"] and p.view["current_round"] == 1
        required = p.kinds("REPLACEMENT_TARGET_REQUIRED")[0]
        assert required.details["reason"] == "TARGET_NOT_IN_CONTACT"
        assert "no longer in reach" in required.public_message
        cursor = p.dice.cursor
        p.say("Creature 1")
        assert p.view["current_round"] == 2 and not p.engine._blocked_reason
        attack = next(x for x in p.kinds("MELEE_RESOLVED") if x.actor_id == "exp-0")
        assert attack.details["target_id"] == "wild-1"
        assert attack.details.get("simultaneous", False) == (faces == TIE)
        assert p.dice.cursor > cursor
        moves = [x for x in p.kinds("MOVEMENT_RESOLVED") if x.actor_id == "exp-0"]
        assert not moves or all(x.details["actual_feet"] == 0 for x in moves)


def test_reply_parser_is_deterministic_and_never_guesses():
    ids = ("wild-1", "wild-2")
    labels = {"wild-1": "Creature 1", "wild-2": "Creature 2", "wild-9": "Creature 9"}
    assert parse_replacement_reply("Creature 2", ids, labels) == ("TARGET", "wild-2")
    assert parse_replacement_reply("  ATTACK the creature 1, please! ", ids, labels) == ("TARGET", "wild-1")
    assert parse_replacement_reply("nearest", ids, labels) == ("NEAREST", None)
    assert parse_replacement_reply("the closest one", ids, labels) == ("NEAREST", None)
    assert parse_replacement_reply("I forfeit the attack", ids, labels) == ("FORFEIT", None)
    assert parse_replacement_reply("", ids, labels) == (None, "EMPTY")
    assert parse_replacement_reply("Creature 9", ids, labels, ("wild-9",)) == (None, "NOT_ELIGIBLE:wild-9")
    assert parse_replacement_reply("Creature 3", ids, labels) == (None, "UNRECOGNISED")
    assert parse_replacement_reply("attack creature 1 and then flee", ids, labels) == (None, "UNRECOGNISED")
    twins = {"a-1": "Orc 1", "b-1": "Goblin 1"}
    assert parse_replacement_reply("1", tuple(twins), twins) == (None, "AMBIGUOUS")


# ---------------------------------------------------------------------------
# Engine level: delayed attacks, withdrawn targets.
# ---------------------------------------------------------------------------
def melee_engine(fixture, allowance, targets, dice, *, delayed=(), target_only=()):
    source = FixedRollSource(dice)
    svc = CombatSessionService(whole_party=True, party_plan_agent=OfferedOptionsTransport().agent(),
        intent_policy=NarrationPolicy(), roll_source_factory=lambda: source,
        battle_fixtures=(fixture,), movement_allowance_factory=allowance)
    e = svc._fresh_encounter("engine-level", fixture.fixture_id).engine
    intents = tuple(e.preflight_attack(a.encounter_actor_id,
        "ATTACK_MELEE" if targets.get(a.encounter_actor_id) else "HOLD",
        a.selected_weapon_ref if targets.get(a.encounter_actor_id) else None,
        delay_source="test.approved.inherent-delay" if a.encounter_actor_id in delayed else None,
        provenance="EXPLICIT" if a.controller is Controller.HUMAN else "AGENT")
        for a in e.definition.members)
    e.accept_managed_round(intents, {a.encounter_actor_id: targets.get(a.encounter_actor_id)
        for a in e.definition.members}, original_text="engine-level", correlation_id="engine-level",
        target_only=frozenset(target_only))
    return e, source


def settle(e, named, *, limit=24):
    """Run the declared actions as the session does, until the round ends or the engine pauses."""
    decisions = []
    for i in range(limit):
        d = e.next_decision()
        if d is None:
            return decisions
        target = d.resolved_target_id or named.get(d.actor_id)
        assert target is None or target in d.allowed_targets, (d, target)
        e.submit(CombatCommand(f"c{i}-{d.actor_id}", e.session_id, d.actor_id, d.version, d.token,
                               e.declared_action(d.actor_id), target))
        decisions.append(d)
    raise AssertionError("the round did not settle")


def answer(e, choice, target=None):
    request = e.pending_replacement()
    return e.resolve_replacement(command_id=f"answer-{len(e.journal())}", token=request.token,
        actor_id=request.actor_id, choice=choice, target_id=target)


def test_delayed_attacker_is_asked_in_its_own_delayed_slot_and_order_is_unchanged():
    fixture, allowance = casualty_room(hp={"wild-0": 1}, human=("exp-0", "exp-1"))
    targets = {"exp-0": "wild-0", "exp-1": "wild-0", "wild-0": "exp-1", "wild-1": "exp-1"}
    dice = (*PARTY_FIRST, HIT, DMG1, *([MISS] * 8))
    e, source = melee_engine(fixture, allowance, targets, dice, delayed=("exp-0",))
    settle(e, targets)
    # exp-1 (ordinary) killed the creature; the foes' ordinary attack came next;
    # only then did the delayed exp-0 reach its checkpoint and find no target.
    assert e.pending_replacement().actor_id == "exp-0"
    assert [x.actor_id for x in e.journal() if x.kind == "MELEE_RESOLVED"] == ["exp-1", "wild-1"]
    assert source.cursor == 5          # initiative 2 + exp-1 attack/damage 2 + wild-1 attack 1
    answer(e, "NEAREST")
    settle(e, targets)
    swings = [(x.actor_id, x.details["target_id"]) for x in e.journal() if x.kind == "MELEE_RESOLVED"]
    assert swings == [("exp-1", "wild-0"), ("wild-1", "exp-1"), ("exp-0", "wild-1")]
    seq = {k: next(x.seq for x in e.journal() if x.kind == k) for k in
           ("REPLACEMENT_TARGET_REQUIRED", "REPLACEMENT_TARGET_RESOLVED")}
    last = [x for x in e.journal() if x.kind == "MELEE_RESOLVED"][-1]
    assert seq["REPLACEMENT_TARGET_REQUIRED"] < seq["REPLACEMENT_TARGET_RESOLVED"] < last.seq
    assert e.round_index == 2 and not e._blocked_reason and source.cursor == 6


class EscapedMorale:
    """Only the fact the attack checkpoint reads: who has withdrawn from the fight."""

    def __init__(self, escaped):
        self._escaped = frozenset(escaped)

    @property
    def escaped_actor_ids(self):
        return self._escaped

    def unavailable_members_of_broken_groups(self):
        return frozenset()

    def observe(self, *args, **kwargs):
        return ()

    def journal(self):
        return ()


def test_a_withdrawn_target_is_unavailable_like_a_fallen_one():
    fixture, allowance = casualty_room(hp={}, human=("exp-0", "exp-1"))
    targets = {"exp-0": "wild-0", "exp-1": "wild-0", "wild-0": "exp-1", "wild-1": "exp-1"}
    e, source = melee_engine(fixture, allowance, targets, (*PARTY_FIRST, *([MISS] * 8)))
    e._morale = EscapedMorale({"wild-0"})            # withdrew after the plan was accepted
    settle(e, targets)
    request = e.pending_replacement()
    assert request.actor_id == "exp-0" and request.reason == "TARGET_WITHDRAWN"
    assert [t for t, _ in request.candidates] == ["wild-1"]
    answer(e, "TARGET", "wild-1")
    settle(e, targets)
    assert e.pending_replacement().actor_id == "exp-1"
    answer(e, "FORFEIT")
    settle(e, targets)
    swings = [(x.actor_id, x.details["target_id"]) for x in e.journal() if x.kind == "MELEE_RESOLVED"]
    assert ("exp-0", "wild-1") in swings and not any(a == "exp-1" for a, _ in swings)
    assert not any(t == "wild-0" for _, t in swings)
    assert e.round_index == 2


def test_unknown_contact_with_the_named_target_still_fails_closed(monkeypatch):
    fixture, allowance = casualty_room(hp={}, human=("exp-0", "exp-1"))
    targets = {"exp-0": "wild-0", "exp-1": "wild-0", "wild-0": "exp-1", "wild-1": "exp-1"}
    e, source = melee_engine(fixture, allowance, targets, (*PARTY_FIRST, *([MISS] * 8)))
    real = e.spatial_provider.get_facts

    def unknown(a, b, **kwargs):
        fact = real(a, b, **kwargs)
        return replace(fact, melee_eligible=None) if (a, b) == ("exp-0", "wild-0") else fact

    monkeypatch.setattr(e.spatial_provider, "get_facts", unknown)
    settle(e, targets)
    # Unreadable contact is unknown, not "unavailable": no prompt, no substitution, no lost attack.
    assert e._blocked_reason == "Unknown post-movement melee eligibility"
    assert e.pending_replacement() is None and source.cursor == 2
    assert not [x for x in e.journal() if x.kind in (
        "TARGET_REASSESSED", "REPLACEMENT_TARGET_REQUIRED", "NO_LEGAL_MELEE_TARGET", "MELEE_RESOLVED")]


def test_withdrawal_releases_an_ordinary_approach_but_not_a_target_only_order():
    fixture, allowance = casualty_room(hp={}, human=("exp-0", "exp-1"))
    targets = {"exp-0": "wild-0", "exp-1": "wild-0", "wild-0": "exp-1", "wild-1": "exp-1"}
    e, _ = melee_engine(fixture, allowance, targets, (*PARTY_FIRST, 1), target_only=("exp-1",))
    assert e._fallen_target_fallback("exp-0") is False
    e._morale = EscapedMorale({"wild-0"})
    assert e._fallen_target_fallback("exp-0") is True       # approach re-aims, no model call
    assert e._fallen_target_fallback("exp-1") is False      # target-only stays binding
    assert e._fallen_target_fallback("wild-0") is False


# ---------------------------------------------------------------------------
# Missile phase: the same policy, ammunition spent only when a shot is taken.
# ---------------------------------------------------------------------------
MISSILE_DICE = (*PARTY_FIRST, HIT, 6, *([MISS] * 8))


def volley(archers, dice, *, controllers=None, retreat=False, far=(), target_only=()):
    """Canonical 3v3 roster with generic bows, ranged room, one 1-HP target named by all archers."""
    fixture, _ = missile_test_battle()
    base = fixture.definition
    profile = replace(fixture.profile, stationary_fixture=False)
    ground = base.battleground
    ref = canonical_computed_scene().encounter.battleground
    nodes = tuple(replace(n, area_id=ground.area.area_id,
                          x_ft=400 if n.entity_id in far else 30 if n.entity_id.startswith("orc-") else 0)
                  for n in ref.spatial_snapshot.nodes)
    spec = replace(ref.computed_scene, profile_ref=profile.profile_id, reach=(), contact_melee=True,
                   open_space_no_cover=True, upper=(500, 30, 10))
    bow = EquipmentRef("shortbow", "Shortbow", "synthetic.missile.loadout")
    controllers = controllers or {}
    party = tuple(replace(m, controller=controllers.get(m.encounter_actor_id, m.controller),
        **({"equipped_items": m.equipped_items if any(i.item_ref == "shortbow" for i in m.equipped_items)
            else (bow, *m.equipped_items), "wielded_weapon_ref": "shortbow"}
           if m.encounter_actor_id in archers else {}))
        for m in base.party.side.members)
    force = base.opposing_forces[0]
    force = replace(force, side=replace(force.side, members=tuple(
        replace(f, hp_current=1) if f.encounter_actor_id == "orc-01" else f for f in force.side.members)))
    definition = replace(base, party=replace(base.party, side=replace(base.party.side, members=party)),
        opposing_forces=(force,), battleground=replace(ground,
            spatial_snapshot=replace(ref.spatial_snapshot, nodes=nodes), computed_scene=spec))
    source = FixedRollSource(dice)
    e = CombatEngine(definition, surprise=SurpriseResult(SurpriseKind.NONE, definition.encounter_id,
            "ENCOUNTER_AGENT", "test", profile.profile_id),
        roller=DiceRoller(source), dice=fixture.dice, profile=profile, session_id="volley",
        managed_rounds=True, missile_scene=MissileScene(tuple((a, "shortbow", 4) for a in archers), ()),
        movement_allowances=lambda r: (MovementAllowance("orc-01", r, 300, "test.allowance",
                                                         profile.profile_id),) if retreat else (),
        fixture_target_immobile=lambda r, t: False)
    intents = tuple(e.preflight_attack(a.encounter_actor_id,
        "ATTACK_MISSILE" if a.encounter_actor_id in archers else "HOLD",
        "shortbow" if a.encounter_actor_id in archers else None,
        provenance="EXPLICIT" if a.controller is Controller.HUMAN else "AGENT")
        for a in e.definition.members)
    named = {a.encounter_actor_id: "orc-01" if a.encounter_actor_id in archers else None
             for a in e.definition.members}
    e.accept_managed_round(intents, named, original_text="volley", correlation_id="volley",
        moves=(MoveIntent("orc-01", (250, 0, 0), "RETREAT"),) if retreat else (),
        tactical_reasons={"orc-01": "Purposeful retreat."} if retreat else None,
        target_only=frozenset(target_only))
    return e, source, named


def ammo(e, who):
    return e.ammunition_snapshot()[(who, "shortbow")]


@pytest.mark.parametrize("choice,target,expected,spent", [
    ("TARGET", "orc-02", "orc-02", True), ("TARGET", "orc-03", "orc-03", True),
    ("NEAREST", None, "orc-03", True), ("FORFEIT", None, None, False)])
def test_missile_pc_with_a_fallen_target_is_asked_and_ammunition_follows_the_shot(choice, target, expected, spent):
    e, source, named = volley(("alho", "sho-rembo"), MISSILE_DICE)
    settled = settle(e, named)
    assert [d.actor_id for d in settled if d.actor_id in ("alho", "sho-rembo")] == ["alho"]
    assert not [x for x in e.journal() if x.kind in ("TARGET_REASSESSED", "NO_LEGAL_MISSILE_TARGET")]
    request = e.pending_replacement()
    assert (request.actor_id, request.phase, request.reason) == ("sho-rembo", "MISSILE", "TARGET_DEFEATED")
    # Ranked by current centre distance: orc-03 sits level with the archer.
    assert [(t, round(d, 1)) for t, d in request.candidates] == [("orc-03", 30.0), ("orc-02", 30.4)]
    assert source.cursor == 4 and ammo(e, "sho-rembo") == 4 and e.status().value == "NEEDS_PLAYER_INPUT"
    answer(e, choice, target)
    settle(e, named)
    shots = [(x.actor_id, x.details["target_id"]) for x in e.journal() if x.kind == "MISSILE_RESOLVED"]
    assert e.round_index == 2 and not e._blocked_reason
    if spent:
        assert shots == [("alho", "orc-01"), ("sho-rembo", expected)]
        assert ammo(e, "sho-rembo") == 3 and source.cursor == 5
    else:
        forfeited = [x for x in e.journal() if x.kind == "ATTACK_FORFEITED"]
        assert shots == [("alho", "orc-01")] and len(forfeited) == 1
        assert forfeited[0].details["ammo_spent"] is False and forfeited[0].details["dice_consumed"] is False
        assert ammo(e, "sho-rembo") == 4 and source.cursor == 4
    assert ammo(e, "alho") == 3


def test_missile_autonomous_archer_takes_the_nearest_with_one_ammunition_and_no_prompt():
    e, source, named = volley(("alho", "sho-rembo"), MISSILE_DICE,
                              controllers={"sho-rembo": Controller.AGENT})
    settled = settle(e, named)
    assert e.pending_replacement() is None and e.round_index == 2
    swap = next(x for x in e.journal() if x.kind == "TARGET_REASSESSED")
    assert (swap.actor_id, swap.phase, swap.details["replacement_target_id"]) == ("sho-rembo", "MISSILE", "orc-03")
    assert swap.details["reason"] == "TARGET_DEFEATED" and swap.details["model_call"] is False
    assert swap.details["ammo_spent"] is False and swap.details["dice_consumed"] is False
    assert [d.resolved_target_id for d in settled if d.actor_id == "sho-rembo"] == ["orc-03"]
    assert [(x.actor_id, x.details["target_id"]) for x in e.journal() if x.kind == "MISSILE_RESOLVED"] == [
        ("alho", "orc-01"), ("sho-rembo", "orc-03")]
    assert ammo(e, "sho-rembo") == 3 and source.cursor == 5


def test_missile_target_that_moved_out_of_range_is_asked_not_paused_or_silently_lost():
    # The foes win initiative and the named creature withdraws beyond bow range.
    e, source, named = volley(("alho",), (*FOES_FIRST, *([MISS] * 8)), retreat=True)
    settle(e, named)
    request = e.pending_replacement()
    assert (request.actor_id, request.reason) == ("alho", "TARGET_NOT_IN_RANGE_OR_SIGHT")
    assert [t for t, _ in request.candidates] == ["orc-02", "orc-03"] and source.cursor == 2
    assert not e._blocked_reason and ammo(e, "alho") == 4
    assert not any(x.kind == "MANAGED_ROUND_PAUSED" for x in e.journal())
    answer(e, "TARGET", "orc-03")
    settle(e, named)
    assert [(x.actor_id, x.details["target_id"]) for x in e.journal() if x.kind == "MISSILE_RESOLVED"] == [
        ("alho", "orc-03")]
    assert ammo(e, "alho") == 3 and e.round_index == 2


def test_missile_no_alternative_is_a_logged_lost_attack_not_a_prompt_or_pause():
    e, source, named = volley(("alho", "sho-rembo"), MISSILE_DICE, far=("orc-02", "orc-03"))
    settle(e, named)
    assert e.pending_replacement() is None and e.round_index == 2 and not e._blocked_reason
    lost = [x for x in e.journal() if x.kind == "NO_LEGAL_MISSILE_TARGET"]
    assert len(lost) == 1 and lost[0].actor_id == "sho-rembo"
    assert lost[0].details["reason"] == "FALLEN_TARGET_NO_ELIGIBLE_REPLACEMENT"
    assert lost[0].details["policy"] == "NO_ELIGIBLE_ALTERNATIVE" and lost[0].details["ammo_spent"] is False
    checks = {c["target"]: c["why"] for c in lost[0].details["private_candidate_checks"]}
    assert set(checks) == {"orc-02", "orc-03"} and "ELIGIBLE" not in checks.values()
    assert ammo(e, "sho-rembo") == 4 and source.cursor == 4


def test_missile_target_only_order_forfeits_without_substitution():
    e, source, named = volley(("alho", "sho-rembo"), MISSILE_DICE, target_only=("sho-rembo",))
    settle(e, named)
    lost = [x for x in e.journal() if x.kind == "NO_LEGAL_MISSILE_TARGET"]
    assert len(lost) == 1 and lost[0].details["policy"] == "TARGET_ONLY_FORFEIT"
    assert e.pending_replacement() is None and ammo(e, "sho-rembo") == 4 and source.cursor == 4
    assert not any(x.kind in ("TARGET_REASSESSED", "REPLACEMENT_TARGET_REQUIRED") for x in e.journal())

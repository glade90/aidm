"""AIDM-DES-018.2.3 — a light command that succeeded is a COMPLETED intention, never an order left for the round planner.

Purpose: Prove the 23 Dec UAT correction (BON, UAT10 on PR #117 at 6ab0a98). After a character drops, picks up, relights or
         hands over a light, the player used to be told "not orderable" and "what would you like her to do instead?"
         about something already done, a stale question about the same character survived into later messages, and a
         natural-language hand-over that the rules would refuse was bounced by the round planner as an unsupported
         order. Here the host settles a character whose action a light command spent (and whom the player did not also
         instruct) as a hold, built by Python; the round planner is asked only about the characters still undecided;
         nothing is asked about the finished character; and every light request, even one the rules will refuse,
         reaches the typed Bookkeeper validation and comes back with its exact reason.
Usage:   python -m pytest aidm/bookkeeper/test/test_light_completion_live.py -q
Notes:   The conversation and plan "models" are scripted. The round-planner double below obeys its prompt to the letter
         ("Never invent HOLD for omitted actors"): given no instruction for a character it asks what that character
         should do instead, which is exactly what BON saw a real model do. They prove the host's flow, not a live
         model's language understanding (that stays a short natural-language UAT).
Change Log: 2026-12-23 COSTA — AIDM-DES-018.2.3 final integration corrections, item 1: new.
"""
from __future__ import annotations

import json

from aidm.bookkeeper.test import test_light_commands_live as live
from aidm.bookkeeper.test.test_light_commands_live import HallucinatingPlan, Table, action, command, ground_lantern
from aidm.combat.party_plan import MovementOrder, order_dict
from aidm.combat.test.test_party_plan import declare as say
from aidm.combat.test.test_read_only_queries import reply as dm_reply
from aidm.illumination.test.lighting_support import lantern, torch


class LiteralPlanner(HallucinatingPlan):
    """A human round planner that never invents a hold: it plans only the characters the player instructed.

    `attacks` maps a character to the target the player named for it. A character absent from it gets a question,
    "What would you like <name> to do instead?", exactly as a real planner following its prompt asks. Allied NPCs and
    creatures are planned by the base double (holds), so a round can complete around the humans.
    """

    def __init__(self, attacks=None):
        super().__init__({})
        self.attacks = dict(attacks or {})

    def __call__(self, body, key, timeout):
        ctx = json.loads(json.loads(body)["input"])
        if ctx["request"]["operation"] != "HUMAN":
            return super().__call__(body, key, timeout)
        self.contexts.append(ctx)
        rows, asked = [], None
        for row in ctx["actors"]:
            ident, target = row["actor_id"], self.attacks.get(row["actor_id"])
            if target is None:
                if f'{row["name"]} holds' in ctx["request"]["original_player_text"]:
                    rows.append(order_dict(MovementOrder(ident, "HOLD", None, None, "EXPLICIT", None, None),
                                           movement_enabled=True))
                else:
                    asked = asked or (ident, row["name"])
                continue
            rows.append(order_dict(MovementOrder(ident, "ATTACK_MELEE", row["current_wielded_ref"], target, "EXPLICIT",
                                                 None, None, approach=True), movement_enabled=True))
        reply = ({"status": "PLAN", "orders": rows, "clarify_actor": None, "message": None} if asked is None else
                 {"status": "CLARIFY", "orders": rows, "clarify_actor": asked[0],
                  "message": f"What would you like {asked[1]} to do instead?"})
        return {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(reply)}]}]}


def humans_asked(table):
    """For each human round-plan request the planner received: the characters it was asked about."""
    return [[a["actor_id"] for a in c["actors"]] for c in table.plan.contexts if c["request"]["operation"] == "HUMAN"]


def ordinary_attack(actor, target, quote):
    return {"actor_id": actor, "quote": quote, "weapon_ref": None, "weapon_quote": None, "ordinary_attack": True,
            "target_id": target, "target_alternatives": []}


def held(table, actor):
    return [e for e in table.engine.journal() if e.kind == "ACTION_HELD" and e.actor_id == actor]


# ── A spent action settles the character ─────────────────────────────────────

def test_a_light_command_that_spends_the_action_completes_the_declaration_and_nobody_is_asked_anything():
    table = Table((ground_lantern(),), [action(command("IGNITE", "exp-0", "l1", "lights the lantern"))],
                  plan=LiteralPlanner())
    with table.open():
        out = table.say("Explorer 0 lights the lantern")
        assert out["error"] is None
        assert out["message"].startswith("Explorer 0: Lantern lit. Combat action accepted.")
        assert humans_asked(table) == [], "the round planner has no order to give for a finished intention"
        assert table.engine.round_index == 2 and table.source("l1")["state"] == "LIT"
        (hold,) = held(table, "exp-0")
        assert hold.details["status"] == "NO_ATTACK"
        assert table.active.round_focus is None and table.active.round_question is None
        for forbidden in ("instead", "orderable", "unsupported", "clarif"):
            assert forbidden not in out["message"].lower()


def test_only_the_characters_still_undecided_are_asked_and_the_settled_one_is_never_mentioned():
    ignite = action(command("IGNITE", "exp-0", "l1", "lights the lantern"))
    then_attack = {**dm_reply("ACTION"), "intent_updates": [ordinary_attack("exp-1", "wild-0", "attacks Creature 0")],
                   "light_commands": []}
    planner = LiteralPlanner()
    table = Table((ground_lantern(),), [ignite, then_attack], human=("exp-0", "exp-1"), plan=planner)
    with table.open():
        first = table.say("Explorer 0 lights the lantern")
        assert humans_asked(table) == [["exp-1"]], "the planner was asked about the undecided character only"
        assert first["message"].startswith("Explorer 0: Lantern lit.")
        assert table.active.round_focus == "exp-1" and table.active.round_question == "What would you like Explorer 1 to do instead?"
        assert "Explorer 0" not in table.active.round_question
        assert [o.actor_id for o in table.active.round_draft] == ["exp-0"] and table.active.round_draft[0].action == "HOLD"
        assert table.engine.round_index == 1 and not table.events("SIDE_INITIATIVE")
        # The player answers for the other character. The model that reads it is told the lantern is already lit.
        planner.attacks["exp-1"] = "wild-0"
        second = table.say("Explorer 1 attacks Creature 0", ident="d2")
        assert second["error"] is None and "Round 1 begins" in second["message"]
        assert table.facts(1)["lighting"]["done_this_round"] == [
            {"actor_id": "exp-0", "command": "IGNITE", "source_id": "l1", "to_actor_id": None}]
        assert humans_asked(table) == [["exp-1"], ["exp-1"]]
        assert table.engine.round_index == 2 and len(table.events("LIGHT_SOURCE_IGNITED")) == 1
        assert len(held(table, "exp-0")) == 1, "the settled hold is the only thing Explorer 0 did besides the light"
        attacks = [e for e in table.engine.journal() if e.kind == "MELEE_RESOLVED" and e.actor_id == "exp-1"]
        assert len(attacks) == 1


def test_a_question_that_was_open_about_a_character_is_dropped_when_its_light_command_finishes_that_character():
    table = Table((ground_lantern(),), [action(), action(command("IGNITE", "exp-0", "l1", "lights the lantern"))],
                  plan=LiteralPlanner())
    with table.open():
        table.say("Explorer 0 does something")
        assert table.active.round_focus == "exp-0"
        assert table.active.round_question == "What would you like Explorer 0 to do instead?"
        out = table.say("Explorer 0 lights the lantern", ident="d2")
        assert out["error"] is None and out["message"].startswith("Explorer 0: Lantern lit. Combat action accepted.")
        assert humans_asked(table) == [["exp-0"]], "asked once, before the light; never again about the finished intention"
        assert table.active.round_question is None and table.active.round_focus is None
        assert table.engine.round_index == 2


def test_the_question_asked_after_a_light_command_is_about_someone_else_and_is_not_repeated_next_round():
    table = Table((ground_lantern(),), [action(command("IGNITE", "exp-0", "l1", "lights the lantern")), action()],
                  human=("exp-0", "exp-1"), plan=LiteralPlanner())
    with table.open():
        table.say("Explorer 0 lights the lantern")
        assert table.active.round_focus == "exp-1"
        prompt = table.view["next_decision"]["prompt"]
        assert prompt == "What would you like Explorer 1 to do instead?" and "Explorer 0" not in prompt
        table.plan.attacks["exp-1"] = "wild-0"
        table.say("Explorer 1 attacks Creature 0", ident="d2")
        assert table.engine.round_index == 2
        fresh = table.view["next_decision"]["prompt"]
        assert fresh.startswith("Party: declare round 2 intentions"), "nothing from round 1 carries over"
        assert table.active.round_focus is None and table.active.round_question is None


# ── What stays with the round planner ────────────────────────────────────────

def test_a_character_the_player_also_instructed_is_not_settled_and_its_instruction_reaches_the_planner():
    hold = {"actor_id": "exp-0", "quote": "holds position", "weapon_ref": None, "weapon_quote": None,
            "ordinary_attack": False, "target_id": None, "target_alternatives": []}
    table = Table((ground_lantern(),), [action(command("IGNITE", "exp-0", "l1", "lights the lantern"), updates=(hold,))],
                  plan=HallucinatingPlan({}))
    with table.open():
        out = table.say("Explorer 0 lights the lantern and holds position")
        assert out["error"] is None and table.engine.round_index == 2
        (human,) = [c for c in table.plan.contexts if c["request"]["operation"] == "HUMAN"]
        mine = human["actors"][0]
        assert mine["actor_id"] == "exp-0" and mine["lighting"]["light_action_used_this_round"] is True
        assert mine["lighting"]["light_intentions_completed_this_round"] == [
            {"command": "IGNITE", "source_id": "l1", "label": "Lantern", "to_actor_id": None}]


def test_a_free_command_does_not_settle_the_character_because_it_still_has_its_action():
    carried = torch("t1", holder="exp-0")
    table = Table((carried,), [action(command("DROP", "exp-0", "t1", "drops the torch"))], plan=LiteralPlanner())
    with table.open():
        out = table.say("Explorer 0 drops the torch")
        assert out["message"].startswith("Explorer 0: ")
        assert humans_asked(table) == [["exp-0"]], "putting a light down is free: the character still needs an order"
        row = next(c for c in table.plan.contexts if c["request"]["operation"] == "HUMAN")["actors"][0]
        assert row["lighting"]["light_action_used_this_round"] is False
        assert row["lighting"]["light_intentions_completed_this_round"] == [
            {"command": "DROP", "source_id": "t1", "label": row["lighting"]["light_intentions_completed_this_round"][0]["label"],
             "to_actor_id": None}]
        assert table.engine.round_index == 1 and table.active.round_focus == "exp-0"


def test_the_planner_is_told_what_the_host_already_carried_out_and_nothing_else_changes_for_unlit_battles():
    carried = torch("t1", holder="exp-0")
    table = Table((carried,), [action()], plan=LiteralPlanner())
    with table.open():
        table.say("Explorer 0 does something")
        row = next(c for c in table.plan.contexts if c["request"]["operation"] == "HUMAN")["actors"][0]
        assert row["lighting"]["light_intentions_completed_this_round"] == []
        assert row["lighting"]["light_actions_orderable_in_round_plan"] is False


# ── Every light request reaches the typed validation ─────────────────────────

# Two explorers within arm's reach of each other (the shared lab room puts them ten feet apart).
SIDE_BY_SIDE = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 3.0), "wild-0": (20.0, 0.0), "wild-1": (20.0, 10.0)}


def test_a_hand_over_the_rules_will_refuse_still_reaches_the_bookkeeper_and_comes_back_with_its_reason(monkeypatch):
    monkeypatch.setattr(live, "POINTS", SIDE_BY_SIDE)
    carried = torch("t1", holder="exp-0")
    table = Table((carried,), [action(command("TRANSFER", "exp-0", "t1", "gives the torch to Explorer 1", to="exp-1"))],
                  human=("exp-0",), hands={"exp-1": 1}, plan=LiteralPlanner())
    with table.open():
        before = table.frozen()
        out = table.say("Explorer 0 gives the torch to Explorer 1")
        mine = table.facts()["lighting"]["actors"]["exp-0"]
        assert all(a["command"] != "TRANSFER" for a in mine["light_actions_now"]), "the rules do not allow it right now"
        assert out["status"] == "NEEDS_PLAYER_INPUT"
        assert out["message"].startswith("Explorer 0 could not do that: ")
        assert "no initiative was rolled" in out["message"]
        assert "(HANDS_FULL)" in out["message"] or "(RECEIVER_HANDS_FULL)" in out["message"], out["message"]
        assert humans_asked(table) == [], "it was never handed to the round planner as an 'unsupported order'"
        assert table.frozen() == before and table.source("t1")["holder_id"] == "exp-0"


def test_the_conversation_model_is_told_to_propose_a_light_request_even_when_the_rules_will_refuse_it():
    carried = torch("t1", holder="exp-0")
    table = Table((carried,), [action()], plan=LiteralPlanner())
    with table.open():
        table.say("Explorer 0 does something")
        note = table.facts()["lighting"]["note"]
        assert "NOT listed" in note and "still put it in light_commands" in note
        assert "the rules engine, not you, decides" in note and "leave it for the round plan" in note


def test_a_hand_over_that_is_legal_is_carried_out_and_settles_the_giver_but_not_the_receiver(monkeypatch):
    monkeypatch.setattr(live, "POINTS", SIDE_BY_SIDE)
    carried = torch("t1", holder="exp-0")
    table = Table((carried,), [action(command("TRANSFER", "exp-0", "t1", "gives the torch to Explorer 1", to="exp-1"))],
                  human=("exp-0", "exp-1"), plan=LiteralPlanner())
    with table.open():
        out = table.say("Explorer 0 gives the torch to Explorer 1")
        assert out["message"].startswith("Explorer 0: ")
        assert table.source("t1")["holder_id"] == "exp-1"
        assert humans_asked(table) == [["exp-1"]], "the receiver still has its own action to declare"
        assert table.active.round_focus == "exp-1" and [o.actor_id for o in table.active.round_draft] == ["exp-0"]
        assert table.engine.light_action_spent("exp-0") and not table.engine.light_action_spent("exp-1")


# ── 25 Dec UAT (a46d6fa): the live model reports a light action twice ────────
# DM-01 is told to report every "nonordinary order", so for "Alho picks up the lantern." the live model returns the
# typed light command AND an entry in intent_updates with no target, no weapon and no attack. In the owner's 23 Dec trace
# all four light orders came back that way. The scripts below reply exactly so; the earlier ones never did.

def also_reported(actor, quote):
    return {"actor_id": actor, "quote": quote, "weapon_ref": None, "weapon_quote": None, "ordinary_attack": False,
            "target_id": None, "target_alternatives": []}


def live_reply(text, *commands, actor="exp-0", more=()):
    return {**dm_reply("ACTION"), "intent_updates": [also_reported(actor, text), *more], "light_commands": list(commands)}


def test_drop_then_pick_up_asks_only_the_character_who_still_has_an_action():
    drop, pick = "Explorer 0 drops the lantern.", "Explorer 0 picks up the lantern."
    hold = "Explorer 1 holds position."
    table = Table((lantern("l1", holder="exp-0", remaining=7200),),
                  [live_reply(drop, command("DROP", "exp-0", "l1", drop)),
                   live_reply(pick, command("PICK_UP", "exp-0", "l1", "picks up the lantern")),
                   {**dm_reply("ACTION"), "intent_updates": [also_reported("exp-1", hold)], "light_commands": []}],
                  human=("exp-0", "exp-1"), plan=LiteralPlanner())
    with table.open():
        first = table.say(drop)
        assert first["message"].startswith("Explorer 0: Lantern put down. The round has not started.")
        assert table.active.round_focus == "exp-0", "putting a light down is free: Explorer 0 still has an action"
        second = table.say(pick, ident="d2")
        assert second["message"] == ("Explorer 0: Lantern picked up. The round has not started.\n\n"
                                     "What would you like Explorer 1 to do instead?")
        assert table.active.round_focus == "exp-1" and second["combat"]["next_decision"]["actor_id"] == "exp-1"
        assert humans_asked(table)[1:] == [["exp-1"]], "the round planner is not told about the finished character"
        assert table.engine.round_index == 1 and not table.events("SIDE_INITIATIVE")
        third = table.say(hold, ident="d3")
        assert "Round 1 begins" in third["message"] and table.engine.round_index == 2
        assert len(held(table, "exp-0")) == len(held(table, "exp-1")) == 1
        assert len(table.events("LIGHT_SOURCE_DROPPED")) == len(table.events("LIGHT_SOURCE_PICKED_UP")) == 1


class WanderingPlanner(LiteralPlanner):
    """A round planner that asks the wrong question: `asks` is (character, words) for each human request in turn."""

    def __init__(self, *asks):
        super().__init__()
        self.asks = list(asks)

    def __call__(self, body, key, timeout):
        ctx = json.loads(json.loads(body)["input"])
        if ctx["request"]["operation"] != "HUMAN" or not self.asks:
            return super().__call__(body, key, timeout)
        self.contexts.append(ctx)
        who, words = self.asks.pop(0)
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(
            {"status": "CLARIFY", "orders": [], "clarify_actor": who, "message": words})}]}]}


STALE = "Explorer 0's lantern pickup is already recorded as completed. What should Explorer 0 do in combat this round?"


def test_a_question_to_the_right_character_about_the_finished_one_is_replaced_by_the_hosts_own():
    text = "Explorer 0 lights the lantern"
    table = Table((ground_lantern(),), [live_reply(text, command("IGNITE", "exp-0", "l1", text))],
                  human=("exp-0", "exp-1"), plan=WanderingPlanner(("exp-1", STALE)))
    with table.open():
        out = table.say(text)
        assert out["message"] == "Explorer 0: Lantern lit. The round has not started.\n\nWhat does Explorer 1 do this round?"
        assert table.active.round_focus == "exp-1" and table.facts(0)["scope"]["unresolved_actor_ids"] == ["exp-0", "exp-1"]


def test_a_finished_character_is_never_questioned_even_when_the_player_said_more_about_it():
    text = "Explorer 0 lights the lantern and does something clever"
    table = Table((ground_lantern(),), [live_reply(text, command("IGNITE", "exp-0", "l1", "lights the lantern"))],
                  human=("exp-0", "exp-1"), plan=WanderingPlanner(("exp-0", STALE)))
    with table.open():
        out = table.say(text)
        assert humans_asked(table) == [["exp-0", "exp-1"]], "the extra words did reach the round planner"
        assert out["message"] == ("Explorer 0: Lantern lit. Explorer 0 has used this round's action on a light, so nothing "
                                  "further was taken. The round has not started.\n\nWhat does Explorer 1 do this round?")
        assert [(o.actor_id, o.action) for o in table.active.round_draft] == [("exp-0", "HOLD")]


def test_when_only_the_finished_character_was_left_the_round_goes_ahead_instead_of_asking():
    text = "Explorer 0 lights the lantern and does something clever"
    table = Table((ground_lantern(),), [live_reply(text, command("IGNITE", "exp-0", "l1", "lights the lantern"))],
                  plan=WanderingPlanner(("exp-0", STALE)))
    with table.open():
        out = table.say(text)
        assert out["error"] is None and table.engine.round_index == 2 and "nothing further was taken" in out["message"]


def test_a_character_speaking_for_itself_is_finished_too_and_the_other_player_is_asked():
    text = "I light the lantern"
    table = Table((ground_lantern(),), [{**live_reply(text, command("IGNITE", "exp-0", "l1", "light the lantern")),
                                        "reply_actor_id": None, "npc_order": None}],
                  human=("exp-0", "exp-1"), plan=LiteralPlanner())
    with table.open():
        out = table.say(text, speaker="exp-0")
        assert humans_asked(table) == [] and table.active.round_focus == "exp-1", out["message"]


def test_the_open_prompt_names_only_those_who_still_have_an_action():
    text = "Explorer 0 lights the lantern and Explorer 1 lights the moon"
    table = Table((ground_lantern(),), [live_reply(text, command("IGNITE", "exp-0", "l1", "Explorer 0 lights the lantern"),
                                                   command("IGNITE", "exp-1", "l1", "Explorer 1 lights the moon"))],
                  human=("exp-0", "exp-1"), plan=LiteralPlanner())
    with table.open():
        assert "Explorer 0, Explorer 1" in table.view["next_decision"]["prompt"]
        table.say(text)                                             # the second command is refused, the first stands
        assert table.view["next_decision"]["prompt"] == "Party: declare round 1 intentions for Explorer 1."


def test_a_real_further_instruction_in_the_same_words_still_reaches_the_planner():
    """Only the character's name and joining words may be left over; a verb is a new instruction."""
    from aidm.combat.session import CombatSessionService
    from aidm.dm.combat_queries import ContinuationUpdate, IntentUpdate
    table = Table((ground_lantern(),), [])
    with table.open():
        same = lambda quote, *lights, **kw: CombatSessionService._only_the_light(
            table.engine, IntentUpdate("exp-0", quote, None, None, kw.get("attack", False), kw.get("target")), lights)
        assert same("Explorer 0 Picks up the lantern", "picks up the lantern.")
        assert same("picks up", "Explorer 0 picks up the lantern")
        assert same("Explorer 0 drops the torch and lights the lantern", "drops the torch", "lights the lantern")
        assert not same("Explorer 0 lights the lantern and holds position", "lights the lantern")
        assert not same("Explorer 0 lights the lantern and moves back", "lights the lantern")
        assert not same("Explorer 0 lights the lantern", "lights the lantern", attack=True, target="wild-0")
        assert not same("Explorer 0 holds")
        assert not CombatSessionService._only_the_light(table.engine, ContinuationUpdate("exp-0", "same again", 1), ("same again",))

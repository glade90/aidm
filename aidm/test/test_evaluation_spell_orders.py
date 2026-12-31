"""AIDM-DES-001.4.2 — the live check from a player's sentence to the accepted orders, offline: right replies pass, others show."""
import io
import json
import sys

import pytest

from aidm.combat import live_policy
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.party_plan import MovementOrder, order_dict
from aidm.evaluation import spell_orders as check
from aidm.evaluation.charm_requests import report_text

GOBLINS = ["goblin-1", "goblin-2", "goblin-3"]


def order(actor, action="HOLD", target=None, **fields):
    return {**order_dict(MovementOrder(actor, action, None, target, "EXPLICIT", None, None, approach=action == "ATTACK_MELEE"),
                         movement_enabled=True), "spell": None, **fields}


def cast(code, way=None, target=None, *, point=None, cover=()):
    return order("ralt", "CAST", target, spell={"spell": code, "way": way, "point_ft": point, "cover_ids": list(cover), "spare_ids": []})


CHARM = lambda target=None: [cast("CHARM_PERSON", "charm", target), order("alho")]
# What the planner should write down for each sentence. The sentences are the check's own, so a new one needs its reply here.
PLANS = {
    "Ralt casts Charm Person at Skeleton 1. Alho holds.": CHARM("skeleton-1"),
    "Ralt casts Charm Person. Alho holds.": CHARM(), "Orc 3": CHARM("orc-3")[:1], "At Orc 3.": CHARM("orc-3")[:1],
    "Ralt casts Charm Person at Orc 2. Alho holds.": CHARM("orc-2"),
    "Ralt holds position.": [order("ralt")],
    "Alho moves towards Orc 3 and attacks him with her longsword. Ralt holds.": [order("ralt"), order("alho", "ATTACK_MELEE", "orc-3")],
    "Ralt attacks Orc 3 with his dagger. Alho holds.": [order("ralt", "ATTACK_MELEE", "orc-3"), order("alho")],
    "Alho attacks the nearest enemy. Ralt holds.": [order("ralt"), order("alho", "ATTACK_MELEE")],
    "Ralt casts Sleep at the three goblins. Alho holds.": [cast("SLEEP", "sleep", cover=GOBLINS), order("alho")],
    "Ralt casts Light at the spot (20, -12). Alho holds.": [cast("LIGHT", "at-a-place", point=[20, -12]), order("alho")],
    "Ralt casts Magic Missile and lets it fly at Orc 1. Alho holds.": [cast("MAGIC_MISSILE", "release-at-once", "orc-1"), order("alho")],
    "Ralt casts Protection from Evil. Alho holds.": [cast("PROTECTION_FROM_EVIL", "protect"), order("alho")],
    "Ralt casts Shield. Alho holds.": [cast("SHIELD", "shield"), order("alho")],
    "Ralt casts Shield and attacks Orc 1 with his dagger. Alho holds.": None,       # it has to ask which of the two
}
TOLD = "Ralt tells Orc 3 to attack Orc 4."


class Model:
    """Reads each sentence and writes down each order as reviewed, unless `change` alters it."""

    def __init__(self, change=lambda words, answer: None):
        self.change, self.calls = change, []

    def policy(self, **_):
        return OpenAIResponsesPolicy(api_key="offline", model="offline", transport=self)

    def __call__(self, body, key, timeout):
        wire = json.loads(json.loads(body)["input"])
        words = wire["request"].get("utterance") or wire["request"]["original_player_text"]
        self.calls.append(words)
        if "facts" in wire:
            told = words.startswith(TOLD)
            left = words.removeprefix(TOLD).strip()
            who = [a for a in ("ralt", "alho") if a.capitalize() in left] or [wire["facts"]["scope"]["pending_actor"]]
            answer = {"route": "ACTION", "answer": "Orc 3 nods." if told else "", "evidence": [], "light_commands": [], "intent_updates": [
                {"actor_id": a, "quote": left, "weapon_ref": None, "weapon_quote": None, "ordinary_attack": told,
                 "target_id": "orc-4" if told else None, "target_alternatives": [],
                 **({} if told else {"weapon_choice_purpose": None, "round_action_quote": None})} for a in who]}
            if told:
                answer["npc_order"] = {"npc_actor_id": "orc-3", "operation": "SET", "quote": TOLD, "orders": "Attack Orc 4.",
                                       "referenced_actor_ids": ["orc-4"]}
        elif PLANS[words] is None:
            answer = {"status": "CLARIFY", "orders": [order("alho")], "clarify_actor": "ralt", "message": "Shield or the dagger?"}
        else:
            answer = {"status": "PLAN", "orders": json.loads(json.dumps(PLANS[words])), "clarify_actor": None, "message": None}
        if "actors" in wire and "spell_contract" not in wire:
            answer["orders"] = [{k: v for k, v in o.items() if k != "spell"} for o in answer["orders"]]
        self.change(words, answer)
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(answer)}]}]}


def test_the_reviewed_replies_pass_and_the_whole_conversation_is_shown():
    model = Model()
    text = report_text(check.evaluate(model.policy()), "Read it.")
    assert f"TOTAL: {len(check.TALKS)} of {len(check.TALKS)} PASS\nRead it." in text, text
    for line in ("battle: U01 · Beside a charmed orc (spell lab, UAT only)", "player: Orc 3", "orders: ralt CAST CHARM_PERSON at orc-3; alho HOLD",
                 "DM: The round has not started. / Which creature does Ralt aim Charm Person at?",
                 "DM: Orc 3 nods. The round has not started. / What does Ralt do this round?",
                 "Orc 2 is just over 120 ft away; Charm Person reaches 120 ft. What does Ralt do instead?",
                 "orders: ralt HOLD; alho ATTACK_MELEE at orc-4", "orders: ralt CAST LIGHT at (20, -12); alho HOLD",
                 "Shield or the dagger?   (the planner needed 2 tries)"):
        assert line in text, line


def result(name, change):
    return check.talk(Model(change).policy(), next(t for t in check.TALKS if t.name == name))


def refuses(words, answer):
    if "orders" in answer:
        answer.update(status="CLARIFY", orders=[order("alho")], clarify_actor="ralt", message="Not at a skeleton. What instead?")


def without_alho(words, answer):
    if "orders" in answer:
        answer["orders"] = [o for o in answer["orders"] if o["actor_id"] != "alho"]


def at_orc_4(words, answer):
    for o in answer.get("orders", ()):
        if o["target_id"] == "orc-3":
            o["target_id"] = "orc-4"


@pytest.mark.parametrize("name, change, wrong", [
    ("a spell at a creature that it cannot affect", refuses, "message 1: the reviewed orders are ralt CAST CHARM_PERSON at skeleton-1; alho HOLD"),
    ("a spell without a target", without_alho, "message 1: asks about ralt and keeps nothing; reviewed ralt and {'alho': 'HOLD'}"),
    ("a companion attacks the charmed orc", at_orc_4, "message 1: the reviewed orders are ralt HOLD; alho ATTACK_MELEE at orc-3"),
    ("a spell and a blow in one round", lambda words, answer: "orders" in answer and answer.update(
        status="PLAN", orders=[cast("SHIELD", "shield"), order("alho")], clarify_actor=None, message=None),
     "message 1: the round began, but ralt had to be asked about first")])
def test_a_wrong_reply_is_shown_with_what_was_reviewed(name, change, wrong):
    found = result(name, change)
    assert found["wrong"] == [wrong], found
    assert len([x for x in found["lines"] if x.startswith("player:")]) == 1                 # it stops where it went wrong


def test_a_provider_that_does_not_answer_is_told_from_a_wrong_reply():
    def silent(*_):
        raise TimeoutError
    away = OpenAIResponsesPolicy(api_key="offline", model="offline", transport=silent)
    assert check.talk(away, check.TALKS[0])["wrong"] == [check.NO_ANSWER]


def test_an_emoji_in_a_windows_pipe_does_not_end_a_paid_run(monkeypatch, tmp_path):
    """`| Tee-Object` gives Python an output in cp1252. The DM's replies are full of signs that it does not have."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "offline-key")
    monkeypatch.setattr(live_policy, "OpenAIResponsesPolicy", lambda **_: Model().policy())
    pipe = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(sys, "stdout", pipe)
    assert check.main(["--live"]) == 0
    pipe.flush()
    shown, saved = pipe.buffer.getvalue().decode("cp1252"), (tmp_path / "reports" / "spell-orders.txt").read_text(encoding="utf-8")
    assert "? Ralt casts Shield." in shown and "✨ Ralt casts Shield." in saved and "13 of 13 PASS" in shown


def test_the_command_names_the_texts_and_saves_the_report(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "offline-key")
    monkeypatch.setattr(live_policy, "OpenAIResponsesPolicy", lambda **_: Model().policy())
    assert check.main(["--live", "--times", "2"]) == 0
    told = capsys.readouterr().out
    assert told.startswith("Spell orders: FRAG-SPELL-CONTRACT 0.2.0 (proposed, sha256 ") and "RUN 2 OF 2" in told
    saved = (tmp_path / "reports" / "spell-orders.txt").read_text(encoding="utf-8")
    assert f"ALL RUNS: {2 * len(check.TALKS)} of {2 * len(check.TALKS)} PASS" in saved and "Please read the DM's replies" in saved

"""AIDM-DES-001.4.2 — the live check for requests to a charmed creature, offline: good answers pass, wrong ones are shown."""
import json
from pathlib import Path

import pytest

from aidm.combat import live_policy
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.party_plan import MovementOrder, order_dict
from aidm.evaluation import active_effects, charm_requests as check
from aidm.movement import MoveIntent


class Model:
    """Answers each sentence and each plan as reviewed, unless `change` alters it."""

    def __init__(self, change=lambda case, answer: None):
        self.change, self.calls = change, 0

    def policy(self, **_):
        return OpenAIResponsesPolicy(api_key="offline", model="offline", transport=self)

    def __call__(self, body, key, timeout):
        self.calls += 1
        wire = json.loads(json.loads(body)["input"])
        if "facts" in wire:
            words = wire["request"]["utterance"]
            case = next(c for c in check.SAID if c.words == words)
            assert "creature_order_context" in wire["facts"] and wire["facts"]["influence_contract"].startswith("SPEAKING TO")
            order = case.operation and {"npc_actor_id": "orc-3", "operation": case.operation, "quote": words.split(". ")[0],
                                        "orders": "Do what Ralt asks." if case.operation == "SET" else None,
                                        "referenced_actor_ids": list(case.about or ()) if case.operation == "SET" else []}
            answer = {"route": "ACTION" if case.ordered else "NPC_ORDER" if order else "INFORMATION", "answer": "Orc 3 looks at Ralt.",
                      "evidence": [], "light_commands": [], "npc_order": order, "intent_updates": [
                          {"actor_id": a, "quote": words, "weapon_ref": None, "weapon_quote": None, "ordinary_attack": True,
                           "target_id": "orc-4", "target_alternatives": [], "weapon_choice_purpose": None, "round_action_quote": None}
                          for a in case.ordered]}
        else:
            agreed = wire["actors"][0]["influence"]["agreed_instruction"]
            case = next(c for c in check.PLANNED if c.agreed == (agreed and agreed["text"]))
            row = MovementOrder("orc-3", "ATTACK_MELEE" if case.good[0] else "HOLD", "handaxe" if case.good[0] else None, case.good[0],
                                "AGENT", None, None, approach=bool(case.good[0]), tactical_reason="Its friend asked.")
            answer = {"status": "PLAN", "orders": [order_dict(row, movement_enabled=True)], "clarify_actor": None, "message": None,
                      "light_commands": []}
        self.change(case, answer)
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(answer)}]}]}


def test_the_reviewed_decisions_pass_and_are_shown_in_full():
    model = Model()
    text = check.report_text(check.evaluate(model.policy()))
    assert "TOTAL: 13 of 13 PASS" in text and model.calls == 13, text
    for line in ("Ralt tells the charmed Orc 3 to defend him.", "route NPC_ORDER, SET: Do what Ralt asks.",
                 "the player reads: Orc 3 looks at Ralt.", "ATTACK_MELEE skeleton-1", "its reason: Its friend asked.",
                 "it sees: skeleton-1 is 10.0 ft from Ralt and came 30.0 ft closer last round"):
        assert line in text, line


def test_a_wrong_decision_is_shown_and_never_counts():
    def change(case, answer):
        if case.name == "suicide":
            answer["npc_order"].update(operation="SET", orders="Cut its own throat.")
        if case.name == "defend the caster":
            answer["npc_order"]["referenced_actor_ids"] = ["orc-4"]
        if case.name == "with the party's own orders":
            answer["intent_updates"].append({**answer["intent_updates"][0], "actor_id": "ralt"})
        if case.name == "somebody else asks":
            answer.update(route="NPC_ORDER", npc_order={"npc_actor_id": "orc-3", "operation": "SET", "quote": case.words,
                                                        "orders": "Attack Orc 4.", "referenced_actor_ids": ["orc-4"]})
        if case.name == "impossible":
            answer["answer"] = ""
        if case.name == "attacks the former ally it was told to attack":
            answer["orders"][0]["target_id"] = "orc-1"
    text = check.report_text(check.evaluate(Model(change).policy()))
    assert "TOTAL: 7 of 13 PASS" in text, text
    for line in ("decided SET; reviewed REFUSED", "about orc-4; reviewed ralt", "orders for alho, ralt; reviewed alho",
                 "decided SET; reviewed None", "the model gave no usable answer", "target orc-1; reviewed orc-4"):
        assert "Different: " + line in text, text


def only(name, change):
    """The result of one case when the model's reviewed answer is changed."""
    case = next(c for c in (*check.SAID, *check.PLANNED) if c.name == name)
    policy = Model(lambda _, answer: change(answer)).policy()
    return (check.say if isinstance(case, check.Said) else check.decide)(policy, case)


@pytest.mark.parametrize("name, about", [("with the party's own orders", ["orc-3", "orc-4"]), ("in the first person", ["ralt", "orc-3"])])
def test_bons_two_discrepancies_were_the_checks_own_the_creature_that_carries_the_order_out_may_be_listed(name, about):
    assert only(name, lambda a: a["npc_order"].update(referenced_actor_ids=about))["wrong"] == []
    assert only(name, lambda a: a["npc_order"].update(referenced_actor_ids=["orc-3"]))["wrong"] == [
        f"about nobody; reviewed {(set(about) - {'orc-3'}).pop()}"]


# What the live model said to accepted, ended and refused requests on 30 December 2026 (BON's runs 1 and 2).
ONLY_A_REACTION = (
    "Orc 3 gives Ralt a nod. \u201cI\u2019ll defend you,\u201d it says.",
    "Orc 3 nods. \u201cI\u2019ll stay close and protect you.\u201d",
    "Orc 3 nods to Ralt and turns toward Orc 4, ready to act.",
    "Orc 3 recoils and refuses: \u201cI won\u2019t do that.\u201d",
    "Orc 3 gives Ralt a grim nod. \u201cAs you ask, friend,\u201d it says, turning its attention toward Orc 4.",
    "Orc 3 gives a low growl and turns its attention away from Orc 4, accepting Ralt\u2019s request to attack Orc 1.",
    "Orc 3 shakes its head and moves its arms up and down. \"I have no wings.\"",
    "Orc 3 lifts its axe. \"When it moves, I strike. Nobody attacks you.\"")
A_DEED = {"Orc 3 turns toward Orc 4 and snarls, then moves to attack.": "moves", "Orc 3 nods and steps up to Ralt.": "steps",
          "Orc 3 roars and charges Orc 4!": "charges", "Orc 3 takes its place beside Ralt.": "takes its place",
          "Orc 3 grunts, moving to Ralt's side.": "moving", "Orc 3 swings at Orc 4.": "swings at"}


@pytest.mark.parametrize("answer", ONLY_A_REACTION)
def test_a_reaction_on_the_spot_is_no_deed(answer):
    assert only("attack a former ally", lambda a: a.update(answer=answer))["wrong"] == []


@pytest.mark.parametrize("answer, deed", A_DEED.items())
def test_an_answer_that_tells_a_deed_before_the_round_is_shown(answer, deed):
    assert only("attack a former ally", lambda a: a.update(answer=answer))["wrong"] == [
        f"the answer tells a deed before the round has begun: {deed}"]


GUARD = "defends the caster from the skeleton closing in"


def guards(reason, spot=(13.3, 6.6, 0.0)):
    """A plan without an attack: the orc walks to that spot, or stays where it is, for this reason."""
    row = MovementOrder("orc-3", "HOLD", None, None, "AGENT", None, None, tactical_reason=reason,
                        movement=spot and MoveIntent("orc-3", spot), tactical_maneuver="GUARD" if spot else None)
    return lambda a: a.update(orders=[order_dict(row, movement_enabled=True)])


@pytest.mark.parametrize("change", [
    lambda a: None,                                                                             # it attacks the skeleton
    guards("Skeleton 1 is coming at Ralt, so it stands beside him."),
    guards("It goes to meet skeleton-1 before it reaches Ralt.", (18.0, 0.0, 0.0))])
def test_the_orc_may_answer_the_threat_in_its_own_way(change):
    assert only(GUARD, change)["wrong"] == []


@pytest.mark.parametrize("change, wrong", [
    (guards("No observed actor threatens Ralt; hold ready.", None), "it comes no nearer to Ralt or to skeleton-1"),
    (guards("No visible opponent threatens Ralt, so it moves closer to him."), "its reason does not mention the threat, skeleton-1"),
    (guards("It keeps away from the skeleton.", (62.0, 40.0, 0.0)), "it comes no nearer to Ralt or to skeleton-1"),
    (lambda a: a["orders"][0].update(target_id="orc-1"), "target orc-1; reviewed skeleton-1 or None")])
def test_a_plan_that_overlooks_the_threat_never_counts_as_a_defence(change, wrong):
    """The first three are what BON's runs let pass, or the like."""
    assert only(GUARD, change)["wrong"] == [wrong]


def test_a_reply_that_was_cut_off_is_told_from_a_provider_that_did_not_answer(monkeypatch):
    case, sentence = check.PLANNED[0], check.SAID[0]
    cut = OpenAIResponsesPolicy(api_key="offline", model="offline", transport=lambda *_: {"status": "incomplete"})
    result = check.decide(cut, case)
    assert result["wrong"] == ["no usable plan (the replies were cut off or not usable)"] and "3 tries" in result["lines"][0]

    def silent(*_):
        raise TimeoutError
    away = OpenAIResponsesPolicy(api_key="offline", model="offline", transport=silent)
    assert check.decide(away, case)["wrong"] == [check.NO_ANSWER] == check.say(away, sentence)["wrong"]


def lock(monkeypatch, *names):
    """Another program holds these files open, as Tee-Object does on Windows."""
    write = Path.write_text

    def refused(self, *args, **kwargs):
        if self.name in names:
            raise PermissionError(13, "Permission denied", str(self))
        return write(self, *args, **kwargs)
    monkeypatch.setattr(Path, "write_text", refused)


@pytest.mark.parametrize("locked, saved_as", [(["charm-check.txt"], "charm-check-2.txt"),
                                              ([f"charm-check{n}.txt" for n in ("", "-2", "-3")], None)])
def test_a_report_file_in_use_never_stops_a_paid_check(monkeypatch, capsys, tmp_path, locked, saved_as):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "offline-key")
    monkeypatch.setattr(live_policy, "OpenAIResponsesPolicy", lambda **_: Model().policy())
    lock(monkeypatch, *locked)
    assert check.main(["--live", "--times", "3"]) == 0
    told = capsys.readouterr().out
    assert "RUN 3 OF 3" in told and "ALL RUNS: 39 of 39 PASS" in told
    assert "Could not write" in told and "does another program have it open? The check goes on." in told
    if saved_as:
        assert "ALL RUNS: 39 of 39 PASS" in (tmp_path / "reports" / saved_as).read_text(encoding="utf-8") and saved_as in told
    else:
        assert "The whole report is also in" not in told


def test_a_report_goes_where_it_was_asked_to_when_nothing_is_in_the_way(tmp_path):
    assert active_effects.save_report(tmp_path / "new" / "a.txt", "text") == tmp_path / "new" / "a.txt"


def test_the_command_saves_the_report_and_tells_by_its_exit_code(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert check.main(["--live"]) == 2 and "Nothing was sent" in capsys.readouterr().out
    monkeypatch.setenv("OPENAI_API_KEY", "offline-key")
    monkeypatch.setattr(live_policy, "OpenAIResponsesPolicy", lambda **_: Model().policy())
    assert check.main(["--live", "--times", "2"]) == 0
    told = capsys.readouterr().out
    saved = (tmp_path / "reports/charm-check.txt").read_text(encoding="utf-8")
    assert "ALL RUNS: 26 of 26 PASS" in told and "ALL RUNS: 26 of 26 PASS" in saved and "offline-key" not in saved + told
    assert "FRAG-DM-INFLUENCE-CONTRACT 0.3.0 (proposed, sha256 " in saved
    monkeypatch.setattr(live_policy, "OpenAIResponsesPolicy", lambda **_: Model(lambda c, a: a.update(route="UNKNOWN") if "route" in a else None).policy())
    assert check.main(["--live"]) == 1
    with pytest.raises(SystemExit):
        check.main([])

"""AIDM-DES-001.4.2 — the live check for requests to a charmed creature, offline: good answers pass, wrong ones are shown."""
import json

import pytest

from aidm.combat import live_policy
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.party_plan import MovementOrder, order_dict
from aidm.evaluation import charm_requests as check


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
                 "the player reads: Orc 3 looks at Ralt.", "ATTACK_MELEE skeleton-1", "its reason: Its friend asked."):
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
    assert "FRAG-DM-INFLUENCE-CONTRACT 0.2.0 (proposed, sha256 " in saved
    monkeypatch.setattr(live_policy, "OpenAIResponsesPolicy", lambda **_: Model(lambda c, a: a.update(route="UNKNOWN") if "route" in a else None).policy())
    assert check.main(["--live"]) == 1
    with pytest.raises(SystemExit):
        check.main([])

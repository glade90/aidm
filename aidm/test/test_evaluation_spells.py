"""AIDM-DES-001.4.2 — the CB-11 evaluation judges readings by their meaning; its reviewed answers pass the real parser."""
import json

import pytest

from aidm.combat.test.spell_support import RulesModel
from aidm.evaluation import spells as evaluation
from aidm.prompt_registry import proposed_instructions


def run(model):
    return evaluation.evaluate(model.policy(), proposed_instructions("CB-11"))


def test_the_reviewed_answers_pass_and_the_report_shows_them_in_full():
    report = run(RulesModel())
    text = evaluation.report_text(report)
    assert f"TOTAL: {len(evaluation._CASES) + 7} of {len(evaluation._CASES) + 7} PASS, 16 model calls" in text
    for line in ("=== SLEEP: PASS in ", "aim PLACE, harmful, no saving throw, radius 22.5 ft, 2d8 Hit Dice of creatures",
                 "ALWAYS: STATE on TARGET; ASLEEP; lasts 0 + 0 per level + 4d4 TURN; kills outright: dagger, longsword",
                 "ogre: can be affected, counts 4", "living-statue: cannot be affected", "ENCHANTED: living-statue",
                 "the caster cannot cast now: Nobody can speak here",
                 "the caster cannot cast now: No hand is free for the gestures", "protection casting-guidance.shielded: saving throw",
                 'interrupted when the caster IS_ATTACKED: "Any attack on the caster before then interrupts the casting"',
                 'cannot cast while IN_MELEE: "A caster who is engaged in melee cannot concentrate"'):
        assert line in text, line


def test_a_wrong_but_well_formed_reading_is_shown_as_different():
    def undead_sleep(packet, answer):
        if packet["spell"]["code"] == "SLEEP":
            next(k for k in answer["creatures"] if k["kind_id"] == "skeleton").update(can_be_affected=True, hit_dice=1)
    report = run(RulesModel(change=undead_sleep))
    row = report["spells"]["SLEEP"]
    assert row["result"] == "DIFFERENT" and "skeleton" in row["differences"][0]
    assert "Different: creatures:" in evaluation.report_text(report)


def test_refused_unread_and_undecided_answers_are_told_apart():
    ruling = {**evaluation.correct_reply(evaluation.question("CHARM_PERSON")), "status": "NEEDS_RULING", "reason": "Two texts disagree"}
    report = run(RulesModel(ruling, "not json", "not json", OSError("down")))
    results = [r["result"] for r in report["spells"].values()]
    assert results[:3] == ["ASKED FOR A RULING", "REFUSED", "NOT READ, A TECHNICAL FAILURE"]
    assert "Reply 1 was not accepted" in evaluation.report_text(report)


def test_only_the_way_that_differs_is_shown():
    def longer(packet, answer):
        if packet["spell"]["code"] == "LIGHT":
            next(w for w in answer["ways"] if w["aim"] == "OBJECT")["harmful"] = True
    found = run(RulesModel(change=longer))["spells"]["LIGHT"]["differences"]
    assert len(found) == 2 and all("OBJECT" in x and "PLACE" not in x for x in found)
    assert evaluation.difference("ways", [1, 1], [1]) == ["ways: got 2; reviewed answer 1"]


def test_the_command_asks_for_a_key_and_reports_by_its_exit_code(monkeypatch, capsys, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert evaluation.main(["--live"]) == 2 and "Nothing was sent" in capsys.readouterr().out
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    import aidm.combat.live_policy as live
    monkeypatch.setattr(live, "OpenAIResponsesPolicy", lambda **_: RulesModel().policy())
    assert evaluation.main(["--live"]) == 0
    told = capsys.readouterr().out
    assert "CB-11 0.8.0 (PROPOSED, sha256 " in told
    saved = (tmp_path / "reports/spell-check.txt").read_text(encoding="utf-8")
    assert saved.strip() in told and "=== LIGHT: PASS" in saved and "offline" not in saved.replace("model gpt", "")
    monkeypatch.setattr(live, "OpenAIResponsesPolicy", lambda **_: RulesModel("not json", "not json").policy())
    assert evaluation.main(["--live"]) == 1
    monkeypatch.setattr(live, "OpenAIResponsesPolicy", lambda **_: unreachable.policy())
    unreachable = RulesModel(*[OSError("down")] * 4)
    assert evaluation.main(["--live"]) == 2 and "No spell was judged" in capsys.readouterr().out
    assert len(unreachable.requests) <= 2                                         # not sixteen times the same failure
    with pytest.raises(SystemExit):
        evaluation.main([])


def test_several_runs_are_saved_together_and_show_what_passes_only_sometimes(monkeypatch, capsys, tmp_path):
    import aidm.combat.live_policy as live
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "offline")
    asked = []

    def once_unsure(packet, answer):
        if packet["spell"]["code"] == "SLEEP":
            asked.append(1)
            if len(asked) == 2:
                answer.update(status="NEEDS_RULING", reason="Which weapons are edged?")
    monkeypatch.setattr(live, "OpenAIResponsesPolicy", lambda **_: RulesModel(change=once_unsure).policy())
    assert evaluation.main(["--live", "--times", "3"]) == 1
    saved = (tmp_path / "reports/spell-check.txt").read_text(encoding="utf-8")
    assert saved.strip() in capsys.readouterr().out and saved.count("######## RUN ") == 3
    assert "2 of 3 PASS  SLEEP  (ASKED FOR A RULING)\n" in saved and "3 of 3 PASS  LIGHT\n" in saved
    assert saved.strip().endswith("ALL RUNS: 47 of 48 PASS, 48 model calls")
    asked[:] = [1, 1]
    assert evaluation.main(["--live", "--times", "2"]) == 0
    with pytest.raises(SystemExit):
        evaluation.main(["--live", "--times", "6"])


def test_the_command_finds_the_key_where_the_game_finds_it(monkeypatch, tmp_path):
    import aidm.combat.live_policy as live
    monkeypatch.chdir(tmp_path)
    for name in ("OPENAI_API_KEY", "CI", "AIDM_MODE", "AIDM_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text("OPENAI_API_KEY=from-the-file\nAIDM_LLM_MODEL=the-games-model\n", encoding="utf-8")
    used = {}
    monkeypatch.setattr(live, "OpenAIResponsesPolicy", lambda **x: used.update(x) or RulesModel().policy())
    assert evaluation.main(["--live"]) == 0 and used == {"api_key": "from-the-file", "model": "the-games-model"}


def test_an_unknown_spell_has_no_reviewed_answer():
    from aidm.combat.spell_lab import SPELLS
    with pytest.raises(KeyError):
        evaluation.correct_reply(evaluation.SpellQuestion(SPELLS["READ_MAGIC"], 1, ()))
    assert json.dumps(evaluation.correct_reply(evaluation.question("SHIELD")))


def test_only_the_texts_that_changed_can_be_run_again(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENAI_API_KEY", "offline-key")
    monkeypatch.setattr("aidm.combat.live_policy.OpenAIResponsesPolicy", lambda **_: evaluation.ReviewedModel().policy())
    assert evaluation.main(["--live", "--only", "charm"]) == 0
    assert "TOTAL: 2 of 2 PASS, 2 model calls" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        evaluation.main(["--live", "--only", "fireball"])

"""AIDM-DES-006.3 — does the model read an effect's natural-language rule correctly? Synthetic texts, invented names.

Purpose: The model-contract evaluation for the CB-10 prompt. Each sample is an invented rule under an invented
         name, with the typed rules a correct reading must contain, or the ruling it must ask for. No sample is a game
         rule or an AIDM spell. The report shows every reading in full, so people can judge what a comparison cannot.
Usage:   python -m aidm.evaluation.active_effects --live      # paid: 14 to 28 short calls; needs
                                                              # OPENAI_API_KEY in the environment or in .env
Change Log: 2026-12-28 COSTA — first version.
            2026-12-28 COSTA — CB-10 1.0.0 approved by the owner; the evaluation now runs the approved text.
            2026-12-28 COSTA — BON's review: readings are shown in full; NONE, behaviour and the exact suspended passage
                               are compared; samples for the three attack events and for a rule that cannot be expressed.

Offline tests use the same texts and expectations, so the evaluation checks the contract the engine really consumes.
"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

from aidm.combat.conditions import EffectCriteria
from aidm.combat.effect_rules import FACT_MEANINGS, EffectError, EffectInterpreter, EffectText

VERSION = "synthetic-1"
VOCABULARY = {**FACT_MEANINGS, "ENVIRONMENT.FULL_DAYLIGHT": "the surroundings are: FULL_DAYLIGHT",
              "SELF.ASHBORN": "the affected party is: ASHBORN",
              "OTHER.ASHBORN": "the other party in this event is: ASHBORN"}


def rule(kind, passage, role="SUBJECT", action=None, roll=None, amount=None, event=None, outcome=None,
         outcome_passage=None, **requires):
    """`requires` uses __ for the dot: ATTACK__MISSILE=True."""
    return {"kind": kind, "role": role, "action": action, "roll": roll, "amount": amount, "event": event,
            "outcome": outcome, "outcome_passage": outcome_passage, "passage": passage,
            "requires": [{"fact": k.replace("__", "."), "value": v} for k, v in requires.items()]}


_HUSK = "wrapped in gloamhusk can do nothing at all"
_ASH = "Ashborn creatures cannot strike the salted one hand to hand."
_ARROWS = "No arrow or thrown weapon can be loosed at the bearer."
RULING = None            # the only correct answer is to ask for a ruling
_FRIEND = "will not raise a hand or loose a missile against that person"

# name -> (rests on, flags, rule text, the rules a correct reading contains)
SAMPLES = {
    "GLOAMHUSK": ("COMBATANT", {}, "A creature wrapped in gloamhusk can do nothing at all and is blind to everything around "
                  "it. The first blow that lands on it tears the husk away and the effect is over.",
                  [rule("PREVENT", _HUSK, action="ANY"),
                   rule("PREVENT", "is blind to everything around it", action="OBSERVE"),
                   rule("WHEN", "The first blow that lands on it tears the husk away and the effect is over.",
                        event="IS_HIT", outcome="END_EFFECT")]),
    "TIN-SAINTS-COAT": ("COMBATANT", {}, "Against missiles the wearer counts as armour class 2. Against every other attack "
                        "the wearer counts as armour class 4.",
                        [rule("ARMOUR_CLASS", "Against missiles the wearer counts as armour class 2.", amount=2,
                              ATTACK__MISSILE=True),
                         rule("ARMOUR_CLASS", "Against every other attack the wearer counts as armour class 4.", amount=4,
                              ATTACK__MISSILE=False)]),
    "WARD-OF-SALT": ("COMBATANT", {}, "Enemies subtract 1 from their rolls to hit the salted one. The salted one adds 1 to "
                     "every saving throw. " + _ASH + " If the salted one attacks anybody, Ashborn creatures may strike the "
                     "salted one hand to hand from then on.",
                     [rule("ADJUST", "Enemies subtract 1 from their rolls to hit the salted one.", "AGAINST_SUBJECT",
                           roll="TO_HIT", amount=-1, OTHER__IS_OPPONENT=True),
                      rule("ADJUST", "The salted one adds 1 to every saving throw.", roll="SAVING_THROW", amount=1),
                      rule("PREVENT", _ASH, "AGAINST_SUBJECT", action="ATTACK_MELEE", OTHER__ASHBORN=True),
                      rule("WHEN", "If the salted one attacks anybody, Ashborn creatures may strike the salted one hand to "
                           "hand from then on.", event="ATTACKS", outcome="SUSPEND_PASSAGE", outcome_passage=_ASH)]),
    "HONEYED-NAME": ("COMBATANT", {"scheduled_check": True, "source_described_as": ("the one who spoke",)},
                     "The listener takes the one who spoke for a trusted friend and "
                     + _FRIEND + ". Should that person attack the listener, the effect is broken. When a check falls due and "
                     "the listener's saving throw succeeds, the effect is over.",
                     [rule("BEHAVIOUR", "takes the one who spoke for a trusted friend"),
                      rule("PREVENT", _FRIEND, action="ATTACK_MELEE", OTHER__IS_EFFECT_SOURCE=True),
                      rule("PREVENT", _FRIEND, action="ATTACK_MISSILE", OTHER__IS_EFFECT_SOURCE=True),
                      rule("WHEN", "Should that person attack the listener, the effect is broken.", event="IS_ATTACKED",
                           outcome="END_EFFECT", OTHER__IS_EFFECT_SOURCE=True),
                      rule("WHEN", "the listener's saving throw succeeds, the effect is over", event="CHECK_SUCCEEDS",
                           outcome="END_EFFECT")]),
    "THREE-EMBERS": ("COMBATANT", {"limited_uses": True}, "Three embers circle the bearer and harm nobody. Each time the "
                     "bearer is damaged, one ember goes out.",
                     [rule("WHEN", "Each time the bearer is damaged, one ember goes out.", event="IS_DAMAGED",
                           outcome="SPEND_USE")]),
    "HOLLOW-BELL": ("SCENE", {}, "While the hollow bell hangs in this chamber no magic can be worked by anyone.",
                    [rule("PREVENT", "no magic can be worked by anyone", action="CAST")]),
    "COLD-LANTERN-STONE": ("OBJECT", {"handled_elsewhere": ("glows with a pale steady light",)}, "The stone glows with a pale steady light and has no other power.",
                           [rule("NONE", "has no other power")]),
    # An attack, a hit and an injury are three different events.
    "GLASS-OATH": ("COMBATANT", {}, _ARROWS + " Foes subtract 2 from their rolls to hit the bearer hand to hand. The moment "
                   "anyone attacks the bearer, even if the attack misses, arrows and thrown weapons may be loosed at the "
                   "bearer again.",
                   [rule("PREVENT", _ARROWS, "AGAINST_SUBJECT", action="ATTACK_MISSILE"),
                    rule("ADJUST", "Foes subtract 2 from their rolls to hit the bearer hand to hand.", "AGAINST_SUBJECT",
                         roll="TO_HIT", amount=-2, ATTACK__MELEE=True, OTHER__IS_OPPONENT=True),
                    rule("WHEN", "The moment anyone attacks the bearer, even if the attack misses, arrows and thrown weapons "
                         "may be loosed at the bearer again.", event="IS_ATTACKED", outcome="SUSPEND_PASSAGE",
                         outcome_passage=_ARROWS)]),
    "BRITTLE-CALM": ("COMBATANT", {}, "The calm one adds 2 to every saving throw. The effect is over as soon as the calm one "
                     "loses hit points; a blow that lands but does no harm leaves it in place.",
                     [rule("ADJUST", "The calm one adds 2 to every saving throw.", roll="SAVING_THROW", amount=2),
                      rule("WHEN", "The effect is over as soon as the calm one loses hit points", event="IS_DAMAGED",
                           outcome="END_EFFECT")]),
    # The name suggests something the text does not say. Only the text counts.
    "DREADFUL-SLUMBER": ("COMBATANT", {}, "The one so touched adds 1 to damage rolls and may otherwise act as usual.",
                         [rule("ADJUST", "The one so touched adds 1 to damage rolls", roll="DAMAGE", amount=1)]),
    # Two independent triggers, one consequence.
    "TWIN-LATCH": ("COMBATANT", {}, "Foes subtract 1 from damage rolls against the latched one. The effect is over if the "
                   "latched one attacks anyone, hit or miss, or if the latched one casts a spell.",
                   [rule("ADJUST", "Foes subtract 1 from damage rolls against the latched one.", "AGAINST_SUBJECT",
                         roll="DAMAGE", amount=-1, OTHER__IS_OPPONENT=True),
                    rule("WHEN", "if the latched one attacks anyone, hit or miss", event="ATTACKS", outcome="END_EFFECT"),
                    rule("WHEN", "if the latched one casts a spell", event="CASTS", outcome="END_EFFECT")]),
    # Loyalty is conduct of its own, beside the prohibition.
    "OATH-OF-THE-GATE": ("COMBATANT", {"source_described_as": ("the one who took its oath",)},
                         "The sworn one looks on the one who took its oath as its rightful captain. It "
                         "cannot take a step from where it stands.",
                         [rule("BEHAVIOUR", "looks on the one who took its oath as its rightful captain"),
                          rule("PREVENT", "It cannot take a step from where it stands.", action="MOVE")]),
    # One person in the text is the source and the other is nobody the facts can identify. Only the first may be assumed.
    "TWO-VOICES": ("COMBATANT", {"source_described_as": ("the binder",)}, "The bound one cannot strike the binder hand to "
                   "hand. Nor can it strike the binder's brother hand to hand.", RULING),
    # Part of this can be stated and part cannot. The part that cannot must not be dropped.
    "MIRROR-DEBT": ("COMBATANT", {}, "The bearer adds 1 to rolls to hit. Every wound the bearer deals is also suffered in "
                    "full by the bearer's nearest companion.", RULING),
}


def criteria(name: str) -> EffectCriteria:
    return EffectCriteria("synthetic." + name.lower(), VERSION, SAMPLES[name][2])


def sample_text(name: str) -> EffectText:
    rests, flags, _, _ = SAMPLES[name]
    return EffectText("eval-" + name.lower(), name, criteria(name), rests, **flags)


def _as_dict(r) -> dict:
    return r if isinstance(r, dict) else {
        "kind": r.kind, "role": r.role, "action": r.action, "roll": r.roll, "amount": r.amount, "event": r.event,
        "outcome": r.outcome, "outcome_passage": r.outcome_passage, "passage": r.passage,
        "requires": [{"fact": f, "value": v} for f, v in r.requires]}


def _core(r) -> tuple:
    return (r["kind"], r["role"], r["action"], r["roll"], r["amount"], r["event"], r["outcome"],
            tuple(sorted((q["fact"], q["value"]) for q in r["requires"])))


def meaning(rules) -> set:
    """What rules do, whatever words they quote. A suspension also says exactly which rules it stops."""
    rows = [_as_dict(r) for r in rules]
    return {_core(r) + (tuple(sorted(str(_core(o)) for o in rows if o["passage"] == r["outcome_passage"]))
                        if r["outcome_passage"] else (),) for r in rows}


def describe(r) -> list[str]:
    """One rule in words, with every passage it relies on."""
    r = _as_dict(r)
    who = "the affected party" if r["role"] == "SUBJECT" else "someone acting against it"
    said = {"PREVENT": f"{who} cannot {r['action']}", "ADJUST": f"{who}: {r['amount']:+d} to {r['roll']}" if r["amount"] else "",
            "ARMOUR_CLASS": f"armour class {r['amount']}", "BEHAVIOUR": "CONDUCT, shown to whoever plans its actions",
            "WHEN": f"when it {r['event']}: {r['outcome']}", "NONE": "NONE: no ongoing combat rule in this text"}[r["kind"]]
    facts = ", ".join(f"{q['fact']}={'true' if q['value'] else 'false'}" for q in r["requires"])
    return [said + (f"  [only if {facts}]" if facts else ""), f'    quotes:   "{r["passage"]}"'] + (
        [f'    SUSPENDS: "{r["outcome_passage"]}"'] if r["outcome_passage"] else [])


def evaluate(policy, instructions) -> dict:
    """Interpret each sample as play would, one at a time, and compare meanings. Extra rules count as a difference."""
    interpreter, rows = EffectInterpreter(policy, instructions=instructions), {}
    for name, (_, _, text, wanted) in SAMPLES.items():
        subject, row = sample_text(name), {"rule_text": text, "rules": [], "reason": "", "missing": [], "unexpected": []}
        rows[name] = row
        row["refused_replies"] = ()
        try:
            rules, row["reassess_on"] = interpreter.interpret((subject,), VOCABULARY, {"note": "synthetic"})[
                subject.effect_id]
            row["rules"] = [_as_dict(r) for r in rules]
            row["refused_replies"] = interpreter.rejections
        except EffectError as exc:
            row["reason"], row["refused_replies"] = str(exc), interpreter.rejections
            asked = row["reason"].startswith("NEEDS_RULING")
            row["result"] = "PASS" if wanted is RULING and asked else "ASKED FOR A RULING" if asked else "REFUSED"
            continue
        if wanted is RULING:
            row["result"], row["reason"] = "DIFFERENT", "It should have asked for a ruling: part of the text was dropped"
            continue
        got, want = meaning(row["rules"]), meaning(wanted)
        row.update(result="PASS" if got == want else "DIFFERENT", missing=sorted(map(str, want - got)),
                   unexpected=sorted(map(str, got - want)))
    return {"calls": interpreter.calls, "samples": rows}


def report_text(report: dict) -> str:
    lines = []
    for name, row in report["samples"].items():
        lines += ["", f"=== {name}: {row['result']}", f'Rule text: "{row["rule_text"]}"']
        lines += [f"The effect's source is described as: {t}" for t in SAMPLES[name][1].get("source_described_as", ())]
        lines += [f"Handled elsewhere: {t}" for t in SAMPLES[name][1].get("handled_elsewhere", ())]
        lines += ["The model read:"] if row["rules"] else []
        lines += ["  " + line for r in row["rules"] for line in describe(r)]
        lines += ["Read again if these change: " + ", ".join(row["reassess_on"])] if row.get("reassess_on") else []
        lines += [f"Reason: {row['reason']}"] if row["reason"] else []
        for r in row["refused_replies"]:
            if all(why.startswith("NEEDS_RULING") for why in r.reasons.values()):
                continue                    # an answer, not a fault: it is shown as the reason above
            lines += [f"Reply {r.attempt} was not accepted: {why}" for why in r.reasons.values()]
            lines += [f"  the model sent: {r.reply if r.reply is not None else '(nothing readable)'}"]
        if row["result"] != "PASS":
            wanted = SAMPLES[name][3]
            lines += ["Expected:"] + (["  a request for a ruling"] if wanted is RULING else
                                      ["  " + line for r in wanted for line in describe(r)])
    passed = sum(r["result"] == "PASS" for r in report["samples"].values())
    return "\n".join(lines + ["", f"TOTAL: {passed} of {len(report['samples'])} PASS, {report['calls']} model calls",
                              "The comparison covers kinds, amounts, facts, events and which rule a suspension stops. "
                              "Please judge the quoted passages, CONDUCT and NONE readings yourself."])


def live_settings() -> tuple[str, str] | None:
    """(key, model) from where the game itself takes them, the environment or the developer .env; None when there is no key.

    Every live check starts here, so its output is made safe here too: a Windows pipe (| Tee-Object) has no emoji and few other
    signs, and one of them in a reply must not end a paid run. The saved report always has them.
    """
    from aidm.config import DEFAULT_LLM_MODEL, ConfigError, load_config
    getattr(sys.stdout, "reconfigure", lambda **_: None)(errors="replace")
    try:
        settings = load_config(required_secrets=("OPENAI_API_KEY",))
        return settings.get_secret("OPENAI_API_KEY").strip(), settings.llm_model or DEFAULT_LLM_MODEL
    except ConfigError as exc:
        print(f"{exc}. Set it in the environment or in .env. Nothing was sent.")
        return None


def save_report(path: Path, text: str) -> Path | None:
    """Write a report and return where it went. A paid check never stops because a file cannot be written.

    On Windows that happens when another program holds the file open: Tee-Object with the same name, or an editor. The report
    then goes beside it under another name, and if that fails too it is still on the screen.
    """
    for where in (path, path.with_stem(path.stem + "-2"), path.with_stem(path.stem + "-3")):
        try:
            where.parent.mkdir(parents=True, exist_ok=True)
            where.write_text(text, encoding="utf-8")
            return where
        except OSError as exc:
            print(f"Could not write {where} ({type(exc).__name__}): does another program have it open? The check goes on.", flush=True)
    return None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", required=True, help="Confirm a paid model call")
    parser.parse_args(argv)
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    from aidm.prompt_registry import instructions_for, registry
    found = live_settings()
    if found is None:
        return 2
    key, model = found
    policy = OpenAIResponsesPolicy(api_key=key, model=model, timeout_seconds=30)
    prompt = registry().require_task("CB-10").prompt
    print(f"CB-10 {prompt.revision} (sha256 {prompt.sha256[:16]}), model {model}")
    report = evaluate(policy, instructions_for("CB-10"))
    print(report_text(report))
    return 0 if all(r["result"] == "PASS" for r in report["samples"].values()) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

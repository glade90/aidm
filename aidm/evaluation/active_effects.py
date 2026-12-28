"""AIDM-DES-006.3 — does the model read an effect's natural-language rule correctly? Synthetic texts, invented names.

Purpose: The model-contract evaluation for the proposed CB-10 prompt. Each sample is an invented rule under an invented
         name, with the typed rules a correct reading must contain. No sample is a game rule or an AIDM spell.
Usage:   python -m aidm.evaluation.active_effects --live      # paid: seven to fourteen short calls; needs
                                                              # OPENAI_API_KEY in the environment
Change Log: 2026-12-28 COSTA — first version.

Offline tests use the same texts and expectations, so the evaluation checks the contract the engine really consumes.
"""
from __future__ import annotations

import argparse
import json
import os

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
    "HONEYED-NAME": ("COMBATANT", {"scheduled_check": True}, "The listener takes the one who spoke for a trusted friend and "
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
    "COLD-LANTERN-STONE": ("OBJECT", {}, "The stone glows with a pale steady light and has no other power.",
                           [rule("NONE", "has no other power")]),
}


def criteria(name: str) -> EffectCriteria:
    return EffectCriteria("synthetic." + name.lower(), VERSION, SAMPLES[name][2])


def sample_text(name: str) -> EffectText:
    rests, flags, _, _ = SAMPLES[name]
    return EffectText("eval-" + name.lower(), name, criteria(name), rests, **flags)


def meaning(rules) -> set:
    """What rules do, without how they were quoted. BEHAVIOUR and NONE are judged by people, not by equality."""
    return {(r.kind, r.role, r.action, r.roll, r.amount, r.event, r.outcome, frozenset(r.requires))
            for r in rules if r.kind not in ("BEHAVIOUR", "NONE")}


def expected(name: str) -> set:
    return {(r["kind"], r["role"], r["action"], r["roll"], r["amount"], r["event"], r["outcome"],
             frozenset((q["fact"], q["value"]) for q in r["requires"])) for r in SAMPLES[name][3]
            if r["kind"] not in ("BEHAVIOUR", "NONE")}


def evaluate(policy, instructions) -> dict:
    """Interpret each sample as play would, one at a time, and compare meanings. Extra rules count as a difference."""
    interpreter, rows = EffectInterpreter(policy, instructions=instructions), {}
    for name in SAMPLES:
        text, want = sample_text(name), expected(name)
        try:
            got = meaning(interpreter.interpret((text,), VOCABULARY, {"note": "synthetic"})[text.effect_id][0])
        except EffectError as exc:
            rows[name] = {"result": "REFUSED", "reason": str(exc)}
            continue
        rows[name] = {"result": "PASS" if got == want else "DIFFERENT",
                      "missing": sorted(map(str, want - got)), "unexpected": sorted(map(str, got - want))}
    return {"calls": interpreter.calls, "samples": rows}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", required=True, help="Confirm a paid model call")
    parser.parse_args(argv)
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    from aidm.config import DEFAULT_LLM_MODEL
    from aidm.prompt_registry import proposed_instructions
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        print("Set OPENAI_API_KEY in the environment first. Nothing was sent.")
        return 2
    policy = OpenAIResponsesPolicy(api_key=key, model=os.environ.get("AIDM_LLM_MODEL", "").strip() or DEFAULT_LLM_MODEL,
                                   timeout_seconds=30)
    report = evaluate(policy, proposed_instructions("CB-10"))
    print(json.dumps(report, indent=2))
    return 0 if all(r["result"] == "PASS" for r in report["samples"].values()) else 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

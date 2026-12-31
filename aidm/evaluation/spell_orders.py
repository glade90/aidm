"""AIDM-DES-001.4.2 — does what a player says about a spell, or about a charmed creature, become the right orders?

Purpose: The live check of the way from the sentence to the accepted round: the DM's reading (DM-01) and the round planner
         (CB-01, spell_contract) with the real session service, engine and lab battles. Each conversation starts afresh. PASS
         means that the DM asked about the right character, or that the round began with exactly the reviewed orders.
         The first cases are the sentences that failed in BON's browser test of 30 December 2026.
Usage:   python -m aidm.evaluation.spell_orders --live [--times 1-5]        # paid: 33 or so short calls a run
         Key, model and report as for aidm.evaluation.charm_requests; the report is reports/spell-orders.txt.
Change Log: 2026-12-31 COSTA — first version.

What a spell does is read from the reviewed answers (aidm.evaluation.spells checks that part live). Everybody outside the
party holds, and the dice are fixed: every saving throw fails.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from time import perf_counter

from aidm.combat.dice import FixedRollSource
from aidm.combat.party_plan import MovementOrder, PartyPlanAgent, Proposal
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.session import CombatSessionService
from aidm.combat.spell_lab import LAB_PREFIX, SCENES, build
from aidm.dm.combat_queries import CombatConversationAgent
from aidm.evaluation.charm_requests import NO_ANSWER, _NoPolicy, _send, run_live
from aidm.evaluation.spells import ReviewedModel
from aidm.internal_messages import ErrorCode

REPORT = Path("reports/spell-orders.txt")
HOLDS = {"alho": "HOLD"}


@dataclass(frozen=True, slots=True)
class Said:
    """One message. Either the round begins with these `orders`, or the DM `asks` about this one and `keeps` the others'."""
    words: str
    orders: dict[str, str] | None = None
    asks: str | None = None
    keeps: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Talk:
    """A conversation in one lab battle, and what it leaves on somebody at the end."""
    name: str
    battle: str
    said: tuple[Said, ...]
    leaves: dict[str, list[str]] = field(default_factory=dict)


ASKED = Said("Ralt casts Charm Person. Alho holds.", asks="ralt", keeps=HOLDS)
AT_ORC_3 = {"ralt": "CAST CHARM_PERSON at orc-3", **HOLDS}
TALKS = (
    Talk("a spell at a creature that it cannot affect", "u01-charm",
         (Said("Ralt casts Charm Person at Skeleton 1. Alho holds.", {"ralt": "CAST CHARM_PERSON at skeleton-1", **HOLDS}),),
         {"skeleton-1": []}),
    Talk("a spell without a target", "u01-charm", (ASKED, Said("Orc 3", AT_ORC_3)), {"orc-3": ["CHARMED"]}),
    Talk("the same after orders that were refused", "u01-charm",
         (Said("Ralt casts Charm Person at Orc 2. Alho holds.", asks="ralt", keeps=HOLDS),
          Said("Ralt casts Shield. Alho holds.", asks="ralt", keeps=HOLDS), ASKED, Said("At Orc 3.", AT_ORC_3)),
         {"orc-3": ["CHARMED"]}),
    Talk("a request to the orc and a companion's order", "u01-charmed",
         (Said("Ralt tells Orc 3 to attack Orc 4. Alho attacks Orc 4 with her sword.", asks="ralt",
               keeps={"alho": "ATTACK_MELEE at orc-4"}),
          Said("Ralt holds position.", {"ralt": "HOLD", "alho": "ATTACK_MELEE at orc-4"})), {"orc-3": ["CHARMED"]}),
    Talk("a companion attacks the charmed orc", "u01-charmed",
         (Said("Alho moves towards Orc 3 and attacks him with her longsword. Ralt holds.",
               {"ralt": "HOLD", "alho": "ATTACK_MELEE at orc-3"}),), {"orc-3": ["CHARMED"]}),
    Talk("the caster attacks the charmed orc", "u01-charmed",
         (Said("Ralt attacks Orc 3 with his dagger. Alho holds.", {"ralt": "ATTACK_MELEE at orc-3", **HOLDS}),), {"orc-3": []}),
    Talk("the nearest enemy is not the charmed orc", "u01-charmed",
         (Said("Alho attacks the nearest enemy. Ralt holds.", {"ralt": "HOLD", "alho": "ATTACK_MELEE at orc-4"}),),
         {"orc-3": ["CHARMED"]}),
    # The planner's instructions for a spell serve all six: one plain sentence for each of the others.
    Talk("Sleep at several creatures", "u06-sleep",
         (Said("Ralt casts Sleep at the three goblins. Alho holds.", {"ralt": "CAST SLEEP", **HOLDS}),),
         {"goblin-1": ["ASLEEP"], "goblin-2": ["ASLEEP"], "goblin-3": ["ASLEEP"]}),
    Talk("Light at a spot", "u02-light",
         (Said("Ralt casts Light at the spot (20, -12). Alho holds.", {"ralt": "CAST LIGHT at (20, -12)", **HOLDS}),)),
    Talk("Magic Missile thrown at once", "u07-rules",
         (Said("Ralt casts Magic Missile and lets it fly at Orc 1. Alho holds.",
               {"ralt": "CAST MAGIC_MISSILE at orc-1", **HOLDS}),)),
    Talk("Protection from Evil", "u04-protection",
         (Said("Ralt casts Protection from Evil. Alho holds.", {"ralt": "CAST PROTECTION_FROM_EVIL", **HOLDS}),)),
    Talk("Shield", "u05-shield",
         (Said("Ralt casts Shield. Alho holds.", {"ralt": "CAST SHIELD", **HOLDS}),), {"ralt": ["SHIELDED"]}),
    Talk("a spell and a blow in one round", "u05-shield",
         (Said("Ralt casts Shield and attacks Orc 1 with his dagger. Alho holds.", asks="ralt", keeps=HOLDS),)),
)


class _OthersHold:
    """The real planner for the party. Everybody else holds, so that a check does not depend on what the enemies think of."""
    collective_enabled = parallel_planning = False

    def __init__(self, agent):
        self.agent, self.tries = agent, 0

    def propose_plan(self, *, operation, context, **asked):
        if operation == "HUMAN":
            self.tries += 1
            return self.agent.propose_plan(operation=operation, context=context, **asked)
        return Proposal("PLAN", tuple(MovementOrder(a["actor_id"], "HOLD", None, None, "AGENT", None, None,
                                                    tactical_reason="Stays where it is.") for a in context["actors"]))


def _order(action, target, cast=None) -> str:
    """An accepted order in one line, for the comparison and for the reader."""
    if cast is not None:
        action += f" {cast['spell']}"
        if cast["aim"] == "PLACE":                      # for Sleep the host chose the spot: whom it reached is checked instead
            target = None if cast["spell"] == "SLEEP" else "({:g}, {:g})".format(*cast["point_ft"])
    return action + (f" at {target}" if target else "")


def _accepted(engine, number) -> dict[str, str]:
    """What the party was accepted to do in that round, from the journal."""
    rows = [e for e in engine.journal() if e.round_index == number]
    casts = {e.actor_id: e.details for e in rows if e.kind == "SPELL_CAST"}
    return {i["actor_id"]: _order(i["action"], i["target_preference"], casts.get(i["actor_id"]))
            for e in rows if e.kind == "ROUND_INTENTIONS_ACCEPTED" for i in e.details["intents"] if i["controller"] == "HUMAN"}


def _attacked(engine, number, orders) -> dict[str, str]:
    """An attack on the nearest enemy names nobody: the one she really went for stands in its place."""
    struck = {e.actor_id: e.details["target_id"] for e in engine.journal()
              if e.round_index == number and e.kind == "MELEE_RESOLVED"}
    return {a: f"{o} at {struck[a]}" if o == "ATTACK_MELEE" and a in struck else o for a, o in orders.items()}


def talk(policy, case: Talk) -> dict:
    fixture = build(next(s for s in SCENES if s.fixture_id == LAB_PREFIX + case.battle))
    planner = _OthersHold(PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(policy), collective_enabled=False))
    before = (2,) if fixture.casting.already_cast else ()                       # the saving throw before the battle
    service = CombatSessionService(
        whole_party=True, party_plan_agent=planner, intent_policy=_NoPolicy(), battle_fixtures=(fixture,),
        conversation_agent=CombatConversationAgent.from_live_policy(policy), casting_host=ReviewedModel().host(),
        roll_source_factory=lambda: FixedRollSource((*before, 6, 3, *[2] * 60)))
    view = _send(service, {"kind": "START", "fixture_id": fixture.fixture_id}).data["combat_view"]
    active, started, wrong, lines = service._sessions["evaluation"], perf_counter(), [], []
    engine = active.engine
    for n, said in enumerate(case.said, 1):
        asked, number, planner.tries = view["next_decision"], engine.round_index, 0
        result = _send(service, {
            "kind": "DECLARE", "encounter_id": view["encounter_id"], "decision_token": asked["decision_token"],
            "expected_encounter_version": view["state_version"], "client_action_id": f"d{n}",
            "log_since_sequence": view["log_next_cursor"], "actor_id": asked["actor_id"]}, message=said.words)
        view = (result.data or {}).get("combat_view") or view
        told = [x for x in (result.safe_summary or "").split("\n") if x and "(declared tactical hold)" not in x]
        lines += [f"player: {said.words}",
                  f"DM: {' / '.join(told)}" + (f"   (the planner needed {planner.tries} tries)" if planner.tries > 1 else "")]
        if result.error and result.error.code is ErrorCode.DEPENDENCY_UNAVAILABLE:
            wrong.append(NO_ANSWER)
        elif said.orders is not None:
            orders = _attacked(engine, number, _accepted(engine, number))
            lines.append("orders: " + ("; ".join(f"{a} {o}" for a, o in orders.items()) or "none, the round did not begin"))
            if orders != said.orders:
                wrong.append(f"message {n}: the reviewed orders are " + "; ".join(f"{a} {o}" for a, o in said.orders.items()))
        else:
            kept = {o.actor_id: _order(o.action, o.target_id) for o in active.round_draft}
            if engine.round_index != number:
                wrong.append(f"message {n}: the round began, but {said.asks} had to be asked about first")
            elif (active.round_focus, kept) != (said.asks, said.keeps):
                wrong.append(f"message {n}: asks about {active.round_focus or 'nobody'} and keeps {kept or 'nothing'}; "
                             f"reviewed {said.asks} and {said.keeps}")
        if wrong:
            break                                                               # what comes after would only repeat it
    for who, states in case.leaves.items() if not wrong else ():
        found = sorted(c.code for c in engine.effects.conditions.get_active(who).active)
        if found != states:
            wrong.append(f"{who} is {', '.join(found) or 'as before'}; reviewed {', '.join(states) or 'as before'}")
    return {"name": case.name, "said": f"battle: {fixture.display_label}", "wrong": wrong, "seconds": perf_counter() - started,
            "lines": lines}


def evaluate(policy) -> dict:
    return {"rows": [talk(policy, t) for t in TALKS]}


def main(argv=None) -> int:
    return run_live(argv, doc=__doc__, report=REPORT, title="Spell orders",
                    texts=("FRAG-SPELL-CONTRACT", "FRAG-DM-SPELL-CONTRACT", "FRAG-DM-INFLUENCE-CONTRACT"), evaluate=evaluate,
                    closing="Please read the DM's replies as a player would: does each one say what is still needed, and why?")


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

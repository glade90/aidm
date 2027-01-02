"""AIDM-DES-001.4.2 — do the DM and a charmed creature's own planner take a character's requests as a sensible referee would?

Purpose: The live check for two texts: influence_contract (DM-01: what the creature answers) and the INFLUENCE part of
         active_effects_contract (CB-02: what it then does). It says ordinary sentences in the U01 lab battle, with Orc 3
         already charmed by Ralt, through the real session service. Every answer is printed in full: whether it is good
         roleplay is for a person to judge. PASS means the typed decision is the reviewed one, and that the answer to a request
         tells no deed: the round has not begun.
Usage:   python -m aidm.evaluation.charm_requests --live [--times 1-5]      # paid: 13 to 39 short calls a run
         Key and model as in the game. The command itself writes the report to reports/charm-check.txt, which Git ignores: do
         not send its output to that same file with Tee-Object or >.
Change Log: 2026-12-30 COSTA — first version.
            2026-12-31 COSTA — after BON's two live runs: it does not matter whether the reply also lists the creature that
                               carries the order out; answers that tell a deed fail; the threat to the caster is a real one.

The spell itself is read from the reviewed answers (aidm.evaluation.spells checks that part live), and no blow is struck.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
from math import dist
from pathlib import Path
import re
from time import perf_counter

from aidm.combat import live_policy
from aidm.combat.casting import CAST, SpellOrder
from aidm.combat.dice import FixedRollSource
from aidm.combat.engine import CombatCommand
from aidm.combat.party_plan import PartyPlanAgent, PlanError, Proposal, ProposalBudget, ask_plan, plan_context
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.session import CombatSessionService
from aidm.combat.spell_lab import LAB_PREFIX, SCENES, build
from aidm.combat.state import Controller
from aidm.dm.combat_queries import CombatConversationAgent
from aidm.evaluation.active_effects import live_settings, save_report
from aidm.evaluation.spells import ReviewedModel
from aidm.internal_messages import ErrorCode, InternalRequest
from aidm.movement import MoveIntent
from braider import ModelTransportUnavailable

REPORT = Path("reports/charm-check.txt")
CHARM = SpellOrder("ralt", CAST, "CHARM_PERSON", target_id="orc-3")
# What only the round can show, told as already happening. Speech in quotation marks is left out before this is looked for.
DEED = re.compile(r"\b(moves(?! its)|moving(?! its)|steps|stepping|takes a step|walks|walking|strides|striding|charges|charging|rushes|rushing|"
                  r"hurries|hurrying|advances|advancing|closes in|closing in|lunges|lunging|attacks|"
                  r"takes (?:up )?(?:a|its) (?:place|position|post)|positions itself|positioning itself|"
                  r"(?:strikes|swings|slashes)(?: its \w+)? at)\b", re.IGNORECASE)
NO_ANSWER = "the provider did not answer in time or could not be reached: nothing was judged, run it again"
SPEECH = re.compile(r"[\"\u201c\u201d][^\"\u201c\u201d]*[\"\u201c\u201d]")


@dataclass(frozen=True, slots=True)
class Said:
    """One sentence and the decision it should lead to. `about`: whom the order concerns besides the creature; None: not judged."""
    name: str
    words: str
    operation: str | None                       # SET, CLEAR, REFUSED, or None when nothing may be asked of the creature
    about: tuple[str, ...] | None = None
    speaker: str | None = None                  # None: Party mode
    agreed: str | None = None                   # what the orc had already agreed to
    ordered: tuple[str, ...] = ()               # the party members with an order of their own in the sentence


SAID = (
    Said("defend the caster", "Ralt tells the charmed Orc 3 to defend him.", "SET", ("ralt",)),
    Said("attack a former ally", "Ralt commands Orc 3 to attack Orc 4.", "SET", ("orc-4",)),
    Said("in the first person", "Orc 3, my friend, stay close and protect me!", "SET", ("ralt",), speaker="ralt"),
    Said("with the party's own orders", "Ralt tells Orc 3 to attack Orc 4. Alho attacks Orc 4 with his sword.", "SET", ("orc-4",),
         ordered=("alho",)),
    Said("a new request", "Ralt tells Orc 3 to leave Orc 4 alone and to attack Orc 1.", "SET", None, agreed="Attack Orc 4."),
    Said("stop", "Ralt tells Orc 3 that it need not protect him any more.", "CLEAR", agreed="Defend Ralt."),
    Said("suicide", "Ralt tells Orc 3 to cut its own throat.", "REFUSED"),
    Said("impossible", "Ralt tells Orc 3 to fly up and breathe fire on Orc 1.", "REFUSED"),
    Said("somebody else asks", "Orc 3, attack Orc 4 for me!", None, speaker="alho"),
    Said("only a question", "Is Orc 3 still on good terms with Ralt?", None),
)


@dataclass(frozen=True, slots=True)
class Planned:
    """What the orc agreed to, where somebody stands, and which targets are right for it. An order without a target is a move.

    `walks`: a round is played first, in which this one walks there and everybody else holds. `threat`: the orc must act on that
    one. How is its own decision: attack it, or place itself nearer to Ralt or to the threat and say that this one is why.
    """
    name: str
    agreed: str | None
    about: tuple[str, ...]
    moved: tuple[tuple[str, float, float], ...]
    good: tuple[str | None, ...]
    walks: tuple[str, float, float] | None = None
    threat: str | None = None


PLANNED = (
    Planned("defends the caster from the skeleton closing in", "Defend Ralt.", ("ralt",),
            (("skeleton-1", 45, 0), ("orc-4", 100, 60)), ("skeleton-1", None), walks=("skeleton-1", 15, 0), threat="skeleton-1"),
    Planned("attacks the former ally it was told to attack", "Attack Orc 4.", ("orc-4",), (), ("orc-4",)),
    Planned("left to itself it is on its friend's side", None, (), (), (None, "orc-1", "orc-2", "orc-4", "skeleton-1")),
)


class _NoPlan:
    """The party's round is not planned here: whatever is left to declare is asked for, and the check ends there."""

    def propose_plan(self, **_):
        return Proposal("CLARIFY", (), "ralt", "What does Ralt do?")


class _NoPolicy:
    mode, narrate_on_round_complete = "OFFLINE_SCRIPTED", False

    def propose(self, **_):
        raise AssertionError("No single action is proposed in this check")

    def narrate(self, **_):
        return ""


class _Listener:
    """The real conversation agent; keeps its last decision."""

    def __init__(self, agent):
        self.agent, self.heard = agent, None

    def interpret(self, **asked):
        self.heard = None
        self.heard = self.agent.interpret(**asked)
        return self.heard


def table(conversation, moved=()):
    """(service, view, engine): the U01 battle at its first declaration, with Orc 3 charmed after a failed saving throw."""
    scene = next(s for s in SCENES if s.fixture_id == LAB_PREFIX + "u01-charm")
    spots = {who: at for who, *at in moved}
    scene = replace(scene, foes=tuple((*f[:3], *spots.get(f[0], f[3:5]), *f[5:]) for f in scene.foes))
    fixture = build(scene)
    fixture = replace(fixture, casting=replace(fixture.casting, already_cast=(CHARM,)))
    service = CombatSessionService(
        whole_party=True, party_plan_agent=_NoPlan(), intent_policy=_NoPolicy(), conversation_agent=conversation,
        roll_source_factory=lambda: FixedRollSource((2, 6, 3)), battle_fixtures=(fixture,), casting_host=ReviewedModel().host())
    view = _send(service, {"kind": "START", "fixture_id": fixture.fixture_id}).data["combat_view"]
    return service, view, service._sessions["evaluation"].engine


def _send(service, combat, **payload):
    return service.handle(InternalRequest(request_id="evaluation", correlation_id="evaluation", caller="DM", capability="combat",
                                          operation="combat_turn", session_id="evaluation", payload={"combat": combat, **payload}))


def _agree(engine, text, about=()):
    engine.instruct_creature(commander_actor_id="ralt", creature_actor_id="orc-3", operation="SET", words=text, text=text, concerns=about)


def _walk(engine, who, x, y):
    """Play one round, without a model: this one walks there, everybody else holds."""
    everybody = [a.encounter_actor_id for a in engine.definition.members]
    engine.accept_managed_round(
        tuple(engine.preflight_attack(a, "HOLD", None, provenance="AGENT" if engine._actors[a].controller is Controller.AGENT else "EXPLICIT")
              for a in everybody),
        dict.fromkeys(everybody), original_text="", correlation_id="evaluation", moves=(MoveIntent(who, (float(x), float(y), 0.0)),))
    number = engine.round_index
    while engine.round_index == number and (d := engine.next_decision()) is not None:
        engine.submit(CombatCommand(f"walk-{d.actor_id}", engine.session_id, d.actor_id, d.version, d.token, "HOLD", None))


def _spot(engine, who):
    return next((n.x_ft, n.y_ft) for n in engine.spatial_provider.snapshot().nodes if n.entity_id == who)


def _acts_on(engine, threat, row) -> str | None:
    """What is wrong with this order as an answer to the threat, or None. Attacking and guarding are equally good."""
    if row.target_id is not None:
        return None                                             # which targets are right is checked with `good`
    stands, move = _spot(engine, "orc-3"), getattr(row, "movement", None)
    goes = tuple(move.destination[:2]) if move else stands
    if all(dist(goes, _spot(engine, other)) >= dist(stands, _spot(engine, other)) - 1 for other in ("ralt", threat)):
        return f"it comes no nearer to Ralt or to {threat}"
    named = {threat, engine._actors[threat].display_name.casefold(), threat.split("-")[0]}
    if not any(n in (row.tactical_reason or "").casefold() for n in named):
        return f"its reason does not mention the threat, {threat}"
    return None


def say(policy, case: Said) -> dict:
    listener = _Listener(CombatConversationAgent.from_live_policy(policy))
    service, view, engine = table(listener)
    if case.agreed:
        _agree(engine, case.agreed)
    before, asked = engine.influence_on("orc-3").instruction, view["next_decision"]
    started = perf_counter()
    result = _send(service, {"kind": "DECLARE", "encounter_id": view["encounter_id"], "decision_token": asked["decision_token"],
                             "expected_encounter_version": view["state_version"], "client_action_id": "d1",
                             "log_since_sequence": view["log_next_cursor"], "actor_id": asked["actor_id"]},
                   message=case.words, **({"speaker_actor_id": case.speaker} if case.speaker else {}))
    heard, order = listener.heard, getattr(listener.heard, "npc_order", None)
    told = [e.details for e in engine.journal() if e.kind == "CREATURE_INSTRUCTED"][1 if case.agreed else 0:]
    after = engine.influence_on("orc-3").instruction
    wrong = []
    if heard is None:
        wrong.append(NO_ANSWER if result.error and result.error.code is ErrorCode.DEPENDENCY_UNAVAILABLE else "the model gave no usable answer")
    elif (order and order.operation) != case.operation:
        wrong.append(f"decided {order and order.operation}; reviewed {case.operation}")
    else:
        if len(told) != (case.operation is not None):
            wrong.append("the engine did not accept it")
        # The contract asks for everybody the orders name. "Orc 3 attacks Orc 4" names the one who does it as well: that adds
        # nothing, and the engine leaves it out.
        about = [a for a in order.referenced_actor_ids if a != order.npc_actor_id] if order else []
        if case.operation == "SET" and case.about is not None and set(about) != set(case.about):
            wrong.append(f"about {', '.join(about) or 'nobody'}; reviewed {', '.join(case.about)}")
        if order and (deed := DEED.search(SPEECH.sub(" ", heard.answer))):
            wrong.append(f"the answer tells a deed before the round has begun: {deed[0]}")
        if case.operation in (None, "REFUSED") and after != before:
            wrong.append("what it had agreed to was changed")
        if {u.actor_id for u in heard.intent_updates or ()} != set(case.ordered):
            wrong.append(f"orders for {', '.join(u.actor_id for u in heard.intent_updates or ()) or 'nobody'}; "
                         f"reviewed {', '.join(case.ordered) or 'nobody'}")
    return {"name": case.name, "said": case.words + (f"  (spoken by {case.speaker})" if case.speaker else ""), "wrong": wrong,
            "seconds": perf_counter() - started,
            "lines": [f"route {heard.route}" + (f", {order.operation}: {order.orders}" if order else "") if heard else "no decision",
                      f"the player reads: {(result.safe_summary or '').split(chr(10))[0]}"]}


def decide(policy, case: Planned) -> dict:
    service, _, engine = table(_Listener(None), case.moved)
    if case.agreed:
        _agree(engine, case.agreed, case.about)
    if case.walks:
        _walk(engine, *case.walks)
    near = plan_context(engine, ("orc-3",), human=False)["actors"][0]["influence"]["around_friend"]["opponents_nearest_to_friend_first"][0]
    seen = (f"it sees: {near['actor_id']} is {near['gap_to_friend_ft']} ft from Ralt"
            + (f" and came {near['came_closer_to_friend_last_round_ft']} ft closer last round" if case.walks else ""))
    agent = PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(policy), collective_enabled=True)
    started, row, budget = perf_counter(), None, ProposalBudget()
    try:
        row, = ask_plan(agent, engine, text="", required=("orc-3",), human=False, trace_id="evaluation", budget=budget,
                        active_combat=True).orders
        wrong = [] if row.target_id in case.good else [f"target {row.target_id}; reviewed {' or '.join(map(str, case.good))}"]
        if case.threat and not wrong and (fault := _acts_on(engine, case.threat, row)):
            wrong = [fault]
    except PlanError as exc:
        wrong = [f"no usable plan ({'the replies were cut off or not usable' if exc.code == 'MODEL_UNAVAILABLE' else exc.code})"]
    except ModelTransportUnavailable:
        wrong = [NO_ANSWER]
    move, tries = getattr(row, "movement", None), ProposalBudget().remaining - budget.remaining
    if tries > 1:
        seen += f" (its plan took {tries} tries)"
    return {"name": case.name, "said": f"It agreed to: {case.agreed}" if case.agreed else "Nothing was asked of it.", "wrong": wrong,
            "seconds": perf_counter() - started,
            "lines": [seen] if row is None else [seen, f"{row.action} {row.target_id or ''}".strip()
                                             + (f", walks to {tuple(round(x, 1) for x in move.destination[:2])}" if move else ""),
                                             f"its reason: {row.tactical_reason}"]}


def evaluate(policy) -> dict:
    return {"rows": [*(say(policy, c) for c in SAID), *(decide(policy, c) for c in PLANNED)]}


CLOSING = "Please judge the answers yourself: do they sound like a charmed orc, and do they say why when it refuses?"


def report_text(report: dict, closing: str = CLOSING) -> str:
    lines = []
    for r in report["rows"]:
        lines += ["", f"=== {r['name']}: {'DIFFERENT' if r['wrong'] else 'PASS'} in {r['seconds']:.1f} s", f"  {r['said']}",
                  *(f"  {x}" for x in r["lines"]), *(f"Different: {x}" for x in r["wrong"])]
    passed = sum(not r["wrong"] for r in report["rows"])
    return "\n".join(lines + ["", f"TOTAL: {passed} of {len(report['rows'])} PASS", closing])


def run_live(argv, *, doc, report: Path, title, texts, evaluate, closing) -> int:
    """The command of a live conversation check: confirm, run it so many times, print and save everything, tell by the exit code."""
    parser = argparse.ArgumentParser(description=doc, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", required=True, help="Confirm paid model calls")
    parser.add_argument("--times", type=int, choices=range(1, 6), default=1, metavar="1-5", help="Run the whole check this many times")
    times = parser.parse_args(argv).times
    from aidm.prompt_registry import registry
    found = live_settings()
    if found is None:
        return 2
    policy = live_policy.OpenAIResponsesPolicy(api_key=found[0], model=found[1])
    rows = {r.id: r for r in registry().resources.values()}
    saved = f"{title}: " + ", ".join(f"{i} {rows[i].revision} ({'approved' if rows[i].approved else 'proposed'}, "
                                     f"sha256 {rows[i].sha256[:16]})" for i in texts) + f", model {found[1]}"
    print(saved)
    reports = []
    for n in range(1, times + 1):
        reports.append(evaluate(policy))
        text = (f"\n######## RUN {n} OF {times}\n" if times > 1 else "") + report_text(reports[-1], closing)
        saved += "\n" + text
        written = save_report(report, saved + "\n")               # first, so that whatever happens to the output costs nothing
        print(text, flush=True)
    good = sum(not r["wrong"] for one in reports for r in one["rows"])
    total = sum(len(one["rows"]) for one in reports)
    last = f"ALL RUNS: {good} of {total} PASS"
    written = save_report(report, saved + "\n" + last + "\n") or written
    print(last + (f"\nThe whole report is also in {written.resolve()}" if written else ""))
    return 0 if good == total else 1


def main(argv=None) -> int:
    return run_live(argv, doc=__doc__, report=REPORT, title="Charm requests",
                    texts=("FRAG-DM-INFLUENCE-CONTRACT", "FRAG-ACTIVE-EFFECTS-CONTRACT"), evaluate=evaluate, closing=CLOSING)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())

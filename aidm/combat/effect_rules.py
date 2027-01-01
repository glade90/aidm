"""AIDM-DES-006.3 — what an active effect's natural-language rule means, as typed rules Python can administer.

Purpose: The model reads the exact rule text of an effect and proposes typed rules, each tied to a verbatim passage and
         to named true/false facts. Python validates the proposal once and afterwards applies it by reading those facts
         at each checkpoint. Nothing here knows the name of any effect, condition or spell.
Usage:   agent = EffectInterpreter(policy)
         rules = agent.interpret((EffectSubjectText("effect-1", criteria, ...),), vocabulary, circumstances)["effect-1"]
         rules = applicable(rules, facts, suspended=())
Change Log: 2026-12-28 COSTA — first version.
            2026-12-28 COSTA — BON's v0.3.0 run: one table says where each fact may be used, for the validator and the
                               model alike; every fault of a reply is named by rule; refused replies are kept for review.
            2026-12-28 COSTA — BON's v0.4.0 run: the caller states which words of the text mean the effect's source.
            2026-12-28 COSTA — AIDM-DES-001.4.2: SharedInterpreter, so one text is read once for a whole service.
            2026-12-30 COSTA — a slip in copying a quotation is mended, not refused; the text's own words are kept.

Why rules with facts, not answers: an answer ("minus one now") goes stale and has to be asked for again; a rule ("minus
one when ATTACK.MISSILE is false") does not. A clock tick, a move or a redraw therefore never calls the model. The text is
interpreted again only when the text, its parameters, the available facts or a declared dependency changed.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from threading import RLock
from typing import Mapping

from aidm.prompt_registry import instructions_for
from aidm.provider_audit import begin_attempt, domain_validation, provider_task
from aidm.saving_throws import SaveCategory

from .conditions import EffectCriteria
from .live_policy import ModelResponseInvalid, ProviderResponseError
from .quotation import locate
from .rules_reference import UnsupportedRule

SUBJECT, AGAINST = "SUBJECT", "AGAINST_SUBJECT"
ANY = "ANY"
ACTIONS = ("ATTACK_MELEE", "ATTACK_MISSILE", "MOVE", "CAST", "OBSERVE", ANY)
ROLLS = ("TO_HIT", "DAMAGE", "SAVING_THROW")
EVENTS = ("ATTACKS", "IS_ATTACKED", "IS_HIT", "IS_DAMAGED", "MOVES", "CASTS", "FALLS",
          "CHECK_SUCCEEDS", "CHECK_FAILS")
OUTCOMES = ("END_EFFECT", "SUSPEND_PASSAGE", "SPEND_USE")
KINDS = ("PREVENT", "ADJUST", "ARMOUR_CLASS", "BEHAVIOUR", "WHEN", "NONE")
REASSESS = ("ENVIRONMENT", "SUBJECT_FACTS", "OTHER_EFFECTS")

# Facts Python can always answer. A host adds verified classifications as SELF.<NAME> and OTHER.<NAME>.
FACT_MEANINGS = {
    "ATTACK.MELEE": "the attack under consideration is a hand-to-hand attack",
    "ATTACK.MISSILE": "the attack under consideration is a missile or thrown-weapon attack",
    "OTHER.IS_EFFECT_SOURCE": "the other party in this event is the one who created this effect",
    "OTHER.IS_OPPONENT": "the other party in this event is on the opposing side",
    "SOURCE.IS_ACTIVE": "the one who created this effect is still in the fight",
    **{f"SAVE.{c.value}": f"the saving throw is in the category {c.value}" for c in SaveCategory},
}


# Where a fact can have a value at all. SELF, SOURCE and ENVIRONMENT facts always do. Anywhere else the rule could never
# apply, so it is refused rather than accepted and silently dead. The same table goes to the model with every request.
_ATTACK_EVENTS = tuple(f"WHEN {e}" for e in ("ATTACKS", "IS_ATTACKED", "IS_HIT", "IS_DAMAGED", "FALLS"))
_ATTACK_USES = ("ADJUST TO_HIT", "ADJUST DAMAGE", "ARMOUR_CLASS", *_ATTACK_EVENTS)
FACT_USES = {"ATTACK": _ATTACK_USES,
             "SAVE": ("ADJUST SAVING_THROW",),
             "OTHER": ("PREVENT ATTACK_MELEE", "PREVENT ATTACK_MISSILE", "PREVENT CAST", "ADJUST SAVING_THROW",
                       "WHEN CASTS", *_ATTACK_USES)}


def fact_uses(fact: str) -> tuple[str, ...]:
    return FACT_USES.get(fact.split(".")[0], ("ANY RULE",))


class EffectError(UnsupportedRule):
    """Fail closed; the message is safe to show a reviewer. Nothing was changed.

    `rejections` holds the refused replies behind it, for diagnosis only: never show them to a player.
    """
    rejections: tuple = ()


@dataclass(frozen=True, slots=True)
class Rejection:
    """One reply that was not accepted: what was wrong, by effect, and exactly what the model sent."""
    attempt: int
    reasons: Mapping[str, str]
    reply: str | None


class EffectUnavailable(EffectError):
    """The interpretation could not be obtained. Not a rules answer."""


@dataclass(frozen=True, slots=True)
class EffectRule:
    kind: str
    role: str                 # whose action, roll or event it is: the affected party's, or that of someone facing it
    action: str | None
    roll: str | None
    amount: int | None        # signed adjustment, or the armour class for ARMOUR_CLASS
    event: str | None
    outcome: str | None
    outcome_passage: str | None
    passage: str              # verbatim
    requires: tuple[tuple[str, bool], ...]


@dataclass(frozen=True, slots=True)
class Interpretation:
    key: str
    rules: tuple[EffectRule, ...]
    reassess_on: tuple[str, ...]
    dependencies: str         # digest of the declared dependencies when it was interpreted


@dataclass(frozen=True, slots=True)
class EffectText:
    """One effect as the model sees it. The label is data and may be any name at all."""
    effect_id: str
    label: str
    criteria: EffectCriteria
    rests_on: str             # COMBATANT, OBJECT, POINT or SCENE
    parameters: tuple[tuple[str, str | int | bool], ...] = ()
    overlay_refs: tuple[str, ...] = ()
    limited_uses: bool = False
    scheduled_check: bool = False
    covers_an_area: bool = False
    handled_elsewhere: tuple[str, ...] = ()     # verbatim passages the trusted caller administers itself
    source_described_as: tuple[str, ...] = ()   # verbatim words by which the text means the one who created the effect

    def packet(self) -> dict:
        return {"effect_id": self.effect_id, "label": self.label, "source_id": self.criteria.source_ref,
                "source_version": self.criteria.source_version, "overlay_refs": list(self.overlay_refs),
                "rule_text": self.criteria.text, "rests_on": self.rests_on, "parameters": dict(self.parameters),
                "limited_uses": self.limited_uses, "scheduled_check": self.scheduled_check,
                "covers_an_area": self.covers_an_area, "handled_elsewhere": list(self.handled_elsewhere),
                "source_described_as": list(self.source_described_as)}


def _obj(properties):
    return {"type": "object", "additionalProperties": False, "properties": properties, "required": list(properties)}


def _choice(values):
    return {"type": ["string", "null"], "enum": [*values, None]}


_TEXT = {"type": "string"}
_RULE = _obj({"kind": {"type": "string", "enum": list(KINDS)}, "role": {"type": "string", "enum": [SUBJECT, AGAINST]},
              "action": _choice(ACTIONS), "roll": _choice(ROLLS), "amount": {"type": ["integer", "null"]},
              "event": _choice(EVENTS), "outcome": _choice(OUTCOMES), "outcome_passage": {"type": ["string", "null"]},
              "passage": _TEXT, "requires": {"type": "array", "items": _obj(
                  {"fact": _TEXT, "value": {"type": "boolean"}})}})
_ROW = _obj({"effect_id": _TEXT, "status": {"type": "string", "enum": ["OK", "NEEDS_RULING"]}, "reason": _TEXT,
             "rules": {"type": "array", "items": _RULE},
             "reassess_on": {"type": "array", "items": {"type": "string", "enum": list(REASSESS)}}})


def effect_schema(n: int) -> dict:
    return _obj({"effects": {"type": "array", "items": _ROW, "minItems": n, "maxItems": n}})


def _unique(pairs):
    found = {}
    for key, value in pairs:
        if key in found:
            raise EffectError("Duplicate key in the interpretation")
        found[key] = value
    return found


def _quoted(passage, text) -> str | None:
    """The rule text's own words that this passage quotes, or None."""
    found = locate(passage, (text,)) if isinstance(passage, str) and len(passage) <= 1000 else None
    return found if found and len(found) >= 12 else None


# Which fields each kind of rule uses; every other one must be null.
_FIELDS = {"PREVENT": {"action"}, "ADJUST": {"roll", "amount"}, "ARMOUR_CLASS": {"amount"}, "BEHAVIOUR": set(),
           "WHEN": {"event", "outcome"}, "NONE": set()}


def _use(raw) -> str:
    """Which kind of rule this is, in the words of FACT_USES. Only known words, whatever the model sent."""
    if type(raw) is not dict or raw.get("kind") not in KINDS:
        return "unknown kind"
    detail = {"PREVENT": ("action", ACTIONS), "ADJUST": ("roll", ROLLS), "WHEN": ("event", EVENTS)}.get(raw["kind"])
    named = raw.get(detail[0]) if detail else None
    return f"{raw['kind']} {named}" if detail and named in detail[1] else raw["kind"]


def _rule(raw, subject: EffectText, vocabulary) -> EffectRule:
    if type(raw) is not dict or set(raw) != set(_RULE["required"]) or raw["kind"] not in KINDS:
        raise EffectError("Malformed rule")
    kind, text = raw["kind"], subject.criteria.text
    used = {k for k in ("action", "roll", "amount", "event", "outcome") if raw[k] is not None}
    if used != _FIELDS[kind] or raw["role"] not in (SUBJECT, AGAINST):
        raise EffectError(f"A {kind} rule uses the wrong fields")
    passage = _quoted(raw["passage"], text)
    if passage is None:
        raise EffectError("A rule must quote its passage exactly from the rule text")
    for name, allowed in (("action", ACTIONS), ("roll", ROLLS), ("event", EVENTS), ("outcome", OUTCOMES)):
        if raw[name] is not None and raw[name] not in allowed:
            raise EffectError(f"Unknown {name}")
    amount = raw["amount"]
    if amount is not None and type(amount) is not int:
        raise EffectError("Amounts are whole numbers")
    if kind == "ADJUST" and (amount == 0 or not -5 <= amount <= 5 or (raw["role"] == AGAINST and raw["roll"] == "SAVING_THROW")):
        raise EffectError("An adjustment is a nonzero whole number from -5 to 5, and a saving throw is the affected party's own")
    if kind == "ARMOUR_CLASS" and (not -10 <= amount <= 9 or raw["role"] != SUBJECT):
        raise EffectError("An armour class is from -10 to 9 and belongs to the affected party")
    if kind == "BEHAVIOUR" and raw["role"] != SUBJECT:
        raise EffectError("Behaviour belongs to the affected party")
    if kind == "WHEN" and raw["role"] != SUBJECT:
        raise EffectError("Events are stated from the affected party's side")
    if raw["role"] == AGAINST and raw["action"] in ("MOVE", "OBSERVE", ANY):
        raise EffectError("Only an attack or a casting can be prevented against the affected party")
    if (raw["outcome"] == "SUSPEND_PASSAGE") != (raw["outcome_passage"] is not None):
        raise EffectError("Only a suspended passage names a passage")
    stops = None if raw["outcome_passage"] is None else _quoted(raw["outcome_passage"], text)
    if raw["outcome_passage"] is not None and stops is None:
        raise EffectError("The suspended passage must be quoted exactly from the rule text")
    if raw["outcome"] == "SPEND_USE" and not subject.limited_uses:
        raise EffectError("This effect has no limited uses to spend")
    if raw["event"] in ("CHECK_SUCCEEDS", "CHECK_FAILS") and not subject.scheduled_check:
        raise EffectError("This effect has no scheduled check")
    requires = []
    if type(raw["requires"]) is not list or len(raw["requires"]) > 8:
        raise EffectError("Malformed facts")
    for item in raw["requires"]:
        if (type(item) is not dict or set(item) != {"fact", "value"} or type(item["value"]) is not bool
                or item["fact"] not in vocabulary or item["fact"] in dict(requires)):
            raise EffectError("A rule may only depend on the supplied facts, each once")
        requires.append((item["fact"], item["value"]))
    use = _use(raw)
    for fact, _ in requires:
        allowed = fact_uses(fact)
        if allowed != ("ANY RULE",) and use not in allowed:
            if fact.startswith("ATTACK.") and use in ("PREVENT ATTACK_MELEE", "PREVENT ATTACK_MISSILE"):
                hint = "The action already names the kind of attack, so remove the fact"
            elif kind == "BEHAVIOUR":
                hint = "Conduct has no other participant: quote the passage without the fact; the planner is told who the source is"
            else:
                hint = "It can be used only in: " + ", ".join(allowed)
            raise EffectError(f"the fact {fact} cannot be used in this kind of rule. {hint}")
    return EffectRule(kind, raw["role"], raw["action"], raw["roll"], amount, raw["event"], raw["outcome"],
                      stops, passage, tuple(requires))


def parse(raw: str, subjects: tuple[EffectText, ...], vocabulary) -> tuple[dict, dict[str, str]]:
    """({effect_id: (rules, reassess_on)}, {effect_id: why it was refused}). A good row survives a bad neighbour."""
    try:
        rows = json.loads(raw, object_pairs_hook=_unique)
        rows = rows["effects"] if type(rows) is dict and set(rows) == {"effects"} else None
    except (TypeError, ValueError):
        rows = None
    if type(rows) is not list or len(rows) != len(subjects):
        return {}, {s.effect_id: "The reply is not the requested list" for s in subjects}
    good, bad = {}, {}
    for subject, row in zip(subjects, rows):
        try:
            if (type(row) is not dict or set(row) != set(_ROW["required"]) or row["effect_id"] != subject.effect_id
                    or type(row["rules"]) is not list or type(row["reassess_on"]) is not list
                    or any(r not in REASSESS for r in row["reassess_on"])):
                raise EffectError("Malformed or misordered effect row")
            if row["status"] != "OK":
                raise EffectError("NEEDS_RULING: " + str(row["reason"])[:300])
            if not 1 <= len(row["rules"]) <= 16:
                raise EffectError("State at least one rule, or one NONE rule when the text changes nothing here")
            rules, faults = [], []
            for n, r in enumerate(row["rules"], 1):
                try:
                    rules.append(_rule(r, subject, vocabulary))
                except EffectError as exc:
                    faults.append(f"Rule {n} ({_use(r)}): {exc}")
            if faults:                      # every fault at once, so one correction can mend them all
                raise EffectError("; ".join(faults))
            rules = tuple(rules)
            if len(set(rules)) != len(rules):
                raise EffectError("Duplicate rule")
            if len(rules) > 1 and any(r.kind == "NONE" for r in rules):
                raise EffectError("NONE stands alone: it cannot be used beside another rule")
            for passage in {r.outcome_passage for r in rules if r.outcome_passage is not None}:
                stops = [r for r in rules if r.passage == passage]
                if not stops or any(r.passage != passage and (r.passage in passage or passage in r.passage)
                                    for r in rules):
                    raise EffectError("outcome_passage must be exactly the passage of the rule that stops, "
                                      "and touch no other rule's passage")
            good[subject.effect_id] = (rules, tuple(sorted(set(row["reassess_on"]))))
        except (EffectError, TypeError, KeyError) as exc:
            bad[subject.effect_id] = str(exc) if isinstance(exc, EffectError) else "Malformed effect row"
    return good, bad


def _proposed_rules(raw: str, pending) -> dict[str, list]:
    """The rules of a refused reply by effect, to send back with the correction. Nothing in them is trusted."""
    try:
        rows = json.loads(raw)["effects"]
        wanted = {s.effect_id for s in pending}
        return {r["effect_id"]: r["rules"] for r in rows if r["effect_id"] in wanted and type(r["rules"]) is list}
    except (TypeError, ValueError, KeyError):
        return {}


class EffectInterpreter:
    """CB-10. One bounded call for every rule text that is new; never a call per attack, tick or redraw."""

    MAX_OUTPUT_TOKENS = 4096        # the ceiling CB-06 already has

    def __init__(self, policy, *, max_attempts: int = 2, instructions: str | None = None) -> None:
        self._instructions = instructions if instructions is not None else instructions_for("CB-10")
        self._policy, self._max = policy, max_attempts
        self.calls = 0
        self.rejections: tuple[Rejection, ...] = ()     # of the latest interpret(), also when a correction succeeded

    def interpret(self, subjects: tuple[EffectText, ...], vocabulary: Mapping[str, str],
                  circumstances: Mapping) -> dict:
        pending, done, failures, refused = tuple(subjects), {}, {}, {}
        self.rejections = ()
        for attempt in range(1, self._max + 1):
            packet = {"task": "INTERPRET_ACTIVE_EFFECTS", "effects": [s.packet() for s in pending],
                      "facts": [{"fact": k, "meaning": v, "use_in": list(fact_uses(k))}
                                for k, v in sorted(vocabulary.items())],
                      "circumstances": dict(circumstances), "corrections_needed": failures, "refused_rules": refused}
            begin_attempt(attempt)
            self.calls += 1
            with provider_task("INTERPRET_ACTIVE_EFFECTS"):
                try:
                    raw = self._policy._invoke(instructions=self._instructions,
                        input_text=json.dumps(packet, separators=(",", ":")),
                        response_schema=effect_schema(len(pending)), response_schema_name="active_effect_rules",
                        max_output_tokens=self.MAX_OUTPUT_TOKENS, max_text_chars=32000)
                except (ProviderResponseError, ModelResponseInvalid):
                    domain_validation("REJECTED", "ACTIVE_EFFECT", reason="NOT_READABLE")
                    failures, refused = {s.effect_id: "The reply could not be read" for s in pending}, {}
                    self.rejections += (Rejection(attempt, dict(failures), None),)
                    continue
                except Exception:
                    domain_validation("ERROR", "ACTIVE_EFFECT")
                    raise EffectUnavailable("The effect's rule could not be interpreted just now") from None
                good, failures = parse(raw, pending, vocabulary)
                needs_ruling = bool(failures) and all(f.startswith("NEEDS_RULING") for f in failures.values())
                domain_validation("REJECTED" if failures else "PASSED", "ACTIVE_EFFECT",
                                  reason="NEEDS_RULING" if needs_ruling else "NOT_ACCEPTED")
            done.update(good)
            if not failures:
                return done
            self.rejections += (Rejection(attempt, dict(failures), raw),)
            if needs_ruling:
                break                       # asking again does not create a missing rule
            pending = tuple(s for s in pending if s.effect_id in failures)
            refused = _proposed_rules(raw, pending)
        error = EffectError("; ".join(sorted(set(failures.values()))))
        error.rejections = self.rejections
        raise error


class SharedInterpreter:
    """One interpreter for every battle of a service. A text already read for the same facts is not sent again.

    A reading that depends on circumstances (reassess_on) belongs to its battle and is never shared.
    """

    def __init__(self, interpreter: EffectInterpreter) -> None:
        self._interpreter, self._held, self._lock = interpreter, {}, RLock()

    def interpret(self, subjects: tuple[EffectText, ...], vocabulary: Mapping[str, str], circumstances: Mapping) -> dict:
        def key(s):
            return json.dumps([{**s.packet(), "effect_id": None}, s.criteria.digest, sorted(vocabulary)], sort_keys=True)
        with self._lock:
            found = {s.effect_id: self._held[key(s)] for s in subjects if key(s) in self._held}
            missing = tuple(s for s in subjects if s.effect_id not in found)
            if missing:
                answers = self._interpreter.interpret(missing, vocabulary, circumstances)
                self._held.update({key(s): answers[s.effect_id] for s in missing if not answers[s.effect_id][1]})
                found.update(answers)
            return found


def holds(rule: EffectRule, facts: Mapping[str, bool | None]) -> bool:
    """Do the rule's facts all hold? A fact that has no meaning in this event (None) means the rule is not engaged."""
    values = [(facts[name], wanted) for name, wanted in rule.requires if name in facts]
    if len(values) != len(rule.requires):
        raise EffectError("An effect depends on a fact that is not established")
    return all(value is wanted for value, wanted in values)


def applicable(rules, facts, suspended=()) -> tuple[EffectRule, ...]:
    return tuple(r for r in rules if not any(r.passage in s or s in r.passage for s in suspended) and holds(r, facts))

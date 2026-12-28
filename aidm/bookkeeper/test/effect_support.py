"""AIDM-DES-006.3 — shared builders for the active-effect tests (not a test module).

The model is a double at the TRANSPORT, so the real adapter, schema, prompt and parser run. It answers from the rule text
it finds in the request and from nothing else: a request without the text gets no answer. Every rule is synthetic.
"""
from __future__ import annotations

from dataclasses import replace
import json

from aidm.bookkeeper.effects import EffectDesk, EffectProposal
from aidm.combat.condition_runtime import CombatConditionRuntime
from aidm.combat.effect_rules import EffectInterpreter
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.evaluation.active_effects import SAMPLES, VERSION, criteria
from aidm.illumination.test.lighting_support import PARTY_FIRST, lit_fixture, lit_service
from aidm.prompt_registry import proposed_instructions

POINTS = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 40.0), "wild-0": (5.0, 0.0), "wild-1": (5.0, 40.0)}
SOURCES = {(criteria(n).source_ref, VERSION): criteria(n).text for n in SAMPLES}


class Reader:
    """Reads the rule text in each request. `faults` are replies (or exceptions) used before any proper answer."""

    def __init__(self, *faults, extra=None):
        self.requests, self.faults = [], list(faults)
        self.answers = {text: (rules, []) for _, _, text, rules in SAMPLES.values()} | (extra or {})

    def __call__(self, body, key, timeout):
        wire = json.loads(body)
        packet = json.loads(wire["input"])
        self.requests.append((wire, packet))
        if self.faults:
            fault = self.faults.pop(0)
            if isinstance(fault, Exception):
                raise fault
            text = fault if isinstance(fault, str) else json.dumps(fault)
        else:
            text = json.dumps({"effects": [
                {"effect_id": e["effect_id"], "status": "OK", "reason": "", "rules": self.answers[e["rule_text"]][0],
                 "reassess_on": self.answers[e["rule_text"]][1]} if self.answers[e["rule_text"]][0] is not None else
                {"effect_id": e["effect_id"], "status": "NEEDS_RULING", "reason": "Shared wounds cannot be expressed",
                 "rules": [], "reassess_on": []} for e in packet["effects"]]})
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}

    def interpreter(self):
        return EffectInterpreter(OpenAIResponsesPolicy(api_key="offline", model="offline", transport=self),
                                 instructions=proposed_instructions("CB-10"))


def fight(*, lit=False, dice=(*PARTY_FIRST, *([10] * 60)), reader=None, points=None, classes=None, sources=None, **scene):
    """(engine, desk, reader, fixed dice) at the first declaration boundary, composed by the real session service."""
    fixture, allowance = lit_fixture(points or POINTS, **scene)
    if not lit:
        fixture = replace(fixture, lighting=None)
    reader = reader or Reader()

    def desk(definition, runtime):
        known = {a.encounter_actor_id: {"ASHBORN": a.encounter_actor_id == "wild-0"} for a in definition.members}
        return EffectDesk(runtime, reader.interpreter(), sources={**SOURCES, **(sources or {})},
                          classifications=known if classes is None else classes)
    service, source = lit_service(fixture, allowance, dice=dice, effect_desk_factory=desk)
    engine = service._fresh_encounter("effect-test", fixture.fixture_id).engine
    assert isinstance(engine.condition_runtime, CombatConditionRuntime) and engine.lighting_enabled is lit
    return engine, engine.effects, reader, source


def effect(name, subject="exp-0", ident=None, **changes):
    described = SAMPLES[name][1].get("source_described_as", ()) if changes.get("source_actor_id") else ()
    return EffectProposal(**{**dict(effect_id=ident or f"fx-{name.lower()}", label=name, subject=subject,
                                    source_described_as=described,
                                    criteria=criteria(name), ruleset_ref="synthetic-rules"), **changes})


def events(engine, kind):
    return [e for e in engine.journal() if e.kind == kind]

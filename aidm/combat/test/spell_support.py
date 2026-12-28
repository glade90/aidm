"""AIDM-DES-001.4.2 — shared builders for the spell tests (not a test module).

The model is a double at the TRANSPORT, so the real adapter, prompts, schemas and parsers run. It answers from the texts it
finds in each request with the reviewed answers of aidm.evaluation.spells: a request without the right text gets none.
"""
from __future__ import annotations

from dataclasses import replace
import json

from aidm.combat.casting import CAST, RELEASE, CastingHost, SpellOrder
from aidm.combat.dice import FixedRollSource
from aidm.combat.engine import CombatCommand
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.session import CombatSessionService
from aidm.combat.spell_lab import LAB_PREFIX, SCENES, build
from aidm.combat.spell_rules import CreatureKind, RuleText, Ruling, SpellQuestion
from aidm.combat.state import Controller
from aidm.combat.test.test_party_plan import NarrationPolicy
from aidm.combat.test.test_target_reassessment import FOES_FIRST, PARTY_FIRST, TIE, OfferedOptionsTransport
from aidm.evaluation.spells import GUIDANCE, SPELLS, STATE_RULES, STATES, correct_reply

__all__ = ["CAST", "RELEASE", "FOES_FIRST", "PARTY_FIRST", "TIE", "RulesModel", "scene", "battle", "spell", "attack", "shoot",
           "declare", "settle", "play", "events", "public", "hp", "states"]


def asked(packet: dict) -> SpellQuestion:
    """The question a CB-11 request puts, rebuilt from the request alone."""
    code = packet["spell"]["code"]
    texts = {t["text_id"]: t["text"] for t in (*packet["guidance"], *packet["states"])}
    known = tuple(t for t in GUIDANCE.for_spell(code) if texts.get(t.text_id) == t.text)
    assert len(known) == len(texts), "The request must carry the approved texts and nothing else"
    assert packet["spell"]["rules"] == SPELLS[code].rules_markdown
    rows = lambda name: tuple(RuleText(t["text_id"], t["text"], "") for t in packet[name])
    return SpellQuestion(SPELLS[code], packet["caster_level"], known,
                         tuple(Ruling(r["ruling_id"], "DURATION" if "lasts" in r["text"] else "AREA", 0, r["text"])
                               for r in packet["rulings"]),
                         tuple(CreatureKind(k["kind_id"], k["name"], k["hit_dice"], k["description"], k["intelligence"])
                               for k in packet["creatures"]),
                         tuple((w["weapon_id"], w["name"]) for w in packet["weapons"]), rows("in_force"), rows("protections"),
                         tuple(packet["caster_facts"]))


class RulesModel:
    """Answers "what does this spell do" (CB-11) and "what does this text mean" (CB-10).

    `change` edits a CB-11 answer before it is sent; `faults` are replies or exceptions used up before any proper answer.
    """

    def __init__(self, *faults, change=None):
        self.faults, self.change, self.requests = list(faults), change, []
        self.rules = {STATES[n].text: rules for n, rules in STATE_RULES.items()}

    def __call__(self, body, key, timeout):
        packet = json.loads(json.loads(body)["input"])
        self.requests.append(packet)
        fault = self.faults.pop(0) if self.faults else None
        if isinstance(fault, Exception):
            raise fault
        if fault is not None:
            text = fault if isinstance(fault, str) else json.dumps(fault)
        elif packet["task"] == "READ_SPELL":
            answer = correct_reply(asked(packet))
            text = json.dumps(answer if self.change is None else self.change(packet, answer) or answer)
        else:
            text = json.dumps({"effects": [{"effect_id": e["effect_id"], "status": "OK", "reason": "", "reassess_on": [],
                                            "rules": [r for r in self.rules[e["rule_text"]]
                                                      if r["passage"] not in e["handled_elsewhere"]]}
                                           for e in packet["effects"]]})
        return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}

    def count(self, task):
        return sum(r["task"] == task for r in self.requests)

    def policy(self):
        return OpenAIResponsesPolicy(api_key="offline", model="offline", transport=self)

    def host(self):
        return CastingHost.open(self.policy(), acceptance_test=True)


def scene(name, **changes):
    """One of the lab's preparations, by the end of its id, with changes for a test."""
    return replace(next(s for s in SCENES if s.fixture_id == LAB_PREFIX + name), **changes)


def battle(where, *dice, model=None, fixture=None, **service_options):
    """(engine, model double, fixed dice) at the first declaration of a lab battle, composed by the real session service."""
    fixture = fixture or build(scene(where) if isinstance(where, str) else where)
    model, source = model or RulesModel(), FixedRollSource(dice)
    service = CombatSessionService(**{**dict(
        whole_party=True, party_plan_agent=OfferedOptionsTransport().agent(), intent_policy=NarrationPolicy(),
        roll_source_factory=lambda: source, battle_fixtures=(fixture,), casting_host=model.host()), **service_options})
    return service._fresh_encounter("spell-test", fixture.fixture_id).engine, model, source


def spell(code, *, by="ralt", release=False, **details):
    return SpellOrder(by, RELEASE if release else CAST, code, **details)


def attack(target, weapon=None):
    return "ATTACK_MELEE", weapon, target


def shoot(target, weapon="shortbow"):
    return "ATTACK_MISSILE", weapon, target


def declare(engine, orders, *, moves=()):
    """Accept one whole round. orders: {actor id: SpellOrder or (action, weapon, target)}; everyone else holds."""
    intents, targets, spells = [], {}, []
    for a in engine.definition.members:
        ident = a.encounter_actor_id
        order = orders.get(ident)
        if isinstance(order, SpellOrder):
            action, weapon, target = order.action, None, order.target_id
            spells.append(order)
        else:
            action, weapon, target = order or ("HOLD", None, None)
            weapon = weapon or (a.selected_weapon_ref if action != "HOLD" else None)
        intents.append(engine.preflight_attack(ident, action, weapon,
                                               provenance="EXPLICIT" if a.controller is Controller.HUMAN else "AGENT"))
        targets[ident] = target
    engine.accept_managed_round(tuple(intents), targets, original_text="spell test", correlation_id="spell-test",
                                moves=tuple(moves), spells=tuple(spells))
    return targets


def settle(engine, targets, *, limit=60):
    """Run the accepted round as the session does, until it ends or the engine pauses."""
    number = engine.round_index
    for n in range(limit):
        d = engine.next_decision()
        if d is None or engine.round_index != number:
            return
        engine.submit(CombatCommand(f"c{number}-{n}-{d.actor_id}", engine.session_id, d.actor_id, d.version, d.token,
                                    engine.declared_action(d.actor_id), d.resolved_target_id or targets.get(d.actor_id)))
    raise AssertionError("the round did not settle")


def play(engine, orders, *, moves=()):
    settle(engine, declare(engine, orders, moves=moves))


def events(engine, kind):
    return [e for e in engine.journal() if e.kind == kind]


def public(engine):
    """Everything the players are told, in order."""
    return [e.public_message for e in engine.journal() if e.public_message]


def hp(engine, actor_id):
    return engine._hp[actor_id]


def states(engine, actor_id):
    return sorted(c.code for c in engine.effects.conditions.get_active(actor_id).active)


def wait(engine, rounds):
    """Let whole combat rounds pass in which nobody does anything (10 game seconds each)."""
    for _ in range(rounds):
        play(engine, {})


def kept(engine, actor_id="ralt"):
    return [(engine.casting._spell_of(e), e.remaining_uses) for e in engine.casting.kept(actor_id)]


def everything(engine):
    """What a refused order must leave exactly as it was."""
    return (engine.snapshot(), len(engine.journal()), engine.effects.now, engine.condition_runtime.conditions.snapshot(),
            {a: engine.casting.ready(a) for a in engine.casting._casters}, engine.spatial_provider.snapshot())

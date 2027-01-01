"""AIDM-DES-001.4.2 — shared builders for the spell tests (not a test module).

The model is a double at the TRANSPORT, so the real adapter, prompts, schemas and parsers run. It answers from the texts it
finds in each request with the reviewed answers of aidm.evaluation.spells: a request without the right text gets none.
"""
from __future__ import annotations

from dataclasses import replace

from aidm.combat.casting import CAST, RELEASE, SpellOrder
from aidm.combat.dice import FixedRollSource
from aidm.combat.engine import CombatCommand
from aidm.combat.session import CombatSessionService
from aidm.combat.spell_lab import BOW, LAB_PREFIX, SCENES, build
from aidm.combat.state import Controller
from aidm.combat.test.test_party_plan import NarrationPolicy
from aidm.combat.test.test_target_reassessment import FOES_FIRST, PARTY_FIRST, TIE, OfferedOptionsTransport
from aidm.evaluation.spells import GUIDANCE, STATES, ReviewedModel as RulesModel, correct_reply  # noqa: F401 - the tests take them from here

__all__ = ["CAST", "RELEASE", "FOES_FIRST", "PARTY_FIRST", "TIE", "RulesModel", "scene", "battle", "spell", "attack", "shoot",
           "declare", "settle", "play", "events", "public", "hp", "states"]


def _archer():
    """U05 as the first testers had it: an orc 60 ft away and a goblin with a bow in range, so that arrows fly while he casts."""
    lab = next(s for s in SCENES if s.fixture_id == LAB_PREFIX + "u05-shield")
    orc = (*lab.foes[0][:3], 60, *lab.foes[0][4:])
    return replace(lab, fixture_id=LAB_PREFIX + "archer", prepared=("SHIELD", "SHIELD"),
                   foes=(orc, ("goblin-1", "Goblin 1", "goblin", 0, -40, 5, 6, BOW)))


def scene(name, **changes):
    """One of the lab's preparations, by the end of its id, with changes for a test. 'archer' exists for the tests only."""
    return replace(next(s for s in (*SCENES, _archer()) if s.fixture_id == LAB_PREFIX + name), **changes)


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

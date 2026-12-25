"""AIDM-DES-018.2.3 — shared scenes for the unseen-attacker tests: an open dark room with one goblin beside each explorer.

Purpose: Give the notice and hold-privacy tests one definition of the room, the dice constants and the small readers they
         share, so the two modules describe the same world.
Usage:   from aidm.combat.test.unseen_support import HIT, MISS, ROOM, dark_room, fight, events, public
Change Log: 2026-12-23 COSTA — AIDM-DES-018.2.3 final integration corrections, items 2 and 5: new.

Generic coordinates only; nothing here names a character or species. In the dark the default goblins (infravision 60 ft)
see the default humans, and the humans see no goblin.
"""
from __future__ import annotations

from aidm.combat.session import CombatSessionService
from aidm.illumination.test.lighting_support import declare, lit_fixture, lit_service, settle

HIT, MISS = 20, 1
# Two explorers, each with one goblin in footprint contact, all in the dark: the goblins see the explorers, not the reverse.
ROOM = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 40.0), "wild-0": (5.0, 0.0), "wild-1": (5.0, 40.0)}


def dark_room(dice, *, hp=None, points=None, sources=(), **kwargs):
    """An open room, every combatant autonomous, at its first declaration boundary."""
    fixture, allowance = lit_fixture(points or ROOM, sources=sources, human=(), hp=hp or {}, **kwargs)
    svc, _ = lit_service(fixture, allowance, dice=dice)
    return svc._fresh_encounter("unseen-test", fixture.fixture_id).engine


def fight(engine, targets):
    declare(engine, targets)
    settle(engine, targets)
    return engine


def events(engine, kind):
    return [e for e in engine.journal() if e.kind == kind]


def public(engine, *, display=True):
    items, _ = CombatSessionService._public_events(engine, 0, deterministic_display=display)
    return items


def party_sees_no_foe(engine):
    return not [a for a in engine.player_view()["actors"] if a["actor_id"].startswith("wild")]

"""AIDM-DES-018.2.3 — shared builders for the Bookkeeper tests (not a test module).

Purpose: Open small, exact Bookkeepers on a real GameClock so each test states only the lights, fuel, places and mode
         it is about. The clock is real (the test never fakes time); the lighting reference is the committed migration
         seed (TEST_ONLY origin), never a database read.
Usage:   bk, expedition = opened(held("t1"), fuel=(("pc", 2),))
         receipt = bk.light(cmd(CommandKind.IGNITE, "pc", "t1"))
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial helpers.
"""
from __future__ import annotations

from itertools import count

from aidm.bookkeeper.exploration import Expedition
from aidm.bookkeeper.modes import GameMode
from aidm.bookkeeper.service import Bookkeeper
from aidm.illumination.geometry import AMBIENT_DARKNESS
from aidm.illumination.ledger import CommandKind, LightCommand, LightSeed, LightState
from aidm.illumination.runtime import ActorLightFacts, LightingScene, LightingSetup
from aidm.illumination.test.lighting_support import reference
from aidm.timekeeping.clock import ClockEventAuthority, GameClock, MENTZER_BASIC_1983

__all__ = ["SIDES", "HERE", "START", "opened", "cmd", "held", "grounded", "scene_with", "setup_for"]

SIDES = {"pc": "party", "ally": "party"}
HERE = {"pc": (0.0, 0.0, 0.0), "ally": (3.0, 0.0, 0.0)}
START = 12600                      # the S25 reviewed source starts mid-afternoon, so tests use the same hour
_serial = count()


def cmd(kind, actor="pc", source="t1", to=None) -> LightCommand:
    return LightCommand(kind, f"b{next(_serial)}", actor, source, to)


def held(source_id="t1", holder="pc", state=LightState.LIT, remaining=None, profile="TORCH") -> LightSeed:
    return LightSeed(source_id, profile, profile.title(), state, remaining, holder_id=holder)


def grounded(source_id="t1", at=(1.0, 0.0, 0.0), state=LightState.LIT, remaining=None, profile="TORCH") -> LightSeed:
    return LightSeed(source_id, profile, profile.title(), state, remaining, position=at)


def scene_with(*seeds, fuel=(), sides=None, ambient=AMBIENT_DARKNESS, hands=2, scene_ref="TEST-EXPEDITION") -> LightingScene:
    sides = dict(SIDES if sides is None else sides)
    facts = tuple(ActorLightFacts(a, "HUMAN" if s == "party" else "GOBLIN", hands) for a, s in sides.items())
    return LightingScene(scene_ref, ambient, tuple(seeds), tuple(fuel), facts, "TEST_FIXTURE")


def setup_for(*seeds, **kwargs) -> LightingSetup:
    return LightingSetup(scene_with(*seeds, **kwargs), reference())


def opened(*seeds, fuel=(), sides=None, placements=None, equipment=None, start=START, ambient=AMBIENT_DARKNESS,
           hands=2, mode=GameMode.EXPLORATION) -> tuple[Bookkeeper, Expedition]:
    """A Bookkeeper on a real GameClock at `start`, in exploration mode, with everyone at HERE and 1 hand in use."""
    sides = dict(SIDES if sides is None else sides)
    authority = ClockEventAuthority()
    clock = GameClock.create_clock("test-expedition", MENTZER_BASIC_1983, authority, initial_game_seconds=start)
    setup = LightingSetup(scene_with(*seeds, fuel=fuel, sides=sides, ambient=ambient, hands=hands), reference())
    bk = Bookkeeper.open(setup, clock=clock, actor_sides=sides, party_side="party", mode=mode,
                         placements=HERE if placements is None else placements,
                         equipment_hands={a: 1 for a in sides} if equipment is None else equipment)
    return bk, Expedition(bk, authority)

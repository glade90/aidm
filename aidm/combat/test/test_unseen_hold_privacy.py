"""AIDM-DES-018.2.3 — a combatant the party cannot see does not appear in the public log, even to say it held.

Purpose: Pin the 23 Dec regression finding (BON asked whether an unseen combatant's HOLD text could disclose it). It could:
         the engine wrote "<name> holds position" for every holder, seen or not, so a foe in the dark was named in
         the public log, the player's transcript and the narrator's input. Darkness is what made this reachable (before
         the lighting story every combatant was visible). A hold by a combatant the party cannot see now leaves no public
         text, in an ordinary round and in a tied exchange, while its private journal entry (reason, command id) is
         unchanged and a visible foe's hold is public exactly as before.
Usage:   python -m pytest aidm/combat/test/test_unseen_hold_privacy.py -q
Change Log: 2026-12-23 COSTA — AIDM-DES-018.2.3 final integration corrections, item 5: new.

Every scene is a generic open room built from exact coordinates; nothing here names a character or species.
"""
from __future__ import annotations

from aidm.combat.test.unseen_support import HIT, MISS, ROOM, dark_room, events, fight
from aidm.illumination.lab import LightingLab
from aidm.illumination.test.lighting_support import FOES_FIRST, TIE, declare, settle, torch


def test_an_unseen_combatants_hold_is_private_and_a_visible_one_is_public_as_before():
    engine = dark_room((*FOES_FIRST, *([MISS] * 40)), points={**ROOM, "wild-1": (5.0, 40.0)},
                       sources=(torch("t1", holder="exp-0"),))
    shown = {a["actor_id"] for a in engine.player_view()["actors"] if a["actor_id"].startswith("wild")}
    assert shown == {"wild-0"}, "Creature 0 is in the torchlight, Creature 1 is far in the dark"
    declare(engine, {})
    settle(engine, {})
    transcript = " | ".join(engine.public_transcript())
    assert "Creature 0 holds position" in transcript, "a visible foe's hold is public as it always was"
    assert "Creature 1" not in transcript, "an unseen foe's hold is not"
    private = {e.actor_id: e for e in events(engine, "ACTION_HELD")}
    assert {"wild-0", "wild-1"} <= set(private) and private["wild-1"].public_message is None
    assert private["wild-1"].details["status"] == "NO_ATTACK", "its hold is still in the private journal"
    assert LightingLab(engine).state()["audit"]["clean"]


def test_an_unseen_combatants_hold_is_private_in_a_tied_exchange_as_well():
    engine = dark_room((*TIE, HIT, 2, *([MISS] * 40)))
    fight(engine, {"wild-0": "exp-0"})
    held = {e.actor_id: e.public_message for e in events(engine, "ACTION_HELD")}
    assert held.get("wild-1", "absent") in (None, "absent")
    assert not any("Creature" in line for line in engine.public_transcript())
    assert LightingLab(engine).state()["audit"]["clean"]

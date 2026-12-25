"""AIDM-DES-018.2.3 — what the party is told when something it cannot see hurts it, and nothing more.

Purpose: Prove the 23 Dec UAT correction (BON, trace 20261223-001818-d7601cec2600, round 3: Goblin 2 hit Evro for 2 and the
         public log was silent). A landed blow from an attacker the party cannot see produces ONE deterministic,
         redacted notice naming only the victim and the damage actually dealt. It is never a miss, a blow that did no
         damage, an attacker, a place, a weapon, a dice roll or a count; it is not duplicated by a tied exchange; the
         log, the player's summary and the narrator consume the same line; and the complete private attack stays in the
         journal.
Usage:   python -m pytest aidm/combat/test/test_unseen_attacker_notice.py -q
Change Log: 2026-12-23 COSTA — AIDM-DES-018.2.3 final integration corrections, item 2: new.

Every scene is a generic open room built from exact coordinates; nothing here names a character or species. In the dark
the default goblins (infravision 60 ft) see the default humans, and the humans see no goblin.
"""
from __future__ import annotations

import json
import re
from dataclasses import replace

import pytest

from aidm.combat.dice import FixedRollSource
from aidm.combat.missile import MissileScene
from aidm.combat.session import CombatSessionService
from aidm.combat.state import EquipmentRef
from aidm.combat.test.test_party_plan import NarrationPolicy
from aidm.combat.test.test_target_reassessment import NamedOrders, OfferedOptionsTransport, play
from aidm.combat.test.unseen_support import HIT, MISS, ROOM, dark_room, events, fight, party_sees_no_foe, public
from aidm.illumination.lab import LightingLab
from aidm.illumination.test.lighting_support import FOES_FIRST, TIE, equip, lit_fixture, settle, torch

NOTICE = re.compile(r"^An unseen attacker hits Explorer [01] for [1-9][0-9]* damage$")
NOTICE_KEYS = {"target_id", "damage", "delivery", "simultaneous", "fell", "source_event_seq", "player_visible"}


# ── One landed blow, one redacted line ───────────────────────────────────────

def test_a_landed_blow_from_an_unseen_attacker_is_reported_once_with_only_the_victim_and_the_damage():
    engine = dark_room((*FOES_FIRST, HIT, 2, *([MISS] * 40)))
    assert party_sees_no_foe(engine)
    fight(engine, {"wild-0": "exp-0"})
    assert engine.snapshot()["hp"]["exp-0"] == 6, "the blow was real: 8 hit points less 2"
    (notice,) = events(engine, "UNSEEN_DAMAGE_SUFFERED")
    assert notice.public_message == "An unseen attacker hits Explorer 0 for 2 damage"
    assert (notice.actor_id, notice.side_id) == (None, None), "the event itself names no attacker"
    assert set(notice.details) == NOTICE_KEYS and notice.details["target_id"] == "exp-0"
    assert (notice.details["damage"], notice.details["delivery"], notice.details["simultaneous"],
            notice.details["fell"]) == (2, "MELEE", False, False)
    lines = [i for i in public(engine) if i["kind"] == "UNSEEN_DAMAGE_SUFFERED"]
    assert [(i["text"], i["cue"]) for i in lines] == [("An unseen attacker hits Explorer 0 for 2 damage", "HIT")]
    assert "roll" not in lines[0], "no dice, modifiers or totals ride along"
    assert engine.public_transcript().count("An unseen attacker hits Explorer 0 for 2 damage") == 1


def test_the_full_private_attack_stays_in_the_journal_exactly_as_before():
    engine = dark_room((*FOES_FIRST, HIT, 2, *([MISS] * 40)))
    fight(engine, {"wild-0": "exp-0"})
    (attack,) = events(engine, "MELEE_RESOLVED")
    assert attack.actor_id == "wild-0" and attack.public_message is None, "still no public text for the attack itself"
    assert (attack.details["target_id"], attack.details["hit"], attack.details["damage"]) == ("exp-0", True, 2)
    assert (attack.details["hp_before"], attack.details["hp_after"]) == (8, 6)
    assert attack.details["hit_roll"]["face"] == HIT and attack.details["damage_roll"]["face"] == 2
    (notice,) = events(engine, "UNSEEN_DAMAGE_SUFFERED")
    assert notice.details["source_event_seq"] == attack.seq and notice.seq == attack.seq + 1


def test_misses_report_nothing_and_so_do_blows_that_did_no_damage_or_were_not_unseen():
    engine = dark_room((*FOES_FIRST, *([MISS] * 40)))
    fight(engine, {"wild-0": "exp-0", "wild-1": "exp-1"})
    assert [e.details["hit"] for e in events(engine, "MELEE_RESOLVED")] == [False, False]
    assert events(engine, "UNSEEN_DAMAGE_SUFFERED") == [] and engine.snapshot()["hp"]["exp-0"] == 8
    assert not any("unseen" in line.lower() for line in engine.public_transcript())
    unseen, victim, other_foe = (engine._actors[i] for i in ("wild-0", "exp-0", "wild-1"))
    assert engine._unseen_damage_notice(unseen, victim, True, 3) == "An unseen attacker hits Explorer 0 for 3 damage"
    assert engine._unseen_damage_notice(unseen, victim, False, 3) is None, "a miss"
    assert engine._unseen_damage_notice(unseen, victim, True, 0) is None, "a hit that did no damage"
    assert engine._unseen_damage_notice(unseen, other_foe, True, 3) is None, "only a party member is a victim here"
    assert engine._unseen_damage_notice(victim, victim, True, 3) is None, "an attacker the party sees is never 'unseen'"


def test_several_attackers_report_only_the_blows_that_landed_and_never_how_many_there_were():
    points = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 40.0), "wild-0": (5.0, 0.0), "wild-1": (0.0, 45.0)}
    engine = dark_room((*FOES_FIRST, MISS, HIT, 3, *([MISS] * 40)), points=points)
    fight(engine, {"wild-0": "exp-0", "wild-1": "exp-1"})
    shown = [e.public_message for e in events(engine, "UNSEEN_DAMAGE_SUFFERED")]
    assert shown == ["An unseen attacker hits Explorer 1 for 3 damage"], "the miss on Explorer 0 left no trace"
    assert all(NOTICE.match(text) for text in shown)
    assert not any(re.search(r"\b(two|three|several|attackers|others|more)\b", t, re.I) for t in engine.public_transcript())


def test_an_unseen_attackers_blow_that_drops_a_party_member_reports_the_fall_once():
    engine = dark_room((*FOES_FIRST, HIT, 6, *([MISS] * 40)), hp={"exp-0": 2})
    fight(engine, {"wild-0": "exp-0"})
    assert engine.snapshot()["hp"]["exp-0"] == 0
    lines = [i for i in public(engine) if i["kind"] == "UNSEEN_DAMAGE_SUFFERED"]
    assert [(i["text"], i["cue"]) for i in lines] == [("An unseen attacker hits Explorer 0 for 6 damage. Explorer 0 falls", "FALL")]
    assert sum(i["text"].count("falls") for i in public(engine)) == 1, "reported once, never repeated by another event"


# ── A visible attacker is reported as it always was, and never twice ─────────

def test_a_visible_attacker_is_reported_as_before_and_an_unseen_one_beside_it_adds_exactly_one_notice():
    # The torch (30 ft) lights Creature 0 at 25 ft; Creature 1 stands just outside its rim. Both strike Explorer 0.
    points = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 30.0), "wild-0": (0.0, 5.0), "wild-1": (-5.0, 0.0)}
    engine = dark_room((*FOES_FIRST, HIT, 2, HIT, 3, *([MISS] * 40)), points=points,
                       sources=(torch("t1", holder="exp-1"),))
    visible = {a["actor_id"] for a in engine.player_view()["actors"] if a["actor_id"].startswith("wild")}
    assert visible == {"wild-0"}, "one goblin is in the torchlight and the other is beyond its rim"
    fight(engine, {"wild-0": "exp-0", "wild-1": "exp-0"})
    texts = [i["text"] for i in public(engine) if i["kind"] in ("MELEE_RESOLVED", "UNSEEN_DAMAGE_SUFFERED")]
    assert len(texts) == 2 and "Creature 0" in texts[0] and "Explorer 0" in texts[0], texts
    assert texts[1] == "An unseen attacker hits Explorer 0 for 3 damage"
    assert "Creature 1" not in " ".join(texts)
    assert len(events(engine, "UNSEEN_DAMAGE_SUFFERED")) == 1, "the visible blow never produces a notice"


def test_when_every_attacker_is_visible_there_is_no_notice_at_all():
    engine = dark_room((*FOES_FIRST, HIT, 2, *([MISS] * 40)), points={**ROOM, "exp-1": (0.0, 12.0)},
                       sources=(torch("t1", holder="exp-0"),))
    assert "wild-0" in {a["actor_id"] for a in engine.player_view()["actors"]}
    fight(engine, {"wild-0": "exp-0"})
    assert events(engine, "UNSEEN_DAMAGE_SUFFERED") == []
    assert any("Creature 0" in line and "Explorer 0" in line for line in engine.public_transcript())


# ── Tied initiative: one line per landed blow, one fall, at the commit ───────

def test_a_tied_exchange_reports_each_landed_unseen_blow_once_and_the_fall_once_at_the_commit():
    engine = dark_room((*TIE, HIT, 6, HIT, 3, *([MISS] * 40)), hp={"exp-0": 2})
    fight(engine, {"wild-0": "exp-0", "wild-1": "exp-1"})
    assert engine.snapshot()["hp"]["exp-0"] == 0 and engine.snapshot()["hp"]["exp-1"] == 5
    notices = events(engine, "UNSEEN_DAMAGE_SUFFERED")
    assert [(n.details["target_id"], n.details["damage"], n.details["simultaneous"], n.details["fell"])
            for n in notices] == [("exp-0", 6, True, False), ("exp-1", 3, True, False)]
    assert [n.public_message for n in notices] == ["An unseen attacker hits Explorer 0 for 6 damage",
                                                   "An unseen attacker hits Explorer 1 for 3 damage"]
    kinds = [e.kind for e in engine.journal()]
    assert kinds.index("UNSEEN_DAMAGE_SUFFERED") < kinds.index("SIMULTANEOUS_EXCHANGE_COMMITTED")
    log = [i["text"] for i in public(engine)]
    assert [t for t in log if "falls" in t] == ["Simultaneous exchange resolves. Explorer 0 falls"], "one fall, one place"
    assert log.count("An unseen attacker hits Explorer 0 for 6 damage") == 1


def test_a_tied_exchange_with_only_misses_from_the_unseen_reports_nothing():
    engine = dark_room((*TIE, *([MISS] * 40)))
    fight(engine, {"wild-0": "exp-0", "wild-1": "exp-1"})
    assert events(engine, "UNSEEN_DAMAGE_SUFFERED") == []
    assert not any("unseen" in i["text"].lower() for i in public(engine))


# ── Missiles: an unseen archer is held to the same rule ──────────────────────

BOW = EquipmentRef("shortbow", "Shortbow", "test.fixture")


def archer_room(dice, *, hp=None):
    """A dark open room where the goblin Creature 0 carries a shortbow and 4 arrows and shoots Explorer 0 from 40 ft."""
    points = {"exp-0": (0.0, 0.0), "exp-1": (0.0, 40.0), "wild-0": (40.0, 0.0), "wild-1": (80.0, 80.0)}
    fixture, allowance = lit_fixture(points, sources=(), human=(), hp=hp or {})
    fixture = replace(fixture, profile=replace(fixture.profile, missile_enabled=True))
    fixture = equip(fixture, "wild-0", BOW, replace_items=True)
    scene = MissileScene((("wild-0", "shortbow", 4),), ())
    service = CombatSessionService(
        whole_party=True, party_plan_agent=OfferedOptionsTransport().agent(), intent_policy=NarrationPolicy(),
        roll_source_factory=lambda: FixedRollSource(dice), battle_fixtures=(fixture,),
        movement_allowance_factory=allowance, fixture_target_immobile=lambda r, t: False,
        missile_context_factory=lambda definition, fixture_id: (None, scene))
    return service._fresh_encounter("missile-unseen", fixture.fixture_id).engine


def shoot(engine):
    intents = tuple(
        engine.preflight_attack(a.encounter_actor_id, "ATTACK_MISSILE" if a.encounter_actor_id == "wild-0" else "HOLD",
                                "shortbow" if a.encounter_actor_id == "wild-0" else None, provenance="AGENT")
        for a in engine.definition.members)
    engine.accept_managed_round(
        intents, {a.encounter_actor_id: ("exp-0" if a.encounter_actor_id == "wild-0" else None)
                  for a in engine.definition.members}, original_text="volley", correlation_id="volley", moves=())
    settle(engine, {"wild-0": "exp-0"})


@pytest.mark.parametrize("initiative,simultaneous", [(FOES_FIRST, False), (TIE, True)])
def test_an_unseen_archers_landed_arrow_is_reported_like_any_unseen_blow_without_naming_the_weapon(initiative, simultaneous):
    engine = archer_room((*initiative, HIT, 4, *([MISS] * 40)))
    assert party_sees_no_foe(engine)
    shoot(engine)
    (attack,) = events(engine, "MISSILE_RESOLVED")
    assert attack.public_message is None and attack.details["weapon_id"] == "shortbow", "private detail is preserved"
    (notice,) = events(engine, "UNSEEN_DAMAGE_SUFFERED")
    assert notice.public_message == "An unseen attacker hits Explorer 0 for 4 damage"
    assert (notice.details["delivery"], notice.details["simultaneous"]) == ("MISSILE", simultaneous)
    assert not any("bow" in line.lower() or "arrow" in line.lower() for line in engine.public_transcript())


# ── No leak through any player surface ───────────────────────────────────────

def test_nothing_that_identifies_the_unseen_attacker_reaches_any_player_surface():
    engine = dark_room((*FOES_FIRST, HIT, 2, HIT, 3, *([MISS] * 40)))
    fight(engine, {"wild-0": "exp-0", "wild-1": "exp-1"})
    hidden = [m for m in engine.definition.members if m.side_id != engine.definition.party.side.side_id]
    assert [m.encounter_actor_id for m in hidden if not engine.player_can_see(m.encounter_actor_id)] == ["wild-0", "wild-1"]
    surfaces = {"player_view": engine.player_view(), "player_query_actors": engine.player_query_actors(),
                "geoviewer_scene": engine.geoviewer_scene(), "public_transcript": list(engine.public_transcript()),
                "public_log": public(engine), "narration_log": public(engine, display=False)}
    forbidden = {tok for m in hidden for tok in (m.encounter_actor_id, m.display_name, *(i.label for i in m.equipped_items),
                                                 *(i.item_ref for i in m.equipped_items))}
    for name, payload in surfaces.items():
        blob = json.dumps(payload, default=str)
        assert not [t for t in forbidden if t and t in blob], (name, [t for t in forbidden if t and t in blob])
    assert LightingLab(engine).state()["audit"]["clean"], "the lab's own leak audit agrees"
    for text in (e.public_message for e in events(engine, "UNSEEN_DAMAGE_SUFFERED")):
        assert NOTICE.match(text), text


# ── The live session: the summary, the narrator and the conversation read the same line ─────────────────────

def test_the_players_summary_the_narrator_and_the_log_all_carry_the_same_single_redacted_line():
    fixture, allowance = lit_fixture(ROOM, sources=(), human=("exp-0",), hp={})
    plan = {"exp-0": None, "exp-1": None, "wild-0": "exp-0", "wild-1": None}
    with play(fixture, allowance, NamedOrders(plan), (*FOES_FIRST, HIT, 2, *([MISS] * 40))) as session:
        reply = session.say("Hold position.")
        line = "An unseen attacker hits Explorer 0 for 2 damage"
        assert reply["message"].count(line) == 1, reply["message"]
        assert "⚔️ " + line + "." in reply["message"]
        (spoken,) = session.policy.calls
        assert spoken.count(line) == 1, "the narrator was given the very same verified event"
        assert not any("wild" in s or "Creature" in s for s in spoken), spoken
        assert not any("Creature" in e["text"] for e in reply["combat"]["new_log_entries"]), "nor does the page's log"
        assert [e["text"] for e in reply["combat"]["new_log_entries"]].count(line) == 1
        assert "Creature" not in json.dumps(session.engine.player_view())

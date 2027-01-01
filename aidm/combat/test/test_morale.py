"""DES-001.5.1 — source-backed, deterministic morale goldens (no LLM/SQL)."""
from __future__ import annotations

from dataclasses import replace
import json

import pytest

from aidm.combat.dice import Die, DiceRoller, FixedRollSource, FixedRollsExhausted
from aidm.combat.morale import (
    MoraleActor, MoraleSubject, MoraleSubjectType, MoraleTrigger,
    MoraleProcessor, MoraleError, evaluate_retainer_order_danger, format_morale_roll,
)


def pc(hp=8, *, dead=False):
    return MoraleActor("pc", "CHARACTER", 8, hp,
                       ("DEAD",) if dead else (), dead)


def orc(i=1, hp=8, *, dead=False, asleep=False, controlled=False):
    tags = ("DEAD",) if dead else (("ASLEEP",) if asleep else
                                 ("CONTROLLED",) if controlled else ())
    return MoraleActor(f"orc{i}", "CREATURE", 8, hp, tags, dead)


def retainer(hp=8):
    return MoraleActor("retainer", "NPC", 8, hp)


def setup(faces, subject, *, extra=()):
    baseline = (pc(), orc(1), orc(2), orc(3), orc(4), retainer())
    source = FixedRollSource(faces)
    return MoraleProcessor((subject,), baseline, roller=DiceRoller(source),
         dice=(Die("morale-A",6,"white"), Die("morale-B",6,"white"))), source


def solo(ml=8):
    return MoraleSubject("solo", MoraleSubjectType.SINGLE_MONSTER, ("orc1",),
                         ml, "Rules.Monster.ORC.1983")


def group(ml=8):
    return MoraleSubject("group", MoraleSubjectType.MONSTER_GROUP,
                         ("orc1","orc2","orc3","orc4"), ml,
                         "Rules.Monster.ORC.1983")


def hireling(ml=8):
    return MoraleSubject("ret", MoraleSubjectType.RETAINER, ("retainer",),
                         ml,"Charisma.Employer.Source")


def observe(proc, key, *, p=None, orcs=None, hire=None):
    orig = [pc(),orc(1),orc(2),orc(3),orc(4),retainer()]
    if p is not None: orig[0] = p
    if orcs:
        for number,a in orcs.items(): orig[number] = a
    if hire is not None: orig[-1] = hire
    return proc.observe(key,tuple(orig))


def checks(events):
    return [e for e in events if e.kind=="MORALE_CHECK"]


def test_single_first_wound_and_quarter_hp_are_distinct_once_per_combat():
    p,s=setup([2,2,4,5],solo(8))
    first=observe(p,"event001",orcs={1:orc(1,6)})
    assert len(checks(first))==1
    assert checks(first)[0].trigger_id=="FIRST_DAMAGE"
    assert checks(first)[0].details["raw_total"]==4
    assert checks(first)[0].details["passed"] is True
    assert observe(p,"event001",orcs={1:orc(1,6)})==first
    assert observe(p,"event002",orcs={1:orc(1,3)})==()
    second=observe(p,"event003",orcs={1:orc(1,2)})
    assert len(checks(second))==1
    assert checks(second)[0].trigger_id=="QUARTER_HP"
    assert checks(second)[0].details["raw_total"]==9
    assert [e.kind for e in second][-2:]==["WITHDRAWAL_INTENT","ESCAPED"]
    assert second[-1].details=={
        "resolution":"MOCKED_IMMEDIATE_ESCAPED","escape_available":True,
        "pursuit_allowed":False,"no_geometry_or_pursuit":True,"escaped_actor_ids":["orc1"]}
    assert p.escaped_actor_ids==frozenset({"orc1"})
    assert p.check_count("solo")==2 and s.cursor==4
    assert observe(p,"event004",orcs={1:orc(1,1)})==() and s.cursor==4


def test_single_first_hit_crossing_quarter_uses_independent_checks_on_one_event():
    p,s=setup([1,1,2,3],solo())
    events=observe(p,"source-one-hit",orcs={1:orc(1,2)})
    assert [e.trigger_id for e in checks(events)]==["FIRST_DAMAGE","QUARTER_HP"]
    assert all(e.details["passed"] for e in checks(events))
    assert p.check_count("solo")==2 and s.cursor==4


def test_escaped_single_does_not_roll_second_check_after_failed_first():
    p,s=setup([6,6,6,6],solo())
    events=observe(p,"first-hit",orcs={1:orc(1,1)})
    assert [e.kind for e in events]==["MORALE_CHECK","WITHDRAWAL_INTENT","ESCAPED"]
    assert p.check_count("solo")==1 and s.cursor==2


def test_morale_first_group_death_can_be_verified_pc_death_with_minus_two():
    p,s=setup([6,6],group(11))
    before=observe(p,"just-a-wound",orcs={1:orc(1,0)})
    assert before==() # HP zero alone does NOT establish an actual death
    result=observe(p,"real-pc-death",p=pc(0,dead=True),orcs={1:orc(1,0)})
    c=checks(result)[0]
    assert c.trigger_id=="FIRST_DEATH_EITHER_SIDE"
    assert c.details["raw_total"]==12
    assert c.details["modifiers"]==[{
        "source":"MENTZER_BASIC_1983_DMRB_P19",
        "reason":"PC_DEAD_NO_MONSTERS_KILLED","amount":-2}]
    assert c.details["adjusted_total"]==10
    assert format_morale_roll(c) == "2d6 = 6 + 6 = 12 - 2 (a character died and no monster did) = 10 vs morale 11"
    assert c.details["passed"] is True
    assert p.check_count("group")==1


def test_group_first_death_with_both_pc_and_monster_killed_is_minus_one():
    p,_=setup([6,6],group(11))
    result=observe(p,"real-deaths",p=pc(0,dead=True),
                   orcs={1:orc(1,0,dead=True)})
    c=checks(result)[0]
    assert c.details["modifiers"][0]["reason"]=="PC_DEAD_AND_MONSTERS_KILLED"
    assert c.details["adjusted_total"]==11
    assert format_morale_roll(c) == "2d6 = 6 + 6 = 12 - 1 (a character and a monster died) = 11 vs morale 11"
    assert c.details["passed"] is True


def test_group_first_monster_death_without_pc_casualty_has_no_modifier():
    p,_=setup([2,3],group())
    result=observe(p,"orc-dead",orcs={1:orc(1,0,dead=True)})
    assert len(checks(result))==1
    assert checks(result)[0].details["modifiers"]==[]
    assert p.check_count("group")==1


def test_group_half_initial_actors_unavailable_even_when_second_is_asleep():
    p,_=setup([2,3,4,5],group())
    result=observe(p,"one-dead",orcs={1:orc(1,0,dead=True)})
    assert len(checks(result))==1
    second=observe(p,"sleep-verified",orcs={1:orc(1,0,dead=True),
                                           2:orc(2,8,asleep=True)})
    assert len(checks(second))==1
    assert checks(second)[0].trigger_id=="HALF_GROUP_UNAVAILABLE"
    assert checks(second)[0].details["original_actor_count"]==4
    assert p.check_count("group")==2


def test_group_below_half_does_not_roll_until_two_of_four_unavailable():
    p,s=setup([3,3],group())
    assert observe(p,"one-zero",orcs={1:orc(1,0)})==()
    assert observe(p,"not-half",orcs={1:orc(1,0),2:orc(2,1)})==()
    assert s.cursor==0
    result=observe(p,"half",orcs={1:orc(1,0),2:orc(2,0)})
    assert checks(result)[0].trigger_id=="HALF_GROUP_UNAVAILABLE"
    assert s.cursor==2 and p.check_count("group")==1


def test_group_half_result_when_monster_dead_and_another_asleep_no_second_roll():
    p,s=setup([6,6],group(5))
    e=observe(p,"two-not-free",orcs={1:orc(1,0,dead=True),
                                    2:orc(2,8,asleep=True)})
    assert len(checks(e))==1 and checks(e)[0].trigger_id=="FIRST_DEATH_EITHER_SIDE"
    assert p.escaped_actor_ids==frozenset({"orc3","orc4"})
    assert s.cursor==2 and p.check_count("group")==1


def test_retainer_first_danger_predicate_always_mocked_false_with_no_dice():
    p,s=setup([6,6],hireling())
    assert evaluate_retainer_order_danger()==(False,"MOCKED_FALSE")
    e=p.inspect_retainer_order("order001","ret")
    assert e.kind=="RETAINER_DANGER_PREDICATE"
    assert e.details["predicate_source"]=="MOCKED_FALSE"
    assert not e.details["fires"] and e.details["first_check_consumed"] is False
    assert e.details["no_roll_performed"]
    assert p.inspect_retainer_order("order001","ret")==e
    assert s.cursor==0 and p.check_count("ret")==0


def test_retainer_quarter_hp_second_check_even_without_first():
    p,s=setup([6,6],hireling())
    p.inspect_retainer_order("order001","ret")
    assert observe(p,"ret-small-hit",hire=retainer(3))==()
    result=observe(p,"ret-quarter-hit",hire=retainer(2))
    assert len(checks(result))==1
    assert checks(result)[0].trigger_id=="QUARTER_HP"
    assert checks(result)[0].details["check_number"]==2
    assert p.check_count("ret")==1 and s.cursor==2
    assert p.escaped_actor_ids==frozenset({"retainer"})


def test_morale_2_will_not_fight_and_never_consumes_any_2d6():
    p,s=setup([6,6],solo(2))
    assert p.escaped_actor_ids==frozenset({"orc1"})
    assert [e.kind for e in p.journal()]==["MORALE_NO_FIGHT"]
    assert observe(p,"source",orcs={1:orc(1,6)})==()
    assert s.cursor==0 and p.check_count("solo")==0


def test_morale_12_never_checks_or_escapes():
    p,s=setup([],solo(12))
    for key,hp in [("wound",4),("quarter",2)]:
        res=observe(p,key,orcs={1:orc(1,hp)})
        assert len(res)==1 and res[0].kind=="MORALE_AUTO_STEADFAST"
        assert res[0].details["no_roll_performed"] is True
    assert s.cursor==0 and not p.escaped_actor_ids


def test_no_roll_on_zero_hp_solo_without_fabricated_death():
    p,s=setup([],solo())
    assert observe(p,"zero",orcs={1:orc(1,0)})==()
    assert s.cursor==0


def test_dice_exhaustion_does_not_spend_check_or_create_outcome():
    p,s=setup([4],solo())
    with pytest.raises(FixedRollsExhausted):
        observe(p,"wound",orcs={1:orc(1,6)})
    assert not p.journal() and p.check_count("solo")==0 and s.cursor==0


def test_replay_different_facts_is_rejected_without_reroll():
    p,s=setup([2,3],solo())
    observe(p,"first",orcs={1:orc(1,6)})
    with pytest.raises(MoraleError,match="Conflicting replay"):
        observe(p,"first",orcs={1:orc(1,5)})
    assert s.cursor==2


@pytest.mark.parametrize("bad", [
    MoraleActor("orc1","CREATURE",8,0), # no verified death, valid incapacitated
])
def test_hp_zero_alone_remains_incapacitated_not_dead(bad):
    assert bad.unavailable and not bad.dead_verified


@pytest.mark.parametrize("kwargs", [
    {"current_hp":-1},
    {"current_hp":9},
    {"starting_hp":0,"current_hp":0},
    {"statuses":("DEAD",),"current_hp":0},
    {"dead_verified":True,"current_hp":0},
    {"statuses":("FAKE_STUN",)},
])
def test_bad_actor_authority_fails_closed(kwargs):
    with pytest.raises(MoraleError):
        MoraleActor(**({**{"actor_id":"orc1","origin":"CREATURE","starting_hp":8,"current_hp":8},**kwargs}))


@pytest.mark.parametrize("ml", [0,1,13,100,True])
def test_no_invalid_morale_score_or_endpoint_rounding(ml):
    with pytest.raises(MoraleError):
        solo(ml)


def test_no_chase_or_surrender_fabricated_and_flags_are_typed():
    with pytest.raises(MoraleError):
        replace(solo(),pursuit_allowed=True)
    with pytest.raises(MoraleError):
        replace(solo(),escape_available=False)
    p,s=setup([6,6],solo())
    result=observe(p,"wound",orcs={1:orc(1,4)})
    assert result[-1].kind=="ESCAPED"
    assert not any(e.kind in ("CHASE", "SURRENDER", "MOVEMENT") for e in result)
    assert "ESCAPED" in json.dumps([e.kind for e in p.journal()])


def test_verified_leadership_score_change_is_no_roll_and_next_normal_check_uses_six():
    processor,source=setup([3,4],group(8))
    change=processor.set_verified_score("group",6,"source-leader-dead",
                                         "Rules.Monster.ORC.2026-11-21")
    assert change.kind=="MORALE_SCORE_UPDATED"
    assert change.details["previous_score"]==8
    assert change.details["new_score"]==6
    assert change.details["dice_rolled"] is False
    assert change.details["check_created"] is False
    assert processor.current_score("group")==6
    assert processor.check_count("group")==0 and source.cursor==0
    replay=processor.set_verified_score("group",6,"source-leader-dead",
                                          "Rules.Monster.ORC.2026-11-21")
    assert replay==change and source.cursor==0
    with pytest.raises(MoraleError,match="Conflicting"):
        processor.set_verified_score("group",7,"source-leader-dead",
                                     "Rules.Monster.ORC.2026-11-21")
    # One verified leader death IS itself the ordinary first-death trigger;
    # no unsolicited additional morale dice or check is generated.
    result=observe(processor,"source-leader-dead",orcs={1:orc(1,0,dead=True)})
    c=checks(result)
    assert len(c)==1 and c[0].trigger_id=="FIRST_DEATH_EITHER_SIDE"
    assert c[0].details["morale_score"]==6
    assert c[0].details["raw_total"]==7 and not c[0].details["passed"]
    assert source.cursor==2 and processor.check_count("group")==1
    assert processor.escaped_actor_ids==frozenset({"orc2","orc3","orc4"})


def test_six_member_group_only_survivors_escape_and_replay_is_idempotent():
    baseline = tuple(orc(i) for i in range(1,7))
    subject = replace(group(),actor_ids=tuple(a.actor_id for a in baseline))
    source = FixedRollSource((1,1,6,6))
    p = MoraleProcessor((subject,),baseline,roller=DiceRoller(source),
                        dice=(Die("morale-A",6,"white"),Die("morale-B",6,"white")))
    first = (orc(1,0,dead=True),*baseline[1:])
    p.observe("first-death",first)
    half = (first[0],orc(2,0),orc(3,0),*baseline[3:])
    events = p.observe("half-down",half)
    escape = [e for e in events if e.kind=="ESCAPED"]
    assert len(escape)==1 and escape[0].details["escaped_actor_ids"]==["orc4","orc5","orc6"]
    assert p.escaped_actor_ids==frozenset(("orc4","orc5","orc6"))
    assert p.observe("half-down",half)==events and source.cursor==4
    assert len([e for e in p.journal() if e.kind=="ESCAPED"])==1

"""Source numeric oracles and deterministic noncombat tool acceptance."""
from dataclasses import replace
import subprocess
import sys
from pathlib import Path
import pytest
from aidm.combat.dice import DiceRoller, Die, FixedRollSource
from aidm.saving_throws import (
    SaveActor, SaveCategory as C, SaveContext, SaveError, SaveGuidance,
    SaveModifier, SaveRequest, SavingThrowTool, lookup_save, SAVE_TABLE_REF,
)


@pytest.mark.parametrize("ref,expected", [
    ("F1",(12,13,14,15,16)), ("human.fighter.3",(12,13,14,15,16)),
    ("F4",(10,11,12,13,14)), ("F6",(10,11,12,13,14)),
    ("F7",(8,9,10,11,12)), ("F9",(8,9,10,11,12)),
    ("F10",(6,7,8,9,10)), ("F12",(6,7,8,9,10)),
    ("C4",(11,12,14,16,15)), ("D1",(8,9,10,13,12)),
    ("E3",(12,13,13,15,15)), ("halfling.1",(8,9,10,13,12)),
    ("MU5",(13,14,13,16,15)), ("Magic-user 1",(13,14,13,16,15)),
    ("T4",(13,14,13,16,15)), ("owner.SaveF1",(12,13,14,15,16)),
])
def test_printed_source_bands(ref,expected):
    assert tuple(lookup_save(ref,c).target for c in C) == expected
    assert all(lookup_save(ref,c).table_ref == SAVE_TABLE_REF for c in C)


def test_normal_man_dmrb_precedence_and_provenance():
    assert tuple(lookup_save("Normal Man",c).target for c in C) == (14,15,16,17,18)
    threshold=lookup_save("NM",C.RODS_STAVES_SPELLS)
    assert threshold.table_ref == SAVE_TABLE_REF
    assert threshold.interpretation_ref == "RI-001-v1.0"
    assert threshold.source_conflict_refs == (
        "Mentzer Basic DMRB p49: 18 (governing)",
        "Mentzer Basic Players Manual p36: 17 (superseded)")
    for c in tuple(C)[:4]:
        assert lookup_save("NM",c).interpretation_ref is None
    assert lookup_save("F1",C.RODS_STAVES_SPELLS).source_conflict_refs == ()


@pytest.mark.parametrize("face,adjust,success",[(17,0,False),(18,0,True),
                                              (17,1,True),(18,-1,False)])
def test_normal_man_spell_save_boundary_and_modifiers(face,adjust,success):
    service,source=tool([face])
    ctx=replace(context("NM"), guidance=(
        SaveGuidance("trap.source","Verified magical exposure; save versus spells."),
        SaveGuidance("fixture.adjustment","Synthetic situational adjustment.")))
    mods=(SaveModifier(adjust,"fixture.adjustment","Applicable adjustment"),) if adjust else ()
    req=request(ctx,C.RODS_STAVES_SPELLS,mods)
    receipt=service.resolve(req)
    assert receipt.threshold.target==18 and receipt.threshold.interpretation_ref=="RI-001-v1.0"
    assert receipt.raw_roll.face==face and receipt.modified_total==face+adjust
    assert receipt.success is success
    assert service.resolve(req) is receipt and source.cursor==1


@pytest.mark.parametrize("ref", [None,"","HD2","F0","F13","C5","MU6","D4","E4","H4","T5","F1 or F2","F-1","F1-1","F+1","F01","F.1.1","HD1","OWNER.SAVEF-1"])
def test_unsupported_profiles(ref):
    with pytest.raises(SaveError):
        lookup_save(ref,C.DEATH_RAY_POISON)


def context(ref="F1", rid="trap-1", scope="expedition-one"):
    return SaveContext(scope,rid,"corr-"+rid,"mentzer-basic-1983.exploration",0,
        "Verified trap", (SaveActor("pc",ref),SaveActor("npc","T1")),
        (SaveGuidance("trap.source","Saving throw versus poison."),
         SaveGuidance("fixture.adjustment","A synthetic condition modifies this save.")))


def request(ctx,category=C.DEATH_RAY_POISON,mods=()):
    return SaveRequest(ctx,"pc",ctx.actors[0].save_profile_ref,category,
                       "trap.source","Verified event requires saving throw",mods)


def tool(faces, die=None):
    source=FixedRollSource(faces)
    return SavingThrowTool(DiceRoller(source),lambda actor: die or Die(actor+"-d20",20,"blue")),source


@pytest.mark.parametrize("category,face,adjust,threshold,expected",[
    (C.DEATH_RAY_POISON,12,0,12,True),(C.DEATH_RAY_POISON,11,0,12,False),
    (C.MAGIC_WANDS,12,1,13,True),(C.PARALYSIS_TURN_TO_STONE,15,-2,14,False),
    (C.DRAGON_BREATH,14,1,15,True),(C.RODS_STAVES_SPELLS,16,0,16,True),
    (C.RODS_STAVES_SPELLS,20,-5,16,False),
])
def test_boundary_signed_modifiers_and_replay(category,face,adjust,threshold,expected):
    service,source=tool([face])
    mods=(SaveModifier(adjust,"fixture.adjustment","Applicable fixture adjustment"),) if adjust else ()
    req=request(context(),category,mods)
    receipt=service.resolve(req)
    assert receipt.threshold.target==threshold and receipt.raw_roll.face==face
    assert receipt.raw_roll.queue_position==0 and receipt.raw_roll.die_id=="pc-d20"
    assert receipt.raw_roll.correlation_id=="corr-trap-1"
    assert receipt.modifier_total==adjust and receipt.modified_total==face+adjust
    assert receipt.success is expected and receipt.request==req
    assert service.resolve(req) is receipt and service.journal()==(receipt,) and source.cursor==1
    with pytest.raises(SaveError,match="Conflicting"):
        service.resolve(replace(req,reason="changed intent"))
    assert source.cursor==1


def test_two_distinct_sources_sum_and_independent_scope():
    service,source=tool([10,12])
    ctx=context()
    req=request(ctx,mods=(SaveModifier(3,"trap.source","source bonus"),
                          SaveModifier(-1,"fixture.adjustment","source penalty")))
    assert service.resolve(req).modified_total==12
    other=request(context(scope="another-expedition"))
    assert service.resolve(other).raw_roll.queue_position==1
    assert source.cursor==2


@pytest.mark.parametrize("kwargs",[
    {"actor_id":"other"},{"save_profile_ref":"T1"},{"category":"SPELLS"},
    {"source_rule_ref":"made-up"},{"reason":""},
    {"modifiers":(SaveModifier(1,"unknown","invalid source"),)},
    {"modifiers":(SaveModifier(1,"trap.source","one"),SaveModifier(1,"trap.source","duplicate"))},
])
def test_request_prevalidation(kwargs):
    service,source=tool([12])
    with pytest.raises(SaveError):
        service.resolve(replace(request(context()),**kwargs))
    assert source.cursor==0 and service.journal()==()


@pytest.mark.parametrize("amount",[True,0,21,-21,1.2,"1"])
def test_modifier_amount_validation(amount):
    with pytest.raises(SaveError):
        SaveModifier(amount,"fixture.adjustment","reason")


def test_invalid_table_or_die_no_roll():
    service,source=tool([12])
    with pytest.raises(SaveError):
        service.resolve(request(context("F13"),C.RODS_STAVES_SPELLS))
    assert source.cursor==0
    service2,source2=tool([6],Die("bad",6,"red"))
    with pytest.raises(SaveError):
        service2.resolve(request(context()))
    assert source2.cursor==0


def test_dice_failure_is_not_retried():
    service,source=tool([])
    req=request(context())
    with pytest.raises(SaveError,match="attempt failed"):
        service.resolve(req)
    with pytest.raises(SaveError,match="Previous dice attempt"):
        service.resolve(req)
    assert source.cursor==0 and service.journal()==()


def test_source_selector_failure_and_invalid_tool():
    with pytest.raises(SaveError):
        SavingThrowTool(None,None)
    source=FixedRollSource([12])
    def unavailable(actor):
        raise KeyError(actor)
    service=SavingThrowTool(DiceRoller(source),unavailable)
    with pytest.raises(SaveError,match="No approved"):
        service.resolve(request(context()))
    assert source.cursor==0


@pytest.mark.parametrize("kwargs",[
    {"state_version":True},{"state_version":-1},{"round_index":0},
    {"actors":()},{"actors":(SaveActor("pc","F1"),SaveActor("pc","T1"))},
    {"guidance":()},{"guidance":(SaveGuidance("dup","first"),SaveGuidance("dup","second"))},
    {"base_rules":"5e"},{"facts":(("daylight","true"),("daylight","false"))},
    {"facts":(("invalid",),)},{"facts":[]},{"event":""},
])
def test_context_validation(kwargs):
    with pytest.raises(SaveError):
        replace(context(),**kwargs)


# Fresh processes are essential: pytest collection can preload combat.dice
# and thereby conceal the exact standalone import failure BON reported.
@pytest.mark.parametrize("first",["shared","combat"])
def test_public_save_tool_import_order_in_fresh_interpreter(first):
    prefix = ("from aidm.saving_throws import SavingThrowTool\n" if first == "shared"
              else "from aidm.combat import CombatEngine\n")
    script = prefix + """
from aidm.saving_throws import (
    SaveActor, SaveCategory, SaveContext, SaveGuidance, SaveRequest,
    SavingThrowTool, lookup_save,
)
from aidm.combat.dice import DiceRoller, Die, FixedRollSource
source = FixedRollSource([18])
ctx = SaveContext("expedition", "trap-001", "corr-001", "basic", 0,
                  "Verified magical exposure", (SaveActor("pc", "NM"),),
                  (SaveGuidance("source", "Saving throw versus spells."),))
req = SaveRequest(ctx, "pc", "NM", SaveCategory.RODS_STAVES_SPELLS,
                  "source", "Verified magical exposure")
tool = SavingThrowTool(DiceRoller(source), lambda actor: Die("d20",20,"blue"))
receipt = tool.resolve(req)
assert receipt.success and receipt.threshold.target == 18
assert receipt.threshold.interpretation_ref == "RI-001-v1.0"
assert tool.resolve(req) is receipt and source.cursor == 1
from aidm.combat import CombatEngine
from aidm.combat.test.test_engine import make_engine
engine, _ = make_engine()
assert isinstance(engine, CombatEngine)
assert isinstance(engine.saving_throws, SavingThrowTool)
"""
    result=subprocess.run([sys.executable,"-c",script],
                          cwd=Path(__file__).resolve().parents[2],
                          capture_output=True,text=True,timeout=30)
    assert result.returncode==0, result.stderr

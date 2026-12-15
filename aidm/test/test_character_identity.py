"""DES-041.5 source mapping and deterministic event projection, offline."""
from dataclasses import replace
from datetime import date
import json

import pytest
from fastapi.testclient import TestClient

from aidm.catalogue import CHARACTER_IDENTITY_SQL, CatalogueError, read_character_identity
from aidm.character_identity import CharacterSex, pronouns
from aidm.b1_live import prepare_reviewed_battles
from aidm.combat.dice import FixedRollSource
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.session import CombatSessionService, ScriptedIntentPolicy, _COMBAT_CUE_EMOJI
from aidm.combat.test.test_combat_session import FakeLogger, start, act, log
from aidm.combat.test.test_engine import make_engine, act as engine_act
from aidm.combat.test.test_missile import make as missile_engine, cmd
from aidm.config import load_config
from aidm.test.test_b1_live import setup
from aidm.test.test_pequod_combat_rules import Reader as RulesReader
from aidm.b1_live import reviewed_reference_config
from aidm.web.app import create_chat_app


def row(name, sex, **changes):
    return dict(RecordDate=date(2026,10,18),CharacterName=name,Active=1,Sex=sex) | changes


@pytest.mark.parametrize("value,expected,forms", [
    ("Female",CharacterSex.FEMALE,("she","her")),
    (" male ",CharacterSex.MALE,("he","his")),
    ("Other",CharacterSex.OTHER,None),
    ("not specified",CharacterSex.OTHER,None),
    (None,None,None),("",None,None),
])
def test_exact_read_and_normalisation(value,expected,forms):
    calls=[]
    def query(sql,params):
        calls.append((sql,params))
        return [row("Unnamed Adventurer",value)]
    r=read_character_identity(query,"Unnamed Adventurer")
    assert calls==[(CHARACTER_IDENTITY_SQL,("Unnamed Adventurer",))]
    assert r.sex is expected and pronouns(r.sex)==forms
    assert r.source_ref=="characters.Character:Unnamed Adventurer:2026-10-18"


@pytest.mark.parametrize("rows", [
    [row("Different", "Female")], [row("Test","Female",Active=0)],
    [row("Test",7)], [row("Test","x"*21)],
    [row("Test","Female"),row("Test","Male")],
    [{"CharacterName":"Test","Active":1,"RecordDate":"2026-10-18"}],
])
def test_bad_source_never_guessed(rows):
    with pytest.raises(CatalogueError):
        read_character_identity(lambda *_:rows,"Test")
    assert read_character_identity(lambda *_:[],"Test") is None


def test_authoritative_bootstrap_pins_active_identity_for_every_party_actor():
    old, config=setup()
    old.identity_rows=[row("Alho","Female"),row("Sho-Rembo","Female"),row("Evro","Male")]
    reader=RulesReader(old)
    _,results=prepare_reviewed_battles(reader,reviewed_reference_config(config))
    assert all(r.status=="READY" for r in results)
    assert [(params[0]) for sql,params in reader.calls if sql==CHARACTER_IDENTITY_SQL]==[
        "Alho","Evro","Sho-Rembo"]
    for r in results:
        party=r.fixture.definition.party.members
        assert [a.sex for a in party]==[CharacterSex.FEMALE,CharacterSex.MALE,CharacterSex.FEMALE]
        assert all(a.sex_source_ref.startswith("characters.Character:") for a in party)
        assert all(a.sex is None for a in r.fixture.definition.opposing_forces[0].side.members)
    old.identity_rows.clear()
    reader.closed=True
    old.disconnected=True
    assert results[0].fixture.definition.party.members[0].sex is CharacterSex.FEMALE


def enrich(definition, sexes):
    members=tuple(replace(a,sex=sexes.get(a.encounter_actor_id),
                          sex_source_ref="TEST_ONLY" if a.encounter_actor_id in sexes else None)
                  for a in definition.party.members)
    return replace(definition,party=replace(definition.party,side=replace(definition.party.side,members=members)))


class RecordingPolicy(ScriptedIntentPolicy):
    def __init__(self):
        self.calls=[]
    def narrate(self,*,verified_events):
        self.calls.append(verified_events)
        return None


def test_chat_and_journal_pronouns_leave_cues_and_narration_unchanged():
    # Same fixed tie fixture used by existing combat-session regression.
    faces=(6,6,2,12,5,1,1,1,6,2)
    source=FixedRollSource(faces)
    definition=enrich(canonical_three_vs_three().encounter,
                     {"alho":CharacterSex.FEMALE,"evro":CharacterSex.MALE,"sho-rembo":CharacterSex.FEMALE})
    policy=RecordingPolicy()
    service=CombatSessionService(prototype_encounter=definition,
                    roll_source_factory=lambda:source,intent_policy=policy)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),
                        combat_session_handler=service)
    with TestClient(app) as client:
        first=start(client)["combat"]
        a=act(client,first,"Orc 1",action_id="tie-alho")
        b=act(client,a["combat"],"HOLD",action_id="tie-sho")
        assert b["status"]=="NEEDS_PLAYER_INPUT"
        view=b["combat"]
        attacks=[x for x in view["new_log_entries"] if x["kind"]=="MELEE_RESOLVED"]
        miss=next(x for x in attacks if x["text"].startswith("Alho misses"))
        assert miss["text"]=="Alho misses Orc 1 with her Flail"
        assert miss["cue"]=="MISS" and _COMBAT_CUE_EMOJI["MISS"]=="💨"
        assert "💨 Alho misses Orc 1 with her Flail." in b["message"]
        assert any(x["text"].startswith("Evro hits Orc 1") and "with his Longsword" in x["text"] for x in attacks)
        assert all("with her" not in x["text"] and "with his" not in x["text"]
                   for x in attacks if x["text"].startswith("Orc"))
        engine=service._sessions["s1"].engine
        event=next(e for e in engine.journal() if e.kind=="MELEE_RESOLVED" and e.actor_id=="alho")
        assert event.public_message=="Alho misses Orc 1"
        assert event.details["attack_display_context"]["possessive_pronoun"]=="her"
        assert event.details["attack_display_context"]["source_ref"]=="TEST_ONLY"
        plain,_=service._public_events(engine,0,deterministic_display=False)
        decorated,_=service._public_events(engine,0)
        assert [dict(x,text="") for x in plain]==[dict(x,text="") for x in decorated]
        assert "Alho misses Orc 1" in [x["text"] for x in plain]
        assert all("with her Flail" not in x and "with his Longsword" not in x for call in policy.calls for x in call)
        assert all("using Short sword" not in x for call in policy.calls for x in call)
        assert all("using Short sword" in x["text"] for x in attacks if x["text"].startswith("Orc"))
        before=(engine.snapshot(),engine.journal(),source.cursor,len(policy.calls))
        audit=log(client,view)["combat"]["new_log_entries"]
        assert next(x for x in audit if x["seq"]==miss["seq"])==miss
        assert (engine.snapshot(),engine.journal(),source.cursor,len(policy.calls))==before
        assert "sex_source_ref" not in json.dumps(b)
        assert "attack_display_context" not in json.dumps(b)
        assert source.cursor==len(faces)


@pytest.mark.parametrize("sex",[None,CharacterSex.OTHER])
def test_unrecognised_sex_uses_original_neutral_name(sex):
    definition=enrich(canonical_three_vs_three().encounter,{"alho":sex})
    engine,source=make_engine([6,2,1],definition=definition)
    engine_act(engine,"ATTACK_MELEE","orc-01")
    event=next(e for e in engine.journal() if e.kind=="MELEE_RESOLVED")
    assert event.details["attack_display_context"]["possessive_pronoun"] is None
    assert event.details["attack_display_context"]["text"]=="Alho misses Orc 1 using Flail"
    assert event.public_message=="Alho misses Orc 1"
    assert source.cursor==3


@pytest.mark.parametrize("face,hit",[(13,True),(12,False)])
def test_missile_event_pronouns_preserve_original_weapon_and_roll(face,hit):
    def edit(f,scene):
        return replace(f,definition=enrich(f.definition,{"sho-rembo":CharacterSex.FEMALE})),scene
    engine,source=missile_engine((6,2,face,4),edit=edit)
    decision=engine.next_decision()
    engine.submit(cmd(engine,decision,"orc-01"))
    event=next(e for e in engine.journal() if e.kind=="MISSILE_RESOLVED")
    assert event.details["hit"] is hit
    assert event.details["attack_display_context"]["text"].startswith(
        "Sho-Rembo "+("hits" if hit else "misses")+" Orc 1 with her ")
    assert event.details["attack_display_context"]["weapon_ref"]=="shortbow"
    assert event.public_message.startswith("Sho-Rembo "+("hits" if hit else "misses"))
    assert source.cursor==(4 if hit else 3)


def test_round_narrator_receives_source_pronouns_without_private_identity_data():
    from aidm.combat.test.test_round_agent import fake_agent
    from aidm.combat.test.test_combat_session import WIN_FACES
    definition=enrich(canonical_three_vs_three().encounter,
        {"alho":CharacterSex.FEMALE,"evro":CharacterSex.MALE,"sho-rembo":CharacterSex.FEMALE})
    specialist,runtime=fake_agent('{"narration":"The party regroups."}')
    source=FixedRollSource(WIN_FACES)
    service=CombatSessionService(prototype_encounter=definition,
        roll_source_factory=lambda:source,intent_policy=specialist)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),
        combat_session_handler=service)
    with TestClient(app) as client:
        first=start(client)["combat"]
        a=act(client,first,"HOLD",action_id="identity-first")
        b=act(client,a["combat"],"HOLD",action_id="identity-second")
        assert len(runtime.calls)==1
        packet=json.loads(runtime.calls[0][0])
        assert packet["task"]=="NARRATE"
        rows={r["name"]:r for r in packet["verified_actor_pronouns"]}
        for name,subject,possessive in (("Alho","she","her"),("Evro","he","his"),("Sho-Rembo","she","her")):
            assert rows[name]=={"name":name,"subject_pronoun":subject,
                                "possessive_pronoun":possessive,"use_name_only":False}
        for name,row in rows.items():
            if name.startswith("Orc"):
                assert row["use_name_only"] and row["subject_pronoun"] is None
        assert "Never infer gender" in packet["identity_contract"]
        assert "TEST_ONLY" not in json.dumps(packet)
        assert "sex_source_ref" not in json.dumps(packet)
        assert "verified_actor_pronouns" not in json.dumps(b)
        assert "Narrative (non-authoritative): The party regroups." in b["message"]
        engine=service._sessions["s1"].engine
        before=(engine.snapshot(),engine.journal(),source.cursor,len(runtime.calls))
        log(client,b["combat"])
        assert (engine.snapshot(),engine.journal(),source.cursor,len(runtime.calls))==before


def test_narration_identity_is_generic_visible_and_source_backed():
    definition=enrich(canonical_three_vs_three().encounter,
        {"alho":CharacterSex.MALE,"evro":CharacterSex.FEMALE,"sho-rembo":CharacterSex.OTHER})
    engine,_=make_engine([],definition=definition)
    # Same roster, reversed source values; never infer from canonical name.
    rows=CombatSessionService._narration_identities(engine,
        ("Alho holds. Evro holds. Sho-Rembo holds. Orc 1 holds.",))
    by_name={r["name"]:r for r in rows}
    assert by_name["Alho"]["subject_pronoun"]=="he"
    assert by_name["Evro"]["possessive_pronoun"]=="her"
    assert by_name["Sho-Rembo"]["use_name_only"]
    assert all(r["subject_pronoun"] is None for r in rows if r["name"].startswith("Orc"))
    assert {r["name"] for r in CombatSessionService._narration_identities(engine,
        ("Evro holds.",))}=={"Evro"}


def test_legacy_live_narration_uses_the_same_identity_contract():
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    packets=[]
    def transport(body,key,timeout):
        packets.append(json.loads(body))
        return {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":"The adventurer holds position."}]}]}
    policy=OpenAIResponsesPolicy(api_key="test-only",model="test-model",transport=transport)
    rows=({"name":"Unnamed Adventurer","subject_pronoun":"she",
           "possessive_pronoun":"her","use_name_only":False},)
    answer=policy.narrate(verified_events=("Unnamed Adventurer holds.",),
        verified_actor_pronouns=rows)
    assert answer=="The adventurer holds position."
    assert len(packets)==1
    ctx=json.loads(packets[0]["input"])
    assert ctx["verified_actor_pronouns"]==list(rows)
    assert "Never infer gender" in ctx["identity_contract"]

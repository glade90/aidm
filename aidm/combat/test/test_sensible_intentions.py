"""DES-004.3.12 controlled live-wire replay of natural declarations.
Scripted semantic responses exercise actual DM-01/CB-01 transport and validators;
they are not evidence of the live model's semantic reasoning.
"""
from dataclasses import replace
import json

import pytest
from fastapi.testclient import TestClient

from aidm.combat.party_plan import MovementOrder, order_dict, PartyPlanAgent
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.modifiers import ModelModifierAgent
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.session import CombatSessionService
from aidm.combat.dice import SystemRandomSource, SourceFace
from aidm.combat.test.test_party_plan import start, declare, events, NarrationPolicy, make, ALHO, SHO, plan
from aidm.combat.test.test_read_only_queries import Transport as DMTransport, reply as dm_reply
from aidm.combat.test.test_movement_generality import general_battle
from aidm.combat.test.test_combat_session import FakeLogger
from aidm.config import load_config
from aidm.web.app import create_chat_app
from aidm.test.test_movement_occupancy import offline_reviewed_battle
from aidm.prompt_registry import instructions_for, fragment_for


def envelope(value):
    return {"status":"completed","output":[{"type":"message","content":[
        {"type":"output_text","text":json.dumps(value)}]}]}


class LowDice(SystemRandomSource):
    def __init__(self):
        self.values=[]
        self.cursor=0
    def roll_sequence(self,sides):
        self.cursor+=len(sides)
        return tuple(SourceFace(self.values.pop(0) if self.values else 1) for _ in sides)


def row(actor,target,*,weapon=None,action="ATTACK_MELEE",approach=True,prior=None,only=False):
    return MovementOrder(actor,action,weapon,target,"INHERITED" if prior else "EXPLICIT",
        prior,None,approach=approach,target_only=only)


def update(actor, quote, *, weapon=None, weapon_quote=None, ordinary=False, target=None, alternatives=(),
           round_action_quote=None):
    result = {"actor_id":actor,"quote":quote,"weapon_ref":weapon,"weapon_quote":weapon_quote,
              "ordinary_attack":ordinary,"target_id":target,"target_alternatives":list(alternatives)}
    if round_action_quote is not None:
        result.update(weapon_choice_purpose="ROUND_ORDER", round_action_quote=round_action_quote)
    return result


def continuation(actor, quote, round_number=1):
    return {"actor_id":actor,"quote":quote,"inherit_round":round_number}


def dm_action(*updates):
    return {**dm_reply("ACTION",None),"intent_updates":list(updates)}


def proposal(*rows,status="PLAN",focus=None,message=None):
    return {"status":status,"orders":[order_dict(o,movement_enabled=True) for o in rows],
            "clarify_actor":focus,"message":message}


class Planning:
    """Human proposals controlled; NPC guard is an explicit test tactic."""
    def __init__(self,human):
        self.human=list(human)
        self.calls=[]
        self.independent=[]
    def __call__(self,body,key,timeout):
        wire=json.loads(body); ctx=json.loads(wire["input"])
        if ctx["request"]["operation"]=="HUMAN":
            self.calls.append(ctx)
            assert wire["instructions"]==instructions_for("CB-01")
            assert ctx["movement_contract"]==fragment_for("CB-01","movement_contract")
            return envelope(self.human.pop(0))
        self.independent.append(ctx)
        assert wire["instructions"]==instructions_for("CB-02")
        assert ctx["request"]["original_player_text"]==""
        assert ctx["accepted_history"]==[] and ctx["draft"]==[]
        return envelope(proposal(*(MovementOrder(a["actor_id"],"HOLD",None,None,"AGENT",None,None,
            tactical_reason="Deliberate guard position for controlled regression.")
            for a in ctx["actors"])))
    def agent(self):
        return PartyPlanAgent.from_specialist(CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(
            api_key="test-only",model="fixture",transport=self)))


def reviewed(human,dm):
    fixture=offline_reviewed_battle(protected=True,uat=True,missile=True)
    planning=Planning(human)
    modifier_calls=[]
    def modifiers(body,key,timeout):
        wire=json.loads(body); ctx=json.loads(wire["input"]); modifier_calls.append(ctx)
        assert wire["instructions"]==instructions_for("CB-06")
        ids=ctx["evaluation_ids"]
        return envelope({"evaluation_ids":ids,"hit_modifiers":[0]*len(ids),"damage_modifiers":[0]*len(ids),
            "rows":[{"evaluation_id":i,"status":"OK","reason":"","effects":[],"reassess_on":[]} for i in ids]})
    agent=ModelModifierAgent.from_live_policy(OpenAIResponsesPolicy(api_key="test-only",model="fixture",
        transport=modifiers),max_attempts=1)
    dice=LowDice()
    svc=CombatSessionService(whole_party=True,party_plan_agent=planning.agent(),conversation_agent=dm.agent(),
        intent_policy=NarrationPolicy(),roll_source_factory=lambda:dice,battle_fixtures=(fixture,),
        require_authoritative_rules=True,fixture_modifier_policy=agent)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),
        combat_session_handler=svc)
    return app,svc,fixture,planning,dice,modifier_calls


@pytest.mark.parametrize("faces",[(6,3),(3,6),(4,4)])
def test_trace_comment_four_default_melee_approach_no_bow_no_clarification(faces):
    # Actual wording and IDs from the failed live trace, controlled semantic
    # proposal uses the new null weapon/default approach contract.
    target1,target4="b1-s25-goblin-01","b1-s25-goblin-04"
    dm=DMTransport([dm_reply("ACTION",None)])
    app,svc,f,t,dice,mods=reviewed([proposal(row("alho",target1),row("sho-rembo",target4))],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        assert e._wielded_refs["alho"]=="flail" and e._wielded_refs["sho-rembo"]=="handaxe"
        assert ("alho","shortbow") in e.ammunition_snapshot()
        assert dice.cursor==0 and len(mods)==1
        text="Alho attacks Goblin 1 and Sho moves and attacks goblin 4"
        dice.values=list(faces)
        r=declare(client,v,text)
        assert r["combat"]["current_round"]==2,r
        assert not e._blocked_reason and len(t.calls)==len(dm.calls)==1
        assert t.calls[0]["request"]["original_player_text"]==text
        assert "ordinary melee attack against a distant target" in t.calls[0]["movement_contract"]
        assert "plain attack is stationary" not in t.calls[0]["movement_contract"]
        assert {x["actor_id"]:x["current_wielded_ref"] for x in t.calls[0]["actors"]}=={
            "alho":"flail","sho-rembo":"handaxe"}
        saved={o.actor_id:o for o in a.round_history[0][1]}
        assert (saved["alho"].weapon_ref,saved["sho-rembo"].weapon_ref)==("flail","handaxe")
        assert (saved["alho"].target_id,saved["sho-rembo"].target_id)==(target1,target4)
        assert all(o.approach and o.movement.maneuver=="NORMAL" for o in saved.values())
        assert not events(e,"MISSILE_RESOLVED")
        assert e.ammunition_snapshot()[("alho","shortbow")]==4
        assert len(events(e,"SIDE_INITIATIVE"))==1
        assert e.clock_runtime.player_clock()["completed_combat_rounds"]==1
        assert [m["assessment_scope"] for m in mods]==["STANDING","ROUND"]
        assert all(m["N"]==9 for m in mods)
        before=e.snapshot(),e.journal(),dice.cursor
        assert declare(client,v,text)["status"]=="BLOCKED"
        assert (e.snapshot(),e.journal(),dice.cursor)==before


def test_confirm_actual_question_preserve_draft_and_information_read_only():
    t1,t4="b1-s25-goblin-01","b1-s25-goblin-04"
    question="Should Sho-Rembo move closer to Goblin 4 and attack with her handaxe?"
    dm=DMTransport([dm_reply("ACTION",None),dm_reply("INFORMATION","Alho is holding a flail.",("actor:alho",)),
                    dm_reply("ACTION",None)])
    app,svc,f,t,dice,mods=reviewed([
        proposal(row("alho",t1),status="CLARIFY",focus="sho-rembo",message=question),
        proposal(row("sho-rembo",t4,weapon="handaxe"))],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        initial="Alho attacks Goblin 1. Sho should attack, but I have not chosen her target."
        r=declare(client,v,initial,ident="first")
        assert r["combat"]["next_decision"]["prompt"]==question
        saved=a.round_draft
        assert len(saved)==1 and saved[0].weapon_ref=="flail" and saved[0].target_id==t1
        before=e.snapshot(),e.journal(),dice.cursor
        read=declare(client,r["combat"],"What weapon is Alho holding?",ident="query")
        assert "flail" in read["message"] and a.round_draft==saved
        assert (e.snapshot(),e.journal(),dice.cursor)==before
        assert len(t.calls)==1 and len(mods)==1
        dice.values=[6,3]
        confirmed=declare(client,read["combat"],"Yes, that's what I want.",ident="confirm")
        assert confirmed["combat"]["current_round"]==2,confirmed
        assert t.calls[-1]["clarification"]["question"]==question
        assert t.calls[-1]["clarification"]["earlier_player_text"]==[initial]
        assert t.calls[-1]["draft"]==[order_dict(saved[0],movement_enabled=True)]
        facts=json.loads(dm.calls[-1]["input"])["facts"]
        assert facts["scope"]["clarification_question"]==question
        assert facts["pending_party_draft"]==[order_dict(saved[0],movement_enabled=True)]
        accepted=a.round_history[0][1]
        assert accepted[0]==saved[0] and accepted[1].target_id==t4
        assert accepted[1].weapon_ref=="handaxe" and accepted[1].approach
        assert len(events(e,"SIDE_INITIATIVE"))==1 and len(mods)==2
        assert e.clock_runtime.player_clock()["completed_combat_rounds"]==1


def test_explicit_bow_is_honoured_and_unknown_weapon_never_substituted():
    t1="b1-s25-goblin-01"
    dm=DMTransport([dm_reply("ACTION",None),
                    dm_action(update("alho","Alho shoots Goblin 1 with her shortbow",
                                     weapon="shortbow",weapon_quote="shortbow",round_action_quote="shoots Goblin 1"))])
    sho_hold=row("sho-rembo",None,action="HOLD",approach=False)
    app,svc,f,t,dice,mods=reviewed([
        proposal(row("alho",t1,weapon="not-owned"),sho_hold),
        proposal(row("alho",t1,weapon="shortbow",action="ATTACK_MISSILE",approach=False),sho_hold)],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        before=e.snapshot(),e.journal(),dice.cursor
        invalid=declare(client,v,"Alho attacks with a weapon that isn't equipped; Sho holds.",ident="invalid")
        assert invalid["status"]=="NEEDS_PLAYER_INPUT"
        assert (e.snapshot(),e.journal(),dice.cursor)==before and len(mods)==1 and len(t.calls)==1
        dice.values=[6,3]
        r=declare(client,invalid["combat"],"Alho shoots Goblin 1 with her shortbow. Sho holds.",ident="bow")
        assert r["combat"]["current_round"]==2,r
        assert a.round_history[0][1][0].weapon_ref=="shortbow"
        assert a.round_history[0][1][1].action=="HOLD"
        assert e.ammunition_snapshot()[("alho","shortbow")]==3
        assert len(events(e,"MISSILE_RESOLVED"))==1
        # An explicit weapon change legitimately invalidates just Alho\'s standing assessment.
        assert [(x["assessment_scope"],x["assessment_reason"],x["N"]) for x in mods]==[
            ("STANDING","NORMAL",9),("STANDING","INVALIDATED_STANDING",1),("ROUND","NORMAL",9)]
        assert mods[1]["subjects"][0]["actor_id"]=="alho"


@pytest.mark.parametrize("target_only,relative",[(True,False),(False,False),(False,True)])
@pytest.mark.parametrize("typed_continuation",[False,True])
def test_generic_repeat_exact_intention_and_current_geometry(target_only,relative,typed_continuation):
    fixture,allowance=general_battle(1,1,18,(4,2),(23,12))
    ident="exp-0"; target=None if relative else "wild-0"
    original=row(ident,target,only=target_only)
    repeated=row(ident,target,weapon="longsword",prior=1,only=target_only)
    # The host's resolved reference wins even if the second interpreter
    # supplies an unrelated explicit HOLD instead of copying history.
    wrong=row(ident,None,action="HOLD",approach=False)
    planning=Planning([proposal(original),proposal(wrong if typed_continuation else repeated)])
    dm=DMTransport([dm_reply("ACTION",None),dm_reply("INFORMATION","Explorer 0 has a longsword.",("actor:exp-0",)),
                    dm_action(continuation(ident,"Same again, please.")) if typed_continuation else dm_reply("ACTION",None)])
    dice=LowDice(); svc=CombatSessionService(whole_party=True,party_plan_agent=planning.agent(),
        intent_policy=NarrationPolicy(),conversation_agent=dm.agent(),roll_source_factory=lambda:dice,
        battle_fixtures=(fixture,),movement_allowance_factory=allowance)
    app=create_chat_app(settings=load_config(environ={"AIDM_MODE":"test"}),logger=FakeLogger(),
        combat_session_handler=svc)
    with TestClient(app) as client:
        v=start(client,fixture); a=svc._sessions["s1"]; e=a.engine
        dice.values=[6,3]
        text="Explorer 0 attacks the nearest creature" if relative else (
            "Explorer 0 attacks Creature 0 only" if target_only else "Explorer 0 attacks Creature 0")
        v2=declare(client,v,text,ident="initial")["combat"]
        assert v2["current_round"]==2
        first=a.round_history[0][1][0]
        assert first.weapon_ref=="longsword" and first.target_id==target and first.target_only==target_only
        before=e.snapshot(),e.journal(),dice.cursor
        read=declare(client,v2,"What was my weapon?",ident="read")
        assert (e.snapshot(),e.journal(),dice.cursor)==before
        assert len(planning.calls)==1
        dice.values=[4,4]
        result=declare(client,read["combat"],"Same again, please.",ident="repeat")
        assert result["combat"]["current_round"]==3,result
        second=a.round_history[1][1][0]
        assert second.provenance=="INHERITED" and second.inherit_round==1
        assert (second.weapon_ref,second.target_id,second.target_only,second.approach)==(
            first.weapon_ref,first.target_id,first.target_only,first.approach)
        assert second.movement.approach_target==first.movement.approach_target
        assert len(events(e,"SIDE_INITIATIVE"))==2 and e.clock_runtime.player_clock()["completed_combat_rounds"]==2
        assert len(planning.calls)==2
        assert planning.calls[1]["accepted_history"][0]["orders"]==[order_dict(first,movement_enabled=True)]
        if typed_continuation:
            assert planning.calls[1]["resolved_continuations"]==[order_dict(second,movement_enabled=True)]
        facts=json.loads(dm.calls[-1]["input"])["facts"]
        assert facts["previous_party_intentions"][0]["orders"]==[order_dict(first,movement_enabled=True)]
        assert "affirmative reply to a concrete pending proposition" in dm.calls[-1]["instructions"]


def test_stationary_default_weapon_and_unchanged_repeat_rejected_if_rewritten():
    dm=DMTransport([dm_reply("ACTION",None),dm_reply("ACTION",None)])
    first=plan(replace(ALHO,weapon_ref=None),replace(SHO,weapon_ref=None))
    bad=plan(replace(ALHO,provenance="INHERITED",inherit_round=1),
             replace(SHO,provenance="INHERITED",inherit_round=1,target_id="orc-03"))
    app,svc,t,source,_,_=make([first,bad],conversation=dm.agent())
    with TestClient(app) as client:
        v=start(client); a=svc._sessions["s1"]; e=a.engine
        r=declare(client,v,"Both attack their named opponents.",ident="first")
        assert r["combat"]["current_round"]==2,r
        assert a.round_history[0][1]==(ALHO,SHO)
        before=e.snapshot(),e.journal(),source.cursor
        r2=declare(client,r["combat"],"Repeat the same orders.",ident="repeat")
        assert r2["status"]=="NEEDS_PLAYER_INPUT" and "INHERITANCE_NOT_EXACT" in r2["message"]
        assert (e.snapshot(),e.journal(),source.cursor)==before


@pytest.mark.parametrize("typed_continuation",[False,True])
def test_weapon_persists_across_bow_hold_and_explicit_switch_back(typed_continuation):
    t1="b1-s25-goblin-01"
    sho_hold=row("sho-rembo",None,action="HOLD",approach=False)
    alho_hold=row("alho",None,action="HOLD",approach=False)
    dm=DMTransport([
        dm_action(update("alho","Alho uses her shortbow on Goblin 1",weapon="shortbow",weapon_quote="shortbow",
                         round_action_quote="on Goblin 1")),
        dm_action(), dm_action(),
        dm_action(update("alho","Alho switches back to melee and attacks Goblin 1",
                         weapon="flail",weapon_quote="melee",round_action_quote="attacks Goblin 1")),
        dm_action(continuation("alho","Repeat round one."),continuation("sho-rembo","Repeat round one.")) if typed_continuation else dm_action(), dm_action(),
    ])
    app,svc,f,t,dice,mods=reviewed([
        proposal(row("alho",t1,weapon="shortbow",action="ATTACK_MISSILE",approach=False),sho_hold),
        proposal(alho_hold,sho_hold),
        proposal(row("alho",t1,action="ATTACK_MISSILE",approach=False),sho_hold),
        proposal(row("alho",t1,weapon="flail"),sho_hold),
        *([] if typed_continuation else [proposal(row("alho",t1,weapon="shortbow",action="ATTACK_MISSILE",approach=False,prior=1),
                 row("sho-rembo",None,action="HOLD",approach=False,prior=1))]),
        proposal(row("alho",t1,approach=False),sho_hold),
    ],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        assert e._wielded_refs["alho"]=="flail"
        for index,(text,weapon,ammo,round_next) in enumerate((
            ("Alho uses her shortbow on Goblin 1. Sho holds.","shortbow",3,2),
            ("Both hold.","shortbow",3,3),
            ("Alho attacks Goblin 1. Sho holds.","shortbow",2,4),
            ("Alho switches back to melee and attacks Goblin 1. Sho holds.","flail",2,5),
            ("Repeat round one.","flail",2,5),
            ("Alho attacks Goblin 1. Sho holds.","flail",2,6),
        )):
            before=e.snapshot(),e.journal(),dice.cursor
            dice.values=[6,3]
            reply=declare(client,v,text,ident=f"persistent-{index}")
            v=reply["combat"]
            assert v["current_round"]==round_next,reply
            assert e._wielded_refs["alho"]==weapon
            assert e.ammunition_snapshot()[("alho","shortbow")]==ammo
            if index==4:
                # She stands in contact with Goblin 1, so repeating the shot is refused for that reason first (COMBAT-013).
                assert "Alho is engaged in melee with Goblin 1 and cannot shoot" in v["next_decision"]["prompt"]
                assert (e.snapshot(),e.journal(),dice.cursor)==before
        assert len(events(e,"MISSILE_RESOLVED"))==2
        assert len(events(e,"SIDE_INITIATIVE"))==5
        assert [o[1][0].weapon_ref for o in a.round_history]==["shortbow",None,"shortbow","flail","flail"]
        assert len(t.calls)==(5 if typed_continuation else 6)
        assert "Weapon persistence is mandatory" in instructions_for("CB-01")


def test_trace_unauthorized_switch_rejected_without_independent_player_choice():
    t1,t4="b1-s25-goblin-01","b1-s25-goblin-04"
    bad=proposal(row("alho",t1,weapon="shortbow",action="ATTACK_MISSILE",approach=False),
                 row("sho-rembo",t4,weapon="handaxe"))
    good=proposal(row("alho",t1),row("sho-rembo",t4))
    dm=DMTransport([dm_action(),dm_action()])
    app,svc,f,t,dice,mods=reviewed([bad,bad,bad,good],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        before=e.snapshot(),e.journal(),dice.cursor
        r=declare(client,v,"Alho attacks Goblin 1. Sho attacks Goblin 4.",ident="bad")
        assert r["combat"]["current_round"]==1 and "UNAUTHORISED_WEAPON_PROPOSAL" in r["message"]
        assert (e.snapshot(),e.journal(),dice.cursor)==before
        assert e._wielded_refs["alho"]=="flail"
        assert len(t.calls)==3 and t.calls[1]["request"]["repair_reason"]["code"]=="UNAUTHORISED_WEAPON_PROPOSAL"
        assert {o["weapon_ref"] for o in t.calls[0]["actors"][0]["options"]}=={None,"flail"}
        dice.values=[6,3]
        r=declare(client,r["combat"],"Send Alho against the first goblin; Sho takes the fourth.",ident="legal")
        assert r["combat"]["current_round"]==2
        assert e._wielded_refs["alho"]=="flail"
        assert len(events(e,"SIDE_INITIATIVE"))==1


def test_trace_plain_attack_and_target_clarification_compiled_from_independent_semantics():
    t1,t4="b1-s25-goblin-01","b1-s25-goblin-04"
    first="Alho attacks Goblin 1 or Goblin 3. Sho attacks Goblin 4."
    answer="Goblin 1."
    question="Which target should Alho attack: Goblin 1 or Goblin 3?"
    sho=update("sho-rembo","Sho attacks Goblin 4.",ordinary=True,target=t4)
    dm=DMTransport([dm_action(sho, update("alho","Alho attacks Goblin 1 or Goblin 3.",
                                         alternatives=(t1,"b1-s25-goblin-03"))),
                    dm_action(update("alho",answer,ordinary=True,target=t1))])
    app,svc,f,t,dice,mods=reviewed([
        proposal(status="CLARIFY",focus="alho",message="Which target and which weapon?"),
        # A verbatim repeat of the actual bad model behaviour must not reopen
        # the independently resolved target or require a weapon choice.
        proposal(status="CLARIFY",focus="alho",message=question),
    ],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        r=declare(client,v,first,ident="first")
        assert r["combat"]["next_decision"]["prompt"]==question
        saved=a.round_draft
        assert len(saved)==1 and saved[0].target_id==t4 and saved[0].weapon_ref=="handaxe"
        assert dice.cursor==0
        dice.values=[6,3]
        r=declare(client,r["combat"],answer,ident="choice")
        assert r["combat"]["current_round"]==2,r
        accepted=a.round_history[0][1]
        assert accepted[0].target_id==t1 and accepted[0].weapon_ref=="flail" and accepted[0].approach
        assert accepted[1]==saved[0]
        assert len(events(e,"SIDE_INITIATIVE"))==1
        assert len(t.calls)==2 and len(dm.calls)==2
        assert dm.calls[0]["text"]["format"]["schema"]["required"][-2:]==["intent_updates", "weapon_switch"]


def test_trace_correction_and_spurious_confirmation_are_not_new_choices():
    t2,t4="b1-s25-goblin-02","b1-s25-goblin-04"
    text="Alho attacks Goblin 1. Sho attacks Goblin 4. Actually, Alho attacks Goblin 2 instead."
    dm=DMTransport([dm_action(update("alho","Actually, Alho attacks Goblin 2 instead.",ordinary=True,target=t2),
                              update("sho-rembo","Sho attacks Goblin 4.",ordinary=True,target=t4))])
    app,svc,f,t,dice,mods=reviewed([proposal(
        row("alho",t2,weapon="shortbow",action="ATTACK_MISSILE",approach=False),
        status="CLARIFY",focus="sho-rembo",message="Please confirm Goblin 4.")],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        dice.values=[6,3]
        r=declare(client,v,text)
        assert r["combat"]["current_round"]==2,r
        assert [(o.target_id,o.weapon_ref) for o in a.round_history[0][1]]==[(t2,"flail"),(t4,"handaxe")]
        assert len(events(e,"SIDE_INITIATIVE"))==1


def test_explicit_switch_survives_target_clarification_but_not_new_round():
    t1,t4="b1-s25-goblin-01","b1-s25-goblin-04"
    first="Alho switches to her shortbow and shoots Goblin 1 or Goblin 6. Sho holds."
    second="Goblin 1."
    third="Alho attacks Goblin 1. Sho holds."
    hold=row("sho-rembo",None,action="HOLD",approach=False)
    dm=DMTransport([
        dm_action(update("alho","Alho switches to her shortbow and shoots Goblin 1 or Goblin 6.",
                         weapon="shortbow",weapon_quote="shortbow",round_action_quote="shoots Goblin 1 or Goblin 6")),
        dm_action(update("alho",second,ordinary=True,target=t1)),
        dm_action(update("alho","Alho attacks Goblin 1.",weapon="flail",weapon_quote="flail",
                         ordinary=True,target=t1)),
    ])
    app,svc,f,t,dice,mods=reviewed([
        proposal(hold,status="CLARIFY",focus="alho",message="Which goblin?"),
        proposal(status="CLARIFY",focus="alho",message="Which weapon?"),
        proposal(row("alho",t1,weapon="shortbow",action="ATTACK_MISSILE",approach=False),hold),
    ],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        r=declare(client,v,first,ident="switch")
        assert a.round_weapon_choices=={"alho":"shortbow"} and e._wielded_refs["alho"]=="flail"
        dice.values=[6,3]
        r=declare(client,r["combat"],second,ident="target")
        assert r["combat"]["current_round"]==2,r
        assert e._wielded_refs["alho"]=="shortbow" and not a.round_weapon_choices
        dice.values=[6,3]
        r=declare(client,r["combat"],third,ident="ordinary")
        assert r["combat"]["current_round"]==3,r
        assert e._wielded_refs["alho"]=="shortbow"
        assert e.ammunition_snapshot()[("alho","shortbow")]==2


def test_repeated_question_is_bounded_and_reply_retained_without_initiative():
    t4="b1-s25-goblin-04"
    q="Which target does Alho choose?"
    partial=proposal(row("sho-rembo",t4),status="CLARIFY",focus="alho",message=q)
    dm=DMTransport([dm_action(),dm_action()])
    app,svc,f,t,dice,mods=reviewed([partial]*4,dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        r=declare(client,v,"Alho attacks one of the goblins. Sho attacks Goblin 4.",ident="first")
        before=e.snapshot(),e.journal(),dice.cursor
        saved=a.round_draft
        r=declare(client,r["combat"],"The first one.",ident="reply")
        assert "answers are retained" in r["message"]
        assert a.round_draft==saved and a.round_inputs[-1]=="The first one."
        assert (e.snapshot(),e.journal(),dice.cursor)==before
        assert len(t.calls)==4


@pytest.mark.parametrize("quote",["flail","Alho attacks Goblin 1.",None])
def test_live_first_declaration_redundant_default_weapon_is_not_a_switch(quote):
    # BON's live smoke failed before CB01 with UNGROUNDED_WEAPON_CHOICE.
    # These are alternative model output shapes which reproduce that code
    # on the previous candidate; the actual raw DM response was not captured.
    t1,t4="b1-s25-goblin-01","b1-s25-goblin-04"
    dm=DMTransport([dm_action(
        update("alho","Alho attacks Goblin 1.",weapon="flail",weapon_quote=quote,
               ordinary=True,target=t1),
        update("sho-rembo","Sho goes for Goblin 4.",weapon="handaxe",weapon_quote="handaxe",
               ordinary=True,target=t4))])
    app,svc,f,t,dice,mods=reviewed([proposal()],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        dice.values=[6,3]
        r=declare(client,v,"Alho attacks Goblin 1. Sho goes for Goblin 4.")
        assert r["combat"]["current_round"]==2,r
        assert [(o.actor_id,o.weapon_ref,o.target_id) for o in a.round_history[0][1]]==[
            ("alho","flail",t1),("sho-rembo","handaxe",t4)]
        assert e._wielded_refs["alho"]=="flail" and e.ammunition_snapshot()[("alho","shortbow")]==4
        assert len(t.calls)==1 and len(dm.calls)==1
        assert len(events(e,"SIDE_INITIATIVE"))==1


def test_weapon_evidence_not_from_model_or_historical_text():
    t1,t4="b1-s25-goblin-01","b1-s25-goblin-04"
    dm=DMTransport([dm_action(
        update("alho","Alho attacks Goblin 1.",weapon="shortbow",weapon_quote="shortbow",
               ordinary=True,target=t1),
        update("sho-rembo","Sho attacks Goblin 4.",ordinary=True,target=t4))])
    app,svc,f,t,dice,mods=reviewed([proposal(row("alho",t1),row("sho-rembo",t4))],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        dice.values=[6,3]
        r=declare(client,v,"Alho attacks Goblin 1. Sho attacks Goblin 4.")
        assert r["combat"]["current_round"]==2,r
        assert t.calls[0]["unverified_weapon_claim_actor_ids"]==["alho"]
        assert "alho" not in [row["actor_id"] for row in t.calls[0]["resolved_ordinary_attacks"]]
        assert t.calls[0]["actors"][0]["authorized_weapon_ref"]=="flail"
        assert a.round_history[0][1][0].weapon_ref=="flail"
        assert e.ammunition_snapshot()[("alho","shortbow")]==4


def test_bad_weapon_claim_does_not_grant_switch_even_if_cb01_agrees():
    t1,t4="b1-s25-goblin-01","b1-s25-goblin-04"
    dm=DMTransport([dm_action(
        update("alho","Alho attacks Goblin 1.",weapon="shortbow",weapon_quote="shortbow",
               ordinary=True,target=t1),
        update("sho-rembo","Sho attacks Goblin 4.",ordinary=True,target=t4))])
    wrong=proposal(row("alho",t1,weapon="shortbow",action="ATTACK_MISSILE",approach=False))
    app,svc,f,t,dice,mods=reviewed([wrong,wrong,wrong],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        before=e.snapshot(),e.journal(),dice.cursor
        r=declare(client,v,"Alho attacks Goblin 1. Sho attacks Goblin 4.")
        assert r["combat"]["current_round"]==1
        assert "UNAUTHORISED_WEAPON_PROPOSAL" in r["message"]
        assert (e.snapshot(),e.journal(),dice.cursor)==before
        assert e._wielded_refs["alho"]=="flail" and len(t.calls)==3


def test_conflicting_actual_weapon_choice_is_not_silently_defaulted():
    t1="b1-s25-goblin-01"
    dm=DMTransport([dm_action(update("alho","Alho attacks Goblin 1 with shortbow.",
                                     weapon="flail",weapon_quote="flail",ordinary=True,target=t1))])
    app,svc,f,t,dice,mods=reviewed([],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        before=e.snapshot(),e.journal(),dice.cursor
        r=declare(client,v,"Alho attacks Goblin 1 with shortbow.")
        assert "UNGROUNDED_WEAPON_CHOICE" in r["message"]
        assert (e.snapshot(),e.journal(),dice.cursor)==before and not t.calls


@pytest.mark.parametrize("ref,quote",[("shortbow","shortbow"),("crossbow","crossbow"),(None,"crossbow")])
def test_unverified_alternate_claim_does_not_override_explicit_unsupported_instruction(ref,quote):
    t1="b1-s25-goblin-01"
    text="Alho attacks Goblin 1 with a crossbow. Sho holds."
    dm=DMTransport([dm_action(update("alho","Alho attacks Goblin 1 with a crossbow.",
                                    weapon=ref,weapon_quote=quote,ordinary=True,target=t1))])
    # CB01 is the independent interpreter of the actual original command.
    app,svc,f,t,dice,mods=reviewed([proposal(status="UNSUPPORTED",message="Alho does not have a crossbow.")],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        before=e.snapshot(),e.journal(),dice.cursor
        r=declare(client,v,text)
        assert "crossbow" in r["message"]
        assert (e.snapshot(),e.journal(),dice.cursor)==before and len(t.calls)==1


def test_correction_cannot_overwrite_unaffected_draft_actor():
    t1,t3,t4="b1-s25-goblin-01","b1-s25-goblin-03","b1-s25-goblin-04"
    first="Alho attacks Goblin 1 or Goblin 3. Sho attacks Goblin 4."
    answer="Goblin 1."
    dm=DMTransport([
        dm_action(update("sho-rembo","Sho attacks Goblin 4.",ordinary=True,target=t4)),
        dm_action(update("alho",answer,ordinary=True,target=t1)),
    ])
    app,svc,f,t,dice,mods=reviewed([
        proposal(status="CLARIFY",focus="alho",message="Which target?"),
        proposal(row("alho",t1),row("sho-rembo",t3,weapon="handaxe")),
    ],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        r=declare(client,v,first,ident="first")
        before=e.snapshot(),e.journal(),dice.cursor
        saved=a.round_draft
        r=declare(client,r["combat"],answer,ident="answer")
        assert r["combat"]["current_round"]==2,r
        assert a.round_history[0][1][1]==saved[0] and saved[0].target_id==t4
        assert len(events(e,"SIDE_INITIATIVE"))==1


@pytest.mark.parametrize("bad_kind",["singleton","ordinary_with_alternatives","duplicate"])
def test_live_repeat_target_alternatives_repair_requires_typed_continuation(bad_kind):
    # Exact BON two utterances; the original raw response was not available.
    # Exercise each distinct malformed alternative shape without accepting it.
    t1,t4="b1-s25-goblin-01","b1-s25-goblin-04"
    initial="Alho attacks Goblin 1. Sho goes for Goblin 4."
    repeat="Keep attacking the same opponents."
    bad=update("alho",repeat,ordinary=bad_kind=="ordinary_with_alternatives",
               target=t1 if bad_kind=="ordinary_with_alternatives" else None,
               alternatives={"singleton":(t1,),"ordinary_with_alternatives":(t1,t4),"duplicate":(t1,t1)}[bad_kind])
    dm=DMTransport([dm_action(update("alho","Alho attacks Goblin 1.",ordinary=True,target=t1),
                              update("sho-rembo","Sho goes for Goblin 4.",ordinary=True,target=t4)),
                    dm_action(bad),dm_action(continuation("alho",repeat),continuation("sho-rembo",repeat))])
    # A valid but incorrect CB-01 row cannot rewrite a verified continuation.
    wrong=proposal(row("alho",t4,weapon="shortbow",action="ATTACK_MISSILE",approach=False),
                   row("sho-rembo",None,action="HOLD",approach=False))
    app,svc,f,t,dice,mods=reviewed([proposal(),wrong],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        dice.values=[6,3]
        r=declare(client,v,initial,ident="initial")
        assert r["combat"]["current_round"]==2,r
        before=a.round_history[-1][1]
        dice.values=[6,3]
        r=declare(client,r["combat"],repeat,ident="repeat")
        assert r["combat"]["current_round"]==3,r
        after=a.round_history[-1][1]
        assert len(dm.calls)==3 and len(t.calls)==2
        assert json.loads(dm.calls[-1]["input"])["request"]["repair_reason"]=="INVALID_TARGET_ALTERNATIVES"
        for x,y in zip(before,after):
            assert (y.actor_id,y.action,y.weapon_ref,y.target_id,y.target_only,y.approach)==(
                x.actor_id,x.action,x.weapon_ref,x.target_id,x.target_only,x.approach)
            assert y.provenance=="INHERITED" and y.inherit_round==1
        assert len(t.calls[-1]["resolved_continuations"])==2
        assert e._wielded_refs["alho"]=="flail" and e.ammunition_snapshot()[("alho","shortbow")]==4
        assert len(events(e,"SIDE_INITIATIVE"))==2


def test_continuation_schema_has_disjoint_shapes_and_invalid_refs_fail_closed():
    from aidm.dm.combat_queries import ROUND_SCHEMA, validate_decision, DecisionError, ContinuationUpdate
    variants=ROUND_SCHEMA["properties"]["intent_updates"]["items"]["anyOf"]
    assert set(variants[0]["required"])=={"actor_id","quote","inherit_round"}
    assert variants[-1]["properties"]["target_alternatives"]["minItems"]==2
    assert all(v["properties"]["target_alternatives"]["maxItems"]==0 for v in variants[1:3])
    with pytest.raises(DecisionError,match="INVALID_INTENT_UPDATE"):
        validate_decision(json.dumps(dm_action({**continuation("alho","As before."),
                                                "target_alternatives":["a","b"]})),{})
    with pytest.raises(DecisionError,match="INVALID_CONTINUATION"):
        validate_decision(json.dumps(dm_action(continuation("alho","As before.",True))),{})
    decision=validate_decision(json.dumps(dm_action(continuation("alho","As before.",4))),{})
    assert decision.intent_updates==(ContinuationUpdate("alho","As before.",4),)
    dm=DMTransport([dm_action(continuation("alho","As before.",4))])
    app,svc,f,t,dice,mods=reviewed([],dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        before=e.snapshot(),e.journal(),dice.cursor
        r=declare(client,v,"As before.",ident="no-history")
        assert "INHERITANCE_NOT_EXACT" in r["message"]
        assert (e.snapshot(),e.journal(),dice.cursor)==before and not t.calls


def test_live_weapon_query_with_incidental_stat_citation_preserves_answer_and_state():
    # Actual final packet from PEQUOD 19 Dec 7112b308, after all three
    # weapon declarations passed. Add the new explicit empty render
    # selection to the recorded response; the cited AC is only advisory.
    t1="b1-s25-goblin-01"
    sho_hold=row("sho-rembo",None,action="HOLD",approach=False)
    statement="What weapon is Alho holding?"
    answer="Alho is currently holding a Flail as her selected weapon."
    read={"route":"INFORMATION","answer":answer,
          "evidence":["actor:alho","stat:alho:ac"],
          "statistic_refs":[],"intent_updates":[]}
    dm=DMTransport([
        dm_action(update("alho","Alho switches to her shortbow and shoots Goblin 1",
                         weapon="shortbow",weapon_quote="shortbow",ordinary=True,target=t1),
                  update("sho-rembo","Sho holds")),
        dm_action(update("alho","Alho attacks the first goblin again",ordinary=True,target=t1),
                  update("sho-rembo","Sho stays put")),
        dm_action(update("alho","changes back to her flail and attacks Goblin 1",
                         weapon="flail",weapon_quote="her flail",ordinary=True,target=t1),
                  update("sho-rembo","Sho holds")),
        read,
        {"route":"INFORMATION","answer":"Alho has AC 99.",
         "evidence":["actor:alho"],"statistic_refs":["stat:alho:ac"],"intent_updates":[]},
    ])
    plans=[
        proposal(row("alho",t1,weapon="shortbow",action="ATTACK_MISSILE",approach=False),sho_hold),
        proposal(row("alho",t1,weapon="shortbow",action="ATTACK_MISSILE",approach=False,prior=1),sho_hold),
        proposal(row("alho",t1,weapon="flail"),sho_hold),
    ]
    app,svc,f,t,dice,mods=reviewed(plans,dm)
    with TestClient(app) as client:
        v=start(client,f); a=svc._sessions["s1"]; e=a.engine
        cases=[
            ("Alho switches to her shortbow and shoots Goblin 1; Sho holds.","shortbow"),
            ("Alho attacks the first goblin again; Sho stays put.","shortbow"),
            ("Alho changes back to her flail and attacks Goblin 1; Sho holds.","flail"),
        ]
        for idx,(text,weapon) in enumerate(cases):
            dice.values=[6,3]
            result=declare(client,v,text,ident=f"live-weapon-{idx}")
            v=result["combat"]
            assert v["current_round"]==idx+2,result
            assert e._wielded_refs["alho"]==weapon
        before=e.snapshot(),e.journal(),dice.cursor
        submitted=declare(client,v,statement,ident="live-weapon-query")
        assert answer in submitted["message"],submitted
        assert submitted["combat"]["current_round"]==4
        facts=json.loads(dm.calls[3]["input"])["facts"]
        assert facts["actor:alho"]["selected_weapon"]=="Flail" and "stat:alho:ac" in facts
        assert (e.snapshot(),e.journal(),dice.cursor)==before and len(t.calls)==3
        stats=declare(client,submitted["combat"],"What is Alho's AC?",ident="live-stat-query")
        assert f"AC = {facts['stat:alho:ac']['value']}" in stats["message"]
        assert "AC 99" not in stats["message"]
        assert (e.snapshot(),e.journal(),dice.cursor)==before and len(t.calls)==3


def test_explicit_statistic_refs_are_not_advisory_citations_or_private_data():
    from aidm.dm.combat_queries import SCHEMA, ROUND_SCHEMA, validate_decision, DecisionError
    for schema in (SCHEMA,ROUND_SCHEMA):
        assert "statistic_refs" in schema["required"]
    facts={"actor:pc":{"selected_weapon":"Sword"},
           "stat:pc:ac":{"type":"armor_class","name":"Hero","basis":"final","value":5}}
    ordinary={"route":"INFORMATION","answer":"The Hero is holding a sword.",
              "evidence":["stat:pc:ac"],"statistic_refs":[]}
    assert validate_decision(json.dumps(ordinary),facts).answer==ordinary["answer"]
    for selection in (["stat:unknown:ac"],["actor:pc"],["stat:pc:ac","stat:pc:ac"],None):
        with pytest.raises(DecisionError,match="INVALID_STATISTIC_SELECTION"):
            validate_decision(json.dumps({**ordinary,"statistic_refs":selection}),facts)
    stat=validate_decision(json.dumps({**ordinary,"evidence":[],"answer":"AC 99",
                                      "statistic_refs":["stat:pc:ac"]}),facts)
    assert "AC = 5" in stat.answer and "99" not in stat.answer

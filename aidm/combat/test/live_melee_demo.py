"""Owner-run five-case genuine Responses API + real read-only PEQUOD catalogue proof.

No fake provider, no mock monster text, no automatic CI or database writes.
"""
from __future__ import annotations
import argparse
from dataclasses import replace, asdict
from datetime import datetime, timezone
from pathlib import Path
import hashlib
import json
import subprocess

from aidm.catalogue import MonsterCatalogue, SqlServerReader
from aidm.combat.catalogue_modifier_handoff import CatalogueMeleeHandoff, monster_source_id
from aidm.combat.dice import DiceRoller, FixedRollSource
from aidm.combat.engine import CombatEngine, CombatCommand, SurpriseResult, SurpriseKind, canonical_dice_kit
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.live_policy import OpenAIResponsesPolicy, _post_json
from aidm.combat.modifiers import ModelModifierAgent
from aidm.combat.modifier_agent import CombatAgentModifierResolver
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE
from aidm.combat.state import MonsterDefinitionSnapshot
from aidm.config import load_config


# Owner-specified acceptance oracle, deliberately confined to this harness.
CASES = (
    ("ordinary-underground","ordinary",False,(0,0)),
    ("ordinary-daylight","ordinary",True,(-1,0)),
    ("leader-underground","ordinary group leader",False,(0,1)),
    ("leader-daylight","ordinary group leader",True,(-1,1)),
    ("chieftain-daylight","tribal chieftain",True,(-1,2)),
)


def fixture_for(snap, role):
    if not snap.reference_complete:
        raise ValueError("Pinned monster row lacks baseline reference data")
    d=canonical_three_vs_three().encounter
    ref=monster_source_id(snap)
    party=d.party
    target=replace(party.side.members[0],armor_class_source=9)
    party=replace(party,side=replace(party.side,members=(target,*party.side.members[1:])))
    force=d.opposing_forces[0]
    roster=tuple(replace(a,source_ref=ref,display_name=snap.monster_name+" "+str(i+1),
        armor_class_source=snap.armor_class,monster_hd_ref=(
            "4" if i==0 and role=="tribal chieftain" else snap.hit_dice_text),
        save_profile_ref=snap.save_as,attack_profiles=(snap.attack_pattern,),
        movement_profile_ref=ref+":movement") for i,a in enumerate(force.side.members))
    # Chieftain HD4 is explicitly authored Encounter test context, not an LLM modifier.
    group=tuple(replace(g,monster_definition_ref=ref,morale_rating=snap.morale) for g in force.groups)
    force=replace(force,side=replace(force.side,members=roster),groups=group)
    definition=MonsterDefinitionSnapshot(ref,snap.armor_class,snap.hit_dice_text,
        snap.attack_pattern,snap.damage_pattern,"Pinned catalogue snapshot",snap.save_as,
        snap.morale,provenance=ref)
    return replace(d,party=party,opposing_forces=(force,),monster_definitions=(definition,))


def run_case(snap, case, config, path):
    name,role,daylight,expected=case
    evidence={"scenario":name,"expected":{"hit":expected[0],"damage":expected[1]},
              "provider_requests":[]}
    def record():
        path.write_text(json.dumps(evidence,indent=2,ensure_ascii=False,default=str),encoding="utf-8")
    def transport(body,key,timeout):
        # The request body includes prompt, exact input and strict schema, not the key.
        attempt={"request":json.loads(body)}
        evidence["provider_requests"].append(attempt)
        record()
        try:
            reply=_post_json(body,key,timeout)
            attempt["response"]=reply
            return reply
        except Exception as exc:
            # Never serialize exception body or credential.
            attempt["transport_error"]=type(exc).__name__
            raise
        finally:
            record()
    policy=OpenAIResponsesPolicy(api_key=config.get_secret("OPENAI_API_KEY"),
        model=config.llm_model,transport=transport)
    agent=ModelModifierAgent.from_live_policy(policy,max_attempts=config.modifier_max_attempts)
    d=fixture_for(snap,role)
    p=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
    dice=FixedRollSource((1,6,18,3))
    e=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,
        "ENCOUNTER_AGENT","catalogue-live-test",p.profile_id),roller=DiceRoller(dice),
        dice=canonical_dice_kit(d),profile=p,session_id="live-melee-"+name,modifier_required=True)
    pending=e.next_decision()
    assert pending is not None and pending.actor_id=="orc-01"
    command=CombatCommand("live-"+name,e.session_id,pending.actor_id,pending.version,
                          pending.token,"ATTACK_MELEE","alho")
    handoff=CatalogueMeleeHandoff(snapshots={"orc-01":snap},
        roles={"orc-01":role,"alho":"player character"},
        scene_provider=lambda _:("Outdoors in direct full daylight." if daylight
                                 else "Underground, no daylight; lit by torches."),
        facts_provider=lambda _: (("FULL_DAYLIGHT",daylight),))
    resolver=CombatAgentModifierResolver(agent,context_factory=handoff)
    before=e.snapshot()
    try:
        decision=resolver.for_attack(command,e)
        assert e.snapshot()==before and dice.cursor==2
        evidence["parsed_modifier"]={"hit":decision.total("MELEE_TO_HIT"),
             "damage":decision.total("MELEE_DAMAGE"),"effects":[asdict(v) for v in decision.effects]}
        result=e.submit(replace(command,modifier_decision=decision))
        details=next(x.details for x in e.journal() if x.kind=="MELEE_RESOLVED")
        evidence["committed"]=details
        actual=(details["modifier_interpretation"]["special_hit"],
                details["modifier_interpretation"]["special_damage"])
        arithmetic=(details["modified_hit"]==18+details["hit_modifier"]["amount"]+expected[0]
             and result["hit"] and result["damage"]==3+details["damage_modifier"]["amount"]+expected[1])
        evidence["status"]="PASS" if actual==expected and arithmetic else "FAIL"
    except Exception as exc:
        evidence["status"]="BLOCKED"
        evidence["error_category"]=type(exc).__name__
    finally:
        evidence["warnings"]=[asdict(x) for x in e.journal() if x.kind=="MODIFIER_LLM_ATTEMPT_WARNING"]
        evidence["pause"]=[asdict(x) for x in e.journal() if x.kind=="MODIFIER_LLM_RETRIES_EXHAUSTED"]
        evidence["provider_request_count"]=len(evidence["provider_requests"])
        evidence["dice_cursor"]=dice.cursor
        evidence["before"]=before
        evidence["after"]=e.snapshot()
        evidence["first_pass"]=evidence["status"]=="PASS" and len(evidence["provider_requests"])==1 and not evidence["warnings"]
        record()
    print(f"{name}: {evidence['status']} | requests={len(evidence['provider_requests'])} warnings={len(evidence['warnings'])}")
    return evidence["first_pass"]


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--record-date")
    parser.add_argument("--source-checked",action="store_true")
    parser.add_argument("--server",default="PEQUOD")
    parser.add_argument("--driver",default="ODBC Driver 18 for SQL Server")
    args=parser.parse_args()
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    if subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],text=True).strip():
        raise SystemExit("Tracked source checkout must be clean")
    config=load_config(required_secrets=("OPENAI_API_KEY",))
    if not config.live_llm or not config.llm_model or not config.get_secret("OPENAI_API_KEY"):
        raise SystemExit("Configure AIDM_LIVE_LLM=1, AIDM_LLM_MODEL and secure API credential")
    import pyodbc
    # Integrated Windows authentication; run under existing least-privilege reader.
    connection_string=(f"DRIVER={{{args.driver}}};SERVER={args.server};DATABASE=DnD;"
                       "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;")
    catalogue=MonsterCatalogue(SqlServerReader(lambda:pyodbc.connect(connection_string,timeout=5)))
    first=catalogue.resolve("MentzerBECMI","ORC",record_date=args.record_date,
                           source_checked_test_only=args.source_checked)
    snap=catalogue.resolve(*first.identity[:2],record_date=first.record_date,
                           source_checked_test_only=args.source_checked)
    if snap!=first or not snap.special_attacks_features.strip():
        raise SystemExit("Pinned monster record changed or contains no SpecialAttacksFeatures")
    root=Path("reports")/"modifier-live"/(datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")+"-"+sha[:12])
    root.mkdir(parents=True,exist_ok=False)
    manifest={"source_sha":sha,"model":config.llm_model,"max_attempts":config.modifier_max_attempts,
        "monster_identity":snap.identity,"source_status":snap.source_status,"schema_version":snap.schema_version,
        "source_reference":snap.source_reference,
        "special_attacks_sha256":hashlib.sha256(snap.special_attacks_features.encode()).hexdigest(),
        "special_attacks_features":snap.special_attacks_features,"case_files":[]}
    path=root/"manifest.json"
    path.write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding="utf-8")
    passed=[]
    for case in CASES:
        dest=root/(case[0]+".json")
        manifest["case_files"].append(dest.name)
        try:
            passed.append(run_case(snap,case,config,dest))
        except Exception as exc:
            # Never overwrite any evidence already captured by the transport.
            if not dest.exists():
                dest.write_text(json.dumps({"scenario":case[0],"status":"BLOCKED",
                    "error_category":type(exc).__name__},indent=2),encoding="utf-8")
            print(case[0]+": BLOCKED (fixture/setup)")
            passed.append(False)
        manifest["first_pass_count"]=sum(passed)
        path.write_text(json.dumps(manifest,indent=2,ensure_ascii=False),encoding="utf-8")
    print(f"FIRST-PASS GATE: {sum(passed)}/5. Evidence: {root}")
    return 0 if all(passed) else 1


if __name__=="__main__":
    raise SystemExit(main())

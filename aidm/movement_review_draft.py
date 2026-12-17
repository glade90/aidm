"""Draft a private additional movement review; NEVER grant approval.

Reuses the existing private B1 review and printed test roster. The explicit
positions/HP/mock coins below are proposals for the separate open-room UAT,
not actual dungeon locations, inventory or approved live state. No SQL, live
launch, mutation of the original review or automatic activation.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path

from aidm.b1_fixtures import read_candidates
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.catalogue import NotPlayable

def draft_movement_review(config, *, source_id="S25", missile=False):
    if not isinstance(config,dict) or "movement_review" in config:
        raise NotPlayable("Unmodified private B1 review required")
    candidate=next((c for c in read_candidates() if c.source_id==source_id),None)
    if candidate is None or source_id not in config.get("reviews",{}):
        raise NotPlayable("Existing reviewed source required")
    base=canonical_three_vs_three().encounter
    party=base.party.members
    originals=config["party"]["actors"]
    if set(originals)!={a.encounter_actor_id for a in party}:
        raise NotPlayable("Complete original private party review required")
    proposal=deepcopy(config)
    scene=config["reviews"][source_id]
    actors={}
    positions={}
    for i,actor in enumerate(party):
        ident=actor.encounter_actor_id
        old=originals[ident]
        # Values proposed for this test only; independently checked against
        # exact active Character/CharacterLevel rows at protected admission.
        actors[ident]={"character_record_date":"2026-10-18",
            "level_record_date":"2026-10-18","appearance_record_date":"2026-12-13",
            "hp_current":actor.hp_current,"mock_encumbrance_cn":(400,800,1200)[i],
            "mock_encumbrance_ref":None,"equipment":deepcopy(old["equipment"]),
            "overrides":[{"ability":o.field_name,"value":o.scenario_value,
                          "approval_ref":o.directive_ref} for o in actor.scenario_overrides],
            "guidance":old["guidance"]}
        if actor.commanding_pc_ref is not None:
            actors[ident].update(standing_orders=actor.standing_orders,
                                commanding_pc_ref=actor.commanding_pc_ref)
        positions[ident]={"xyz":[0,i*10,0],"orientation_degrees":0}
    for i,row in enumerate(candidate.roster()):
        positions[row["actor_id"]]={"xyz":[25,i*10,0],"orientation_degrees":0}
    missiles=None
    if missile:
        # Explicit proposed fixture loadout; cannot be admitted without an
        # ordinary-shot review. Existing ordinary shield compatibility and
        # exact persisted equipment rules still gate this proposal.
        ident=party[0].encounter_actor_id
        equipment=actors[ident]["equipment"]
        if not any(i["item_ref"]=="shortbow" for i in equipment):
            equipment.append({"item_ref":"shortbow","label":"Shortbow"})
        missiles={"ordinary_character_shot_review_ref":None,
                  "ammunition":[{"actor_id":ident,"weapon_ref":"shortbow","count":4}]}
    proposal["movement_review"]={"source_id":source_id,"scene_review_ref":None,
        "party_review_ref":None,
        "scene":"Proposed separate open planar UAT room, no objects; confirm source-specific environmental facts and ordinary attacks.",
        "facts":deepcopy(scene["facts"]),"actors":actors,"positions":positions,
        "lower":[-5,-5,-1],"upper":[45,max(20,(candidate.count_max-1)*10)+5,10],
        "missile":missiles}
    return proposal

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--source-id",default="S25")
    p.add_argument("--missile",action="store_true")
    a=p.parse_args(argv)
    try:
        if a.review.resolve()==a.output.resolve():
            raise NotPlayable("Original private review cannot be overwritten")
        draft=draft_movement_review(json.loads(a.review.read_text(encoding="utf-8")),
                                    source_id=a.source_id,missile=a.missile)
        with a.output.open("x",encoding="utf-8") as out:
            json.dump(draft,out,indent=2,ensure_ascii=False)
            out.write("\n")
        print("DRAFT ONLY — review receipts, exact dates, HP, equipment and scene must be confirmed before admission")
        return 0
    except (ValueError,KeyError,TypeError,OSError):
        print("BLOCKED — invalid source review or output already exists; no overwrite")
        return 1

if __name__=="__main__":
    raise SystemExit(main())

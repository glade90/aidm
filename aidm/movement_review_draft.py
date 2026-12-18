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

# Authored test-scene proposals only, indexed by encounter identity rather
# than species. Entries are (name, party xy, opposing xy, upper bounds).
# Order is canonical party roster / exact printed source roster respectively.
# No coordinates or formation policy are embedded in the combat runtime.
_FORMATIONS = {
    "S12": ("staggered wedge", ((5,0),(0,14),(4,28)),
            ((27,0),(30,14),(40,7),(40,25)), (50,38,10)),
    "S15": ("two staggered ranks", ((5,0),(-2,14),(8,28)),
            ((30,0),(26,14),(37,0),(39,14),(32,28)), (50,38,10)),
    "S16": ("spread cluster with reserves", ((0,0),(4,14),(-2,28)),
            ((25,0),(31,14),(25,28),(39,0),(43,14),(39,28),(34,40),(48,40)),
            (58,50,10)),
    "S20": ("split flank approach", ((5,0),(2,14),(10,28)),
            ((23,0),(30,14),(14,39),(33,32)), (45,49,10)),
    "S25": ("broad crescent and rear support", ((4,0),(-2,14),(4,28)),
            ((29,0),(27,14),(29,28),(40,7),(44,20),(40,35)), (54,45,10)),
}


def draft_all_movement_reviews(config):
    """Copy the approved reference party; propose five distinct test scenes.

    Never change the existing reference or stationary receipts. The new
    scene/party receipts are intentionally absent until BON reviews them.
    """
    if (not isinstance(config,dict) or "movement_reviews" in config
            or not isinstance(config.get("movement_review"),dict)):
        raise NotPlayable("Existing single movement review required")
    reference=config["movement_review"]
    if reference.get("profile_revision")!="v1.3":
        raise NotPlayable("Current v1.3 reference review required")
    proposal=deepcopy(config)
    reviews={}
    party_ids=tuple(a.encounter_actor_id for a in canonical_three_vs_three().encounter.party.members)
    if set(reference["actors"])!=set(party_ids):
        raise NotPlayable("Complete reference party required")
    for candidate in read_candidates():
        ident=candidate.source_id
        if ident not in config["reviews"]:
            raise NotPlayable("Complete original B1 reviews required")
        formation, party_xy, enemy_xy, upper = _FORMATIONS[ident]
        if len(party_xy)!=len(party_ids) or len(enemy_xy)!=candidate.count_max:
            raise NotPlayable("Formation must cover the exact source roster")
        review=deepcopy(reference)
        review.update(source_id=ident,scene_review_ref=None,party_review_ref=None,
            scene=f"Proposed {ident} separate open planar test arena, {formation}; confirm environmental facts and equipment.",
            facts=deepcopy(config["reviews"][ident]["facts"]),
            lower=[-10,-10,-1],upper=list(upper))
        positions={actor_id:{"xyz":[x,y,0],"orientation_degrees":0}
                   for actor_id,(x,y) in zip(party_ids,party_xy,strict=True)}
        for row,(x,y) in zip(candidate.roster(),enemy_xy,strict=True):
            positions[row["actor_id"]]={"xyz":[x,y,0],"orientation_degrees":180}
        review["positions"]=positions
        reviews[ident]=review
    proposal["movement_reviews"]=reviews
    return proposal


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",required=True,type=Path)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--source-id",default="S25")
    p.add_argument("--missile",action="store_true")
    p.add_argument("--all-five",action="store_true",help="Propose all five from current v1.3 reference")
    a=p.parse_args(argv)
    try:
        if a.review.resolve()==a.output.resolve():
            raise NotPlayable("Original private review cannot be overwritten")
        config=json.loads(a.review.read_text(encoding="utf-8"))
        if a.all_five:
            if a.missile or a.source_id!="S25":
                raise NotPlayable("All-five proposal preserves existing reference loadout")
            draft=draft_all_movement_reviews(config)
        else:
            draft=draft_movement_review(config,source_id=a.source_id,missile=a.missile)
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

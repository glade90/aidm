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
from aidm.spatial_config import PROFILE, classify, spatial_issues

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


def draft_all_movement_reviews(config, *, only=None):
    """Copy the approved reference party; propose five distinct test scenes.

    `only` limits the proposal to the named sources (DES-018.7.4 migration).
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
        if only is not None and ident not in only:
            continue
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


# DES-001.3.2 proposal for the party of four, planar and object-free like the others. Chosen so that one start position
# offers, for BON to confirm on the live graph: Sho-Rembo (a halfling) directly between Alho and Goblin 2, Evro (taller)
# directly between Ralt and Goblin 3, a clear long-range throw from Ralt to Goblin 2, and Goblin 1 beyond dagger range.
_RALT_PARTY = {"alho":(2,14),"evro":(13,25),"sho-rembo":(12,14),"ralt":(4,25)}
_RALT_FOES = ((25,3),(28,14),(26,25),(38,8),(40,20),(38,32))
RALT_DAGGERS = 4      # CharacterExpedition_Ralt_B1_12: "four daggers, including his distinctive ornate ... dagger"


def draft_ralt_review(config):
    """Propose S25 with Ralt as a fourth character; NEVER grant approval or copy his dimensions.

    The three existing characters are copied from the approved reference review. Every receipt is null, and
    appearance_record_date is null: the reviewer enters the RecordDate of the active row that holds his dimensions.
    """
    if (not isinstance(config,dict) or "movement_review_ralt" in config
            or not isinstance(config.get("movement_review"),dict)
            or config["movement_review"].get("profile_revision")!="v1.3"):
        raise NotPlayable("Current v1.3 reference review, and no existing Ralt review, required")
    candidate=next(c for c in read_candidates() if c.source_id=="S25")
    # The S25 battle's own approved loadout when there is one, else the reference it was copied from.
    reference=(config.get("movement_reviews") or {}).get("S25") or config["movement_review"]
    if set(reference["actors"])!=set(_RALT_PARTY)-{"ralt"} or "S25" not in config.get("reviews",{}):
        raise NotPlayable("Complete reference party and S25 review required")
    proposal=deepcopy(config)
    review=deepcopy(reference)
    review["actors"]["ralt"]={"character_record_date":"2026-10-18","level_record_date":"2026-10-18",
        "appearance_record_date":None,"hp_current":4,"mock_encumbrance_cn":400,"mock_encumbrance_ref":None,
        "equipment":[{"item_ref":"dagger","label":"Dagger"}],"overrides":[],"prepared_spells":["MAGIC_MISSILE"],
        "guidance":"Ordinary character attacks. Dagger proficiency is narrative only: no extra modifiers."}
    ammunition=[r for r in (reference.get("missile") or {}).get("ammunition",())]
    review.update(source_id="S25",scene_review_ref=None,party_review_ref=None,
        scene="Proposed S25 separate open planar test arena, party of four; confirm environmental facts and equipment.",
        facts=deepcopy(config["reviews"]["S25"]["facts"]),lower=[-10,-10,-1],upper=[54,45,10],
        positions={**{k:{"xyz":[x,y,0],"orientation_degrees":0} for k,(x,y) in _RALT_PARTY.items()},
                   **{row["actor_id"]:{"xyz":[x,y,0],"orientation_degrees":180}
                      for row,(x,y) in zip(candidate.roster(),_RALT_FOES,strict=True)}},
        missile={"ordinary_character_shot_review_ref":None,
                 "ammunition":[*deepcopy(ammunition),{"actor_id":"ralt","weapon_ref":"dagger","count":RALT_DAGGERS}]})
    proposal["movement_review_ralt"]=review
    return proposal


def migrate_spatial_config(config):
    """Propose the spatial data an existing private file still lacks; keep every entry it already has.

    Legacy stationary, reference-only and part-filled files are supported. The
    result is a new unapproved draft: every added receipt is null, so it stays
    blocked until BON or the owner reviews it. A complete file has nothing to
    migrate. Invalid existing entries are reported by --check, never repaired.
    """
    if not isinstance(config,dict) or not isinstance(config.get("movement_reviews",{}),dict):
        raise NotPlayable("Private review object required")
    proposal=deepcopy(config)
    if "movement_review" not in proposal:
        proposal=draft_movement_review({k:v for k,v in proposal.items() if k!="movement_reviews"})
        proposal["movement_review"]["profile_revision"]=PROFILE
    present=config.get("movement_reviews",{})
    missing=tuple(c.source_id for c in read_candidates() if c.source_id not in present)
    if missing:
        base={k:v for k,v in proposal.items() if k!="movement_reviews"}
        added=draft_all_movement_reviews(base,only=missing)["movement_reviews"]
        proposal["movement_reviews"]={**deepcopy(present),**added}
    elif "movement_review" in config:
        raise NotPlayable("Nothing is missing; correct the reported entries in a reviewed copy")
    else:
        proposal["movement_reviews"]=deepcopy(present)
    return proposal


def _check(config):
    state=classify(config)
    issues=spatial_issues(config)
    print("SPATIAL CONFIG",state)
    for issue in issues:
        print(*issue.lines(),sep="\n")
    print("RESULT",f"BLOCKED — {len(issues)} item(s) to resolve before any battle can be played" if issues else
          "COMPLETE — run aidm.b1_live check to confirm it against the approved database")
    return 1 if issues else 0


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--review",required=True,type=Path)
    p.add_argument("--output",type=Path)
    p.add_argument("--source-id",default="S25")
    p.add_argument("--missile",action="store_true")
    p.add_argument("--all-five",action="store_true",help="Propose all five from current v1.3 reference")
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--check",action="store_true",help="Read only: say what spatial data the file lacks")
    mode.add_argument("--migrate",action="store_true",help="Draft everything a legacy file lacks into a new file")
    mode.add_argument("--ralt",action="store_true",help="Propose S25 with Ralt as a fourth character")
    a=p.parse_args(argv)
    if not a.check and a.output is None:
        p.error("--output is required unless --check is used")
    if (a.check or a.migrate or a.ralt) and (a.all_five or a.missile or a.source_id!="S25"):
        p.error("--check, --migrate and --ralt take no other drafting option")
    try:
        if a.check:
            return _check(json.loads(a.review.read_text(encoding="utf-8")))
        if a.review.resolve()==a.output.resolve():
            raise NotPlayable("Original private review cannot be overwritten")
        config=json.loads(a.review.read_text(encoding="utf-8"))
        if a.ralt:
            draft=draft_ralt_review(config)
        elif a.migrate:
            draft=migrate_spatial_config(config)
        elif a.all_five:
            if a.missile or a.source_id!="S25":
                raise NotPlayable("All-five proposal preserves existing reference loadout")
            draft=draft_all_movement_reviews(config)
        else:
            draft=draft_movement_review(config,source_id=a.source_id,missile=a.missile)
        with a.output.open("x",encoding="utf-8") as out:
            json.dump(draft,out,indent=2,ensure_ascii=False)
            out.write("\n")
        print("DRAFT ONLY — review receipts, exact dates, HP, equipment and scene must be confirmed before admission")
        if a.migrate:
            _check(draft)
        return 0
    except NotPlayable as exc:
        print("BLOCKED —",str(exc)+"; no file written")
        return 1
    except (ValueError,KeyError,TypeError,OSError):
        print("BLOCKED — invalid source review or output already exists; no overwrite")
        return 1

if __name__=="__main__":
    raise SystemExit(main())

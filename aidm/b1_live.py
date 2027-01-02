"""DES-001.7.12.1 — local read-only B1 preflight and reviewed browser launcher.

No automatic approval, SQL writes, player-supplied config, or species rules.
Run from a protected checkout under the dedicated integrated-auth reader.
The review file is private owner/BON configuration, not an application API.
"""
from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
import json
import os
import re
import subprocess

from aidm.b1_bootstrap import B1MeleeReview, B1Review, review_first_five
from aidm.b1_fixtures import read_candidates
from aidm.catalogue import CatalogueError, MonsterCatalogue, MonsterTestScenarios, NotPlayable, SqlServerReader, read_character_identity
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.hit_chart import version_date
from aidm.combat.modifiers import RuleBundle
from aidm.combat.rules_reference import FLAIL_RULE, PrototypeReferenceProvider, RuleProfile
from aidm.combat.state import ActorPlacement, EquipmentRef, MeleeEligibility
from aidm.hit_chart_repository import load_monster_hit_chart
from aidm.spatial_config import SpatialDataRequired

_REF = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z")


def _receipt(value):
    if not isinstance(value, str) or not _REF.fullmatch(value):
        raise NotPlayable("Missing explicit review receipt")
    return value


def _exact(obj, keys):
    if not isinstance(obj, dict) or set(obj) != set(keys.split()):
        raise NotPlayable("Incomplete or unexpected private review fields")


def _source_text(source):
    return {"attack_pattern":source.attack_pattern, "damage_pattern":source.damage_pattern,
            "save_as":source.save_as, "guidance":source.special_attacks_features}


def _profile_and_party(data, chart, rules_snapshot_factory=None, profile_id=None, *, reader):
    _exact(data, "review_ref house_rule_overlays actors")
    ref = _receipt(data["review_ref"])
    if not isinstance(data["house_rule_overlays"], list) or any(
            x != FLAIL_RULE for x in data["house_rule_overlays"]):
        raise NotPlayable("Unsupported reviewed overlay")
    profile = RuleProfile(house_rule_overlays=tuple(data["house_rule_overlays"]),
                          morale_enabled=True, fixture_loadout_confirmed=True,
                          **({'profile_id': profile_id} if profile_id is not None else {}))
    base = canonical_three_vs_three().encounter
    actors = data["actors"]
    if not isinstance(actors, dict) or set(actors) != {a.encounter_actor_id for a in base.party.members}:
        raise NotPlayable("Explicit party review required for every member")
    provider = PrototypeReferenceProvider(chart) if rules_snapshot_factory is None else None
    party, roles, bundles = [], [], []
    for original in base.party.members:
        ident = original.encounter_actor_id
        actor = actors[ident]
        _exact(actor, "equipment expected_ac weapon_damage_sides role guidance")
        if not isinstance(actor["equipment"], list) or not actor["equipment"]:
            raise NotPlayable("Explicit equipment required")
        items = []
        for entry in actor["equipment"]:
            _exact(entry, "item_ref label")
            items.append(EquipmentRef(_receipt(entry["item_ref"]), entry["label"], ref, "REVIEWED_TEST_LOADOUT"))
        # Source abilities and HP remain the established synthetic party.
        # Owner review covers these and the entire chosen equipment list.
        # The reviewed party template supplies the authored character name
        # (the catalogue's stable natural key). Only the active versioned
        # row supplies Sex; display names are never interpreted as gender.
        identity = read_character_identity(reader, original.display_name)
        updated = replace(original, equipped_items=tuple(items), armor_class_source=None,
                          attack_profiles=(items[0].item_ref,),
                          sex=identity.sex if identity is not None else None,
                          sex_source_ref=identity.source_ref if identity is not None else None)
        if rules_snapshot_factory is not None:
            provider = rules_snapshot_factory((updated,))
            if any(provider.equipment.definition(i.item_ref).category not in ("ARMOUR", "SHIELD") for i in items[1:]):
                raise NotPlayable("Unsupported party armour/equipment")
        elif any(i.item_ref not in ("plate","ordinary-shield","plus-one-shield") for i in items[1:]):
            raise NotPlayable("Unsupported party armour/equipment")
        ac, _ = provider.effective_ac(updated, profile)
        if (type(actor["expected_ac"]) is not int or ac != actor["expected_ac"]
                or type(actor["weapon_damage_sides"]) is not int
                or provider.weapon(items[0].item_ref,profile).sides != actor["weapon_damage_sides"]):
            raise NotPlayable("Party AC or weapon damage disagrees with supported rules")
        if not isinstance(actor["guidance"], str) or not actor["guidance"].strip():
            raise NotPlayable("Explicit reviewed party modifier guidance required")
        party.append(updated)
        roles.append((ident,actor["role"]))
        bundles.append(RuleBundle("party.review."+ident, ref, actor["guidance"], (ident,)))
    return replace(base.party,side=replace(base.party.side,members=tuple(party))), profile, tuple(roles), tuple(bundles)


def _review(candidate, entry, party, profile, roles, bundles, catalogue):
    _exact(entry, "revision record_date source_review_ref owner_scene_ref mechanics_ref melee_review_ref source_text scene facts weapons")
    if type(entry["revision"]) is not int or entry["revision"] < 1:
        raise NotPlayable("Explicit fixture revision required")
    refs = tuple(_receipt(entry[k]) for k in ("source_review_ref","owner_scene_ref","mechanics_ref","melee_review_ref"))
    date = version_date(entry["record_date"])
    source = catalogue.resolve("MentzerBECMI",candidate.species,record_date=date)
    if entry["source_text"] != _source_text(source):
        raise NotPlayable("Reviewed source text differs from exact approved version")
    if not isinstance(entry["facts"],dict) or any(type(v) is not bool for v in entry["facts"].values()):
        raise NotPlayable("Explicit scene facts required")
    weapons = entry["weapons"]
    roster = candidate.roster()
    if not isinstance(weapons,dict) or set(weapons) != {a["actor_id"] for a in roster}:
        raise NotPlayable("Explicit weapon for each source actor required")
    base = canonical_three_vs_three().encounter
    force = base.opposing_forces[0]
    group_id, side_id = "group-"+candidate.source_id, "opponents-"+candidate.source_id
    from aidm.combat.state import Combatant, Controller, Origin, MonsterGroup, CombatSide, OpposingForce
    ref = "Rules.Monster:"+":".join(source.identity)
    foes=[]
    for i,row in enumerate(roster,1):
        weapon=weapons[row["actor_id"]]
        _exact(weapon,"item_ref label")
        item=EquipmentRef(_receipt(weapon["item_ref"]),weapon["label"],refs[1],"REVIEWED_TEST_LOADOUT")
        # All stats originate in the pinned catalogue or source roster.
        foes.append(Combatant(row["actor_id"],f"{source.monster_name} {i}",side_id,
            Origin.CREATURE,ref,Controller.AGENT,row["hp_start"],row["hp_start"],
            group_id=group_id,armor_class_source=source.armor_class,
            monster_hd_ref=source.hit_dice_text,equipped_items=(item,),
            publicly_visible=True))
    foes=tuple(foes)
    group=MonsterGroup(group_id,tuple(a.encounter_actor_id for a in foes),ref,source.morale)
    force=OpposingForce("force-"+candidate.source_id,CombatSide(side_id,"OPPONENTS",foes,
                         default_controller=Controller.AGENT),(group,))
    pos=base.battleground.initial_placements[0].position
    area=replace(base.battleground,
        initial_placements=tuple(ActorPlacement(a.encounter_actor_id,pos) for a in (*party.members,*foes)),
        melee_relations=tuple(MeleeEligibility(a.encounter_actor_id,b.encounter_actor_id,True)
                              for a in party.members for b in foes))
    template=replace(base,encounter_id="review-"+candidate.source_id,party=party,
        opposing_forces=(force,),battleground=area,monster_definitions=(),
        rules_profile_ref=profile.profile_id,house_rule_overlay_refs=profile.house_rule_overlays)
    m=B1MeleeReview(refs[3],source.identity,source.attack_pattern,source.damage_pattern,source.save_as,
        source.special_attacks_features,entry["scene"],tuple(sorted(entry["facts"].items())),roles,bundles)
    # Receipt expressly covers this exact source AND approved ordinary test
    # scene, not arbitrary future use of the species or exceptional roles.
    return B1Review(candidate.source_id,entry["revision"],date,*refs[:3],template,profile,m.matches,melee=m)


def reviewed_reference_config(config):
    """Compose exact release-pinned mechanical versions without editing the owner review.

    This release selects the approved SQL reference versions introduced by
    DES-001.6.4. The existing private B1 review retains its original path and
    bytes, including original chart, scene, roster and approval receipts.
    No database lookup or prototype fallback is performed here.
    """
    if not isinstance(config, dict):
        raise NotPlayable("Explicit review configuration required")
    pinned = {
        "record_date": "2026-12-12",
        "class_level_record_date": "2026-10-18",
        "profile_code": "AIDM_BASIC_APPROVED",
        "profile_revision": "v1.0",
    }
    if "combat_reference" in config and config["combat_reference"] != pinned:
        raise NotPlayable("Reviewed mechanical reference version differs from release")
    return {**config, "combat_reference": pinned}


def prepare_reviewed_battles(reader, config):
    """Load chart, validate private reviews and return all five assessments.

    A bad/missing individual review blocks only its entry; an invalid common
    chart or party blocks all. SQL is consumed only here, not by the app.
    """
    if not isinstance(config, dict):
        raise NotPlayable("Explicit review configuration required")
    authority = "combat_reference" in config
    _exact(config, "chart_version party reviews" + (" combat_reference" if authority else "")
           + (" movement_review" if "movement_review" in config else "")
           + (" movement_reviews" if "movement_reviews" in config else "")
           + (" movement_review_ralt" if "movement_review_ralt" in config else ""))
    if any(k in config for k in ("movement_review","movement_reviews","movement_review_ralt")) and not authority:
        raise NotPlayable("Movement requires authoritative reference versions")
    chart=load_monster_hit_chart(reader,record_date=config["chart_version"])
    factory, profile_id = None, None
    if authority:
        from aidm.combat.pequod_rules import load_combat_rules_snapshot
        version = config["combat_reference"]
        _exact(version, "record_date class_level_record_date profile_code profile_revision")
        profile_id = "MentzerBECMI:" + _receipt(version["profile_code"]) + ":" + _receipt(version["profile_revision"])
        def factory(actors):
            return load_combat_rules_snapshot(reader,
                record_date=version["record_date"], class_level_record_date=version["class_level_record_date"],
                profile_code=version["profile_code"], profile_revision=version["profile_revision"],
                chart_record_date=config["chart_version"], actors=actors)
    party,profile,roles,bundles=_profile_and_party(config["party"],chart,factory,profile_id,reader=reader)
    candidates=read_candidates()
    supplied=config["reviews"]
    if not isinstance(supplied,dict) or set(supplied)-{c.source_id for c in candidates}:
        raise NotPlayable("Unexpected review source ID")
    catalogue=MonsterCatalogue(reader)
    reviews={}
    invalid=set()
    for candidate in candidates:
        if candidate.source_id not in supplied:
            continue
        try:
            reviews[candidate.source_id]=_review(candidate,supplied[candidate.source_id],
                party,profile,roles,bundles,catalogue)
        except (CatalogueError,ValueError,TypeError,KeyError):
            invalid.add(candidate.source_id)
    results=review_first_five(MonsterTestScenarios(reader),catalogue,reviews=reviews,hit_chart=chart,
                              rules_snapshot_factory=factory)
    return chart,tuple(replace(r,blockers=("PRIVATE_REVIEW_INVALID",*r.blockers),fixture=None)
                       if r.source_id in invalid else r for r in results)


def inspect_catalogue(reader, chart_version):
    """Private inspection only; no approval even if every source exists."""
    catalogue,scenarios=MonsterCatalogue(reader),MonsterTestScenarios(reader)
    try:
        chart=load_monster_hit_chart(reader,record_date=chart_version)
        chart_result={"version":chart.record_date,"approved_cells":len(chart.rolls)}
    except CatalogueError:
        chart_result={"version":chart_version,"approved_cells":0}
    result=[]
    for c in read_candidates():
        entry={"source_id":c.source_id,"scenario_code":c.scenario_code,"source_hp":list(c.source_hp),
               "species":c.species,"approved_version":None,"draft_version":None,"scenario":None}
        try:
            source=catalogue.resolve("MentzerBECMI",c.species)
            entry["approved_version"]=source.record_date
        except CatalogueError:
            try:
                source=catalogue.resolve("MentzerBECMI",c.species,source_checked_test_only=True)
                entry["draft_version"]=source.record_date
            except CatalogueError:
                source=None
        if source is not None:
            entry["source_text"]=_source_text(source)
            entry["source_stats"]={"ac":source.armor_class,"hd":source.hit_dice_text,"morale":source.morale,
                "movement_turn":str(source.movement_turn_feet),"movement_round":str(source.movement_round_feet)}
        try:
            s=scenarios.resolve(c.scenario_code,include_unready_test_only=True)
            entry["scenario"]={"revision":s.revision,"status":s.status,"ready":s.ready,
                "roster":json.loads(s.monster_roster_json),"scene":json.loads(s.scene_facts_json),
                "cases":[{"code":x.case_code,"phase":x.phase,"status":x.status} for x in s.cases]}
        except CatalogueError:
            pass
        result.append(entry)
    return {"chart":chart_result,"entries":result,"inspection_only":True}


def _local_reader(server, driver):
    from aidm.reader_probe import (_validate_inputs,_token_whoami,_connect_integrated,_check_permissions,
                                  _SQL_OBJECT_PERMS,_one,_zero,ProbeBlocked)
    machine=os.environ.get("COMPUTERNAME","")
    expected=machine+"\\AIDM_Reader"
    sha=subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip()
    _validate_inputs(expected,server,driver,machine,sha)
    account,_=_token_whoami()
    if account.casefold()!=expected.casefold():
        raise ProbeBlocked("WINDOWS_PROCESS_IDENTITY_MISMATCH")
    conn=_connect_integrated(server,driver)
    try:
        _check_permissions(conn,expected)
        cursor=conn.cursor()
        try:
            cursor.execute(_SQL_OBJECT_PERMS,*("Rules.MonsterHitRoll",)*6)
            p=cursor.fetchone()
            if p is None or len(p)!=6 or not _one(p[0]) or not all(_zero(x) for x in p[1:]):
                raise ProbeBlocked("HIT_CHART_PERMISSIONS_NOT_READONLY")
        finally:
            cursor.close()
    finally:
        conn.close()
    return SqlServerReader(lambda:_connect_integrated(server,driver)),sha


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("inspect","check","serve"))
    parser.add_argument("--review",type=Path)
    parser.add_argument("--report",type=Path)
    parser.add_argument("--chart-version",default="2026-11-29")
    parser.add_argument("--server",default="PEQUOD")
    parser.add_argument("--driver",default="ODBC Driver 18 for SQL Server")
    parser.add_argument("--port",type=int,default=8000)
    args=parser.parse_args(argv)
    try:
        reader,sha=_local_reader(args.server,args.driver)
        if args.mode=="inspect":
            report=inspect_catalogue(reader,args.chart_version)
            report["source_sha"]=sha
            if args.report is None:
                raise NotPlayable("Private report path required")
            args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
            for entry in report["entries"]:
                print(entry["source_id"],"approved",entry["approved_version"] or "-",
                      "scenario",entry["scenario"]["status"] if entry["scenario"] else "MISSING")
            print("INSPECT PASS (not readiness approval)")
            return 0
        if args.review is None:
            raise NotPlayable("Private reviewed JSON required")
        config=reviewed_reference_config(json.loads(args.review.read_text(encoding="utf-8")))
        chart,results=prepare_reviewed_battles(reader,config)
        fixtures=tuple(r.fixture for r in results if r.status=="READY")
        for r in results:
            print(r.source_id,"SOURCE",r.status,",".join(r.blockers))
        print(f"SOURCE REVIEWS READY {len(fixtures)}/{len(results)} CHECKOUT {sha}")
        if len(fixtures)<len(results):
            print("BLOCKED REVIEWED_FIXTURES_NOT_READY")
            return 1
        # DES-018.7.4: source readiness is not playability. All five and the reference need reviewed movement.
        from aidm.movement_live import RALT_FIXTURE_IDS, prepare_playable_fixtures
        playable=prepare_playable_fixtures(reader,config,fixtures)
        for f in playable:
            print(f.fixture_id,f.status,"MOVEMENT")
        four={f.fixture_id for f in playable}&RALT_FIXTURE_IDS
        print(f"SPATIAL READY {len(playable)-len(four)}/{len(results)+1}")
        if four:        # offered once the approved Ralt review is present (DES-001.7.1.2)
            print(f"PARTY OF FOUR READY {len(four)}/{len(RALT_FIXTURE_IDS)}")
            for ident in sorted(RALT_FIXTURE_IDS-four):
                print("NOT OFFERED",ident,"— its approved scene leaves no legal place for Ralt; the log line gives the reason")
        # DES-018.2.3: reviewed light for every battle that has positions (read-only reference; fails closed to unlit).
        from aidm.illumination.scenes import attach_reviewed_lighting
        fixtures,lighting_lines=attach_reviewed_lighting(reader,playable)
        # DES-001.4.2: the prepared spells of the battles that have a caster (read-only; fails closed to no casting).
        from aidm.config import load_config
        from aidm.reviewed_casting import attach_reviewed_casting
        fixtures,casting_lines=attach_reviewed_casting(reader,fixtures,acceptance_test=load_config().spell_lab)
        for line in (*lighting_lines,*casting_lines):
            print(line)
        if args.mode=="check":
            return 0
        from aidm.web.app import create_chat_app
        import uvicorn
        settings=load_config(required_secrets=("OPENAI_API_KEY",))
        if not settings.live_llm:
            raise NotPlayable("Explicit live model required for owner demonstration")
        app=create_chat_app(settings=settings,battle_fixtures=fixtures,require_authoritative_rules=True)
        uvicorn.run(app,host="127.0.0.1",port=args.port)
        return 0
    except SpatialDataRequired as exc:
        print("BLOCKED",str(exc.issues[0]))
        for issue in exc.issues:
            print(*issue.lines(),sep="\n")
        return 1
    except Exception as exc:
        # Safe local console: no raw SQL/credentials/private guidance.
        print("BLOCKED",type(exc).__name__)
        return 1


if __name__=="__main__":
    raise SystemExit(main())

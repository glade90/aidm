"""PLAN-029 owner-run read-only proof. Run from the exact reviewed checkout.

No model, app activation, SQL writes, or private source text in output.
Controlled functional probes use copies of the reviewed actors, never persist.
"""
import argparse
from dataclasses import replace
import json
import os
from pathlib import Path
import sys

# Script is under scripts; resolve checkout before importing AIDM.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aidm.b1_fixtures import read_candidates
from aidm.b1_live import prepare_reviewed_battles, reviewed_reference_config
from aidm.catalogue import SqlServerReader
from aidm.combat.rules_reference import UnsupportedRule
from aidm.combat.state import Origin, ScenarioOverride


def require(value, message):
    if not value:
        raise RuntimeError(message)


def reject(call, message):
    try:
        call()
    except UnsupportedRule:
        return
    raise RuntimeError(message)


def verify(query, config):
    chart, results = prepare_reviewed_battles(query, reviewed_reference_config(config))
    expected = {c.fixture_id for c in read_candidates()}
    require(len(results) == 5 and all(r.status == "READY" and r.fixture is not None for r in results),
            "FIXTURE_NOT_READY")
    require({r.fixture.fixture_id for r in results} == expected, "FIXTURE_ID_MISMATCH")
    for r in results:
        f = r.fixture
        p = f.rules_snapshot
        require(p is not None and p.hit_chart == chart, "AUTHORITATIVE_SNAPSHOT_MISSING")
        require(bool(f.label.strip()), "SCENARIO_NAME_MISSING")
        for actor in f.definition.members:
            if actor.origin is Origin.CREATURE:
                require(p.effective_ac(actor, f.profile)[0] == actor.armor_class_source,
                        "MONSTER_AC_CHANGED")
                for ac in (9,6,3,0,-1):
                    require(p.attack_target(actor, ac) == chart.lookup(actor.monster_hd_ref,ac),
                            "MONSTER_HIT_PATH_CHANGED")
            else:
                for ac, roll in ((9,10),(6,13),(3,16),(0,19),(-1,20)):
                    require(p.attack_target(actor,ac)[0] == roll, "PC_HIT_CHART_MISMATCH")
                reject(lambda: p.attack_target(actor,-2), "UNSUPPORTED_AC_ACCEPTED")
        print(r.source_id, "READY")
    f=results[0].fixture
    p=f.rules_snapshot
    actor=next(a for a in f.definition.members if a.encounter_actor_id=="evro")
    # Reviewed plate + ordinary shield => base AC2 at neutral DEX.
    source_dex=next(v.source_value for v in actor.ability_scores if v.name=="DEX")
    original_overrides=tuple(v for v in actor.scenario_overrides if v.field_name!="DEX")
    for score, expected_ac in ((3,5),(11,2),(16,0),(18,-1)):
        probe=replace(actor,armor_class_source=None,scenario_overrides=original_overrides+
                      (ScenarioOverride("DEX",source_dex,score,"PLAN-029-TEST-ONLY"),))
        ac, parts=p.effective_ac(probe,f.profile)
        require(ac==expected_ac and any("AbilityModifier" in v.rule_id for v in parts),
                "DEX_AC_MISMATCH")
        require(p.effective_ac(replace(probe,armor_class_source=2),f.profile)[0]==2,
                "FINAL_AC_DOUBLE_ADJUSTED")
        print("DEX",score,"DERIVED_AC",ac,"FINAL_AC",2)
    missing=replace(actor,armor_class_source=None,scenario_overrides=original_overrides,
                    ability_scores=tuple(v for v in actor.ability_scores if v.name!="DEX"))
    reject(lambda:p.effective_ac(missing,f.profile),"MISSING_DEX_ACCEPTED")
    print("DES-001.6.4.1 TARGETED_READBACK_PASS")
    print("DES-001.6.4.2 TARGETED_READBACK_PASS AC9=10 AC6=13 AC3=16 AC0=19 AC-1=20")
    print("READBACK PASS 5/5")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", choices=("DnD","DnD_00164_Test"),required=True)
    parser.add_argument("--review",type=Path,default=Path(os.environ.get("LOCALAPPDATA","."))/"AIDM/approvals/B1_Reviewed.json")
    args=parser.parse_args()
    if os.name!="nt" or os.environ.get("COMPUTERNAME","").upper()!="PEQUOD":
        print("BLOCKED: local PEQUOD Windows readback only")
        return 1
    try:
        import pyodbc
        cs=("DRIVER={ODBC Driver 17 for SQL Server};SERVER=PEQUOD;"
            f"DATABASE={args.database};Trusted_Connection=yes;Encrypt=yes;"
            "TrustServerCertificate=yes;APP=AIDM_PLAN029")
        q=SqlServerReader(lambda:pyodbc.connect(cs,timeout=5,autocommit=False))
        verify(q,json.loads(args.review.read_text(encoding="utf-8")))
        print("DATABASE",args.database)
        return 0
    except Exception as exc:
        # No driver details, review contents, paths or raw exceptions.
        print("BLOCKED",type(exc).__name__)
        return 1


if __name__=="__main__":
    raise SystemExit(main())

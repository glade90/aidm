"""DES-018.7.1 read-only operator verification of exact movement migration.

Uses existing reviewed SqlServerReader and typed repositories. No migration,
credential changes, profile activation or live model calls.
"""
from __future__ import annotations
import argparse
from dataclasses import asdict
import json
import os
from datetime import datetime,timezone

from .catalogue import (CatalogueError, SqlServerReader, read_character_occupancy,
    read_monster_occupancy)
from .rule_profiles import RuleProfileRepository, MOVEMENT_PINS, DEAD_MOVEMENT_PINS, TACTICAL_MOVEMENT_PINS
from .rule_profile_readback import readback as historical_profiles

# Operator acceptance oracle only, not movement defaults or runtime authority.
_APPROVAL="Owner 13 Dec 2026; DES-018.7.1 approved combat occupancy, not published anatomy"
_CHARACTERS=(("Alho",5.5),("Evro",6.5),("Sho-Rembo",3))
_MONSTERS=(("BANDIT",6),("GNOLL",7),("GOBLIN",4),("HOBGOBLIN",6.5))

def readback(query, *, profile_revision="v1.1"):
    base,old=historical_profiles(query)
    active=RuleProfileRepository(query).load("AIDM_BASIC_APPROVED","v1.1")
    if (frozenset(d.key for d in active.decisions)!=MOVEMENT_PINS
            or any(active.require(*d.key)!=d for d in old.decisions)
            or active.require("RI-003","v1.0").selected_value["bands"]!=[
                {"max_cn":400,"feet":40},{"max_cn":800,"feet":30},
                {"max_cn":1200,"feet":20},{"max_cn":1600,"feet":10},
                {"max_cn":2400,"feet":5},{"max_cn":None,"feet":0}]):
        raise CatalogueError("Movement profile differs from exact approved policy")
    chars=tuple(read_character_occupancy(query,name,"B1",record_date="2026-12-13")
                for name,_ in _CHARACTERS)
    mons=tuple(read_monster_occupancy(query,"MentzerBECMI",name,record_date="2026-11-22")
                for name,_ in _MONSTERS)
    for row,(_,height) in zip(chars,_CHARACTERS,strict=True):
        d=row.dimensions
        if (float(d.d1_ft),float(d.d2_ft),float(d.height_ft),d.approval_ref)!=(5,5,height,_APPROVAL):
            raise CatalogueError("Character occupancy differs from approved migration")
    for row,(_,height) in zip(mons,_MONSTERS,strict=True):
        d=row.dimensions
        if ((float(d.d1_ft),float(d.d2_ft),float(d.height_ft),d.approval_ref)!=(5,5,height,_APPROVAL)
                or row.movement_round_ft!=30 or row.short_exception is not False):
            raise CatalogueError("Monster occupancy differs from approved migration")
    historical=(base,old)
    if profile_revision in ("v1.2","v1.3"):
        revised=RuleProfileRepository(query).load("AIDM_BASIC_APPROVED","v1.2")
        if (frozenset(d.key for d in revised.decisions)!=DEAD_MOVEMENT_PINS
                or any(revised.require(*d.key)!=d for d in active.decisions if d.rule_id!="HR-009")):
            raise CatalogueError("New profile differs beyond approved occupancy revision")
        historical=(*historical,active)
        active=revised
    if profile_revision=="v1.3":
        tactical=RuleProfileRepository(query).load("AIDM_BASIC_APPROVED","v1.3")
        if (frozenset(d.key for d in tactical.decisions)!=TACTICAL_MOVEMENT_PINS
                or any(tactical.require(*d.key)!=d for d in active.decisions)):
            raise CatalogueError("Tactical profile differs beyond approved doctrine")
        historical=(*historical,active)
        active=tactical
    elif profile_revision not in ("v1.1","v1.2"):
        raise CatalogueError("Unreviewed profile revision")
    return {"historical_profiles":[{"code":p.profile_code,"revision":p.revision,"count":len(p.decisions)}
               for p in historical],
            "profile":{"code":active.profile_code,"revision":active.revision,
                       "approval":active.approval_reference,"decisions":[asdict(d) for d in active.decisions]},
            "characters":[asdict(x) for x in chars],"monsters":[asdict(x) for x in mons]}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database",choices=("DnD","DnD_0031_Test"),required=True)
    parser.add_argument("--driver",choices=("ODBC Driver 17 for SQL Server","ODBC Driver 18 for SQL Server"),
                        default="ODBC Driver 17 for SQL Server")
    parser.add_argument("--profile-revision",choices=("v1.1","v1.2","v1.3"),default="v1.1")
    args=parser.parse_args(argv)
    if os.name!="nt" or os.environ.get("COMPUTERNAME","").upper()!="PEQUOD":
        print("BLOCKED: local PEQUOD Windows readback only")
        return 1
    try:
        import pyodbc
        conn=(f"DRIVER={{{args.driver}}};SERVER=PEQUOD;DATABASE={args.database};"
              "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;APP=AIDM_DES01871")
        query=SqlServerReader(lambda:pyodbc.connect(conn,timeout=5,autocommit=False))
        result=readback(query,profile_revision=args.profile_revision)
        print(json.dumps({"status":"PASS","server":"PEQUOD","database":args.database,
            "utc":datetime.now(timezone.utc).isoformat(),**result},default=str,indent=2))
        return 0
    except Exception:
        print("BLOCKED: exact movement readback unavailable or inconsistent; no database change")
        return 1

if __name__=="__main__":
    raise SystemExit(main())

"""DES-041.5 read-only PEQUOD proof using the same catalogue/fixture path.

Run under ordinary Windows integrated auth against the exact candidate.
No SQL writes, live LLM calls, application startup, or private narrative output.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))

from aidm.b1_live import prepare_reviewed_battles, reviewed_reference_config
from aidm.catalogue import SqlServerReader, read_character_identity
from aidm.character_identity import CharacterSex, pronouns
from aidm.combat.fixtures import canonical_three_vs_three


def verify(query, config):
    # These are owner-approved acceptance oracles, not runtime branches.
    required={"Alho":CharacterSex.FEMALE,"Sho-Rembo":CharacterSex.FEMALE}
    actors=canonical_three_vs_three().encounter.party.members
    identities={a.display_name:read_character_identity(query,a.display_name) for a in actors}
    for name, identity in identities.items():
        print("ACTIVE_CHARACTER",name,
              identity.record_date if identity else "MISSING",
              identity.sex.value if identity and identity.sex else "UNKNOWN")
    if any(identities.get(name) is None or identities[name].sex is not expected
           for name,expected in required.items()):
        print("BLOCKED: approved female identity missing or incorrect; review exact source rows before any correction.")
        return False
    _, results=prepare_reviewed_battles(query,reviewed_reference_config(config))
    if len(results)!=5 or any(r.status!="READY" or r.fixture is None for r in results):
        print("BLOCKED: reviewed fixture readiness")
        return False
    for result in results:
        for a in result.fixture.definition.party.members:
            identity=identities[a.display_name]
            if (a.sex != (identity.sex if identity else None)
                    or a.sex_source_ref != (identity.source_ref if identity else None)):
                print("BLOCKED: source-to-combatant mapping mismatch")
                return False
        if any(pronouns(a.sex) is not None for a in result.fixture.definition.members
               if a.side_id != result.fixture.definition.party.side.side_id):
            print("BLOCKED: unverified opponent pronouns")
            return False
        print(result.source_id,"READY","CHARACTER_IDENTITY_MATCH")
    print("DES-041.5 READBACK PASS 5/5")
    return True


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review",type=Path,default=Path(os.environ.get("LOCALAPPDATA","."))/"AIDM/approvals/B1_Reviewed.json")
    args=parser.parse_args()
    if os.name!="nt" or os.environ.get("COMPUTERNAME","").upper()!="PEQUOD":
        print("BLOCKED: local PEQUOD Windows readback only")
        return 1
    try:
        import pyodbc
        print("SOURCE",subprocess.check_output(["git","rev-parse","HEAD"],text=True).strip())
        print("DATABASE DnD")
        connection=("DRIVER={ODBC Driver 17 for SQL Server};SERVER=PEQUOD;"
                    "DATABASE=DnD;Trusted_Connection=yes;Encrypt=yes;"
                    "TrustServerCertificate=yes;APP=AIDM_DES0415")
        reader=SqlServerReader(lambda:pyodbc.connect(connection,timeout=5,autocommit=False))
        return 0 if verify(reader,json.loads(args.review.read_text(encoding="utf-8"))) else 1
    except Exception as exc:
        print("BLOCKED",type(exc).__name__)
        return 1


if __name__=="__main__":
    raise SystemExit(main())

"""Owner-run ordinary Windows read-only verification of DES-003.1.

No privileged identity, no arbitrary SQL, no password, no automatic migration.
"""
from __future__ import annotations

import argparse
import os

from .catalogue import CatalogueError, SqlServerReader
from .rule_profiles import RuleProfileRepository


def readback(query):
    repo = RuleProfileRepository(query)
    base = repo.load("BASIC_SOURCE_ONLY", "v1.0")
    selected = repo.load("AIDM_BASIC_APPROVED", "v1.0")
    if (len(base.decisions) != 2 or len(selected.decisions) != 7
            or any(d.kind != "INTERPRETATION" for d in base.decisions)
            or tuple(d for d in selected.decisions if d.kind == "INTERPRETATION") != base.decisions
            or base.selected("FLAIL_GENERAL", "ADDED_WEAPON")):
        raise CatalogueError("Unexpected profile membership")
    if (selected.require("HR-002", "v1.1").selected_value != {"allowed": True, "attack_damage": "1d8"}
            or selected.require("HR-001", "v1.0").selected_value != {"shape": "CIRCLE", "radius_ft": 22.5}
            or selected.require("RI-001", "v1.0").selected_value != {"target": 18}
            or selected.require("RI-002", "v1.0").selected_value != {"turns": 1}):
        raise CatalogueError("Initial profile readback differs from approved mapping")
    return base, selected


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", choices=("DnD", "DnD_0031_Test"), required=True)
    parser.add_argument("--driver", choices=("ODBC Driver 17 for SQL Server", "ODBC Driver 18 for SQL Server"),
                        default="ODBC Driver 17 for SQL Server")
    args = parser.parse_args(argv)
    if os.name != "nt" or os.environ.get("COMPUTERNAME", "").upper() != "PEQUOD":
        print("BLOCKED: local PEQUOD Windows readback only")
        return 1
    try:
        import pyodbc
        conn = (f"DRIVER={{{args.driver}}};SERVER=PEQUOD;DATABASE={args.database};"
                "Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes;APP=AIDM_DES0031")
        query = SqlServerReader(lambda: pyodbc.connect(conn, timeout=5, autocommit=False))
        base, selected = readback(query)
        print("READBACK PASS", args.database, base.profile_code, base.revision, len(base.decisions),
              selected.profile_code, selected.revision, len(selected.decisions))
        return 0
    except Exception:
        print("BLOCKED: readback missing, unavailable or inconsistent; no database change")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

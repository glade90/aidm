"""DES-001.4.1 owner-run read-only PEQUOD evidence command.

Run in a protected source checkout under the dedicated Windows reader token.
Never run as a privileged SQL login. No database writes or LLM calls.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess

from aidm.catalogue import CatalogueError, SqlServerReader
from aidm.reader_probe import (
    ProbeBlocked, _validate_inputs, _token_whoami, _connect_integrated,
    _check_permissions, _SQL_OBJECT_PERMS, _one, _zero,
)
from aidm.spell_catalogue import SpellCatalogue, select_rules, planned_combat


SPELL_OBJECTS = ("Rules.Spells", "characters.Character", "characters.CharacterSpell")
FIRST_LEVEL_CODES = frozenset({
    "CHARM_PERSON", "DETECT_MAGIC", "FLOATING_DISC", "HOLD_PORTAL",
    "LIGHT", "MAGIC_MISSILE", "PROTECTION_FROM_EVIL", "READ_LANGUAGES",
    "READ_MAGIC", "SHIELD", "SLEEP", "VENTRILOQUISM",
})


def restricted_reader(server, driver):
    machine = os.environ.get("COMPUTERNAME", "")
    expected = machine + "\\AIDM_Reader"
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    _validate_inputs(expected, server, driver, machine, sha)
    account, _ = _token_whoami()
    if account.casefold() != expected.casefold():
        raise ProbeBlocked("WINDOWS_PROCESS_IDENTITY_MISMATCH")
    connection = _connect_integrated(server, driver)
    try:
        _check_permissions(connection, expected)
        cursor = connection.cursor()
        try:
            for name in SPELL_OBJECTS:
                cursor.execute(_SQL_OBJECT_PERMS, *((name,) * 6))
                row = cursor.fetchone()
                if row is None or len(row) != 6 or not _one(row[0]) or not all(_zero(p) for p in row[1:]):
                    raise ProbeBlocked("SPELL_OBJECT_NOT_READONLY:" + name)
        finally:
            cursor.close()
    finally:
        connection.close()
    return SqlServerReader(lambda: _connect_integrated(server, driver)), sha


def readback(reader):
    catalogue = SpellCatalogue(reader)
    definitions = catalogue.active_group("MentzerBECMI", "Magic-User", 1)
    if len(definitions) != 12 or {s.key.code for s in definitions} != FIRST_LEVEL_CODES:
        raise CatalogueError("First level source inventory incomplete or changed")
    verified = tuple(catalogue.resolve(s.key) for s in definitions)
    if verified != definitions:
        raise CatalogueError("Source changed during readback")
    book = catalogue.spellbook("Ralt")
    if {k.code for k in book.known_keys} != {"MAGIC_MISSILE", "READ_MAGIC"} or len(book.entries) != 2:
        raise CatalogueError("Ralt known book changed; source review required")
    if any(k.logical[:3] != ("MentzerBECMI", "Magic-User", 1) for k in book.known_keys):
        raise CatalogueError("Unexpected Ralt spell identity")
    return {"definitions": [
        {"raw": asdict(s), "selected": asdict(select_rules(s, sleep_circle=True)),
         "planned_combat": planned_combat(s.key)} for s in verified],
        "known_book": asdict(book), "prepared_or_castable": "NOT_ASSERTED"}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server", default="PEQUOD")
    parser.add_argument("--driver", default="ODBC Driver 17 for SQL Server")
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        reader, sha = restricted_reader(args.server, args.driver)
        report = readback(reader)
        report["source_sha"] = sha
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        print("READBACK PASS 12 definitions / Ralt 2 known spells / SOURCE", sha)
        return 0
    except ProbeBlocked as exc:
        print("BLOCKED", exc.reason)
        return 1
    except Exception as exc:
        print("BLOCKED", type(exc).__name__)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Restricted reader/CLI checks with no real SQL or Windows token."""
import json
import pytest

from aidm import spell_readback as smoke
from aidm.catalogue import SqlServerReader, CatalogueError
from aidm.reader_probe import ProbeBlocked
from aidm.test.test_spell_catalogue import Rows


class Cursor:
    def __init__(self, rights):
        self.rights = rights
        self.names = []
        self.closed = False
    def execute(self, sql, *params):
        assert sql == smoke._SQL_OBJECT_PERMS
        assert len(params) == 6 and len(set(params)) == 1
        self.names.append(params[0])
    def fetchone(self):
        return self.rights
    def close(self):
        self.closed = True


class Connection:
    def __init__(self, rights):
        self.c = Cursor(rights)
        self.closed = False
    def cursor(self):
        return self.c
    def close(self):
        self.closed = True


def setup(monkeypatch, rights=(1,0,0,0,0,0), account="PEQUOD\\AIDM_Reader"):
    monkeypatch.setenv("COMPUTERNAME","PEQUOD")
    monkeypatch.setattr(smoke.subprocess,"check_output",lambda *a,**k: "a"*40+"\n")
    monkeypatch.setattr(smoke,"_token_whoami",lambda: (account,"S-1-5-21-1"))
    connection = Connection(rights)
    opened = []
    def connect(server,driver):
        opened.append((server,driver))
        return connection
    monkeypatch.setattr(smoke,"_connect_integrated",connect)
    monkeypatch.setattr(smoke,"_check_permissions",lambda c,e: None)
    return connection, opened


def test_restricted_reader_checks_all_objects_and_closes(monkeypatch):
    conn, opened = setup(monkeypatch)
    reader, sha = smoke.restricted_reader("PEQUOD","ODBC Driver 17 for SQL Server")
    assert isinstance(reader,SqlServerReader) and sha == "a"*40
    assert tuple(conn.c.names) == smoke.SPELL_OBJECTS
    assert conn.closed and conn.c.closed and len(opened)==1


@pytest.mark.parametrize("rights", [(0,0,0,0,0,0),(1,0,1,0,0,0),None,(1,0)])
def test_missing_or_unsafe_permissions_fail_closed(monkeypatch,rights):
    conn, opened = setup(monkeypatch,rights)
    with pytest.raises(ProbeBlocked,match="SPELL_OBJECT_NOT_READONLY"):
        smoke.restricted_reader("PEQUOD","ODBC Driver 17 for SQL Server")
    assert conn.closed and conn.c.closed and len(opened)==1


def test_wrong_token_no_connection(monkeypatch):
    _, opened = setup(monkeypatch,account="PEQUOD\\Admin")
    with pytest.raises(ProbeBlocked,match="WINDOWS_PROCESS_IDENTITY_MISMATCH"):
        smoke.restricted_reader("PEQUOD","ODBC Driver 17 for SQL Server")
    assert not opened


def test_cli_private_report_and_safe_failure(monkeypatch,tmp_path,capsys):
    reader = Rows()
    monkeypatch.setattr(smoke,"restricted_reader",lambda *a: (reader,"a"*40))
    report = tmp_path/"report.json"
    assert smoke.main(["--report",str(report)]) == 0
    assert "READBACK PASS 12" in capsys.readouterr().out
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["source_sha"] == "a"*40
    assert data["prepared_or_castable"] == "NOT_ASSERTED"
    def denied(*a):
        raise ProbeBlocked("SPELL_OBJECT_NOT_READONLY:Rules.Spells")
    monkeypatch.setattr(smoke,"restricted_reader",denied)
    missing = tmp_path/"not-written.json"
    assert smoke.main(["--report",str(missing)]) == 1
    assert "SPELL_OBJECT_NOT_READONLY" in capsys.readouterr().out
    assert not missing.exists()
    monkeypatch.setattr(smoke,"restricted_reader",lambda *a: (reader,"a"*40))
    reader.spells.pop()
    assert smoke.main(["--report",str(missing)]) == 1
    assert "BLOCKED CatalogueError" in capsys.readouterr().out
    assert not missing.exists()


def test_readback_requires_exact_known_inventory():
    reader = Rows()
    reader.books["Ralt"].pop()
    with pytest.raises(CatalogueError):
        smoke.readback(reader)
    reader = Rows()
    reader.books["Ralt"][0]["SpellCode"] = "SLEEP"
    with pytest.raises(CatalogueError):
        smoke.readback(reader)

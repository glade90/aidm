"""Offline CLI gate and two pinned profiles, never SQL or real credentials."""
from aidm import rule_profile_readback as rb
from aidm.catalogue import CatalogueError, RULE_PROFILE_SQL, RULE_SELECTION_SQL
from aidm.test.test_rule_profiles import Reader
import pytest


def both():
    readers = {code: Reader(code) for code in ("BASIC_SOURCE_ONLY", "AIDM_BASIC_APPROVED")}
    return readers, lambda sql, args: readers[args[1]](sql, args)


def test_exact_initial_readback():
    readers, query = both()
    base, selected = rb.readback(query)
    assert len(base.decisions) == 2 and len(selected.decisions) == 7
    assert all(len(r.calls) == 2 for r in readers.values())
    next(r for r in readers["AIDM_BASIC_APPROVED"].rows if r["RuleId"] == "HR-002")["SelectedValueJson"] = '{"allowed":true,"attack_damage":"1d10"}'
    with pytest.raises(CatalogueError):
        rb.readback(query)


def test_blocked_wrong_host(monkeypatch, capsys):
    monkeypatch.setenv("COMPUTERNAME", "OTHER")
    assert rb.main(["--database","DnD_0031_Test"]) == 1
    assert "local PEQUOD" in capsys.readouterr().out


def test_readback_mismatching_membership():
    readers, query = both()
    r = readers["AIDM_BASIC_APPROVED"]
    r.rows = r.rows[:-1]
    r.header["SelectedCount"] -= 1
    with pytest.raises(CatalogueError):
        rb.readback(query)

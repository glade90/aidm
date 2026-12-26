"""DES-035.8.1: the offline round benchmark runs and reports; it asserts no timings (they are machine-specific)."""
import importlib.util
import json
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "benchmark_combat_round.py"


@pytest.fixture(scope="module")
def bench():
    spec = importlib.util.spec_from_file_location("benchmark_combat_round", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_one_round_is_timed_in_daylight_and_darkness_with_and_without_the_html_trace(bench):
    from aidm.illumination.geometry import AMBIENT_DARKNESS, AMBIENT_DAYLIGHT
    for ambient in (AMBIENT_DAYLIGHT, AMBIENT_DARKNESS):
        for trace in (False, True):
            run = bench.measure(2, 2, ambient, trace=trace)
            assert run["declare_ms"] > 0 and run["start_ms"] > 0 and run["model_calls"] >= 1 and run["status"]
            assert run["areas_percent"] is None


def test_profile_attributes_the_applications_time_to_areas_that_add_up(bench):
    from aidm.illumination.geometry import AMBIENT_DARKNESS
    areas = bench.measure(3, 3, AMBIENT_DARKNESS, profile=True)["areas_percent"]
    assert {"geometry and movement", "illumination", "bookkeeper"} <= set(areas)
    assert sum(areas.values()) == pytest.approx(100, abs=1.0)
    assert bench._area("/x/aidm/illumination/geometry.py") == "illumination" and bench._area("/x/aidm/combat/engine.py") == "combat engine"
    assert bench._area("/usr/lib/python3/json/decoder.py") == "python, libraries" and bench._area("/x/aidm/web/app.py") == "other aidm"


def test_command_line_prints_a_table_and_writes_json(bench, tmp_path, capsys):
    out = tmp_path / "bench.json"
    assert bench.main(["--sizes", "2x2", "--repeat", "1", "--profile", "--json", str(out)]) == 0
    printed = capsys.readouterr().out
    assert "| 2x2 | 4 |" in printed and "share of application time by area" in printed
    rows = json.loads(out.read_text())
    assert rows[0]["party"] == 2 and set(rows[0]) >= {"daylight_ms", "darkness_ms", "daylight_trace_ms", "darkness_trace_ms"}
    assert [r["profile"] for r in rows[1:]] == ["2x2 DAYLIGHT", "2x2 DARKNESS"]


def test_step_stage_is_timed_at_its_worst_with_every_mover_at_the_tool_cap(bench):
    stage = bench.step_stage(repeat=1)
    assert stage["movers"] == 6 and stage["waves"] >= 1 and stage["wall_ms"] > 0 and stage["stop_point_ms"] > 0
    assert stage["round_trips"] > 6 * 8 and stage["geometry_tool_ms"] > 0       # the loop really ran to its cap


def test_command_line_reports_the_step_stage_only_when_asked(bench, tmp_path, capsys):
    out = tmp_path / "bench.json"
    assert bench.main(["--sizes", "2x2", "--repeat", "1", "--step-stage", "--json", str(out)]) == 0
    assert "movement-step stage, 6 movers at the tool cap" in capsys.readouterr().out
    assert any("step_stage" in row for row in json.loads(out.read_text()))
    assert bench.main(["--sizes", "2x2", "--repeat", "1"]) == 0
    assert "movement-step stage" not in capsys.readouterr().out

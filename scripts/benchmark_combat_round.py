"""Reproducible offline benchmark of the application's own time for one combat round (DES-035.8.1).

Scripted zero-latency models drive the real HTTP declaration, geometry, movement, lighting, Bookkeeper, dice and round
settlement, so each figure is what the application spends outside the model provider. No SQL, provider credentials,
network or timing assertions. Figures are machine-specific: compare runs made on one machine with one source SHA.

    python scripts/benchmark_combat_round.py [--sizes 3x3,6x8,8x8] [--repeat 3] [--profile] [--step-stage] [--json out.json]

SIZES are party x foes (at most 8 per column of the fixture). Only the first declaration of each battle is a complete
round, so that is what is timed; START is timed separately. `--profile` adds where the application's time goes by area.
`--step-stage` times the application's part of the movement-step stage at its worst (six S25 movers, every one probing
`stop_point` to the tool cap and failing both attempts); the scripted round above does not run that loop.
"""
from __future__ import annotations

import argparse
import cProfile
import collections
import json
import logging
from pathlib import Path
import pstats
import statistics
import sys
import tempfile
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
AREAS = (("illumination", "illumination"), ("bookkeeper", "bookkeeper"), ("turn_trace", "turn_trace"),
         ("geometry and movement", ("computed_geometry.py", "geometry.py", "movement.py")),
         ("combat engine", "combat/engine.py"), ("party plan", "combat/party_plan.py"))


def _area(path):
    for name, marks in AREAS:
        if any(m in path or path.endswith(m) for m in ((marks,) if isinstance(marks, str) else marks)):
            return name
    return "other aidm" if "/aidm/" in path else "python, libraries"


def measure(party, foes, ambient, *, trace=False, profile=False):
    """Milliseconds for START and for the first full declaration; optionally the per-area profile of that declaration."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from fastapi.testclient import TestClient
    from aidm.combat.test.test_combat_session import FakeLogger
    from aidm.combat.test.test_movement_generality import OfferedOptionsTransport
    from aidm.combat.test.test_party_plan import NarrationPolicy, declare, start
    from aidm.config import load_config
    from aidm.illumination.geometry import AMBIENT_DARKNESS
    from aidm.illumination.test.lighting_support import lantern, lit_fixture, lit_service
    from aidm.turn_trace import TraceArchive
    from aidm.web.app import create_chat_app

    points = {f"exp-{i}": (6.0 * (i // 8), 10.0 * (i % 8)) for i in range(party)}
    points.update({f"wild-{j}": (25.0 + 6 * (j // 8), 10.0 * (j % 8)) for j in range(foes)})
    sources = ()
    if ambient == AMBIENT_DARKNESS:      # two lanterns light the party; the foes advance out of the dark
        sources = (lantern("lantern-1", holder="exp-0"), lantern("lantern-2", holder="exp-1" if party > 1 else "exp-0"))
    fixture, allowance = lit_fixture(points, sources=sources, ambient=ambient, party=party, foes=foes,
                                     human=("exp-0",), rates=(20, 15))
    transport = OfferedOptionsTransport()
    service, _ = lit_service(fixture, allowance, party_plan_agent=transport.agent(), intent_policy=NarrationPolicy(),
                             dice=(6, 3, *([10] * 400)))
    app = create_chat_app(settings=load_config(environ={"AIDM_MODE": "test"}), logger=FakeLogger(), combat_session_handler=service)
    if trace:
        app.state.html_trace_archive = TraceArchive(tempfile.mkdtemp())
    profiler = cProfile.Profile() if profile else None
    logging.disable(logging.CRITICAL)     # the application logs every movement step; that is not what is being timed
    try:
        with TestClient(app) as client:
            began = perf_counter()
            view = start(client, fixture)
            started_ms = (perf_counter() - began) * 1000
            if profiler:
                profiler.enable()
            began = perf_counter()
            reply = declare(client, view, "everyone attacks the nearest enemy", ident="benchmark-1")
            declared_ms = (perf_counter() - began) * 1000
            if profiler:
                profiler.disable()
    finally:
        logging.disable(logging.NOTSET)
    areas = None
    if profiler:
        spent = collections.defaultdict(float)
        for (path, _, _), (_, _, own, _, _) in pstats.Stats(profiler).stats.items():
            spent[_area(path.replace("\\", "/"))] += own
        total = sum(spent.values())
        areas = {name: round(100 * seconds / total, 1) for name, seconds in sorted(spent.items(), key=lambda kv: -kv[1])}
    return {"start_ms": started_ms, "declare_ms": declared_ms, "model_calls": len(transport.contexts),
            "status": reply.get("status"), "areas_percent": areas}


def step_stage(*, repeat=3):
    """The application's own time for the movement-step stage with zero-latency scripted models, at its worst: six movers
    (the S25 fixture), each probing `stop_point` up to the tool cap on both attempts. Provider time is not measured."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from aidm.combat import destination_step as ds
    from aidm.combat.party_plan import plan_context
    from aidm.combat.test.live_cb02_isolated import build

    _, active, foes = build((lambda *a: None, "offline", "offline"))
    engine = active.engine
    context = plan_context(engine, foes, human=False, bundles=active.round_bundles, collective=True)
    movers = [f"b1-s25-goblin-0{n}" for n in range(1, 7)]
    rows = {m: {"target_id": t, "weapon_ref": None, "tactical_reason": "x"} for m, t in zip(movers, ("alho", "evro", "sho-rembo") * 2)}
    usage = {"input_tokens": 100, "output_tokens": 20}
    finish = {"output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(
        {"chosen_result": 1, "tactical_reason": "advance"})}]}], "usage": usage}

    def transport(body, key, timeout):
        used = sum(1 for item in json.loads(body)["input"] if item.get("type") == "function_call_output")
        if used >= ds.MAX_TOOL_CALLS:
            return finish
        arguments = json.dumps({"goal_slot": 3, "destination": [9 + used, 0, 0], "waypoints": []})
        return {"output": [{"type": "function_call", "call_id": f"c{used}", "name": "stop_point", "arguments": arguments}], "usage": usage}

    probe = ds.Step(engine, context, movers[0], "alho", (), ())
    probes = []
    for n in range(20):
        began = perf_counter()
        probe.stop_point(3, [9 + n % 5, 0, 0], [])
        probes.append((perf_counter() - began) * 1000)
    runs = []
    for _ in range(repeat):
        began = perf_counter()
        results, _, waves = ds.resolve_side(transport, "k", "m", engine, context, rows, movers, parallel=True)
        runs.append((perf_counter() - began) * 1000)
    totals = ds.stage_totals(results, waves)
    return {"movers": len(movers), "wall_ms": statistics.median(runs), "waves": totals["waves"],
            "round_trips": totals["round_trips"], "geometry_tool_ms": totals["geometry_tool_s"] * 1000,
            "stop_point_ms": statistics.mean(probes)}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--sizes", default="2x2,3x3,3x6,6x6,6x8,8x8", help="party x foes, comma separated")
    parser.add_argument("--repeat", type=int, default=3, help="battles per figure; the median is reported")
    parser.add_argument("--profile", action="store_true", help="also print where the application's time goes")
    parser.add_argument("--step-stage", action="store_true", help="also time the application's part of the movement-step stage")
    parser.add_argument("--json", help="write every figure as JSON")
    args = parser.parse_args(argv)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from aidm.illumination.geometry import AMBIENT_DARKNESS, AMBIENT_DAYLIGHT
    results = []
    print("| party x foes | combatants | daylight ms | darkness ms | daylight + HTML trace ms | darkness + HTML trace ms |")
    print("|---|---|---|---|---|---|")
    for size in args.sizes.split(","):
        party, foes = (int(n) for n in size.lower().split("x"))
        row = {"party": party, "foes": foes}
        for ambient in (AMBIENT_DAYLIGHT, AMBIENT_DARKNESS):
            for trace in (False, True):
                runs = [measure(party, foes, ambient, trace=trace) for _ in range(args.repeat)]
                row[f"{ambient.lower()}{'_trace' if trace else ''}_ms"] = statistics.median(r["declare_ms"] for r in runs)
        results.append(row)
        print(f'| {party}x{foes} | {party + foes} | {row["daylight_ms"]:.0f} | {row["darkness_ms"]:.0f} | '
              f'{row["daylight_trace_ms"]:.0f} | {row["darkness_trace_ms"]:.0f} |', flush=True)
    if args.profile:
        party, foes = (int(n) for n in args.sizes.split(",")[-1].lower().split("x"))
        for ambient in (AMBIENT_DAYLIGHT, AMBIENT_DARKNESS):
            areas = measure(party, foes, ambient, profile=True)["areas_percent"]
            results.append({"profile": f"{party}x{foes} {ambient}", "areas_percent": areas})
            print(f"\n{party}x{foes} {ambient}, share of application time by area (%): " + ", ".join(f"{k} {v}" for k, v in areas.items()))
    if args.step_stage:
        stage = step_stage(repeat=args.repeat)
        results.append({"step_stage": stage})
        print(f'\nmovement-step stage, {stage["movers"]} movers at the tool cap on both attempts, zero-latency models: '
              f'{stage["wall_ms"]:.0f} ms over {stage["waves"]} waves and {stage["round_trips"]} round trips '
              f'(geometry tool time, all movers added up: {stage["geometry_tool_ms"]:.0f} ms; one stop_point: {stage["stop_point_ms"]:.1f} ms)')
    if args.json:
        Path(args.json).write_text(json.dumps(results, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

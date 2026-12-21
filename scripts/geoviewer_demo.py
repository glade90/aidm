"""AIDM-DES-018.2.2 — offline GeoViewer demo server for BON functional UAT.

Purpose: Serve the real browser app with the synthetic *computed* three-versus-three scene and a fixed dice source,
         so the GeoViewer can be exercised with true geometric distances and the same dice every time. No model,
         no API key, no database; loopback only. This is a review aid, not a product entry point, and it does not
         add the computed scene to the live selectable fixtures (see docs/COMPUTED_GEOMETRY_018_8.md).
Usage:   python scripts/geoviewer_demo.py [--port 8000] [--legacy]
         then open http://127.0.0.1:8000/chat and press "Start combat". Stop with Ctrl+C.
         --legacy serves the default fixture instead (placeholder positions and authored distances).
Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial demo launcher.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# The approved two-round win used by the combat-session tests, then neutral dice so a longer session keeps working.
FACES = (6, 2, 12, 5, 1, 1, 6, 2, 17, 4, 12, 3) + (6, 2, 12, 5) * 40
HOST = "127.0.0.1"


def create_demo_app(*, computed: bool = True):
    """The ordinary chat app with a deterministic dice source (and, by default, the computed scene)."""
    from aidm.combat.dice import FixedRollSource
    from aidm.combat.fixtures import canonical_computed_scene
    from aidm.combat.session import CombatSessionService
    from aidm.web import create_chat_app

    options = {"prototype_encounter": canonical_computed_scene().encounter} if computed else {}
    service = CombatSessionService(roll_source_factory=lambda: FixedRollSource(FACES), **options)
    return create_chat_app(combat_session_handler=service)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline GeoViewer demo (fixed dice, no model, loopback only).")
    parser.add_argument("--port", type=int, default=8000, help="port on 127.0.0.1 (default 8000)")
    parser.add_argument("--legacy", action="store_true",
                        help="serve the default legacy fixture (placeholder positions, authored distances)")
    args = parser.parse_args(argv)
    import uvicorn

    app = create_demo_app(computed=not args.legacy)
    print(f"GeoViewer demo ({'legacy' if args.legacy else 'computed'} scene): http://{HOST}:{args.port}/chat  (Ctrl+C to stop)")
    uvicorn.run(app, host=HOST, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

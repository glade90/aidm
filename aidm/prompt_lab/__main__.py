"""Start the prompt lab on this computer: python -m aidm.prompt_lab [--port 8123] [--traces folder] [--practice]"""
from __future__ import annotations

import argparse
from pathlib import Path

from .app import KEY_NAME, create_app, provider_key, trace_root
from .runner import results_root


def main(argv=None):
    import uvicorn
    p = argparse.ArgumentParser(prog="python -m aidm.prompt_lab", description=__doc__)
    p.add_argument("--port", type=int, default=8123)
    p.add_argument("--traces", type=Path, help=f"folder of trace sessions (default: {trace_root()})")
    p.add_argument("--practice", action="store_true", help="simulated answers and timings; no key, no provider call, no cost")
    args = p.parse_args(argv)
    # Practice results live apart, so a rehearsal can never sit among measurements.
    results = results_root().with_name("prompt-lab-practice") if args.practice else results_root()
    print(f"AIDM prompt lab: open http://127.0.0.1:{args.port}   (Ctrl+C to stop)")
    print("  PRACTICE: simulated numbers, nothing is sent" if args.practice
          else f"  {KEY_NAME}: {'found' if provider_key() else 'NOT FOUND - you can look, but not run'}")
    print(f"  results: {results}")
    uvicorn.run(create_app(traces=args.traces, results=results, practice=args.practice), host="127.0.0.1", port=args.port,
                log_level="warning")


if __name__ == "__main__":
    main()

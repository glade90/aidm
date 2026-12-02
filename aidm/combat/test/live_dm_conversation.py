"""Open-ended DES-015.5 actual configured provider smoke diagnostic.

Not collected as automated pytest and does not contain acceptance sentences.
Run with an explicitly opted-in live model and the normal environment secret.
"""
from __future__ import annotations

import logging
from pathlib import Path
import subprocess
from uuid import uuid4

from fastapi.testclient import TestClient
from aidm.combat.dice import FixedRollSource
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.session import CombatSessionService
from aidm.config import load_config
from aidm.web.app import create_chat_app


def state(service, session, source):
    active = service._sessions[session]
    e = active.engine
    clock = e.condition_runtime.clock.snapshot() if e.condition_runtime else None
    return (e.snapshot(), e.journal(), e._pending, frozenset(active.seen_actions),
            active.last_narrated_seq, source.cursor, e.spatial_provider.snapshot(),
            e.saving_throws.journal(), clock)


def main():
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s %(message)s")
    settings = load_config(required_secrets=("OPENAI_API_KEY",))
    if not settings.live_llm or not settings.llm_model or not settings.get_secret("OPENAI_API_KEY"):
        raise SystemExit("Explicit AIDM_LIVE_LLM and configured model/credential required.")
    root = Path(__file__).resolve().parents[3]
    sha = subprocess.check_output(["git","rev-parse","HEAD"], cwd=root, text=True).strip()
    dirty = subprocess.check_output(["git","status","--porcelain","--untracked-files=no"],
                                    cwd=root,text=True).strip()
    if dirty:
        raise SystemExit("Use a clean tracked candidate checkout for evidence.")
    print("Source SHA:", sha)
    print("Configured model:", settings.llm_model, "| transport: configured Responses HTTPS")
    policy = OpenAIResponsesPolicy(api_key=settings.get_secret("OPENAI_API_KEY"),
                                  model=settings.llm_model)
    # Actual raw dice service, synthetic fixed faces only. First decision
    # occurs before any automated enemy turn. Subsequent attacks can proceed.
    source = FixedRollSource((6, 2, *([1] * 512)))
    service = CombatSessionService(intent_policy=CombatRoundAgent.from_live_policy(policy),
                                  roll_source_factory=lambda: source)
    app = create_chat_app(settings=settings, combat_session_handler=service)
    session = "dm-live-" + uuid4().hex[:12]
    with TestClient(app) as client:
        initial = client.post("/api/turn", json={"session_id":session,
            "correlation_id":"start-"+session,"combat":{"kind":"START"}})
        initial.raise_for_status()
        payload = initial.json()
        view = payload.get("combat")
        if not view or not view.get("next_decision"):
            raise SystemExit("Could not reach a live player-input boundary.")
        print(payload["message"])
        while view.get("next_decision"):
            try:
                utterance = input("Player> ")
            except (EOFError, KeyboardInterrupt):
                break
            if not utterance.strip():
                continue
            before = state(service, session, source)
            pending = view["next_decision"]
            action_id = "turn-" + uuid4().hex[:16]
            result = client.post("/api/turn",json={"session_id":session,
                "correlation_id":action_id,"message":utterance,"combat":{
                    "kind":"ACTION","encounter_id":view["encounter_id"],
                    "client_action_id":action_id,"actor_id":pending["actor_id"],
                    "decision_token":pending["decision_token"],
                    "expected_encounter_version":view["state_version"],
                    "log_since_sequence":view["log_next_cursor"]}})
            result.raise_for_status()
            payload = result.json()
            after = state(service,session,source)
            print(payload["message"])
            print("State unchanged:", before == after,
                  "| dice cursor:", before[5], "->", after[5],
                  "| status:", payload.get("status"))
            view = payload.get("combat") or view


if __name__ == "__main__":
    main()

"""AIDM-DES-018.2.3 — offline illumination demo for BON functional UAT.

Purpose: Serve the real browser app with the four reviewed lighting-lab fixtures, scripted dice and a scripted planner,
         so every lighting rule can be exercised in minutes with the same result every time. No model, no key, no
         database; loopback only. This is a review aid, not a product entry point: the labs are test fixtures and
         the referee panel shows facts (hidden opponents, exact distances) that a player must never see.
Usage:   python scripts/illumination_demo.py [--port 8000]
         then open http://127.0.0.1:8000/chat, press "Select Battle", choose one of the four "Lab" fixtures and press
         "Start selected battle". Use the Lighting lab panel under the battlefield. To play a round, type any words
         in the chat box and send them: the planner ignores the words and has every combatant attack the first
         opponent it is allowed to see, or hold. Every attack misses and the party wins initiative, so nobody dies
         and a lab can be replayed. Stop with Ctrl+C.
         The same labs run against a deployed UAT server (PEQUOD) with AIDM_LIGHTING_LAB=1; see
         docs/ILLUMINATION_018_2_3.md.
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial demo launcher.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HOST = "127.0.0.1"
OFFLINE_MODEL = "offline-scripted-planner"
OFFLINE_PLACEHOLDER = "offline-demo-placeholder"      # the policy object insists on a non-empty string; nothing is sent


class DemoDice:
    """Scripted dice: the party always wins initiative and every other die shows 1 (every attack misses)."""

    def __init__(self):
        from aidm.combat.dice import RollSourceKind, SourceFace
        self.kind = RollSourceKind.FIXED
        self._face = SourceFace
        self._cursor = 0

    def roll_sequence(self, sides):
        selected = tuple(sides)
        faces = (6, 3) if selected == (6, 6) else (1,) * len(selected)       # (party, foes) initiative; else a 1
        start, self._cursor = self._cursor, self._cursor + len(selected)
        return tuple(self._face(face, start + i) for i, face in enumerate(faces))

    def roll_many(self, count, sides):
        return self.roll_sequence((sides,) * count)


class OfflineNarration:
    """The narration step: a fixed sentence. Nothing here reads or invents combat facts."""

    mode = "INJECTED_POLICY"
    narrate_on_round_complete = True

    def propose(self, **kwargs):
        raise RuntimeError("The offline demo has no intent interpreter; the scripted planner decides every order.")

    def narrate(self, *, verified_events):
        return "The round is resolved; the combat journal and the referee panel show exactly what the engine did."


class ScriptedPlanner:
    """Stands in for the model on the planner's wire: fight what is in reach, else close on the nearest, else hold.

    The engine only offers opponents the actor can see, so a hidden opponent is never chosen. An actor already in
    reach attacks where it stands; one that is not (Lab 3 only, the one movement-capable lab) advances to the nearest
    approach the engine offers, which is how a lit torch or lantern is carried across the floor.
    """

    def __call__(self, body, key, timeout):
        from aidm.combat.party_plan import MovementOrder, order_dict
        from aidm.movement import MoveIntent

        ctx = json.loads(json.loads(body)["input"])
        who = "EXPLICIT" if ctx["request"]["operation"] == "HUMAN" else "AGENT"
        moving = ctx.get("movement_mode") in ("SYNTHETIC_FIXTURE", "REVIEWED_DATABASE")
        orders = []
        for row in ctx["actors"]:
            ident = row["actor_id"]
            attack = next((o for o in row["options"] if o["action"] == "ATTACK_MELEE"), None)
            weapon = None if attack is None else attack["weapon_ref"]
            # The offered-target lists carry different names in the two kinds of row; "in reach now" is the first.
            in_reach = [] if attack is None else (attack.get("attack_eligible_pre_move_ids") or attack.get("currently_legal_targets")
                                                  or ([] if moving else attack.get("targets")) or [])
            approaches = (row.get("movement") or {}).get("approach_options") or []
            if in_reach:
                order = MovementOrder(ident, "ATTACK_MELEE", weapon, in_reach[0], who, None, None,
                                      tactical_reason="Attack the first opponent in reach that can be seen.")
            elif moving and approaches and attack is not None:
                here = row["movement"]["position_ft"]
                chosen = min(approaches, key=lambda o: sum((a - b) ** 2 for a, b in zip(o["destination"], here)))
                order = MovementOrder(ident, "ATTACK_MELEE", weapon, chosen["target_id"], who, None, None,
                                      movement=MoveIntent(ident, tuple(chosen["destination"])),
                                      tactical_reason="Close on the nearest opponent that can be seen.")
            else:
                order = MovementOrder(ident, "HOLD", None, None, who, None, None,
                                      tactical_reason="Hold: no opponent in reach can be seen.")
            orders.append(order_dict(order, movement_enabled=moving))
        reply = {"status": "PLAN", "orders": orders, "clarify_actor": None, "message": None}
        return {"status": "completed", "output": [{"type": "message", "content": [
            {"type": "output_text", "text": json.dumps(reply)}]}]}


def create_demo_app():
    """The ordinary chat app, whole-party mode, with the four lighting labs and the scripted planner."""
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    from aidm.combat.party_plan import PartyPlanAgent
    from aidm.combat.round_agent import CombatRoundAgent
    from aidm.combat.session import CombatSessionService
    from aidm.illumination.lab import lighting_lab_fixtures
    from aidm.web import create_chat_app

    specialist = CombatRoundAgent.from_live_policy(OpenAIResponsesPolicy(
        api_key=OFFLINE_PLACEHOLDER, model=OFFLINE_MODEL, transport=ScriptedPlanner()))
    dice = DemoDice()
    service = CombatSessionService(
        whole_party=True, party_plan_agent=PartyPlanAgent.from_specialist(specialist),
        intent_policy=OfflineNarration(), roll_source_factory=lambda: dice, battle_fixtures=lighting_lab_fixtures(),
        lighting_lab=True)
    return create_chat_app(combat_session_handler=service)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline illumination demo (scripted dice and planner, loopback only).")
    parser.add_argument("--port", type=int, default=8000, help="port on 127.0.0.1 (default 8000)")
    args = parser.parse_args(argv)
    import uvicorn

    app = create_demo_app()
    print(f"Illumination demo (four lighting labs): http://{HOST}:{args.port}/chat  (Ctrl+C to stop)")
    uvicorn.run(app, host=HOST, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

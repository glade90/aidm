"""AIDM-DES-018.2.3 — HTTP surface of the lighting UAT lab (referee view and whitelisted controls).

Purpose: Let BON's functional UAT see the authoritative lighting state behind a lab encounter and drive its few
         reviewed controls (light commands, ambient light, exploration turns) without long random battles.
Usage:   install(app, service)            # only when service.has_lighting_lab; create_chat_app does this
         GET  /api/lighting-lab/state?session_id=...      → {"lab": {...}}
         POST /api/lighting-lab/command {session_id, op, preview?} → {"result": {...}, "lab": {...}}
Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial lab endpoints.
            2026-12-22 COSTA — AIDM-DES-018.2.3 integration: any lit encounter, a MODE control, time through the host.

Not a player route. The state carries authority-only facts (every foe's light and sight lines) for the referee, so the
routes exist only when the host enabled AIDM_LIGHTING_LAB outside production AND the session's active encounter models
lighting (a lab fixture or a reviewed battle). Anything else answers 404 and reveals nothing. The controls call the same engine entry
points the game uses; this module decides no rule.
"""
from __future__ import annotations

import json
import re

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from aidm.combat.session import CombatSessionService
from aidm.illumination.lab import LabError, LightingLab

_SESSION = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:-]{0,79}")
_HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
_MAX_BODY = 4096
_FIELDS = {"op", "kind", "actor_id", "source_id", "to_actor_id", "ambient", "mode"}

# Served into /chat (after the reserved panel) only when the lab is enabled; the client fills it with textContent.
PANEL_HTML = (
    '<section id="lighting-lab" class="geo-panel geo-panel--lab" aria-labelledby="lab-title" hidden>'
    '<header class="geo-header"><h2 id="lab-title" class="geo-title">Lighting lab · referee view</h2>'
    '<p id="lab-status" class="geo-status" role="status">Start a battle that models lighting</p>'
    '<button id="lab-collapse" class="geo-collapse" type="button" aria-expanded="true" aria-controls="lab-body">'
    'Hide</button></header><div id="lab-body" class="lab-body"></div></section>')


def _deny(status: int, code: str) -> JSONResponse:
    return JSONResponse({"error": code}, status_code=status, headers=_HEADERS)


def _lab_for(service: CombatSessionService, session_id: object) -> LightingLab | None:
    if not isinstance(session_id, str) or not _SESSION.fullmatch(session_id):
        return None
    found = service.lighting_lab_encounter(session_id)
    if found is None:
        return None
    try:
        return LightingLab(*found)
    except LabError:
        return None


def install(app: FastAPI, service: CombatSessionService) -> None:
    """Mount the two lab routes. The caller has already checked service.has_lighting_lab."""

    @app.get("/api/lighting-lab/state", include_in_schema=False)
    def lab_state(session_id: str = ""):
        lab = _lab_for(service, session_id)
        if lab is None:
            return _deny(404, "NO_LIGHTING_LAB_ENCOUNTER")
        return JSONResponse({"lab": lab.state()}, headers=_HEADERS)

    @app.post("/api/lighting-lab/command", include_in_schema=False)
    async def lab_command(request: Request):
        try:
            raw = await request.body()
            if len(raw) > _MAX_BODY:
                return _deny(413, "REQUEST_TOO_LARGE")
            body = json.loads(raw)
        except (ValueError, UnicodeError):
            return _deny(400, "INVALID_REQUEST")
        if not isinstance(body, dict) or set(body) - {"session_id", "op", "preview"}:
            return _deny(400, "INVALID_REQUEST")
        op, preview = body.get("op"), body.get("preview", False)
        if (not isinstance(op, dict) or set(op) - _FIELDS or type(preview) is not bool
                or any(not isinstance(v, str) or len(v) > 80 for v in op.values())):
            return _deny(400, "INVALID_REQUEST")
        lab = _lab_for(service, body.get("session_id"))
        if lab is None:
            return _deny(404, "NO_LIGHTING_LAB_ENCOUNTER")
        result = lab.execute(op, preview=preview)
        return JSONResponse({"result": result, "lab": lab.state()}, headers=_HEADERS)

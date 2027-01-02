"""Local browser-chat composition for AIDM's existing Meta Service.

Purpose: Serve one static chat page on the very same FastAPI/Meta application
         as POST /api/turn, using the real thin DM and Combat stubs.
Usage: python -m uvicorn aidm.web.app:create_chat_app --factory --host 127.0.0.1 --port 8000
Change Log: 2026-11-20 DAVOS — AIDM-DES-014.1 local browser prototype.
            2026-11-20 DAVOS — AIDM-DES-025.2 actual combat session injection.

No second HTTP server, database or duplicate rules engine. A live model is
strictly opt-in; default sessions use deterministic scripted intentions.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from pathlib import Path
import mimetypes
import re
from html import escape

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, Response, StreamingResponse
from starlette.background import BackgroundTask
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Scope, Receive, Send

from braider import FakeModelRuntime, ModelChoice, ModelTarget

from aidm.battle_registry import BattleFixture
from aidm.catalogue import RowReader
from aidm.hit_chart_repository import load_monster_hit_chart
from aidm.combat import CombatAgent
from aidm.combat.casting import CastingHost
from aidm.combat.session import CombatSessionService, IntentPolicy
from aidm.combat.condition_runtime import CombatConditionRuntime
from aidm.combat.state import EncounterDefinition
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.combat import live_policy as _combat_live_policy_module
from aidm.combat.round_agent import CombatRoundAgent
from aidm.combat.modifiers import ModifierPolicy, ModelModifierAgent
from aidm.config import Settings, load_config
from aidm.counter_assets import counter_image
from aidm.dm import DungeonMasterAgent
from aidm.internal_messages import InternalRequest, InternalResult
from aidm.meta.http import create_app
from aidm.meta.runtime import RuntimeLogger, ServiceRegistry
from aidm.versioning import BuildIdentity, get_build_identity

_STATIC = Path(__file__).resolve().parent / "static"
_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; "
    "connect-src 'self'; img-src 'self' data:; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)


class AidmPrefix:
    """Fixed compatibility alias; reuse the same app, registry and sessions."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            path = scope["path"]
            if path in ("/aidm", "/aidm/") and scope["method"] in ("GET", "HEAD"):
                return await RedirectResponse("/aidm/chat", status_code=307)(scope, receive, send)
            if path.startswith("/aidm/"):
                alias = path[len("/aidm"):]
                if (alias in ("/chat", "/api/turn", "/api/live-trace", "/api/trace-session", "/api/trace-export", "/status", "/health")
                        or alias.startswith(("/static/", "/assets/counters/", "/api/lighting-lab/"))):
                    raw = scope.get("raw_path", path.encode("utf-8"))
                    scope = dict(scope, path=alias, raw_path=raw[len(b"/aidm"):] if raw.startswith(b"/aidm/") else alias.encode("utf-8"))
        await self.app(scope, receive, send)


class _RevalidatedStatic(StaticFiles):
    """Browser code that is checked with the server on every load (DES-018.2.3, 25 Dec UAT).

    Without this header a browser may go on using yesterday's modules after a new candidate is deployed. The files
    keep their ETag, so an unchanged file costs one small 304.
    """

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "no-cache"
        return response


def create_chat_app(
    *, settings: Settings | None = None, logger: RuntimeLogger | None = None,
    combat_handler: Callable[[InternalRequest], InternalResult] | None = None,
    dm_handler: Callable[[InternalRequest], InternalResult] | None = None,
    combat_session_handler: Callable[[InternalRequest], InternalResult] | None = None,
    intent_policy: IntentPolicy | None = None,
    battle_fixtures: tuple[BattleFixture, ...] = (),
    hit_chart_reader: RowReader | None = None,
    hit_chart_version: str | None = None,
    fixture_modifier_policy: ModifierPolicy | None = None,
    condition_runtime_factory: Callable[[EncounterDefinition, IntentPolicy], CombatConditionRuntime] | None = None,
    whole_party: bool | None = None,
    require_authoritative_rules: bool = False,
    identity_provider: Callable[[], BuildIdentity] = get_build_identity,
) -> FastAPI:
    """Compose *one* Meta app with injectable stub agents and a local chat page.

    A test can wrap/inject the Combat handler to prove the real call chain.
    Both defaults are offline synthetic agents and do not require API keys.
    """
    targets = {ModelChoice.BALANCED: ModelTarget("offline-fake", "synthetic")}

    if combat_handler is None:
        combat = CombatAgent(
            runtime=FakeModelRuntime("Private synthetic intent, never a result"),
            model_targets=targets,
            approved_encounter_context="Approved synthetic combat training encounter",
        )
        combat_handler = combat.handle

    if (hit_chart_reader is None) != (hit_chart_version is None):
        raise ValueError("Explicit chart reader and version required together")
    if hit_chart_reader is not None and combat_session_handler is not None:
        raise ValueError("Configure chart on injected session service instead")
    hit_chart = (load_monster_hit_chart(hit_chart_reader, record_date=hit_chart_version)
                 if hit_chart_reader is not None else None)
    if (battle_fixtures or fixture_modifier_policy is not None) and combat_session_handler is not None:
        raise ValueError("Configure fixtures on the injected session service instead")
    fixture_options: tuple[tuple[str, str, str], ...] = ()
    lab_service: CombatSessionService | None = None
    if combat_session_handler is None:
        if intent_policy is None:
            # Always resolve the *switch and model* through the validated
            # configuration loader: it honours the local .env in development,
            # with process environment taking precedence. In test/CI/prod,
            # the loader deliberately ignores local .env.
            configured = settings if settings is not None else load_config()
            if configured.live_llm:
                # Request the credential explicitly, and only in live mode.
                # An already-injected Settings must have requested its secret
                # at construction; never bypass a test's injected boundary.
                if settings is None:
                    configured = load_config(required_secrets=("OPENAI_API_KEY",))
                secret = configured.get_secret("OPENAI_API_KEY")
                model = configured.llm_model
                if not secret or not model:
                    raise ValueError("Live model requires explicitly configured key and model")
                options = {}
                if configured.trace_next_turn:
                    directory = getattr(logger, 'directory', None)
                    options['trace_directory'] = (Path(directory) if directory else Path('.')) / 'logs' / 'provider-traces'
                if configured.trace_full_payload:
                    # Full payloads can include private encounter data. Never
                    # put them under a synced checkout or public web directory.
                    from os import environ
                    local_root = environ.get("LOCALAPPDATA")
                    private_root = (Path(local_root) / "AIDM" if local_root else
                                    Path.home() / ".local" / "state" / "aidm")
                    options["trace_directory"] = private_root / "diagnostics" / "provider-traces"
                    options["trace_full_payload"] = True
                existing_policy = OpenAIResponsesPolicy(api_key=secret, model=model, **options)
                if fixture_modifier_policy is None and any(f.melee_plan is not None for f in battle_fixtures):
                    fixture_modifier_policy = ModelModifierAgent.from_live_policy(
                        existing_policy, max_attempts=configured.modifier_max_attempts)
                # Reuse this exact configured provider via Braider's
                # Combat specialist. CombatSessionService also composes the
                # DES-015.5 DM semantic agent from that same policy; no second
                # credential/client or natural-language combat action parser.
                # An explicitly monkeypatched/alternate policy in older tests
                # is still injectable through the pre-existing seam.
                intent_policy = (
                    CombatRoundAgent.from_live_policy(existing_policy)
                    if isinstance(existing_policy, _combat_live_policy_module.OpenAIResponsesPolicy)
                    else existing_policy
                )
        # Live configured Combat specialist uses the whole-party interface.
        # Offline/injected legacy regression adapters retain their explicit seam.
        managed = isinstance(intent_policy, CombatRoundAgent) if whole_party is None else whole_party
        missile_context_factory = None
        if managed and not require_authoritative_rules:
            from aidm.combat.missile_fixtures import missile_test_battle, missile_test_context
            existing = {f.fixture_id for f in battle_fixtures}
            extra = tuple(missile_test_battle(extended=x)[0] for x in (False, True))
            battle_fixtures = (*battle_fixtures, *(f for f in extra if f.fixture_id not in existing))
            missile_context_factory = missile_test_context
            # DES-018.2.3: selectable UAT lighting fixtures, only when the host opted in (never in production).
            if (settings if settings is not None else load_config()).lighting_lab:
                from aidm.illumination.lab import lighting_lab_fixtures
                present = {f.fixture_id for f in battle_fixtures}
                battle_fixtures = (*battle_fixtures, *(f for f in lighting_lab_fixtures() if f.fixture_id not in present))
        # DES-001.4.2: casting needs the configured model, and its texts approved by the owner or this host's test opt-in.
        spell_lab = (settings if settings is not None else load_config()).spell_lab
        casting_host = CastingHost.for_intent_policy(intent_policy, acceptance_test=spell_lab) if managed else None
        if casting_host is not None and spell_lab and not require_authoritative_rules:
            from aidm.combat.spell_lab import spell_lab_fixtures
            present = {f.fixture_id for f in battle_fixtures}
            battle_fixtures = (*battle_fixtures, *(f for f in spell_lab_fixtures() if f.fixture_id not in present))
        host = settings if settings is not None else load_config()
        service = CombatSessionService(intent_policy=intent_policy, battle_fixtures=battle_fixtures, casting_host=casting_host,
                                       hit_chart=hit_chart, fixture_modifier_policy=fixture_modifier_policy,
                                       condition_runtime_factory=condition_runtime_factory,
                                       whole_party=managed, missile_context_factory=missile_context_factory,
                                       require_authoritative_rules=require_authoritative_rules,
                                       lighting_lab=host.lighting_lab, referee_journal=host.html_trace)
        fixture_options = service.public_fixture_options()
        lab_service = service
        combat_session_handler = service.handle
    elif isinstance(combat_session_handler, CombatSessionService):
        fixture_options = combat_session_handler.public_fixture_options()
        lab_service = combat_session_handler
    lab_enabled = lab_service is not None and lab_service.has_lighting_lab

    if dm_handler is None:
        dm_handler = DungeonMasterAgent(
            runtime=FakeModelRuntime("Legacy DM gateway runtime unused; live conversation uses scoped DM Braider"),
            model_targets=targets,
            combat_handler=combat_handler,
            combat_session_handler=combat_session_handler,
            approved_encounter_id="synthetic-combat-demo",
        )

    registry = ServiceRegistry(required=("dm", "combat", "combat_session"))
    registry.register("combat", combat_handler)
    registry.register("combat_session", combat_session_handler)
    registry.register("dm", dm_handler)

    app = create_app(settings=settings, registry=registry, logger=logger,
                     identity_provider=identity_provider)
    app.add_middleware(AidmPrefix)
    if lab_enabled:
        from aidm.web.lighting_lab import install as install_lighting_lab
        install_lighting_lab(app, lab_service)
    # Windows MIME registries may incorrectly classify ES modules as text/plain.
    # Browsers require a JavaScript MIME type for .mjs module scripts.
    mimetypes.add_type("text/javascript", ".mjs", strict=True)
    # The vendored Three.js build keeps its upstream .js name (DES-018.2.2); pin it the same way so the type
    # never depends on the host's registry (the Windows CI runner reports application/javascript).
    mimetypes.add_type("text/javascript", ".js", strict=True)
    app.mount("/static", _RevalidatedStatic(directory=_STATIC), name="chat-static")

    @app.get("/", include_in_schema=False)
    def entry() -> RedirectResponse:
        return RedirectResponse("/chat", status_code=307)

    @app.get("/assets/counters/{name}", include_in_schema=False)
    def counter_art(name: str, request: Request):
        # DES-018.2.2: read-only presentation art, only manifest-verified bytes.
        found = counter_image(name[:-5]) if name.endswith(".webp") else None
        headers = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-cache"}
        if found is None:
            return Response(status_code=404, headers=headers)
        raw, digest = found
        headers["ETag"] = f'"{digest}"'
        if request.headers.get("If-None-Match") == headers["ETag"]:
            return Response(status_code=304, headers=headers)
        return Response(content=raw, media_type="image/webp", headers=headers)

    @app.get("/api/live-trace", include_in_schema=False)
    async def live_trace(request: Request, after: int = 0):
        # No directory listing or access by public session/correlation ID.
        # The host must arm tracing; the capability is sent in a header, not a URL.
        archive=request.app.state.html_trace_archive
        data=archive.read_live(request.headers.get("X-AIDM-Trace-Key"),max(0,after)) if archive else None
        return JSONResponse(content=data if data is not None else {},status_code=200 if data is not None else 404,
                            headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff"})

    def trace_session(request):
        archive=request.app.state.html_trace_archive
        return archive.session(request.headers.get("X-AIDM-Trace-Session-Key")) if archive else None

    trace_headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff",
                   "Referrer-Policy":"no-referrer"}

    @app.get("/api/trace-session", include_in_schema=False)
    def trace_summary(request: Request):
        session=trace_session(request)
        return JSONResponse(content=session.summary() if session else {},
                            status_code=200 if session else 404,headers=trace_headers)

    @app.post("/api/trace-export", include_in_schema=False)
    async def trace_export(request: Request):
        session=trace_session(request)
        if session is None:
            return JSONResponse({},status_code=404,headers=trace_headers)
        try:
            raw=await request.body()
            if len(raw)>65536:
                raise ValueError("Selection too large")
            body=json.loads(raw)
            if not isinstance(body,dict) or set(body)-{"mode","selected"} or (
                body.get("mode")!="selected" and "selected" in body):
                raise ValueError("Invalid trace selection")
            filename,media,data=await asyncio.to_thread(session.export,body.get("mode"),body.get("selected"))
        except (ValueError,TypeError,UnicodeError):
            return JSONResponse({"error":"Select completed comments from this trace session."},
                                status_code=400,headers=trace_headers)
        except Exception:
            return JSONResponse({"error":"Trace export unavailable."},status_code=503,headers=trace_headers)
        headers={**trace_headers,"Content-Disposition":f'attachment; filename="{filename}"',
                 "Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; img-src data:; sandbox"}
        if isinstance(data,bytes):
            return Response(content=data,media_type=media,headers=headers)
        def chunks():
            try:
                while block:=data.read(65536):
                    yield block
            finally:
                data.close()
        return StreamingResponse(chunks(),media_type=media,headers=headers,
                                 background=BackgroundTask(data.close))

    @app.get("/chat", include_in_schema=False)
    def chat() -> HTMLResponse:
        # Same test/admin page and existing turn endpoint; only safe labels.
        # No data provider calls while rendering, starting, or resetting.
        page = (_STATIC / "index.html").read_text(encoding="utf-8")
        if app.state.html_trace_archive is not None:
            page=page.replace('id="trace-sidebar" hidden','id="trace-sidebar"').replace('id="referee-note" hidden','id="referee-note"')
        if lab_enabled:
            from aidm.web.lighting_lab import PANEL_HTML
            page = page.replace("<!-- trusted lighting lab -->", PANEL_HTML)

        if fixture_options:
            options = []
            for ident, label, status in fixture_options:
                option = (f'<option value="{escape(ident, quote=True)}">'
                          f'{escape(label)} — {escape(status)}</option>')
                from aidm.movement_live import MOVEMENT_FIXTURE_ID, RALT_FIXTURE_IDS
                # Replace only the exact registered B1 placeholder, never
                # duplicate IDs or enable any other source entry. A stationary
                # TEST_ONLY source keeps its label there, so it cannot pass
                # for a playable battle (DES-018.7.4).
                pattern = rf'<option value="{re.escape(ident)}" disabled>[^<]*</option>'
                page, count = re.subn(pattern, lambda _: option, page)
                if count == 0 and (status != "READY" or ident in (MOVEMENT_FIXTURE_ID, *RALT_FIXTURE_IDS)):
                    options.append(option)      # no placeholder: the reference, the parties of four, synthetic tests
                elif count != 1:
                    raise ValueError("Missing or duplicate B1 selector placeholder")
            if options:
                page = page.replace("<!-- trusted fixture options -->",
                                    '<optgroup label="Prepared test battles">' + "".join(options) + "</optgroup>")
        return HTMLResponse(
            page, headers={"Cache-Control": "no-store", "Content-Security-Policy": _CSP},
        )

    return app


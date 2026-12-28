---
title: "AIDM - Meta Service / Runtime Harness Design"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-18T00:11:28Z"
updated: "2026-11-18T00:11:28Z"
---

# AIDM — Meta Service / Runtime Harness Design

**Document:** AIDM-ARCH-RUNTIME-001 · **Story:** AIDM-DES-013 · **Version:** 0.1 (initial accepted baseline) · **Date:** 18 November 2026

**Owner:** BON · **Approval:** Project Owner, 18 November 2026 · **Status:** Design accepted; AIDM-DES-013 Complete. At approval, implementation was still open in 013.1 and 013.2; both are now Complete ([Meta Service](../META_RUNTIME.md)).

## 1. Goal and first executable outcome 

Provide a single locally running Python Meta Service that starts and supervises AIDM's server-side components. Establish a testable **application lifecycle** and a registered **browser/API → DM adapter → tool dispatcher → structured response** seam without implementing game rules, permanent world state or a full Dungeon Master yet. 

Minimum demo: run one documented command; health/status shows ready; submit an example player request through a local HTTP interface; a fake DM/dispatcher calls a registered harmless mock tool; the response accurately reports the mock result and does **not** claim actual combat or HP mutations; stop gracefully. Verify with pytest and no API key/network beyond local loopback. This implements a narrow integration seam, not the whole AIDM MVP.

## 2. Sources, authority and existing code 

Source A: **AIDM – Architecture & Execution v0.3**, especially its single player-facing DM, 1 Meta Service / 2 HTML / 3 DM / 4a–i orchestrator boundaries, first talking-application milestone and proposed request/result envelopes. That source remains a planning proposal; BON's details here are not claims of previous approval.

Source B: **Golden Braid Engineering Standards** §§6–9 (testing, documentation, build identity, SDLC), §12 (approved .env precedence/secure settings) and §13 (logging/observability); **Architecture Standards** v0.1 (cohesion, explicit interfaces, replaceable adapters and authoritative state outside prose).

Source C: **GitHub glade90/aidm/main** , inspected 18 November 2026. The aidm Python package, aidm/config.py with load_config, aidm/test_runner.py, and pyproject.toml already exist. Airtable marks repository/config/logger foundation Build Stories complete, but implementation imports and integrations must be verified against the developer branch/merged code rather than assumed from Story stage alone. Reuse, do not duplicate.

## 3. Component authority and boundaries 

**Component** |  **Owns** | **Must not own**  
---|---|---  
Meta Service (DES-013)  | Startup/config assembly, lifespan, service registration, health/readiness, HTTP transport adapter, shared logging/correlation, clean shutdown, safe errors | Combat rules, world mutations, hidden map, LLM persona/prompt, dispatcher routing policies, HTML design  
HTML Interface (DES-014) | Player presentation and local browser interaction  | Game state authority or backend service lifecycle  
DM (DES-015)  | One persistent player-facing conversational identity, interpretation, narrative, model API boundary | Direct HP/dice/geometry mutation or server startup   
Dispatcher (DES-016 / DES-033)  | Registered command/tool selection, validated delegation envelopes and response statuses | Service creation, browser rendering or hidden global state  
Bookkeeper / Rules / Geometry / Combat (later DES) | Authoritative state, rule results, exact geometry and ledger | Ad hoc writes from Meta/DM; not required for first mock flow   
  
Meta Service manages **process/resource lifetime** , not an always-running model thought loop. The server may remain alive while idle, but LLM requests happen on demand; there is no background token generation simply because the application process is open.

## 4. Architecture and runtime flow 

Local browser/client (DES-014) → HTTP adapter (Meta) → DM interface (DES-015; fake initially) → dispatcher/tool boundary (DES-016; fake initially) → registered deterministic mock tool → structured result → DM/player-safe response → client. Startup connects the real configuration and logging services, then registers adapters; dependency injection makes fake services available in tests.

Use a single local Python process. **Framework decision (18 November 2026): BON selects FastAPI as the AIDM HTTP/API adapter and Uvicorn as the ASGI server** , after Project Owner delegated the choice (familiar with Flask but open to BON's recommendation). The rationale is typed request/response validation, automatic interactive API docs, straightforward async I/O, and future streaming/WebSocket support. Flask remains a sound simpler alternative but need not be introduced as a second server. This is a **project-specific** transport choice, not a Golden Braid-wide mandate. Keep the service registry, domain operations, DM and dispatch contracts independent of FastAPI; no CrewAI or background model loop. Do not split into microservices, job queues or subprocesses for the first increment. Avoid premature streaming implementation.

## 5. Startup, readiness and shutdown contract

  1. **BOOTSTRAPPING:** Determine runtime mode and load validated settings once through existing load_config. A development-mode .env is optional; process environment overrides it; required secrets are only checked when an enabled capability actually needs them. No secrets in diagnostics.
  2. **INITIALIZING:** Obtain central build VERSION/full SHA/build type from DES-030.1 when available; initialise shared technical log facade from DES-035.1; create correlation-ID context, instantiate service registry and register approved adapters (fake tool first). Do not reimplement either shared service.
  3. **READY:** Only report readiness after mandatory local dependencies are valid and HTTP dispatch can accept requests. Optional absent components should be reported as unavailable/degraded without faking service health.
  4. **SERVING:** Accept local requests with bounded timeouts, clear response statuses and request correlation; isolate each request's context and errors. Idle time does not invoke an LLM.
  5. **STOPPING/STOPPED:** Stop accepting new work, allow in-flight work to finish or time out, release owned resources and flush the logger. Repeated stop is safe; do not try to persist game state until Bookkeeper has defined its contract. 
  6. **FAILED:** On invalid required configuration, missing mandatory service or unrecoverable startup error, return a nonzero exit/failed startup with safe diagnostics and no false READY status. Individual request failures return a controlled response, not a crash of the Meta Service. 



Idempotent start/stop and lifecycle-state transitions are important; no mandatory plugin platform, self-restarting supervisor, cloud deployment or recovery service in this first increment. DES-040 will govern operational deployment/backup/recovery later. 

## 6. Minimal interfaces (provisional; coordinate with DES-014–016) 

**Composition interface:** create_app(settings=None, dm=None, dispatcher=None, logger=None) returns an application instance with registered dependencies, no network activity at module import time; lifecycle is explicit. start(), stop() or equivalent ASGI lifespan hooks are thin wrappers; names are design candidates to ratify with developers.

**Status:** HTTP GET /health (liveness and ready/degraded state, without secrets); GET /status (safe build/version identifier, registered capabilities and status). Avoid revealing prompts, credentials, internal map data, filesystems or provider configurations. Where DES-030.1 source identity is not available, show UNKNOWN instead of guessing.

**Player request seam:** provisional POST /api/turn request including optional/newly allocated session_id, player text and correlation_id. Result status from known envelope vocabulary (COMPLETED, NEEDS_PLAYER_INPUT, BLOCKED, NEEDS_RULING, ERROR, HANDOFF), player-safe message, permitted structured tool result/event references and correlation_id. A mocked implementation must report what truly happened: a mock attack tool is not an authoritative combat outcome. DES-014/015/016/033 will own final schema and path, which may be revised before implementation.

**Service registry:** Explicit names, callable/contract, health and permissions; duplicate names/unknown tools fail safely; allowed tool inventory is injected, not inferred from arbitrary Python imports. Replace test mocks with real components without changing the Meta Service's core lifecycle code.

**Session policy:** The Meta Service may carry a short-lived opaque session/request identifier and propagate correlation. Future conversation continuity belongs to DES-015; durable campaign/character/world history to DES-017 Bookkeeper. Do not store canonical session/world mutations in a Meta-local cache.

## 7. Error handling, timeouts, security and telemetry

One request failure should not terminate the local runtime. Use structured failures with status/correlation and no raw exception traceback in player-facing HTTP output. Log internal failures with the shared logger and build identity. When a tool or provider is unavailable, respond ERROR/BLOCKED or a genuine fallback, never invent a successful action. Avoid retrying any state-changing action without its later idempotency contract. Enforce simple local-only origin/bind by default; authentication/network exposure beyond loopback requires separate design. Timeouts/config come through DES-034.1; no real API keys needed for mock route. Console/log messages must not print raw prompts, hidden domain content or secrets.

Propagate correlation IDs to every request, service/tool call and returned status. DES-035.1 owns technical log formatting, rotation and severity; DES-035.2 owns advanced prompt/token/JSON replay telemetry when selected; Bookkeeper and player journal remain separate authoritative/event projections. Do not add alternative log files or emit duplicate log records from multiple factories.

## 8. Tests and design acceptance

Test locally, deterministically and offline: create/start/stop, ready/failed startup, no import-time I/O, existing config loader injected, logger integration, duplicate tool registration, mock request success and failure, correlation through mock chain, safe health/status fields, no hidden/secret output, no LLM call while idle, timeouts/cancellation and repeated stop. Use source-colocated test/ and the established aidm.test_runner reporting workflow. When UI/DM/tool components are introduced, add a single integration test: browser/request → Meta → mocked DM/dispatcher/tool → truthful response. Real LLM integration is a later Story under DES-015, not a DES-013 acceptance prerequisite.

## 9. Build decomposition and priorities (proposed)

**013.1 — Technical / COSTA / estimated 1h:** FastAPI/Uvicorn local runtime composition, start/stop, lifecycle and service registry, reuse load_config, logger and build identity, GET /health and GET /status, safe errors and tests. Developer TEST then Complete/ALEK, no BON UAT. **Required developer explanation:** before coding, tell Project Owner in plain language what modules/classes/endpoints will be written, why each exists, how FastAPI routes and Uvicorn server relate to the Python application, and how to start/stop/test. At completion, walk through the code and live /health and /status demo, explain tests and integration limitations; record evidence and handover in Release Notes.

**013.2 — Functional / DAVOS / estimated 1h:** FastAPI POST /api/turn → typed/Pydantic request → injected mock DM/dispatcher/tool → validated player-safe response, no actual combat or authoritative HP mutation; safe failure cases and independent BON UAT written upfront. **Required developer explanation:** before coding, show the planned request schema, fake adapters, changed files, expected response and why the mock does not count as real combat; after coding demonstrate /docs, successful mock call, invalid input and error cases, annotated execution flow and test/UAT evidence in language understandable to a Flask-experienced developer new to FastAPI. Record explanation and handover in Release Notes. Functional BUILD/TEST → BON UAT → Complete/ALEK.

Build Stories 013.1 and 013.2 already exist in Airtable, classified Technical and Functional respectively, both in **Project Backlog / Unprioritized** with no Sprint/Iteration allocation. COSTA and DAVOS are proposed implementers; ALEK owns selection and capacity. Both have explicit pre-build plain-English explanation and post-build walkthrough acceptance criteria. AIDM-DES-013 Design is **Complete** on Project Owner approval; implementation remains separate. DES-014–016 and real model integration retain their own independent Stories.

## 10. Decisions for Project Owner and coordination

**Decision confirmed 18 November 2026:** Project Owner selected **FastAPI + Uvicorn** as the AIDM project HTTP transport/server, accepting BON's recommendation despite prior Flask experience. Local Meta Service remains one Python process, explicitly started/stopped, with injected adapters and no idle LLM. Meta owns the FastAPI transport, not DM routing or game-state authority. First increments expose GET /health, GET /status, POST /api/turn and development /docs. Final player schema and integration contracts remain coordinated under DES-014/015/016/033. **Project Owner approved the whole DES-013 design and directed its closure on 18 November 2026.** No live runtime implementation, real LLM, streaming, deployment or authentication is thereby claimed.

**Source links:** AIDM – Architecture & Execution; Golden Braid Engineering Standards §§8, 9, 12, 13; Architecture Standards v0.1; GitHub glade90/aidm main. This document does not supersede those authorities or invent approved platform technology.

**Change History:** 2026-11-18 | BON | v0.1 drafted against existing foundation Stories, Engineering Standards and live GitHub tree. 2026-11-18 | Project Owner | Design approved, FastAPI + Uvicorn confirmed, DES-013 closed; both existing Build Stories held Project Backlog / Unprioritized and extended with developer education/handover acceptance criteria. **Approval:** Initial Meta Service design accepted; downstream implementation subject to separate developer testing and Functional BON UAT.

# AIDM-DES-014.1 — Browser chat

**Classification:** Functional · **Developer:** DAVOS · **Sprint/Iteration:** 2 / 2.2 BUILD+TEST, BON UAT in 2.3.

**Current state (28 December 2026):** the page now plays real battles: choose a battle, start it, and declare actions in ordinary language for the party or one character. With `AIDM_LIVE_LLM` on, a live model interprets, plans and narrates; Python resolves everything. The sections from "The first increment" to "Known limitations" describe the original stub page of November 2026. It still answers when no battle is running. Later additions are described at the end.

## The first increment (November 2026)

Run **one** existing Meta/FastAPI application, open a small chat page, and send the approved synthetic combat phrase. The browser calls only the existing Meta `POST /api/turn`, not Combat or a new UI backend.

### Start on PEQUOD (Windows / Git Bash)

```bash
python -m pip install -r requirements-dev.txt
python -m uvicorn aidm.web.app:create_chat_app --factory --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000/chat**. Use this exact sample first:

> I swing my sword at the orc.

A successful response begins **“Simulation only: the combat intention was received”** and explicitly states that no dice were rolled, no damage was calculated and no hit points or world state changed. `BLOCKED` for unknown messages is expected in this deliberately limited prototype. Press **Ctrl+C** to stop the local server. No paid API token or `.env` is needed for the fake agents.

## Architecture and ownership

```text
Browser /chat (HTML + chat.mjs + client.mjs)
    |
    | POST /api/turn (existing endpoint; same origin)
    v
Meta Service (COSTA DES-013.1; DAVOS DES-013.2 HTTP seam)
    |
    | InternalRequest {capability=dm, operation=player_turn,
    |                  message, session_id, correlation_id}
    v
DungeonMasterAgent(Braider) (DAVOS DES-015.2)
    |
    | make_child_request: new request ID, same correlation/session,
    | original player text, trusted encounter fixture
    v
CombatAgent(Braider) (COSTA DES-004.1; injected handle method)
    |
    | InternalResult {status, safe_summary, simulated=True,
    |                 combat_resolved=False}
    v
DM stub re-envelopes against parent request ID, retaining safe text/status
    |
    v
Meta safe TurnResponse -> browser text node
```

**The browser never talks directly to Combat**, chooses an agent, interprets dice, stores HP or acts as Bookkeeper. The Meta service is the only HTTP boundary. The Combat stub makes a fake model invocation and returns an approved static summary, not an executed hit. The inherited DM Braider model is deliberately never invoked.

The factory `aidm.web.app:create_chat_app` uses the existing `aidm.meta.http.create_app` and `ServiceRegistry` and adds a local `/chat` page and `/static/*` asset mount **on the same FastAPI app**. It is an assembly/composition root, not a second server or endpoint for game actions.

### Files and why

- `aidm/web/app.py` — compose existing Meta app and injectable real stub DM/Combat, serve `/chat` and static assets; fake models/encounter are trusted synthetic startup fixtures, not player JSON fields.
- `aidm/web/static/index.html` — semantic chat transcript, textarea, Send and working indicator.
- `aidm/web/static/chat.css` — simple responsive mobile/desktop styling and focus indications.
- `aidm/web/static/client.mjs` — one isolated, mockable `POST /api/turn` fetch client; one browser-tab session ID and a new correlation ID for each turn; safe error handling and reply-ID checks.
- `aidm/web/static/chat.mjs` — DOM wiring and pending-state guard to prevent duplicate sends; ordered history; keyboard Enter/Shift+Enter; **textContent only** for player and server text. No HTML injection.
- `aidm/web/test/test_web_chat.py` — offline FastAPI TestClient exercise of actual Meta→DM→Combat chain with spy, status/ID verification, blocked/clarification/unavailable/handler error, no leaked proposals and static assets.
- `aidm/web/test/chat_client.test.mjs` — **separate** offline browser-client/DOM checks using Node's built-in `node:test`; fake `fetch`, no npm libraries, HTTP server, Combat or network.

To honour the accepted UAT text, the narrow DM fixture now recognises `I swing my sword at the orc.` as well as the prior exclamation mark or no final punctuation. It **forwards the exact message unchanged** and is *not* a general grammar parser.

### Why session IDs originate in this browser prototype

BON's original design anticipated a server-issued opaque session ID, but the accepted `TurnRequest/TurnResponse` from DES-013.2 currently **only echoes** the client's session ID. To avoid changing that approved interface during a browser-only Build, `ChatApiClient` creates a random opaque session ID once per live browser page and verifies the returned echo. Each submission gets a fresh correlation ID. These IDs do not establish authentication, persistence, a server-side session or canonical game state. Refreshing the page begins a new in-memory session. Server-issued session negotiation is deferred to a future contract change.

### Tests and verification

```bash
python -m pytest aidm/web/test/test_web_chat.py aidm/dm/test/test_dm_agent.py -q
python -m aidm.test_runner
node --test aidm/web/test/chat_client.test.mjs
```

Run the JavaScript command if Node.js is installed; it is independent of the Python test runner and **does not count toward Python coverage**. Browser manual inspection and BON independent UAT are also separate.

BON's Functional UAT A–G: open `/chat`, submit the period-ending scripted phrase; verify one browser POST to `/api/turn`, actual DM/Combat call spy and safe synthetic output; make two sequential turns with same session/different correlation; attempt unsupported/blank text, stop/restart backend after page load, verify recovery; paste markup-looking input and confirm it is *text*, not HTML; check keyboard and mobile width. Automated Python tests verify the actual contract behind the page; Node tests verify mock-fetch/DOM pending/safety. Actual human browser UAT is still required.

## Known limitations

No real DM LLM or autonomous intent selection, no combat rolls/HP or authoritative state, no conversation memory or persisted session, no login/multiplayer, no streaming or rich dice/map UI. Current stub supports only the approved synthetic combat statement; unrelated requests are safely blocked. The browser has no offline fallback after a server outage, but it remains usable and reports the error safely; restarting the local server permits another attempt. Real combat has since been connected behind the same DM/Meta contract ([Human-driven combat](HUMAN_COMBAT_ROUNDTRIP.md)).

**Workflow:** DAVOS developer BUILD+TEST → BON independent Functional UAT Testing in Iteration 2.3 → Complete/ALEK after BON accepts and Owner confirms combined actual hours. Never count the earlier DM-stub Technical tests as this Functional UAT.

## DES-014.1.3 — Active character speaker (combat prototype)

The chat speaker selector offers Party (the existing collective declaration mode) and the living, non-withdrawn human-controlled characters of the current encounter. The server obtains the roster from authoritative encounter state, not from browser-supplied character names. Party is the initial selection and is restored on encounter replacement. Changing selection is a local presentation operation; it neither submits a turn nor starts initiative. This is prototype session/party membership validation, not production authentication.

An ACTION or DECLARE can carry an optional `speaker_actor_id` alongside the unchanged utterance. Meta validates the shape and restricts the claim to encounter actions; DM forwards it, and Combat validates membership and human control under the encounter lock before any model or engine action. Selected-character context resolves first-person references to that actor. The selected-character proposal is scoped to that actor's row in the pending party declaration; accepted rows for other characters remain unchanged. Initiative is not rolled until the complete party plan is ready. Party mode remains the way to issue a collective declaration or direct multiple PCs. No selector or read-only dialogue changes combat state.

Successful responses may carry validated `player_speaker` and `response_speaker` identities (stable actor ID plus display name). A selected-character information response can be attributed to a current NPC when the model supplies a permitted reply actor. NPCs cannot impersonate human speakers. The browser captures identity at submission, retains each historical label, uses the returned validated reply attribution, and renders all text as plain text. Trace comments preserve the submitted and returned speaker IDs. A reply to a preceding submission is not relabelled when selection changes. Receipt/recovery integration with the separate pending-turn story must preserve these optional fields too.

NPC commands and standing orders were added by DES-004.3.13 ([conversation routes](READ_ONLY_COMBAT_QUERIES_DES_015_5.md#current-routes)); this increment supplied the identity/context and reply attribution seam, not an alternative authority path or a fabricated acceptance of an unexecuted command. Tests cover the real offline Meta/DM/Combat route with a controlled model transport, forged identities, scoped drafts, read-only NPC responses, Party mode, and mock-browser selection and pending attribution. Live model/browser acceptance remains BON's responsibility.

## DES-018.2.2 — GeoViewer battlefield beside the chat

On screens wider than 900 px the page is now two columns: the conversation (unchanged) on the left, and the **GeoViewer** on the right, with an empty panel below it reserved for future character statistics. On narrower screens the viewer stacks above the conversation. The viewer is presentation only: it draws the optional `geoviewer` block that the existing `POST /api/turn` combat reply now carries, and the page still sends game actions only through that endpoint. The one addition to the browser's requests is read-only counter art, `GET /assets/counters/{name}.webp`. Three.js is vendored under `aidm/web/static/vendor/three/` because the Content-Security-Policy allows scripts from this origin only. The contract, privacy rules, colours, camera, extension points, tests and limitations are in `docs/GEOVIEWER_DES_018_2_2.md`.

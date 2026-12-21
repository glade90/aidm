---
title: "AIDM - HTML Player Interface"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-18T14:11:07Z"
updated: "2026-11-18T14:11:07Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM - HTML Player Interface

**Design Story:** AIDM-DES-014 · **Initial minimum contract, v0.1:** 18 November 2026 · **Owner:** BON · **Status:** Proposed design, for Project Owner acceptance. Designed for early prototype use, not the final AIDM player experience.

## 1. Goal

A small generic browser chat interface for interacting with one player-facing Dungeon Master. Keep the HTML/UI reusable when backend services are replaced or expanded. During the combat-first prototype the browser must reach the **Combat prototype through the stub Dungeon Master** ; the Combat Agent/Orchestrator must not communicate with the player browser directly.

## 2. First-version layout and behaviour

  - **Chat history:** A readable scrolling transcript of player and DM messages, ordered as received. No visual adventure-specific formatting required.
  - **Player input:** A plain text box and Send control; enter text, submit and display the player message. Prevent unintentional duplicate sends while a turn is pending.
  - **DM response:** Display the player-safe text received from the backend, plus concise clarification/error statuses when applicable. A combat reply is presented simply as the DM response, not as a separate specialist chat persona.
  - **Session:** Keep the server-issued opaque session identifier for subsequent turns within the active browser session; do not invent durable cross-session history in the browser. For the prototype, start/restart can be minimal and explicit.
  - **Application status:** Show a minimal readiness/working/error indication based on existing Meta Service /health or /status and pending responses. Avoid claiming the game is running when the backend is unavailable.
  - **Presentation:** Simple responsive HTML/CSS/JavaScript, keyboard usable, legible, safe text rendering without HTML injection. Avoid frontend framework commitment absent evidence of need.



## 3. Authoritative request path — core requirement

**Browser player chat → FastAPI Meta Service (DES-013, provisional POST /api/turn) → DungeonMasterAgent stub (DES-015.2) → injected Combat prototype/Combat Orchestrator interface (initially DES-004.1 CombatAgent stub; later real combat) → same DM stub → Meta Service response → browser DM message.**

The UI calls only the Meta Service HTTP interface; it does **not** invoke CombatAgent directly, understand combat rules, select an orchestrator, construct the specialist's tools, commit game state or parse model output. The DM stub owns the player-facing handoff. Its initial delegation may be scripted/fixed for the known combat scenario; the eventual DM LLM-driven selection is a separate later design.

**Separation for development:** DES-013.2 owns the existing HTTP /api/turn fake DM/dispatcher seam. That dependency should accept the existing DES-015.2 stub DM and DES-004.1 Combat stub via injection without a new route or a second server. DES-014.1 owns browser presentation and its HTTP client. DES-015.3 separately proves the same stub-to-combat relationship from a CLI; do not make the CLI an intermediary for the browser.

## 4. Minimum API contract (reuse the existing seam)

The frontend sends a player text turn with an optional/returned session identifier to the Meta Service and receives an explicit result status, player-safe DM text and session/correlation references as available. The exact JSON fields will use the agreed schema from DES-013.2 and DES-033, **not a second UI-specific request model**. Handle COMPLETED, NEEDS_PLAYER_INPUT, BLOCKED and ERROR gracefully; additional statuses can be rendered generically. Retain one correlation per turn so responses are associated with the right input. No state changes occur through browser local logic.

## 5. Acceptance demonstration

  1. Start the single local AIDM Meta Service and open the chat page in a desktop or mobile browser. Initial network calls stay on local/dev host as configured; no paid LLM API key is required.
  2. Enter _I swing my sword at the orc._ The browser sends one request to the Meta Service, which invokes the stub DM, which invokes the injected Combat prototype. The returned simulated combat narrative displays as the DM's response. No direct UI-to-Combat call and no actual HP/dice mutation is falsely claimed by the mocked chain.
  3. Enter a second message; retain the session ID while correctly associating each request/response. Previous messages remain visible in the running page.
  4. Demonstrate a clarification/blocked response and an unavailable-server/tool failure; show readable messages rather than raw tracebacks, and permit retry after recovery.
  5. With a mock HTTP response, the browser can also be tested independently of a working Combat prototype, proving the UI does not depend on combat details.
  6. Show the implementation dependencies and boundaries to the Project Owner before coding and an annotated working walkthrough on completion; use the established Functional Build BON UAT flow.



## 6. In scope / Out of scope

**In:** generic browser chat, minimal session propagation, DM reply, loading/health/error presentation, calls to the existing Meta Service HTTP interface, acceptance demonstration passing through stub DM to injected Combat prototype.

**Out:** map and cartography views, character sheets, combat controls/dice animations, inventory UI, multiple agents talking to the player, standalone chat memory service, real DM personality/model, new server/HTTP API, multiplayer/accounts, persistence beyond the backend's current capabilities, streaming audio/video and elaborate visual theming.

## 7. Delivery and future expansion

**New Build:** AIDM-DES-014.1 — Build Generic HTML Chat Client for Stub-DM Combat Prototype (Functional). It consumes the approved Meta Service APIs; relies on DES-013.1/.2 server/transport and the DES-015.2/004.1 stub chain for full demo. The initial UI may be developed and tested with mock HTTP responses while these dependencies are completed. No separate browser-to-Combat wiring or additional service is required.

As richer capabilities become available (Cartographer maps, character sheet, inventory, dice reports, stateful conversation and real Combat), extend the player interface under new Design/Build Stories. Keep the browser boundary stable where practical: it presents player input and safe DM/backend response, rather than becoming a game engine.

**Related designs:** AIDM - Architecture & Execution v0.3; AIDM-DES-013 Meta Service design and DES-013.2 /api/turn; DES-015 DM principles + DES-015.2 stub; DES-016 request dispatch register; DES-033 shared message contracts; DES-004 Combat Agent; DES-015.3 CLI prototype.

**Change history:** 2026-11-18 — BON — v0.1 minimum generic HTML chat and explicit browser→Meta→stub DM→Combat prototype→stub DM→browser requirement, confirmed by Project Owner.

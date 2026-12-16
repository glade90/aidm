# Patch 0.3.5.6 — intention simplification and local turn trace

Owner direction: no redesign of Meta, DM, CB01, CB02, CombatEngine or Geometry.
No SQL changes. Preserve the exact 0.3.5.5 mechanics and existing safety boundaries.

## Simplification

- DM remains the existing semantic router/read-only responder, but at a whole-party
  declaration it no longer vetoes an intended order with its own clarification.
  CB01 owns combat clarification. DM INFORMATION/UNKNOWN are read-only.
- Delete the special stationary-attack shortcut and actor-name regex draft gate.
  A new explicit CB01 row may replace its provisional row; automatic repair and
  inheritance cannot rewrite a prior explicit choice. Unaffected rows remain.
- Remove duplicate whole-plan validation in the planner; final acceptance and
  authoritative engine checks remain. Do not auto-accept a clarified order.
- Simplify versioned prompts and remove the obsolete ACTION_AFTER_REPAIR route
  prohibition. Keep current legal weapon/target, source authority, no secret
  enemy plans, pre-initiative validation and one attack economy.
- Share database-backed pronoun projection for DM, CB01 and CB05/LG02.
  Clarifications use names; ordinary queries and narration have verified facts.
- Suppress the stale pending prompt on information replies. The browser no
  longer appends a second question to the server's player-facing reply.

## Trace log — owner-corrected design

In the PEQUOD Control Panel (separate glade90/pequod repository, PR7), check
**AIDM HTML trace log** immediately below **AIDM live LLM (configured key/model
required)**. The checkbox defaults OFF. It applies on AIDM Start, Restart,
Deploy or Rollback using the existing service launch path; changing the box
does not stop or reconfigure a running game. The controller explicitly supplies
AIDM_HTML_TRACE=1 or 0. AIDM reads this host-owned environment setting at startup;
development mode only. No chat checkbox, browser request flag or dotenv opt-in.

A single timestamped standalone HTML report accumulates all valid submitted
user comments for that enabled service run, across encounters and sessions.
New service starts create a new report, preserving earlier reports.
Windows: `%LOCALAPPDATA%\AIDM\diagnostics\turn-traces`
POSIX: `~/.local/state/aidm/diagnostics/turn-traces`

Open the newest HTML locally and refresh as comments finish. One tab per
comment, chronological admission order (parallel requests may complete out
of order). Each tab contains:
- Original comment and correlation ID.
- Before position graph, captured from the existing authoritative spatial
  snapshot inside the session lock before dispatch.
- Vertical actual execution flow: clickable expandable call rows with
  input/output, errors and timing. LLM rows group rendered instructions,
  request, response, extracted proposal, receipts and domain validation.
  Nested/parallel call start order and thread names are shown, not a fabricated
  serial sequence. Large payloads are collapsed; omissions/caps are explicit.
- After position graph, captured under the same lock after dispatch. Both
  use the same frame and scale, actual coordinates and verified footprints
  where available. No fabricated graph for comments without an encounter.

Instrument existing Meta/DM/session/planner/validation/engine/geometry
boundaries and provider transport. This is not an exhaustive Python profiler.
No additional model calls, dice, movement commits or game-state mutations.
Valid comments refused before dispatch appear as rejected tabs; malformed
HTTP requests do not. START/RESET/VIEW_LOG without prose do not create tabs.
A timeout can leave the actual worker running; the completed report tab
appears when the worker finishes. Trace failures cannot retry game actions.

Reports contain private encounter and provider data; no report HTTP route,
no static serving and no raw report returned through the player API or panel.
Verify restrictive owner-only Windows ACLs on the local directory and
parents, same as DES-035.4. Do not share/sync or enter secrets in comments.
Large captures are bounded per turn. Escaping, credential screening, exclusive
temporary files and atomic replacement protect the report. Retention is
operator-managed; delete old reports after use. Unchecked launch writes no
new report. Existing one-shot JSONL audit remains independent.

## Acceptance

Offline regression checks deterministic behavior and capture fidelity with
transport doubles. It cannot prove language understanding. Owner/BON must
exercise the failed Round 4 utterances through the actual 0.3.5.6 production
routing and configured live model, examine the HTML tabs, and repeat varied
legitimate intentions. Do not mark DES-018.7 accepted on mocked output.
Prior delayed-missile precedence, timeout reconciliation and live latency
remain separate open issues. Do not release/merge without the exact-source gate.

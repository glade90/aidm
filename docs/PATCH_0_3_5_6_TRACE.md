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

## Trace log

On PEQUOD open the existing chat in a local loopback development browser.
The checkbox **Trace log (private HTML on PEQUOD)** is unchecked initially.
Check it, then submit a comment normally. Each checked comment creates one
timestamped standalone HTML report after the actual worker completes.

Windows: `%LOCALAPPDATA%\AIDM\diagnostics\turn-traces`
POSIX: `~/.local/state/aidm/diagnostics/turn-traces`

Sort by modified time and open the latest HTML in a browser. The report has
a numbered tab for each recorded call (actual call-start order); click to see
input and output. LLM tabs group actual rendered instructions, input/wire
payload, provider response, extracted proposal, receipt and domain validation.
Deterministic tabs include selected boundaries: Meta, DM, declaration,
plan context, binding, validation, independent plan, engine decisions and
commands, movement/geometry commit, and final result. This is not an exhaustive
Python profiler. Large sections expand on demand. Limits and omitted
sections are explicit. Parallel call order is arrival order, not a claimed
serial execution sequence. No new provider calls, tools, dice or state writes
are introduced by tracing. The existing restricted JSONL provider audit stays.

Only a loopback development request can opt in. Reports are NOT returned by
the player API or hosted under /static. Remote phone requests do not enable
this diagnostic. Ensure the Windows local trace directory and parent ACLs
are owner-private (same requirements as DES-035.4); never use a synced or
shared directory. Model/player data is escaped as text, script disabled,
credential patterns omitted, file capture bounded. Do not enter secrets in
comments; delete reports after diagnostic use. Turning the checkbox off stops
new captures; it does not delete earlier reports. Existing HTTP timeouts are
unchanged; a report for a timed-out worker appears only if the actual worker
finishes. A diagnostic failure does not retry or change an action.

## Acceptance

Offline regression checks deterministic behavior and capture fidelity with
transport doubles. It cannot prove language understanding. Owner/BON must
exercise the failed Round 4 utterances through the actual 0.3.5.6 production
routing and configured live model, examine the HTML tabs, and repeat varied
legitimate intentions. Do not mark DES-018.7 accepted on mocked output.
Prior delayed-missile precedence, timeout reconciliation and live latency
remain separate open issues. Do not release/merge without the exact-source gate.

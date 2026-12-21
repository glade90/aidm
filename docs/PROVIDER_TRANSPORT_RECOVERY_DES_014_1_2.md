# DES-014.1.2 — provider failure recovery
## Root cause
ESTER reproduced CB-06 on dd5dcc6 (17 Dec): nine actors, ROUND assessment.
Two of ten physical provider calls timed out without a response; eight other
calls returned aligned arrays of zeros with NEEDS_RULING rows repeating the
technical failure. The server spent 71.86 s and committed no round. The broad
CB-06 exception catch converted a missing transport response into per-actor
repair failures. Subsequent repair packets treated a network exception as a
source prerequisite, and recursively incorporated model-provided reason text.
This was neither a proven zero modifier nor a real missing rule.

## Contract
* Reuse the same serialized body (including schema, source context and repair
  scope if any) for one transient retry at the existing Responses adapter.
  Transport timeout, connection interruption, temporary DNS, HTTP 408/429
  and selected transient 5xx qualify. Permanent/unknown failures fail closed.
  Each physical call has its own provider receipt; logical attempt remains
  unchanged, and transport_attempt identifies original versus retry.
* Retry only within min(2 × configured per-call timeout, 30 seconds), using
  remaining time to clamp the socket timeout; admission guards apply to each
  physical call. The underlying synchronous urllib timeout is a socket
  timeout, not an interruptible end-to-end watchdog. No automatic command retry. In the accepted COMBAT-008 follow-up, CB-06
  batch calls default to 15 seconds per send (explicit configuration takes
  precedence); other calls retain 10 seconds and the ceiling remains 30.
  No modification of semantic attempt limits.
* Invalid wire/output envelope and actual evidence/contract violations remain
  on the bounded semantic-repair path. A genuine source ruling uses a fixed
  validation category; raw reason text stays in private provider diagnostics.
  Neither technical exception text nor invented zero effects enter the model's
  next rule context, combat ledger, journal or conversation.
* Before initiative the session returns BLOCKED / DEPENDENCY_UNAVAILABLE with
  the authoritative view and unconsumed decision token. Existing accepted
  standing rows/clarifications stay intact; uncommitted proposals are not
  authoritative. Resubmit only after confirmed failure, with a fresh request
  correlation. Standing initialization can be retried using idempotent START.
* After round acceptance, freeze at the unresolved checkpoint, retaining
  earlier commits and suppressing further actions. Do not replay the round.
  This story does not implement human-authorised checkpoint continuation.
* DES-014.1.1 (COSTA PR #101) owns pending/late result receipts and browser
  reconciliation. The integration includes that accepted work, #103 and #104
  on main a95b5df6 with DES-014.1.3 speaker identity, DES-014.1.1 outcome
  recovery, and the accepted DES-018.7.2 movement implementation. Receipt polls never submit
  a player speaker claim or a new declaration. They project the original
  request/result, and the browser verifies the recovered speaker against the
  original submission rather than the current selector. No deployment or
  merge is authorized by this integration.

## Regression evidence
Tests exercise actual injected Responses transport (not model semantics):
timeout then success, transport exhaustion then explicit clean declaration,
exact nine-actor batch payload identity, schema-only repair, real source
ruling, standing/round ledger preservation, dice/clock/HP/journal invariants,
mid-round frozen checkpoint, HTTP classification, and retry deadline/receipts.
No paid provider calls are required for deterministic regression.

## Integrated acceptance verification

ESTER independently passed seven controlled scenarios on the stacked #104
head 0c79e13; retain that evidence. The integrated candidate retains the
standalone transport and batch tests, adds a real Meta→DM→Combat/provider
transport timeout crossing the HTTP deadline plus verified NPC reply receipt,
confirmed precommit failure and same-token resubmission, and checks original
speaker retention, stale/malformed identity rejection, no new trace comments
for receipt polls, and no duplicate state/dice/journal changes. The browser
also verifies manual receipt recovery after selection changes. The owner has accepted ESTER’s UAT and authorized Ready for Release;
ALEK owns the final exact-candidate release gate. No intentional disruption
of the live provider.

## 21 December 2026 — release integration

PR #103 merges current main (a95b5df6) into dd5dc877, retaining the
stacked #104 changes. PR #111’s unique integrated HTTP transport test is
retained alongside main’s non-transport late reply test; its older browser,
trace and movement implementations are not reintroduced. Speaker metadata
is preserved on successful and blocked responses, including receipt readback.
The existing collective destination-step direct transport path (DES-018.7.2)
retains its accepted two-attempt tactical procedure; this story’s shared
Responses retry does not redesign that separate path. No whole-turn wall-time
guarantee or persisted receipt across restart is asserted.

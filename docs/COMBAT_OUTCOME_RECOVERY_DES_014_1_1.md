# DES-014.1.1 — Browser recovery of late combat outcomes

## Root cause and scope

The default Meta HTTP wait is 30 seconds (`AIDM_REQUEST_TIMEOUT_SECONDS`).
A typed combat request is shielded at that boundary: the actual worker can
continue after the 504/TIMEOUT response. Meta already rejects same-session
requests with BLOCKED/TIMEOUT while the original worker is active. Before
this story, the browser displayed an unknown outcome and required the
operator to repeatedly use View full combat log. The original declaration
must never be reissued merely because the HTTP wait expired.

This story leaves the deadline, server worker registration, provider
retry policy, combat rules, and deterministic state ownership unchanged.
COSTA's DES-014.1.2 owns provider/transport failure classification and
recovery; provider latency is a separate dependency, not masked here.

## Browser behavior

- Normal successful turns follow the existing path without any extra reads.
- A correlated Meta 504/TIMEOUT (or BLOCKED/TIMEOUT from a combat action)
  enters a pending recovery display. The previous authoritative clock,
  HP, journal and decision are retained; send, start, reset, selector and
  additional log requests remain locked until recovery completes.
- Poll only the existing Meta POST /api/turn VIEW_LOG with the same session
  and encounter, a fresh read correlation and cursor zero. No action ID,
  player prose, decision token, or mutation is sent. No provider calls.
  A pending BLOCKED/TIMEOUT is not an empty authoritative journal. Retry
  serially at two-second intervals, at most 60 attempts and at most
  120 seconds of automatic recovery (individual reads bounded to 10s).
  Automatic reads omit the trace key: retain the original comment/graph,
  not a swarm of synthetic comments.
- A validated read of the same encounter must not regress version, log
  cursor, round or previously available clock. It restores the full
  journal without duplicates along with current HP, clock, phase,
  terminal/pause state and next decision. The chat explicitly identifies
  recovery, not an additional action. A successful read may be unchanged
  (e.g. a failed declaration or clarification); never infer a round from
  passage of time. Do not fabricate the original lost narration.
- On budget exhaustion, failed/invalid read or unverified transport error,
  retain the last verified state and keep mutations locked. The manual
  View full combat log control is available when automatic recovery ends.
  Only successful authoritative readback unlocks an uncertain declaration.
  A verified rules pause is still a pause; no automatic replay/reset.
  Existing uncertain RESET requires explicit START re-sync if its
  encounter ID changed; this story does not introduce auto-reset.

## ESTER / ALEK handoff

Controlled evidence uses actual Meta worker and CombatSessionService with
an injected wait and fixed dice, with trace off and on: 504, pending
BLOCKED/TIMEOUT reads, release worker, read the exact committed round, and
repeat read to prove journal/HP/clock/token/dice and no duplicate action.
Node tests verify pending UI, trace suppression, same-encounter and
nonregression checks, read cancellation and bounded failure/manual
recovery. No paid model call or PEQUOD change is required for these tests.

For independent validation, isolate the exact candidate; do not lower
production timeouts or intentionally disrupt a real provider. Observe a
normal combat round with configured deadline and then reproduce the delay
using the controlled injection. Verify the previous display remains
explicitly last verified while waiting; the original declaration is sent
once, exactly one initiative/clock advance is committed, the log has
no duplicated entries, and the next declaration uses the new token and
version. Trace on: no automatic read comment tabs. Expired recovery must
leave send/reset/start locked until a successful read; a rules pause must
remain a pause. Actual configured provider timing is not established by
offline tests.

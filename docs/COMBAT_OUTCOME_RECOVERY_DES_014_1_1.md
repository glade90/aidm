# DES-014.1.1 — Combat latency and authoritative outcome recovery

## Root cause

The configured Meta HTTP wait defaults to 30 seconds. Shielded typed combat workers deliberately continue after that deadline: cancelling the HTTP wait does not undo committed actions. The browser previously treated the 504 as an unknown outcome, and its manual VIEW_LOG could only retrieve the current snapshot, not prove which declaration produced it or restore the original DM response. A read racing an unreceived request could incorrectly clear uncertainty. The 18 Dec trace cited in the story reports an 80-second CB-06 retry sequence and a 95.7-second Meta result; provider/transport recovery and ordinary round latency are separate DES-014.1.2/CB-06 work.

## Resolution

- Keep the same POST /api/turn and configured request/provider deadlines. The existing per-session pending-worker guard remains authoritative; no action retry, extra gameplay/LLM calls, or combat-rule changes.
- Meta retains one latest ACTION/DECLARE task receipt per session (256 sessions maximum, process-local). VIEW_LOG with the original correlation and encounter ID is a read-only receipt check: PENDING while the worker is running, RESOLVED with the exact original allowlisted result, or UNAVAILABLE if verification is impossible. A subsequent mutation invalidates the old receipt. Other sessions/encounters/correlations cannot read it. Receipts do not survive process restart.
- The browser shows an explicitly stale clock and pending status, disables actions and reset, and polls for the original outcome every 2 seconds, up to 30 attempts. It never reissues the declaration. Upon verified completion it applies the returned journal delta, HP, clock, version and next decision, and displays the original narration once. An explicit journal read can recover the same receipt after the polling budget. If the receipt cannot be verified, read-only journal inspection is possible but cannot unlock further play automatically.
- Receipt checks do not create gameplay dispatches or extra live trace comment tabs. Existing START/RESET re-sync remains unchanged. A worker whose result cannot be safely projected is not considered a successful recovery; investigation is required.

## Verification

Controlled browser tests exercise late completion, stale/mismatched/unavailable receipt, manual inspection, blocked action/reset, one narration, journal delta and updated clock/HP/token. A real deterministic whole-party round is deliberately delayed past the HTTP deadline, with/without live HTML tracing. Verify exactly one planning call, one initiative, correct dice consumption, identical journal/HP/clock on repeat receipt/full log, no other session or stale receipt leak.

BON PEQUOD: use exact candidate, configured model and unchanged deadline. Play ordinary live round (trace off/on) and record latency; on controlled late worker verify status changes to pending, no duplicate declaration or reset, and authoritative recovery. For natural long-running round, timeout alone must not be confused with a failed action. Review trace and journal against exact round. Do not merge without acceptance.

## DES-014.1.3 integration

The original boundary retains the verified submitted character ID. A receipt
returns original player/NPC attribution, not the currently selected actor.
The client stores the original speaker ID with the pending correlation and
encounter; receipt reads omit any speaker claim. A mismatched returned speaker
fails closed without advancing the verified view or enabling replay. Automatic
and manual receipt recovery render the actual NPC reply label when present.

The original trace continues to show its actual HTTP timeout (not NPC
dialogue); the late worker NPC identity is separately labelled on that same
comment, and receipt checks create no extra trace comments.

## Release integration (21 Dec 2026)

BON's standalone 6/6 UAT for d3c40eb2 remains the accepted functional
evidence. Merge current main 361675c9 into the original PR #101 branch.
The four overlapping files keep the original receipt and per-session worker
guard, the accepted character speaker fields and verified original speaker,
and the current per-comment trace facilities. The controlled tests cover
a real delayed whole-party round with trace enabled/disabled, late selected
NPC dialogue with a successful model response after the HTTP deadline,
no state or dice change during read-only polling, wrong-speaker rejection,
and correct original dialogue attribution after selection changes. No provider
retry policy, movement mechanics, deadlines or receipt architecture changed.
PRs #103/#104 are deliberately excluded; #105 is already part of main and
remains intact. Final integration belongs to ALEK.

# COMBAT-008 • CB-06 batch retry handling

## Reproduction

The S25 initialization trace `20261220-091941-a2f33177dfe9.html` shows TimeoutError on calls 1 and 7. Calls 2–6 returned NEEDS_RULING for all nine rows, echoing a technical failure that the host had supplied in repair_failures. Call 8 passed. The Round 1 packet in `Pasted markdown(2).md` has FULL_DAYLIGHT=true. The second call returned hit totals [0,0,0,-1,-1,-1,-1,-1,-1] and zero damage adjustments, but all nine rows repeated a technical failure as NEEDS_RULING. The validator correctly rejected the response. The proposed totals provide no evidence of a committed attack.

## Ownership and behavior

At 3b9fdfb, BatchModifierAgent.assess turned every invocation exception into a failed ruling for every pending row. It selected REPAIR by attempt number, even without a proposal. DAVOS #103 owns one bounded, identical-payload retry for transient transport failures and returns a typed technical failure on exhaustion. That retry retains the logical attempt, outstanding feedback, and accepted rows. No new retry loop runs in CB-06. #101 owns late client outcome recovery.

This follow-up keeps the original assessment reason until row validation supplies feedback. An incomplete provider envelope consumes a bounded output attempt and records a rejection. It neither adds technical text to the prompt nor erases prior feedback. A valid decoded batch is checked using existing deterministic rules. Only unresolved rows are sent again. The ledger receives a batch only when every row passes. On exhaustion, the attempt fails closed. Accepted rows are local to the current assessment, never reused across new encounters. Normal cadence remains one standing batch plus one per round.

## Verification

Run the focused cases from the candidate checkout.

```powershell
python -B -m pytest -q aidm/combat/test/test_combat_008.py aidm/combat/test/test_batch_modifiers.py
```

The controlled tests inject transient timeouts during initialization, Round 1 and partial repair, plus exhaustion and unusable envelopes. They compare physical request bytes, semantic attempt numbers, accepted effects and dice. The live smoke uses the configured provider, controlled nine-actor S25 fixture, test-only daylight rule, deterministic initiative and die. It checks all nine combined hit and damage totals and one resolved creature attack for each lighting state. An unchanged transient retry counts as another physical call. Only a repair matching the actual rejected IDs and feedback from the preceding validation is permitted. The smoke reports PASS WITH REPAIRS separately from PASS CLEAN. Review all reported repair reasons for unnecessary loops. A repeated normal batch, mismatched repair, invalid retry, unresolved row or incorrect applied adjustment fails the smoke.

```powershell
python -B -m aidm.combat.test.live_combat_008 --approve-live
```

BON should repeat only UAT06 and UAT08 on the integrated candidate. Retain UAT01–05 evidence. UAT07 remains deferred to DES-001.7.11 in iteration 4.10. Owner acceptance is pending.

For diagnosis after a single lighting case fails, append `--daylight on` or `--daylight off`. The default still exercises both. Each WIRE line measures the original provider send, including response reading and wire decoding. Errors include the exception class and HTTP status or underlying URL error class where available. Transport exhaustion fails the case without a semantic repair. A single-case run only verifies the selected lighting state.

## Live timeout evidence

PEQUOD at d14115b9 recorded TimeoutError at 10,407 ms and 9,875 ms on the identical daylight standing packet. Neither send reached validation. The previous 10 s default allowed about 20 s total. CB-06 batch requests now default to 15 s per send with one transient retry inside the existing 30 s ceiling. This is a per-invocation budget. The adapter checks remaining time before sending and rejects late results. Socket waits can overshoot slightly. Explicit timeouts still take precedence, and other requests retain their 10 s default. A controlled 12 s response tests the new allowance. Live timing and the earlier six-row repairs require separate verification.

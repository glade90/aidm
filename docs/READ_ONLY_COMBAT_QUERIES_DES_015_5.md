# DES-015.5 — live semantic DM combat conversation

Owner hard-failed the previous regex classifier and static answer templates.
They have been removed from the production query path. At a validated paused
player input the session orchestrator invokes the DM CombatConversationAgent,
a Braider using the same configured OpenAIResponsesPolicy/ResponsesBraiderRuntime
as the existing Combat specialist. No new credentials, hardcoded model, phrase
tables or natural-language attack parser. All live utterances enter semantic
classification, including ordinary orders, before the existing action route.
Only an explicit ACTION result can reach the existing specialist.

The trusted reader projects current party roster/HP/status, confirmed selected
weapon, recorded known equipment and partial counts, current visible opponents
and allowed targets. No complete inventory is assumed, and no hidden roster,
opponent HP/AC/equipment, source rules or private ledger enters the model.
Context is bounded to four accepted information/clarification exchanges scoped
to the same pending decision, discarded after an action or reset. It cannot
grant facts or permissions. The model writes a natural answer with fact keys;
Python validates the schema and exact evidence keys, and a separate model
verification call checks semantic entailment and ambiguity. This is not a
formal proof of natural-language truth; the verifier is probabilistic.
The verifier sees only cited facts (plus scope) for information answers.
A failed, invalid or rejected interpretation can never be repaired into ACTION.
Model failures, unsupported citations and rejection fail closed. Maximum three
DM provider attempts total (including verification); no silent fallback into
combat. No journal/HP/initiative/clock/dice/resources/action-ID mutation on
questions. Conversation context alone may be updated. Existing UI prompt and
VIEW_LOG remain unchanged. Offline test/action-only mode does not emulate
natural conversation; tests explicitly inject response doubles.

Log marker dm_conversation records configured model, attempt, operation,
hashed trace, returned/error status, transport kind and request/response digests,
plus accepted route; never the API key or raw private payload. Stub transport tests are not real live evidence.
Run with existing configured AIDM_LIVE_LLM=1 and model/key from environment;
BON/owner ask fresh open-ended questions, follow-ups, typos, equipment counts,
unknown/absent actors and protected foe info; verify preserved pending state
and subsequent legal action. Inspect sanitised invocation logs. No merge
until independent live UAT. No claim of live inference from automated stubs.


## Open-ended actual provider diagnostic (PEQUOD or configured host)

From the exact candidate checkout, use the already configured key/model and
live opt-in:

```bash
export AIDM_LIVE_LLM=1
python -m aidm.combat.test.live_dm_conversation
```

The diagnostic uses the actual HTTPS Responses transport, the real Meta/DM/
Combat HTTP route, fixed encounter dice for reproducibility and unrestricted
owner-entered utterances. No prewritten questions or model response doubles.
Enter any question or order; it reports the answer, state/cursor invariance,
and sanitised model metadata. Ctrl-D/Ctrl-C ends the session. A changed state
is only appropriate when the owner actually intended an order. This is a
developer smoke tool, not an automatic BON semantic acceptance oracle.

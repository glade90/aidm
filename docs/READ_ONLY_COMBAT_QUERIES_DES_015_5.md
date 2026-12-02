# DES-015.5 — live semantic DM combat conversation (Round 2 remediation)

BON's Round 2 live rejection showed 25 successful provider responses but only
two accepted routes out of nine utterances. Exact UI choices were incorrectly
routed through the model, and the dual interpretation/verification contract
was brittle. Exact target names/numbers, existing explicit roster selection
and HOLD now run through the original deterministic resolver first, after
session/actor/token/version validation. Free-form language uses the DM
CombatConversationAgent Braider with the same configured Responses transport.
No regex question recognizer, response templates, hardcoded model, or new
combat intent parser. Only ACTION reaches the existing Combat specialist.

A single model response normally suffices. Routes ACTION, INFORMATION,
UNKNOWN, UNSUPPORTED and CLARIFY separate valid information, unavailable
facts, invalid orders and genuine ambiguity from provider/contract failure.
INFORMATION requires authorised evidence keys; UNKNOWN/UNSUPPORTED/CLARIFY
can explain limitations without claiming facts. Python enforces closed
fact projection, schema, route and evidence validation, and all game-state
authority. The redundant second semantic verifier is removed: citation
validation is not a proof of natural-language entailment. Actual semantic
accuracy remains a live acceptance responsibility, not a CI claim.

Maximum three calls on repair. Specific stable reason codes are supplied to
the model and logged, not merely an attempt number. A repaired ACTION is
never accepted. No fallback into a command after an uncertain interpretation.
The scoped public facts exclude opponent HP/AC/equipment/traits and hidden
actors; recorded party equipment is not complete inventory. Context is four
accepted conversational exchanges on the same pending decision, cleared
on action/reset. Read-only answers never consume state, dice, resources,
clock, action IDs, journal, or narration.

Logs include configured transport/model, hashed request/response/trace,
accepted route, authorised evidence keys and validation reason. DEBUG logging
adds bounded redacted structured metadata (route, authorised evidence,
unknown evidence count, answer length), never raw generated prose, unknown
keys, credential, or private state. Actual provider smoke command:
```bash
export AIDM_LIVE_LLM=1
python -m aidm.combat.test.live_dm_conversation
```
This accepts unrestricted runtime input using the configured HTTPS transport.
Automated tests use explicit doubles and are not live evidence. No merge until
fresh independent functional acceptance. Offline mode remains action-only.

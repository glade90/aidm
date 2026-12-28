# DES-015.5 — Live DM combat conversation

## Current routes

At each declaration the live conversation model (DM-01) proposes one route. Python checks it before anything changes.

| Route | Effect |
|---|---|
| `ACTION` | Declarations go on to combat planning |
| `INFORMATION`, `UNKNOWN`, `UNSUPPORTED`, `CLARIFY` | A reply only. No state, dice or time is used |
| `NPC_ORDER` | Sets or clears an ally's standing order ("Evro, protect me") |
| `WEAPON_SWITCH` | Changes the wielded weapon before initiative, at no cost; see below |

**Standing orders (DES-004.3.13).** The speaker must be one selected character, before initiative, and the ally must be under that character's command. The order must quote the player's own words and name only visible combatants. The ally's acknowledgement is shown only after the order is recorded. It guides later planning for that ally: it is not an immediate action, and it uses no turn, dice or time. A one-off request, or an order combined with the speaker's own action, is refused or clarified. Allied standing orders and their planning use are described in [autonomous mandates](AUTONOMOUS_MANDATES_DES_004_3_9_10.md).

The rest of this page is the original record of the Round 2 correction, followed by later additions.

## Round 2 correction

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

## DES-004.3.14 — immediate equipment changes

Managed pre-initiative DM-01 packets advertise a separate, typed `WEAPON_SWITCH` route with a version-pinned context fragment. Standalone explicit requests use the existing equipped-item catalogue, selected-PC/Party authority and verbatim evidence; the engine validates eligibility, class, shield and occupied lighting hands. Only the existing wielded reference and its associated damage die change. The engine records a zero-time equipment receipt and increments the encounter state version; the regular response rebuilds GeoViewer from the same equipped reference and graph snapshot. No plan, initiative, clock, move or attack occurs. A conflicting draft for that PC alone is invalidated and explicitly clarified; unrelated orders and weapon grants survive. The next actual attack still requires ordinary movement, LOS, melee/missile, ammunition and action validation. Existing explicit weapon-and-attack declarations retain their normal route. No VERSION change, deployment or independent UAT acceptance is implied.


### COMBAT-014 — immediate equipment refresh recovery

ESTER's reviewed S25 trace showed DM-01 returning `ACTION` with an explicit
weapon choice but no round action, and CB-01 clarifying as if the character
had already equipped it. The authoritative wielded reference and viewer
projection correctly remained unchanged; no frontend cache invalidation
was missing. DM-01 now prioritises the standalone `WEAPON_SWITCH` route.
A deferred ACTION containing an explicit weapon choice must identify a real
round order with verbatim action evidence or an answer to a pending
weapon-specific clarification; otherwise the host requests bounded semantic
repair before invoking CB-01, and refuses if repair fails. Equipment
acknowledgment comes from the existing authoritative commit, followed by the
existing versioned projection. Controlled gateway and Chromium regressions
replay the selected-PC HOLD then Party switch in both directions, including
the original malformed route and exhausted repair. The regression uses
model doubles; independent live-model UAT remains the acceptance gate.


### COMBAT-014 — illuminated S25 retest recovery

The second live trace (20261228-152010-d3c8f90551c2, comment 3, steps
28–32) establishes that DM-01 chose the correct actor, weapon and
`WEAPON_SWITCH` route. Alho was carrying a lit lantern: the two-handed
Shortbow plus the occupied lighting hand requires three hands, exceeding
the two available. The approved COMBAT-012 restriction correctly
prevented equipment mutation. The misleading generic authority failure
is replaced by a typed, safe occupied-hand refusal with an actionable
explanation. Unverifiable equipment facts continue to fail closed.
The player must explicitly free the hand (e.g. put down the lantern);
weapon switching never implicitly changes lighting or relaxes equipment
restrictions. The gateway and Chromium tests now also cover the reviewed
lit S25 fixture, valid refusal, free explicit DROP, and immediate
bidirectional weapon and GeoGraph updates before initiative. Model
doubles do not constitute independent live UAT acceptance.

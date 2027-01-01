# DES-004.3.12 — failed UAT repair

Source: BON trace 20261219-090126-a8c7d1c17998(1).html, tested commit
dd5dcc6e2d9b1a7c463cfe4c01fc3ddb1cf21894. This is a diagnosis of the
recorded execution, not a replay of the provider. No private trace or
credentials are included in the repository.

## COMBAT-001

- Comment 2 DM-01 correctly returned ACTION. CB-01 attempt 1 invented a
  Shortbow missile approach and was rejected as ORDER_FIELDS. Attempt 2
  returned a type-valid Shortbow missile order with EXPLICIT provenance
  despite the user never choosing it. Host validation accepted it.
- Comments 6–7 show a real Shortbow choice followed by a target correction;
  comment 8 starts with Shortbow wielded but CB-01 returned EXPLICIT Flail.
  Comment 9 reports Flail. The previous guard applied only to INHERITED
  orders, and EXPLICIT was an untrusted model-provided provenance label.
- Resolution: DM-01 now independently proposes actor-scoped semantic choices
  with verbatim grounding from the current player utterance. The host
  validates equipment refs and literal weapon evidence against the actor's
  recorded equipment; only a separately grounded choice can authorize a
  changed weapon. The pending authorization survives clarification and
  is discarded at round commit/reset. CB-01 is shown only the selected weapon
  as an attack option; it cannot authorize a switch by marking a row EXPLICIT.
  Both proposal processing and final acceptance check authorization.
- The independent DM interpretation is still semantic, not a deterministic
  natural-language oracle: the host verifies actual quoted evidence and
  item identity, not English meaning such as negation or pronoun resolution.
  No command-phrase table, actor-specific rules or tactical changes.

## COMBAT-002

- Comments 10–12: DM-01 correctly returned ACTION for the initial alternative,
  "Goblin 1." and the explicit correction. CB-01 had received the earlier
  declaration and latest replies, but repeated precisely the same compound
  question; the host accepted every CLARIFY, retaining only Sho's completed
  row. Comment 15 only succeeded when the player supplied the internal
  attack-mode wording. Comment 14 also misrouted a request for an example.
- Comment 18 attempts 1–2 were invalid missile-approach rows; attempt 3
  correctly selected Alho's corrected opponent and identified Sho's target
  in the question but unnecessarily paused for confirmation.
- Resolution: DM-01 independently reports fully resolved plain attacks
  (including a target selection, a concrete affirmative answer or a
  correction). The host compiles that typed meaning using the authorised
  current weapon and existing movement/preflight rules, retaining unaffected
  draft rows. Independently identified affected actors also constrain which
  saved draft rows CB-01 is permitted to revise. CB-01 cannot reopen a resolved choice: genuine explicit target alternatives
  are represented by exact IDs and the host renders a target-only question,
  so a free-text question cannot add an invented weapon choice; a redundant clarification
  becomes PLAN if coverage is complete. Identical or repeatedly rephrased
  no-progress clarifications receive bounded repair; if exhausted the host
  retains the actual answers and pauses without initiative or another echo.
  Since 31 December 2026 (DES-001.4.2) it then asks in its own words who still
  owes an order, and counts only the questions about the present matter: an
  order that the rules refused is not an answer.
  A genuinely unresolved/illegal choice still needs clarification.
- CB-01/DM-01 prompt resources updated; CB-02, CB-06, geometry, attack
  eligibility, disengagement and the round scheduler are unchanged.

## Verification

Deterministic regression cases script the real provider-transport interface
and intentionally give CB-01 the wrong weapon, repeated clarification,
or redundant confirmation. These results do not establish actual model
semantic quality. The explicit live smoke is separate:

```bash
# clean PR #95 checkout, developer environment and existing secret provision
export AIDM_MODE=development
export AIDM_LIVE_LLM=1
python -m aidm.combat.test.live_sensible_intentions --approve-live
```

Run with the existing configured model and API key on the developer
workstation; the smoke uses deterministic dice and synthetic reviewed
fixture mechanics, real DM-01 and CB-01 calls, and controlled autonomous
and modifier responses to isolate this story. No production state is used.
Do not claim live pass unless the real configured provider has run.


## Live smoke regression — 19 December, candidate 0a253291

BON ran the opt-in smoke on PEQUOD with gpt-4.1-mini. The first command
("Alho attacks Goblin 1. Sho goes for Goblin 4.") received an accepted
DM-01 ACTION route but the host rejected UNGROUNDED_WEAPON_CHOICE before
CB-01 or initiative. The raw semantic update was not captured in the
available receipt, so its precise weapon-ref/quote values are unknown.

Root cause: the host treated any model-populated weapon field as a
required explicit-change claim, even when the model merely restated a
default weapon or attached an invalid optional quote to a plain attack.
The previous injected tests had only correct null defaults or expected a
hard rejection on fabricated evidence. This was a developer test gap.

Resolution: distinguish current/pending weapon from a genuine switch.
A redundant default assertion cannot change equipment; an unsupported
optional alternate claim is discarded and the original player intent is
independently interpreted by CB-01 with the current/pending weapon as
the only authorised option. It cannot auto-compile or silently overwrite
a possibly explicit unsupported selection. Actual conflicting equipment
evidence still fails closed. Both proposal and final acceptance enforce
weapon authorisation. No additional routine model invocation, phrase
recognition, actor-specific logic or combat mechanics.

Added actual-wire controlled regressions for the first smoke command,
invented alternate weapon claims, conflicting explicit evidence, both
weapon directions and an unsupported weapon choice. The live smoke
reports the exact failing case and separates the melee-repeat and
weapon-switch sequences so it never relies on shooting at melee contact.
The smoke is still a live-provider gate; offline passes are not semantic
acceptance.

## COMBAT-003 — live continuation regression

BON's configured gpt-4.1-mini smoke on 267578267d40c0d62e1e02c5daeb0f531717a6ae
passed the initial natural attack, then "Keep attacking the same opponents."
failed in DM-01 validation on all three attempts with
INVALID_TARGET_ALTERNATIVES (trace 2289947991cb3df5), at round 2.
No CB-01 proposal or initiative was reached for that continuation.
The receipt includes request/response hashes and the validation code, not
the raw response JSON; the precise invalid array/ordinary flag cannot be
reconstructed. The validator returned this code for a singleton, duplicate,
overlong/non-string array, or a nonempty array on an ordinary attack.

Root cause at the interface: the old DM-01 contract forced every affected
actor into the fresh-declaration shape, including an alternatives array
and no typed way to reference an unchanged accepted order. It depended on
the model leaving irrelevant fields empty; the independent repeat semantics
already supported by CB-01 could never be reached after DM validation failed.

The round-specific response contract now separates an unchanged continuation
(actor ID, exact latest quote and accepted round number) from fresh ordinary,
deferred and genuinely ambiguous declarations. A true alternative requires
at least two target IDs, null resolved target and no ordinary flag. Python
continues rejecting malformed/mixed/duplicate alternatives. The host
verifies actor, verbatim latest quote and immutable accepted history, copies
the exact historical action/weapon/target/preferences/explicit movement,
rebinds existing semantic approach under current geometry, and runs the
same deterministic validation and commit guard. CB-01 cannot overwrite a
resolved continuation. If the historical weapon differs from the currently
wielded one, no round can be committed without a new explicit choice.
No phrase matching, new tactical mechanics, CB-02/CB-06 changes or extra
routine model calls.

Controlled regressions exercise the exact two smoke utterances with
multiple invalid alternative shapes, successful typed replacement,
host protection against CB-01 changing the repeat, unknown round reference,
strict/relative target flags, and a historical weapon mismatch. Actual
provider packets are still necessary to establish semantic success.

The independent live smoke groups now run even if another group fails,
print accepted intentions, and emit synthetic-fixture DM-01/CB-01 input
and response JSON for failed groups (never an authentication key). The
smoke exits nonzero if any group fails. Dependent cases within a failed
sequence stop, rather than executing against invalid state. The full
configured-model gate remains required before the story returns to BON.

## PEQUOD complete smoke — 19 December, candidate 7112b308

The owner supplied the complete actual smoke console and all captured
packets for the failed group, exact clean SHA 7112b308f3f36773be4eae48bc6fd67b09c58eb2
using gpt-4.1-mini. Three groups passed (melee-repeat with both continuation
paraphrases, one-answer clarification, individual correction). In the
weapon-persistence group, all three declarations **passed**, confirmed by
accepted rows and subsequent DM facts: flail -> shortbow, ordinary
repeat retains shortbow, explicitly back to flail. Its failure was the
following read-only question, not an equipment or round-plan failure.

Actual request: "What weapon is Alho holding?"
Actual returned structured response:
```json
{"route":"INFORMATION","answer":"Alho is currently holding a Flail as her selected weapon.","evidence":["actor:alho","stat:alho:ac"],"intent_updates":[]}
```
The authoritative facts also said selected_weapon=Flail, and the unrelated
AC fact was 3. DM's validator treated every valid stat citation in
evidence as a request for deterministic numeric rendering, discarding the
correct natural answer and returning AC text instead. The assertion
checking for "flail" then failed. No error in weapon authorization, CB-01
or equipment persistence occurred.

Resolution: separate advisory evidence from explicit statistic_refs in
the strict DM response contract. Only a nonempty verified selection of
requested public statistic keys triggers existing deterministic rendering,
even if a model supplies inaccurate numeric prose. An empty selection lets
the ordinary natural answer stand regardless of incidental citations.
Historical/injected old-shape responses retain compatibility; the live
structured contract requires the explicit selection. No natural-language
phrase recognition, code changes to CB-01, weapon authorization, continuation,
or combat execution. Record actual-packet regression with the new empty
selection, all three observed weapon transitions, read-only state/dice
invariance and a subsequent actual-statistics rendering test. Log the
read-only answer and assert authoritative wielded state in smoke. Full
live smoke must still be repeated on the new exact candidate, before
manual UAT; prior run was 3/4 groups, not a full PASS.

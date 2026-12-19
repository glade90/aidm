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

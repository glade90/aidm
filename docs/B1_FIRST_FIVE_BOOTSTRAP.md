# DES-001.7.12.1 — B1 gated bootstrap increment, 29 November 2026

This increment is developer integration, not a source approval, PEQUOD deployment, or BON Functional UAT. All five original candidate rows remain draft and no B1 battle is enabled by the default launcher. Since [DES-018.7.4](MANDATORY_MOVEMENT_DES_018_7_4.md) the stationary fixtures prepared here are `TEST_ONLY` sources for the movement builder and are never playable themselves.

## Runtime contract

- `review_first_five(scenarios, catalogue, reviews=...)` uses only the existing first-five source manifest and read-only provider. It returns five individual UNSUPPORTED or READY results with explicit blocker codes. Missing rows, source pins, approvals, cases and mechanics are fail-closed.
- Explicit host-provided `B1Review` requires source ID, scenario revision, approved species record date, BON source receipt, owner scene/loadout receipt, mechanics receipt, authored encounter template, rule profile and capability checker. References must match the reviewed DB scene. No reviews are shipped.
- Candidate count, actor IDs, HP, AC, species, count choice, source reference, normalized case phases and revision must match. Maximum printed count is an explicitly approved **test** choice, not mandatory dungeon stocking. Exact source combat fields must match the pinned catalogue version; unresolved differences are blocked rather than overriding generic species data. Movement mismatch is blocked pending reviewed override support. Roles, weapons, surprise/hostility and fully visible stationary geometry must be explicitly resolved.
- Current first slice requires morale on, verified equipment/AC, no missile/magic, the existing HD1 attack band, and no unsupported special attacks. A caller-supplied capability callback cannot bypass the actual engine provider. Gnoll damage bonus and other HD bands remain blocked. Approved actor state and source snapshot are immutable once prepared.
- A reviewed, prepared fixture can replace **only its own** disabled B1 option in the existing selector. Runtime fixture status READY requires a trusted prepared fixture, never a client request or DB flag alone. Existing synthetic options remain TEST_ONLY. The normal launcher is unchanged. Source metadata/HP/approval references are not sent to the browser.
- Use `tuple(r.fixture for r in results if r.fixture is not None)` as `battle_fixtures` when creating the explicitly configured test app. No DB is queried during browser render, START, RESET or ACTION. No schema change or SQL write.

## Current blockers

| Entry | Unresolved capability |
| --- | --- |
| S12 Gnolls | HD2 attack band; source weapon +1; conditional guidance |
| S15 Hobgoblins | HD1+1 attack band; scene-dependent guidance |
| S16 Goblins | HD1-1 attack band; scene-dependent guidance |
| S20 Bandits | HD1 supported; real skill/role/scene, equipment, version approval and source compatibility unresolved |
| S25 Goblins | Same band/conditional rules as S16, distinct roster |

All five also need actual reviewed source versions, normalized ready cases, owner-approved test count/scene/party equipment, and supported rules. COSTA's merged morale implementation is incorporated; condition-driven death/withdrawal triggers must still be verified for the intended encounter flow. No new rule story is implemented here.

## Verification

`python -m pytest aidm/test/test_b1_bootstrap.py -q` verifies five draft blockers, unsupported bands, inconsistent source/review data, and a **mock** reviewed HD1 Bandit end-to-end round and reset. A mock approval exercises the gate only; it is not evidence that actual B1 bandits are ready. The live PEQUOD smoke, five actual gameplay outcomes, owner browser demonstration and independent BON UAT remain outstanding.


## 29 November — accepted ACTION modifier integration

Main PR35 (152da8fad696b03c11f41fe9767d91e41d127d3f) is incorporated into davos. Its accepted scope is ACTION-only melee Hit/Damage. Persistent effects, exceptional role/attack-tier changes, additional saves/conditions and other unimplemented mechanics remain blocked. The complete DES-001.7.14 chart remains the actual deterministic lookup; the small temporary attack-band table was not adopted.

The real catalogue text contains descriptive attacks, damage and save notation, unlike the compact B1 printed entries. Do NOT change species records or B1 facts to make strings match. A trusted B1Review may now carry an optional B1MeleeReview with:
- independently reviewed exact source identity (ruleset, species code, version), exact AttackPattern, DamagePattern, SaveAs and SpecialAttacksFeatures from that version; BON attests equivalence/explicit chosen weapon mode and all applicable mechanics for this ordinary encounter;
- distinct reviewed receipt matched to scenario SceneFactsJson.melee_review_ref, exact modifier_environment and modifier_facts, e.g. an explicitly approved underground torchlit scene with FULL_DAYLIGHT=false; no invented daylight/roles;
- independently reviewed per-party role and combat-only RuleBundle data, including the approved absence of additional special modifiers if appropriate. No GeneralDescription or SpecialEncounterFeatures enters the modifier context.

Numeric AC, HD, morale, source IDs, roster/HP and movement checks remain exact. Any discrepancy, unresolved source, wrong receipt or unsupported capability blocks readiness. The existing mechanics_supported callback remains mandatory; a textual reconciliation never authorizes persistent or special mechanics. The private FixtureMeleePlan is bound to all selected actor identities and sources, preflight validated, then uses COSTA's ModelModifierAgent via the normal CombatSessionService for both human and NPC melee attacks. The app can create the interpreter only in explicitly configured live mode, or accept an injected policy for tests. No modifier-source or DB query at runtime. No global context reuse when switching/resetting fixtures. No policy -> no fixture admission to the session. Existing default synthetic fixture and mock baseline remain available, no automatic real B1 activation.

### Suggested first two live test cases for owner/BON review
S12 and S25 are distinct authentic source entries with already verified counts and HP, testing both an ordinary weapon damage modifier and conditional daylight guidance. This is a developer recommendation, not approval of their actual scene, equipment or source versions. Alternative S15/S25 avoids weapon-bonus reconciliation if BON prefers. The selector AC6 requires two distinct B1 sets; if upper wandering remains mandatory per existing governance, obtain ALEK's explicit scope disposition rather than silently substituting stock sets.

Before live bootstrap: confirm actual approved chart and all 5 scenario/source versions; get BON's explicit review of B1 vs Mentzer damage mode, one equipped weapon and save notation, no exceptional roles/persistent effects in these scenes; get owner-confirmed actual weapons and party AC/loadout (Alho unresolved historically), count selection, no surprise, hostile stationary scenario, exact environment, roles/party bundles. Persist audited exact approved receipts and normalized test cases, not the mock values. None of these live approvals or SQL writes are performed by this build.

Developer test uses source-faithful S12/S25 roster IDs/HP and explicitly MOCK reviewed source/scene approvals. It checks actual engine attacks, distinct per-fixture modifier context, player source vs enemy source, source privacy, reset/stale rejection and no SQL after preparation. No real-model or PEQUOD proof is implied. Actual two-battle owner live demonstration and all five actual outcomes still need the reviewed local data and live run.

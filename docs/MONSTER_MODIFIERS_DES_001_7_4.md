# AIDM-DES-001.7.4 — Source-interpreted monster and party modifiers

COSTA — 29 November 2026 — FIRST SOURCE-BACKED COMBAT IMPLEMENTATION

Source contract: Mentzer Basic 1983; owner-authored, version-pinned Rules.Monster v0.4 SpecialAttacksFeatures (Combat only). GeneralDescription and SpecialEncounterFeatures belong to DM/Encounter and are not numeric Combat rules.

## Model and deterministic tool boundaries

A genuine Braider ModelModifierAgent runtime interprets a complete approved natural-language combat bundle using the same Responses model transport already available to CombatRoundAgent. No Orc, Goblin or species-specific switch exists in the interpreter.

Each request requires a trusted per-event ModifierContext with versioned source, exact actor/target IDs, Encounter-provided roles and equipment, sourced HP/AC, scene facts such as FULL_DAYLIGHT and original rules profile. Approved sources are permitted; SourceChecked requires explicit TEST_ONLY, never auto-promoted.

Model outputs are strict typed proposals: APPLY / NO_MODIFIER / NEEDS_RULING plus operation (MELEE_TO_HIT, MELEE_DAMAGE, ATTACK_BAND or MORALE_SCORE), signed amount or source row value, matching source ID, exact excerpt of approved Combat guidance, true fact keys and mutually exclusive stacking groups. Deterministic validation rejects fake quotes, untrue/unknown conditions, duplicate modifiers, oversized values, foreign actors, unsupported effects and model failures before dice.

The deterministic CombatEngine alone resolves hit/damage dice, baseline ability modifiers and HP. It re-evaluates modifiers per melee action via an injected trusted source-facts factory, journals source/model decision/actor/target, and applies only allowed hit/damage arithmetic. ATTACK_BAND is verified against the pre-authored HD, not used to change it. Generic 1–4HD hit chart rows are sourced to Mentzer Basic DMRB pp.23,49.

## Examples and acceptance scope

Orc guidance: -1 Hit in FULL daylight for ordinary Orcs and chieftain; ordinary leader +1 Damage (never Hit); chieftain +2 Damage (not +3), with a pre-authored 4HD hit row. Orc leader's independently verified death must change group morale 8 to 6 at the NEXT NORMAL check, without a new trigger. HP/AC and variant roles come from the Encounter roster, not from this feature.

Goblin guidance: ordinary Goblin -1 Hit in full daylight; torches/lanterns alone do not count. No innate Goblin damage bonus. Goblin king and bodyguard exceptions require explicit authored roles, not automatic spawning.

Genericity proof: an unrelated synthetic Fae gains +2 Damage while a silver bell rings, and a party-side cleric gains +1 Hit when carrying an approved banner. Both use exactly the same Python interpreter/validator.

## Functional dependencies / not yet accepted

The current CombatEngine has a policy + trusted context injection seam, but the default CombatSessionService and browser do not yet supply reviewed source bundles. The source loader currently blocks all nonempty SpecialAttacksFeatures by design; controlled eligibility requires a separate affirmative rules-capability approval before such rows become playable.

MORALE_SCORE may be proposed as a typed event result, but the verified leader-DEAD-to-group-score update needs wiring to the existing generic MoraleProcessor. HP zero is not evidence of death. No extra morale roll may be created. Continuous live session/DM end-to-end source-backed UAT, genuine provider-backed model inference, and return path to the player-safe gateway also remain outstanding. A pre-scripted FakeModelRuntime is an offline regression oracle, not proof the model independently reasoned.

Never treat a source excerpt alone as semantic verification of the arithmetic. BON must inspect source selection, applicability, actual roll calculations, re-evaluation on daylight/leader change, bounded ambiguity, no duplicate stacking, and player-safe output on actual provider-backed inputs.

## Governance

No SQL write, rule approval, B1 fixture activation, house-rule invention, source stats auto-generation, unexpected surprise or movement. Python >=90% coverage, independent Node tests, exact-SHA regression, BON Functional UAT and ALEK acceptance are separate gates. Actual development time requires owner confirmation.


## 29 November — bounded integration revisions

The first documentation snapshot above described leadership and source clearance as outstanding. The development branch now includes **opt-in, independently bounded implementations**, not yet BON accepted:

- **Leadership morale:** CombatEngine._reconcile_sourced_group_morale is invoked only after a source_event_id has been found in the trusted ConditionStateService ledger. It checks the preauthored Orc leader role, HP zero AND a verified DEAD status; it never treats HP zero alone as proof of death. The Braider modifier interpreter must return a source-referenced, validated group MORALE_SCORE value. The MoraleProcessor.set_verified_score records a source-verified change of group ML 8 to 6, with **no extra check or dice**. The ordinary source-verified morale trigger then uses ML6; the action and replay are audited. No general rule event factory for real DEATH is asserted: tests use an explicitly verified synthetic ConditionState receipt and a registered DEAD status in a dedicated test ledger.
- **Loader gate:** prepare_prototype_encounter accepts an optional, separate `modifiers_supported` trusted capability callback that must explicitly approve the exact pinned Combat source before nonempty guidance is accepted; the existing mechanics_supported gate remains mandatory. Without both approvals, the loader continues to reject. This does not approve inactive SourceChecked database rows, B1 fixtures or unsupported species.
- **Session gateway:** CombatSessionService accepts a trusted, server-injected modifier interpreter and per-event context factory. An opted-in test drives the actual existing Meta /api/turn through CombatSession and the deterministic Engine. The default app DOES NOT activate source modifiers, and no current source-loader side effects or real model API calls are implied.
- **Re-evaluation:** tests verify the same actor source with FULL_DAYLIGHT true and false on consecutive decisions, new model invocation each time, and a player-only conditional banner bonus, without stale or stacked modifiers.

The integration and model-run UAT still require independently approved source bundles and a genuine live-provider interpretation using fully trusted encounter/environment facts and authoritatively sourced event identities. Model outputs are not semantically infallible merely because quoted text and fact keys are valid. BON must independently check arithmetic, role distinctions, end-to-end application and the complete player-safe projection before Story acceptance.

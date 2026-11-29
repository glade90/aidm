# AIDM-DES-001.7.4 — Narrative-driven generic modifiers (rebaseline)

**COSTA · 29 November 2026 · Draft PR #35 · implementation not yet Functional UAT accepted.**

## Correct responsibility boundary

The **precombat Encounter Engine** will eventually read approved/versioned
monster records from PEQUOD and build a complete actor roster, including
stats, GeneralDescription, SpecialAttacksFeatures and
SpecialEncounterFeatures. **This story mocks that upstream handoff.**
Neither the Combat Agent nor the Combat Engine queries PEQUOD at runtime.
The local SQL deployment sources
\`Database/tables/inserts/Monster_Mentzer_Basic_Four_Species_Insert.sql\`
and \`Monster_Mentzer_Basic_Goblin_Insert.sql\` provide controlled test
narrative specimens; this is **not** a claim of having re-queried PEQUOD.

Per action:

1. \`MockEncounterNarrativeHandoff\` holds sourced actor narratives and
   supplies the **current scene as ordinary prose**, actor and target IDs,
   verified actor source/version and actual combat round.
2. \`CombatAgentModifierResolver\` calls the specialist
   \`ModelModifierAgent\` (a Braider LLM using the existing opt-in Responses
   transport). The **LLM**, not Python keywords or named daylight predicates,
   interprets source narrative and actual situation. It emits a typed
   \`ModifierDecision\`.
3. \`CombatSessionService\` invokes the Combat Agent for BOTH human/player
   and monster/NPC attacks, then submits the preinterpreted decision
   attached to \`CombatCommand\`.
4. \`CombatEngine\` **does not call any model**. It independently verifies
   source/actor/target/round/version, permissible operations, bounded amounts,
   source-excerpt provenance and exclusive stacking, then combines the
   accepted modifier plan with deterministic base mechanics, rolls the
   physical dice, updates HP and commits scope/consumption only after a real
   legal action. Internal source/model traces remain private.
5. The DM receives a player-safe projection, never raw monster narratives,
   secret source IDs, model response or unverified rule claims.

There is NO production \`if monster == Orc/Goblin\`, named
\`FULL_DAYLIGHT\` prerequisite, or Python parser that tries to understand
what daylight, a diving attack, a character's enchanted belt, etc. *means*.
The model interprets those relationships from the supplied narratives.
Rules-aware semantic correctness and uncertainty need independent BON UAT;
source-excerpt membership is not proof of accurate interpretation.

## Hybrid baseline + narrative effects

Known character STR-to-hit/STR-to-damage adjustments, equipment and hit
tables remain in the deterministic \`ReferenceProvider\`. They are applied
to player and monster actions according to that provider's approved
underlying rules. **Do not propose or apply them a second time via an LLM.**
The specialist model handles narrative-derived exceptions, special
creatures, temporary spells, potions and environmental/encounter effects.
The former must have separately authoritative sources and stats; the
latter need active and accurately sourced encounter descriptions.

This first slice provides the typed contract and generic lifecycle for
such effects, but does **not** implement all spellcasting/potion/condition
creation, state transition, dispel or movement mechanics. Those producers
will send their events into the same shared modifier interface later.

## Modifier data and lifetimes

A model contribution carries \`operation\` (currently MELEE_TO_HIT,
MELEE_DAMAGE, source-advisory ATTACK_BAND, or event-scoped MORALE_SCORE),
signed \`amount\`, \`source_id\`, literal \`source_excerpt\`,
\`fact_keys\` if available, mutually exclusive \`exclusive_group\`,
and optional \`scope\`, \`effect_id\` and \`expires_round\`.

| Scope | Deterministic interpretation |
|---|---|
| ACTION | Current legal action only; never stored |
| ONCE | One matching roll, then permanently consumed; a missed hit does **not** spend a one-use damage modifier |
| ROUND | From first activation through that combat round only |
| UNTIL_ROUND | Active through a designated inclusive round, never beyond |
| COMBAT | Remains for combat until a trusted cancellation or encounter end |

A stable effect instance ID prevents duplicated and renewed effects when
the same source is reinterpreted across rounds. Scopes are **actor-specific**,
not monster-specific, and work equally for NPCs and player characters.
An LLM cannot assert that an effect starts, persists or ends unless the
trusted current description and its source support that claim. A
publisher-sourced "first swoop" can therefore be ONCE; a temporary
magical bonus can be UNTIL_ROUND; an innate always-present trait can be
COMBAT; a normal Strength bonus should stay in the deterministic source
provider rather than entering the LLM lifecycle at all.

Changing weather, equipment or conditions is supplied as **fresh narrative
per relevant action**, not as a coded scene fact such as FULL_DAYLIGHT.
This first prototype does not yet have a generic source-authorised
condition/potion cancel producer, so persistent effect cancellation requires
an explicit trusted integration later.

## Tests and acceptance

- Source-controlled Orc and Goblin general/special narratives used as
  **mocked** input samples, with no actual PEQUOD runtime connection.
- Unknown fictional creature and character both accepted without species
  code changes; full general + combat + encounter narratives are sent in
  the model's authorised context.
- Scripted-model integration through Combat Agent → real
  CombatSession/Engine → actual deterministic d20/damage dice.
- One use, round-only, explicit expiry, combat-long, replay, cancellation
  and actor scoping; one-use Damage survives an attack miss.
- A valid but manually forged dataclass (bypassing the model response
  parser) is independently rejected by the deterministic engine.
- Orc/Goblin baseline scenario fixtures and optional morale-score change
  from a **verified** condition state; no additional morale roll.
- Existing default combat (when no modifier resolver is enabled) remains
  unchanged, including accepted legacy 3v3 regression.

**Important remaining work:** run independent actual-provider LLM inference
against BON-approved narrative samples; compare to current PEQUOD source
records under owner permission; separately review correctness of
spell/potion/effect producers and state cancellation. The local PEQUOD SQL
instance is not accessible from the GitHub connector; no live DB test has
been claimed. The old prototype \`CombatSessionService\` still contains
Orc-specific status/target shortcuts from earlier demo stories. Those are
**legacy orchestration debt**, NOT used to interpret modifiers, and should
be generalised under a separate controlled story.

The PR stays **Draft, unmerged, In Progress / COSTA** until source-matched
developer regression and ALEK/BON gates are satisfied. Do not treat
scripted-model responses as genuine LLM Functional UAT.


## BON live UAT failure and corrected LLM modifier contract — 29 Nov 2026

BON used a genuine configured OpenAI Responses model on the earlier feature SHA
\`0ff6018a9334824b04b24b37e3a0222652e73942\` and recorded **1 PASS,
5 FAIL, 2 BLOCKED**. The 2 blocked cases have BON-authored source/actor
identity mismatches (Goblin/synthetic narrative with an Orc actor identity).
The real-model failures, source IDs and observations remain recorded in
Airtable and on bonnie branch
\`Database/migrations/uat_three_table/14_Record_DES_001_7_4_UAT.sql\`.
Their previous results must not be overwritten by developer fake-model tests.

The new \`AIDM-DES-001.7.4-LLM-v2\` prompt includes the complete response
schema, distinct event and lifetime semantics, the permissible source IDs,
exact true-fact keys and short generic (species-free) examples. The live
model must return a JSON object with exactly \`status\`, \`reason\`, \`effects\`.
Each effect has \`operation\`, \`amount\`, \`source_id\`,
\`source_excerpt\`, \`fact_keys\`, \`exclusive_group\`, \`scope\`,
\`effect_id\` and \`expires_round\`. Exact contracts:

- For \`MELEE_TO_HIT\` and \`MELEE_DAMAGE\`, amount is the signed additional
  arithmetic increment, not an aggregate including deterministic Strength.
  For \`MORALE_SCORE\`, amount is the absolute new value, e.g. a rule
  changing morale **8 to 6** requires amount **6**, NOT delta -2.
  \`ATTACK_BAND\` is also absolute, pre-Encounter-approved HD only.
- \`fact_keys\` contains only exact keys that were explicitly supplied
  \`true\` in \`facts\`. If the scene prose establishes a condition but the
  named facts dictionary is empty, emit \`fact_keys: []\`. The model must
  NEVER fabricate \`event_kind\`, \`actor_id\`, \`round_index\`,
  \`scene_narrative\` or other context field names as true fact tokens.
- For \`scope: ACTION\`, \`effect_id: ""\` and
  \`expires_round: null\` are required. For \`ROUND\`, \`ONCE\` and
  \`COMBAT\` the effect ID is stable and \`expires_round: null\`.
  Only \`UNTIL_ROUND\` uses an absolute inclusive integer
  \`expires_round\`. \`MORALE_SCORE\` and \`ATTACK_BAND\` are ACTION-only.
- Baseline STR +3 hit / +3 damage is already in the engine; a *distinct*
  sourced banner +1 hit must still be emitted as \`MELEE_TO_HIT: +1\`.
  This applies to character and monster narrative modifiers alike.
- \`source_id\` is an exact authorized source ID; \`source_excerpt\`
  is a literal 12–500-character substring of its narrative/rules source.
  If the source, actor identity, prerequisite or duration is uncertain,
  emit \`NEEDS_RULING\` with an empty effects array; never invent.

When a model returns a structurally invalid result, a bounded **single
correction** is allowed: replay the unchanged trusted context with the raw
invalid proposal and validation error as untrusted data. On a second invalid
proposal, reject before any CombatEngine dice or HP/state operation.
The model is never automatically granted new authoritative facts or
permission to continue after a successful state-changing action.

Developer tests simulate the exact field mistakes observed in UAT and
verify schema instructions, single correction and fail-closed behaviour.
This proves contract integration, NOT genuine LLM semantic performance.
BON must correct U02/U05 mock actor/source identities and rerun the live
provider test matrix on the new exact feature SHA. PR #35 stays draft,
story UAT Testing / BON, no merge/functional acceptance implied.

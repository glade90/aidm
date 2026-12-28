# AIDM-DES-001.7.4 — Narrative-driven generic modifiers (rebaseline)

**COSTA · 29 November 2026 · merged; acceptance is recorded in Airtable.**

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
**legacy orchestration debt**, NOT used to interpret modifiers. They have since
been removed ([generic targeting](GENERIC_TARGETING_DES_001_7_4_1.md)).

When this was written, the PR stayed **Draft, unmerged, In Progress / COSTA** until source-matched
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


## Owner requirement: ten-attempt LLM resilience, log warning, combat pause — 29 Nov 2026

**ALEK:** on every failure, even the first, record an internal diagnostic WARNING. For each trusted modifier interpretation attempt, make no more than the configured maximum number of LLM requests (**default TEN TOTAL**), including the original. If the final allowed attempt fails, do not substitute HOLD, skip the actor, fabricate zero modifiers or proceed with dice. PAUSE the combat for user investigation.

The Combat Agent's ModelModifierAgent retries with the SAME trusted ModifierContext: exact versioned narrative, actor, target, round, source IDs, already-applied deterministic baselines and verified conditions. Each failed structural/schema validation, explicit NEEDS_RULING or model/transport exception writes one Python WARNING (with correlation/event ID, actor, attempt number, configured maximum and sanitized category), and the engine's private MODIFIER_LLM_ATTEMPT_WARNING event. Log model bodies, private source and credentials nowhere in the public projection. An initial failure leaves its audit event even if attempt two succeeds. Following requests are correction requests (with the previous invalid response and generic validation error as UNTRUSTED input) or requests to retry an unavailable transport. No event attempts roll any combat dice, alter HP, advance the round or commit duration effects.

If all configured attempts fail, a ModifierRetriesExhausted causes CombatEngine.pause_modifier_interpretation to set a blocking reason and journal MODIFIER_LLM_RETRIES_EXHAUSTED with status PAUSED_FOR_INVESTIGATION. CombatStatus.NEEDS_RULING is exposed as a paused message by CombatSessionService. The pending actor, target, state version and HP remain unchanged. Critically, a subsequent browser ACTION cannot generate a request beyond the configured limit; the session gateway returns the existing pause without invoking a new LLM. An explicit owner/operator investigation is required to proceed; no automatic resume is supplied.

The parser still validates literal source quote and source_id, true fact keys, signed-vs-absolute semantics, lifecycle and actor/target. **Known limitation:** an LLM response that is structurally valid but *semantically wrong* (e.g. inaccurate NO_MODIFIER) is not automatically detectable by this retry policy; BON must rerun actual-provider semantic cases. This is availability/contract resilience, not a guarantee of correct model reasoning.

Offline regressions under aidm/combat/test/test_modifier_retry_pause.py cover first-failure warning with eventual success, ninth failed/tenth valid, all ten invalid attempts, private log audit, preserved pending/HP/version/dice, failed Meta route returning PAUSED_FOR_INVESTIGATION and no extra model calls. Earlier BON results are preserved for independent retest.

**Clarification on the magical +1:** BON's invented silver-standard example is a TEST fixture only, not an AIDM item/spell or sourced adventure rule. It tests that already-valid +3 Strength Hit and +3 Strength Damage are separate from an invented fixture's independently sourced +1 Hit. This example must not be hardcoded into production or treated as a real canonical magical modifier.


### Configuration — COSTA3
`AIDM_MODIFIER_MAX_ATTEMPTS` is a positive integer, default `10` total requests (not ten retries plus the initial request). It is loaded by the existing `aidm.config` boundary, from the development `.env` or process environment (which takes precedence); test/CI/production ignore `.env`. The modifier specialist snapshots it at construction. Invalid values fail closed. The engine validates the final warning against the exhausted limit; the pause and private warning policy are unchanged. Restart/recreate the agent to apply a changed value. Non-default limits 1, 3 and 12 are covered by the Meta gateway exhaustion test.


## COSTA Round 2 — semantic completeness and dynamic pause diagnostic
The live specialist now requires a v3 rule inventory for each supplied source and each allowed operation. It scans all clauses, explicitly checks Hit and Damage independently, records applicable/excluded/alternative/baseline/no-rule rows, then reconciles every APPLY row to exactly one executable effect. Literal source excerpts and complete source-operation coverage are validated before the Engine sees the proposal; incomplete/inconsistent reviews enter the existing configured retry loop with an INCOMPLETE_MODIFIER_REVIEW warning. No extra LLM call is made, including at limit 1; the response budget is raised to the existing adapter maximum. The private combat journal retains the accepted review; no private text is projected to players. Distinct non-overlapping clauses may contribute to the same signed operation, but duplicate/overlapping clauses, exclusive groups and multiple absolute replacements are rejected. The gateway obtains the actual exhausted attempt count from the Engine snapshot, not a hard-coded string. Legacy scripted fixtures use an explicitly test-only subclass so earlier deterministic coverage is preserved; strict v3 tests exercise the production path. A self-reported inventory cannot prove that a model noticed all clauses or reasoned correctly; genuine provider UAT is still mandatory. No species-specific rules, new provider, external verification calls, or scope expansion into DES-001.7.4.1.

Optional real-provider demonstration on the configured developer workstation: `python -m aidm.combat.test.test_modifier_semantic_review` with AIDM_LIVE_LLM=1, AIDM_LLM_MODEL and the existing securely configured OPENAI_API_KEY. Reports only expected/actual totals and status for leader, unfamiliar creature and player-side effects; no dice, no credentials or source narratives in output. This is developer demonstration, not BON acceptance.


## Owner-directed melee contract redesign (Round 3)
The default ModelModifierAgent melee path now uses exactly status/reason/hit_modifiers/damage_modifiers with strict Responses API json_schema. Non-melee uses the existing legacy interpreter; historical contract/lifecycle tests remain explicitly legacy. Python validates source ID, nonzero signed integer in existing -5..5 bounds, reason, duration, baseline overlap and exact repeated contributions; mechanical identifiers are Python-owned. Distinct reasons from one source may coexist; semantic equivalence and exclusivity are not proven by schema. Non-ACTION duration is rejected rather than converted or omitted. ATTACK_BAND stays in independently authored encounter/attack table context, not an LLM signed modifier. No semantic verifier added. Real catalogue snapshot handoff and live demonstration are required before full regression or BON UAT. No provider calls or source data fabricated here.

### Initial real-model demonstration only
From clean exact branch checkout on PEQUOD, use the existing read-only SQL identity and pyodbc, configured AIDM_LIVE_LLM=1 and AIDM_LLM_MODEL and securely supplied key. Run `python -m aidm.combat.test.live_melee_demo --source-checked` for the inactive SourceChecked test row (omit flag for Approved Active); optionally pass `--record-date YYYY-MM-DD`. It pins the actual unique catalogue row by re-resolving its exact date, builds explicit mocked encounter roles and fixed attack dice, and captures actual provider payload and response for each attempt in a private Git-ignored reports folder. No fabricated SQL fallback. A first-pass 5/5 with zero warning/retry is the gate, not a full regression or UAT. Read the output JSON; do not commit it or send API keys. Full CI deliberately deferred per owner instruction.


### Genuine PEQUOD demonstration 1 — 29 Nov 2026
Owner console and all 27 response texts supplied for exact candidate 44bf6e31b9a92799359745e1591e349e151c0814, real pinned Orc 2026-11-21 (MentzerBECMI), ODBC Driver 17, SourceChecked test mode. All 27 responses had expected signed Hit/Damage and ACTION; all five first replies were semantically correct. Actual committed gate 4 PASS, 1 BLOCKED (ordinary leader underground), 27 requests, 23 warnings, first-pass 0/5. Root cause: redundant top-level OK reason empty in each rejected response, legal by the API schema but rejected by Python. Fix only the OK summary check: required string, maximum 500, may be empty. NEEDS_RULING and each effect reason remain nonblank. No prompt/schema changes or species logic. New focused tests cover all five observed response shapes and invalid reasons. Fresh live gate still required before full regression or UAT. Evidence folder reports/modifier-live/20261129T172953109684Z-44bf6e31b9a9 remains untouched.


### Genuine PEQUOD demonstration 2 — initial live gate PASS, 29 Nov 2026
Owner supplied terminal result on exact detached candidate `feab8635c150dfca6ff9fa4cbd84bb0105cb21b1`, explicit `--server PEQUOD --driver "ODBC Driver 17 for SQL Server" --record-date 2026-11-21 --source-checked`. All five scenarios PASS with one genuine provider request and zero warnings each; FIRST-PASS GATE 5/5. Harness gates include the actual deterministic committed special modifiers and hit/damage arithmetic. Expected/committed totals: ordinary underground 0/0; ordinary daylight -1/0; ordinary leader underground 0/+1; ordinary leader daylight -1/+1; tribal chieftain daylight -1/+2 (no ordinary leader stacking). Total 5 calls, 0 warnings, no blocked scenarios. Evidence folder on PEQUOD `reports/modifier-live/20261129T173346122115Z-feab8635c150`. Console supplied by owner; raw new case files and manifest not independently read here. Previous run preserved separately. This documentation-only commit starts developer regression following the passed live gate; application and test code remain identical to the demonstrated SHA. PR35 remains draft/unmerged, no Functional UAT reassignment or acceptance yet. Persistent effect execution in v4 remains explicitly out of scope; existing legacy morale/lifecycle retained.

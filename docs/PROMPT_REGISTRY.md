# DES-042.3 — immutable prompt registry, compatibility release

Approved design: DES-042.2 v1.4, OneNote §4a. Frozen integrated source:
`21b88b5bd93afb25ecb0d42adfbc27edd00aa832`. Private live evaluation
baseline run `271e1849649d4dfb81699fb7a1089129` remains in PEQUOD; this change
does not change its quality disposition or execute another paid evaluation.

## Runtime contract (owner-directed decomposition, v1.1.0)

`aidm/resources/manifest.json` indexes one exact resource set (stable ID,
revision, path, SHA-256, ownership, allowed tasks, role and dependencies).
Each model-capable task has one adjacent JSON binding and Markdown task
instruction. Its binding is the only mapping of persona, ordered skills,
repair skills, code-owned context/response contract, empty model_tools and
descriptive host operations. CB-07/08 also bind the four compatibility
instruction fragments used in the legacy request payload. Host operations
and context are not executable from JSON.

This release is **DECOMPOSED_EXACT**. The two persona Markdown files and
five SKILL.md files now hold the original role and procedural passages,
organised as named, exact-byte variants. Each task Markdown contains the
remaining task-specific content and explicit `[[AIDM:PERSONA]]` or
`[[AIDM:SK-01]]`-style slots. Its adjacent binding alone selects the
variants within its authorised persona and skill families. The registry
validates and replaces the fixed slots in their original positions once
when loading the immutable resource set. The actual host selects the
specific binding at each planning, round-specialist and legacy-repair
invocation. No user text, context, template expressions, dynamic dispatch
or arbitrary paths are used in composition.

Role and skill passages are shared when the original wording is identical;
different wording stays in separate named variants rather than rewritten
into a generic instruction. The mixed round-agent and plan branches
remain present in the rendered instructions to preserve exact parity.
CB-09 has no standalone persona passage in the original, and CB-04
has no separately mapped skill. The approved revised 1988 DM voice remains
inactive. Generalising variants, removing unrelated branches, changing
instruction order or adopting new persona/skill wording would be a
separate semantic change. No quality fixes or context changes here.

| ID | Existing invocation | Binding |
|---|---|---|
| DM-01 | Conversation / stat facts / repair | dm/combat-conversation |
| CB-01 | HUMAN plan / repair | combat/plan-human-round |
| CB-02 | INDEPENDENT plan / repair | combat/plan-independent-round |
| CB-03 | INTENT | combat/interpret-melee-intent |
| CB-04 | CONDITION_PROPOSAL | combat/propose-condition |
| CB-05 | NARRATE | combat/narrate-verified-events |
| CB-06 | Current melee / repair | combat/interpret-melee-modifiers |
| CB-07 | Legacy modifier / morale | combat/interpret-legacy-modifiers |
| CB-08 | REPAIR_MODIFIER_JSON or RETRY_MODIFIER_INTERPRETATION | combat/repair-legacy-modifiers |
| CB-09 | SAVING_THROW | combat/interpret-saving-throw |
| CB-10 | INTERPRET_ACTIVE_EFFECTS (status in the DES-006.3 addendum) | combat/interpret-active-effects |
| CB-11 | READ_SPELL (proposed; see the DES-001.4.2 addendum) | combat/read-spell |
| LG-01 | Direct intent compatibility | legacy/direct-intent |
| LG-02 | Direct narration compatibility | legacy/direct-narration |

The manifest holds the current revision and approval of every resource; this table does not repeat them.

**Contract fragments in the context.** Some instructions are sent with the facts and not in the instruction text, so requests that do not need them stay unchanged: `movement_contract` (CB-01 in movement battles), `npc_light_contract` (CB-02 in lit battles), and `npc_order_contract` and `weapon_switch_contract` (DM-01). Proposed: `spell_contract` (CB-01, DM-01) and `active_effects_contract` (CB-01, CB-02).

ST-01 is the synthetic demonstration, with its original test-only inline
instruction; ST-02 is the non-invoking gateway placeholder. Neither is an
active gameplay task or registered in the live manifest. Generic injected
transport test seams remain supported and report LEGACY_INLINE, not an
invented resource identity. Source-specific game guidance, player text,
typed context, schema, policy, retry metadata and player-visible UI text
remain where they were.

### Request settings owned by code

Output ceilings and reasoning effort are request settings, not prompt text, so they are set in code and are not in the
bindings. Changing one needs owner approval, a test that pins it, and an entry here.

| Setting | Applies to | Value | Approval |
|---|---|---|---|
| `reasoning.effort` | CB-02, hostile collective plan only, first attempt and repairs (`round_agent.HOSTILE_PLAN_REASONING_EFFORT`) | `low` | DES-035.8, ALEK / Owner, 25 Dec 2026 ([evidence](PERFORMANCE_ROUND_1_035_8.md)) |
| `reasoning.effort` | CB-11, both attempts (`spell_rules.SpellReader.EFFORT`) | `low` | **Pending**, with the prompt (DES-001.4.2) |
| `reasoning.effort` | CB-02, the plan of a creature that a spell has won over, all attempts (same constant as the hostile plan, which it has left) | `low` | **Pending**, with the texts (DES-001.4.2) |

Every other request, including CB-01, the allied and stationary CB-02 plans and the CB-02S movement steps, sends no
`reasoning` field and so runs at the provider's default. No resource, revision or hash changed for this setting.

## Fail closed and telemetry

Package-relative stdlib loader verifies the complete set on first trusted
import, then caches immutable resources. Exact UTF-8 read, bounded size,
strict JSON, duplicates, revisions, hashes, path containment, symlink,
dependency graph, task scope, binding role, response/context contract
and host references are checked. No hot-reload or fallback. No model is
allowed to select resources or acquire new authority. The existing
Responses adapter sends precisely the original serialized request.
Resource-sourced string values carry a host marker; audit resolves the
existing fixed task ID, checks exact selected instruction and response
contract before provider transport, and attaches resource-set, binding,
task-template, active persona/skill-family and exact selected variant/legacy
fragment identities to TaskIdentity. The task-template hash is distinct from
the rendered-instruction SHA. CB-08 includes the dynamic SK-05 legacy
repair fragment located alongside that skill; CB-07 does not include it.
Existing rendered-instruction SHA, counts, receipt, validation,
retry and restricted trace remain; no new provider calls or prompt bodies
in ordinary telemetry. Generic direct diagnostic calls keep LEGACY_INLINE.

## Release and verification

Existing protected source clone/check-out deploys tracked resources with
the exact source; .gitattributes prevents CRLF conversion of hashed
resource bytes on Windows. No additional dependency or manual copy.
Resource validation is exercised in normal startup/preflight. Rollback
restores exact previous source and its resource set together. Do not
manually edit deployed files. Future approved changes need a resource
revision and manifest/hash update; semantic changes require separate
review and evaluation.

Canonical CI fetches the frozen ancestor, archives it and runs
scripts/capture_prompt_parity.py against the original and candidate with
fixed injected responses. The test compares complete wire SHA-256,
instructions/input/schema hashes, request counts/order and safe typed
outcomes for all production tasks and retry variants, including the
DES-015.5.2 stat query and follow-up. Resource integrity/missing data,
unknown/unauthorised component and malformed variant rejection, packaged
zip reading, actual host task selection and provider audit identity tests
are also included. No live calls: this is byte parity and deterministic contract
evidence, not evidence of improved semantic behavior. The live baseline's
failures remain for ALEK/BON separate disposition. No release promotion
until appropriate quality acceptance; technical handback to ALEK.

## DES-018.2.3 addendum — autonomous light handling (CB-02, approved 24 Dec 2026)

**Status: approved.** The owner approved the exact fragment text on 24 Dec 2026 (Airtable, DES-018.2.3; Git blob `8da344df46dc`) and confirmed it on 28 Dec 2026. It was introduced with BIND-CB-02 1.18.0 and resource set 1.37.0. The only new resource is
`FRAG-NPC-LIGHT-CONTRACT@1.0.0` (`tasks/combat/fragments/npc_light_contract.md`), bound to CB-02 as the compatibility
fragment `npc_light_contract`. It follows the pattern DM-01 and CB-01 already use (`npc_order_contract`,
`movement_contract`): the host puts the fragment text in the planning **context**, never in the instructions.

* **Unlit encounters are unchanged, byte for byte.** The rendered CB-02 instructions are the same bytes (SHA-256
  `e069e19f…f649`, still pinned by `test_prompt_registry.py` and the parity baseline) and the fragment is supplied only
  when the encounter models light. No unlit request, schema or response contract changes.
* **Lit encounters** receive `npc_light_contract` in the CB-02 context, and an autonomous plan may return a
  `light_commands` list (schema variants `LIT_SCHEMA`, `LIT_INDEPENDENT_MOVEMENT_SCHEMA`, `LIT_COLLECTIVE_SCHEMA` in
  `aidm/combat/party_plan.py`, chosen by `round_agent` from the presence of `lighting` in the context).
* **The model proposes; Python decides.** Every entry is a typed NPC tool call previewed through the Bookkeeper while the
  plan is checked (a refusal is a repairable `LIGHT_COMMAND_REFUSED` carrying the Bookkeeper's own reason; on the group's
  last permitted attempt an illegal entry is left out and recorded privately, so a light never costs a round its plan),
  and is carried out only inside the engine's round acceptance, after every declared attack has been validated.
* **Rollback** is the previous resource set: restoring BIND-CB-02 1.17.0 and removing the fragment restores the exact
  earlier behaviour (the code then never finds the fragment and a lit encounter's autonomous plans cannot be planned, so
  roll back the source and its resources together, as for every release).
* **Later wording changes** need a new review: a new fragment revision and manifest hash, no code changes.

## DES-006.3 addendum — reading active effects (CB-10, approved 28 Dec 2026)

New task CB-10 `interpret-active-effects`, revision 1.0.0 (1.1.0 since 30 December 2026, see the DES-001.4.2 addendum): one effect's rule text in, typed rules out. No existing prompt text, schema, token limit or effort changed. Response ceiling 4,096 tokens (the same as CB-06), provider default effort, at most two attempts.

**Status: approved by the owner on 28 Dec 2026.** 1.0.0 is the text of 0.5.0, byte for byte; its rendered hash is pinned in the tests. A new prompt can start as `proposed`: list its id in `PROPOSED_TASK_IDS` and mark its manifest rows `proposed`. `instructions_for` then refuses it with `PROMPT_NOT_APPROVED`, and `proposed_instructions` returns the text for offline tests and evaluation only.

**0.2.0 (BON's review, 28 Dec 2026):** `NONE` only when there is no in-scope ongoing rule; anything material that cannot be expressed is `NEEDS_RULING`. Attack, hit and injury are defined separately. A suspended passage must match exactly one rule's passage. New input `handled_elsewhere`.

**0.3.0 (same review):** which kinds always use SUBJECT; `OBSERVE` is sight only; `OTHER` is relative to the affected party; facts in one rule are joined by AND; passage length; `reassess_on` never replaces a missing fact.

BON ran 0.1.0 live once on 28 Dec 2026 (7 of 7 samples, `gpt-6-luna`). BON ran 0.3.0 once the same day: 9 of 11 samples, 12 calls. 0.2.0 was not run.

**0.4.0 (after the 0.3.0 run):** relationships, attitudes, loyalties and duties are always their own `BEHAVIOUR` rule, with an example. Each fact arrives with the kinds of rule it may be used in. Several independent triggers give one `WHEN` rule each. A correction request now names every fault by rule and returns the refused rules. BON ran it once on 28 Dec 2026: 12 of 13 samples, 13 calls.

**0.5.0 (after the 0.4.0 run):** `source_described_as` carries the exact words by which a text means the effect's source, supplied by the trusted caller. Nobody else a text mentions may be taken for the source. BON tested it live on 28 Dec 2026; the result belongs in the Airtable Story DES-006.3.

**A later change** of text, schema, effort or token limit needs a new evaluation run, a new revision and owner approval. See [Active effects](ACTIVE_EFFECTS_DES_006_3.md).

## DES-001.4.2 addendum — reading spells (CB-11, proposed 28 Dec 2026)

New task CB-11 `read-spell`, revision 0.8.0: one spell's printed rule, the owner's rulings and the referee guidance in; typed data out. It states the ways to aim the spell, its saving throw, dice, results and duration, which creatures it can affect, what interrupts a casting and whether it can be cast now. Response ceiling 4,096 tokens (the same as CB-06 and CB-10), effort `low`, at most two attempts. Python checks every quotation and number.

**First live check, 29 December 2026 (0.1.0, gpt-6-luna): 5 of 16 PASS.** The model gave four different answers to "what interrupts a casting", let a caster with full hands cast, excluded the ogre from Sleep as "very large", and asked for a ruling on the texts for charmed and for a kept missile. Revision 0.2.0 said these things in plain words and was never run live. Revision 0.3.0 adds the owner's rulings of 29 December: any attack before the magic phase interrupts, melee prevents casting, and one free hand is enough. `IN_MELEE` is a new answer for `spoiled_by`.

**Second live check, 30 December 2026 (0.3.0): 13 of 16 PASS.** Every reading of what interrupts or prevents a casting was right. The model asked for a ruling on how many missiles a first-level caster has and on the words "with a weapon or with harmful magic" in the Protection from Evil text; the reading of Light differed. Revision 0.4.0 states the number of missiles and says "in any way" instead. Revision 0.5.0 adds the owner's house rule that Hit Dice, not size, decide whom Sleep affects.

**Third and fourth live checks, 30 December 2026: 16 of 16 PASS on 0.4.0, 15 of 16 on 0.5.0.** The Light text is the same in both. On 0.5.0 the model also let light shine from the eyes of a blinded creature; the book does not settle this, and the owner then ruled that the light does shine. Revision 0.6.0 says so.

**Fifth live check, 30 December 2026 (0.6.0): 14 of 16 PASS.** The Light ruling was read correctly. The model asked for a ruling on whether creatures have eyes and on which weapons are edged. It had settled both in earlier runs. The cause was the instruction to use only the supplied texts. Revision 0.7.0 keeps the rules to the supplied texts and allows everyday knowledge about ordinary things. The check can now run several times (`--times 3`), because one run does not show what the model answers only sometimes.

**Sixth live check, 30 December 2026 (0.7.0, three runs): 44 of 48 PASS.** Every refused reply was refused for its quotation and not for its meaning. Python now finds the quoted words in the text and keeps the text's own words (`aidm/combat/quotation.py`); it still refuses another number or a missing "not". Revision 0.8.0 says how to quote a duration that lasts as long as the spell, and that a magic missile also harms a creature that only magical weapons can hurt (confirmed by the owner the same day).

**Seventh live check, 30 December 2026 (0.8.0, three runs): 47 of 48 PASS.** For full hands the model once named the casting rule as the source and not the fact about the hands. The reading was right; the code now accepts it. No text changed.

**CB-10 1.1.0.** The owner directed on 30 December 2026 that the model must use its own judgement. CB-10 now says: the rules come from the text, the present situation from the supplied facts, and everything else is everyday knowledge. It asks for a ruling only when a sensible referee could not settle the point either. The change is in the paragraph PLAIN SENSE and in the first sentences of NEEDS_RULING. Live check on 30 December 2026: 14 of 14 PASS, in two runs. All results: [test specification](SPELL_TEST_SPEC_DES_001_4_2.md).

**Status: proposed. The owner has not approved it.** `instructions_for` and `fragment_for` refuse all of the following, and only a host with `AIDM_SPELL_LAB=1` uses them:

| Text | Goes to | Purpose |
|---|---|---|
| `TASK-CB-11` 0.8.0 | CB-11 | The instructions |
| `FRAG-CASTING-GUIDANCE` 0.11.0 | CB-11, and each condition text to CB-10; `requests` only to DM-01 and CB-02; `for_later_spells` to no model | How the referee applies the six spells, from the owner's clarifications of 28 December, with the source of each text. Also how a charmed person takes orders: since 0.10.0 as the caster's NPC, by the owner's ruling |
| `FRAG-SPELL-CONTRACT` 0.2.0 | CB-01 context, only when the player speaks about a caster | How to write down an order for a spell, without judging it |
| `FRAG-DM-SPELL-CONTRACT` 0.1.0 | DM-01 context, only when a listed character is a caster | A spell is a round order, never an ordinary attack |
| `FRAG-ACTIVE-EFFECTS-CONTRACT` 0.3.0 | CB-01 and CB-02 context, only when a listed actor is under an effect or a creature fights for us | Follow the conduct an effect asks for; how a charmed creature plans; that nobody of the party attacks one unasked |
| `FRAG-DM-INFLUENCE-CONTRACT` 0.3.0 | DM-01 context, only while a creature listens to a character | What a charmed creature answers to an order: accept, stop or refuse |

No approved instruction text, schema, ceiling or effort changed. A plan without a caster sends the same request as before. A plan with one uses a schema variant with a `spell` object in each order. While a creature listens to a character, the conversation schema has the existing `npc_order` object with one more operation, `REFUSED`; `NPC_ORDER` and its approved text for standing orders are unchanged. Bindings: CB-01 1.20.0, CB-02 1.21.0, DM-01 1.19.0, CB-11 0.11.0; manifest 1.47.0.

**Charm Person after its first UAT, 30 December 2026.** The instructions of CB-11 are unchanged. In the charm text "abilities and side" is now "abilities", by the owner's ruling that a charmed creature is in effect the caster's NPC. That changes one of the nine spell requests and one of the seven condition requests; the rest are the same except for the version label of the guidance, and their live results above still count. To run live: the charm texts (`python -m aidm.evaluation.spells --live --only charm`) and the two texts on orders (`python -m aidm.evaluation.charm_requests --live`).

**After BON's first live runs, 31 December 2026.** `FRAG-DM-INFLUENCE-CONTRACT` 0.3.0 changes two sentences: the creature's answer is a reaction on the spot and tells nothing of the deed, and a refusal gives its reason. No other text changed. CB-02 gets one more object of facts for a charmed creature (`around_friend`); its text needs no change for that.

**After BON's first browser test, 31 December 2026.** The planner had refused a Charm Person at a skeleton by itself. `FRAG-SPELL-CONTRACT` 0.2.0 says that it writes down what the player orders and does not judge it: any creature the player names is the target, and what the player did not say stays null, for the host to ask. It explains the new repair code `SPELL_ORDER_REQUIRED`. The list of spells in the context no longer says what a spell does, and says when to choose a way only where there are several. While a creature that the party has seen is out of sight, the context names it (`seen_earlier_and_out_of_sight_now`). No other text changed, and the requests of the three earlier live checks are the same byte for byte. To run live: `python -m aidm.evaluation.spell_orders --live`.

**After BON's second browser test, 1 January 2027.** No text that a model reads has changed. `FRAG-CASTING-GUIDANCE` 0.11.0 has one more field for the host, `for_later_spells`: the sentence of Shield that casting carries out when a Magic Missile arrives ([between the two readers](requirements/des-001-4-spell-phase.md#between-the-two-readers)). Every request of the spell check and of the charm check is byte for byte the same as on `f10551a`. What differs in play: the facts for DM-01 name the armour class an effect gives (`in_effect`), and the narrator reads why an effect prevented something. **One setting more is proposed:** in a battle with casting CB-05 may use 600 output tokens instead of 250. To run live: `python -m aidm.evaluation.spells --live --only shield --times 3`.

**To approve:** run `python -m aidm.evaluation.spells --live`, `python -m aidm.evaluation.charm_requests --live` and `python -m aidm.evaluation.spell_orders --live`, review the texts, decide on the two proposed settings (the `low` effort for a charmed creature's plan and the 600 tokens for the narrator), then change the seven `proposed` rows of the manifest to `approved`, move `CB-11` from `PROPOSED_TASK_IDS` to `TASK_IDS` and pin its hash. No other code changes. See [the spell phase](requirements/des-001-4-spell-phase.md#implementation--des-00142-28-december-2026).

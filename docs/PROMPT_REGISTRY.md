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
| LG-01 | Direct intent compatibility | legacy/direct-intent |
| LG-02 | Direct narration compatibility | legacy/direct-narration |

The manifest holds the current revision and approval of every resource; this table does not repeat them.

**Contract fragments in the context.** Some instructions are sent with the facts and not in the instruction text, so requests that do not need them stay unchanged: `movement_contract` (CB-01 in movement battles), `npc_light_contract` (CB-02 in lit battles), and `npc_order_contract` and `weapon_switch_contract` (DM-01).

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

New task CB-10 `interpret-active-effects`, revision 1.0.0: one effect's rule text in, typed rules out. No existing prompt text, schema, token limit or effort changed. Response ceiling 4,096 tokens (the same as CB-06), provider default effort, at most two attempts.

**Status: approved by the owner on 28 Dec 2026.** 1.0.0 is the text of 0.5.0, byte for byte; its rendered hash is pinned in the tests. A new prompt can start as `proposed`: list its id in `PROPOSED_TASK_IDS` and mark its manifest rows `proposed`. `instructions_for` then refuses it with `PROMPT_NOT_APPROVED`, and `proposed_instructions` returns the text for offline tests and evaluation only.

**0.2.0 (BON's review, 28 Dec 2026):** `NONE` only when there is no in-scope ongoing rule; anything material that cannot be expressed is `NEEDS_RULING`. Attack, hit and injury are defined separately. A suspended passage must match exactly one rule's passage. New input `handled_elsewhere`.

**0.3.0 (same review):** which kinds always use SUBJECT; `OBSERVE` is sight only; `OTHER` is relative to the affected party; facts in one rule are joined by AND; passage length; `reassess_on` never replaces a missing fact.

BON ran 0.1.0 live once on 28 Dec 2026 (7 of 7 samples, `gpt-6-luna`). BON ran 0.3.0 once the same day: 9 of 11 samples, 12 calls. 0.2.0 was not run.

**0.4.0 (after the 0.3.0 run):** relationships, attitudes, loyalties and duties are always their own `BEHAVIOUR` rule, with an example. Each fact arrives with the kinds of rule it may be used in. Several independent triggers give one `WHEN` rule each. A correction request now names every fault by rule and returns the refused rules. BON ran it once on 28 Dec 2026: 12 of 13 samples, 13 calls.

**0.5.0 (after the 0.4.0 run):** `source_described_as` carries the exact words by which a text means the effect's source, supplied by the trusted caller. Nobody else a text mentions may be taken for the source. BON tested it live on 28 Dec 2026; the result belongs in the Airtable Story DES-006.3.

**A later change** of text, schema, effort or token limit needs a new evaluation run, a new revision and owner approval. See [Active effects](ACTIVE_EFFECTS_DES_006_3.md).

## DES-001.7.4.3 addendum — plain sense in the combat rule prompts (30 Dec 2026)

**Owner's direction, for every prompt that interprets rules:** the model is used for its judgement, so a prompt must not forbid it. The game rules come from the supplied texts, never from what the model remembers of other editions. The present situation comes from the supplied facts. Everything else is the model's own judgement, as a sensible referee's would be; it asks for a ruling only where such a referee would have to ask.

`SK-01` 1.2.0 says this in three of its variants. CB-06 (combat modifiers, binding 1.6.0) and CB-09 (saving throws, binding 1.2.0) therefore have new instructions. The facts of the battle stay as strict as before: plain sense never creates a modifier and never settles an unknown fact, and `FULL_DAYLIGHT=false` is still not daylight. CB-02, CB-07 and CB-08 only name the new revision; their instructions are unchanged. No schema, effort, token limit or code changed.

**Status:** not checked live. It covers only this part of DES-001.7.4.3; the rest of that Story is open. CB-10 and CB-11 get the same direction in DES-001.4.2.

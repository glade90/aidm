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
| LG-01 | Direct intent compatibility | legacy/direct-intent |
| LG-02 | Direct narration compatibility | legacy/direct-narration |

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

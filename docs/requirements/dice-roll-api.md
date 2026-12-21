---
title: "AIDM - Dice and Roll API"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-20T16:15:31Z"
updated: "2026-11-20T16:15:31Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM - Dice and Roll API

**Document:** AIDM-CMB-DICE-001 · **Accepted historical Design:** AIDM-DES-005.1 v0.3, Complete/Project Owner-approved 20 November 2026, 0.50 actual hours. **IMPORTANT PROPOSED CHANGE:** v0.4 owner architecture correction in §10, **pending new review/signoff** : physical Die has ID/colour/number of sides, raw DiceRoller returns unmodified faces only; ALL arithmetic/modifiers belong to Combat Rules/Resolution. §§2–9 record historical v0.3 semantics and must not be mistaken for corrected architecture. **Active Technical Build:** DES-005.2 (COSTA Sprint 2 Iteration 2.1, PR \#12 READY, OPEN/UNMERGED, old modifier contract; merge hold recorded). Future heterogeneous raw batch: DES-005.3, Project Backlog. No changes to historical design hours; proposed v0.4 not yet an accepted Build contract.

## 1. Purpose, sources and non-goals

Specify a small deterministic, testable and auditable dice generator **while preserving the identity of the particular dice a player chooses to roll**. The Project Owner explained that a D&D player's dice collection has distinct colours, shapes, physical characteristics and sentimental histories: during play Alho uses the **red d20** and Evro the **gold d20**. Distinct dice of the same face count must not become interchangeable anonymous random generators in the event history. Source basis: AIDM Combat Requirements C-04, MEM-03, NFR-01 (reproducible outcomes) and user's 20 November 2026 clarification (physical die identity and future on-screen collection). Golden Braid Engineering Standards §6.5 governs deterministic testing.

**Critical separation:** Dice generation returns numbers and provenance. It does **not** decide whether a combatant attacks, a hit succeeds, a saving throw fails, morale should be checked, initiative order, modifiers or damage rules. No arbitrary dice expression becomes automatically permissible under Mentzer Basic just because the roller can parse it. Callers must validate the chosen dice expression and any modifier against the approved versioned rules profile before invoking the roller. Actual rulebook tables, phase sequence and die expressions are not asserted verified by this generic tool Design.

**Out of scope for COSTA 's initial 005.2 Build:** full DiceCollection CRUD/database, persistent die catalogues, player-to-character preference UI, 3D dice geometry/materials/textures/physics, rule adjudication, hit/damage/morale, Bookkeeper/event persistence, browser rendering, LLM/CrewAI and complete parent DES-005 tool catalogue. **In scope now:** an OPTIONAL stable die-instance identity per rolled face so history can identify specifically which die was rolled. The richer collection model and future rendered dice are defined at the design level in §8 for later implementation.

## 2. Proposed API and typed data contract

**Main API:** DiceRoller(source: RollSource).roll(request: RollRequest) -&gt; RollResult. The API is ordinary in-process Python, independent of FastAPI/Braider, with an injected randomness source. Optional helper parse_dice_expression(expression: str) -&gt; (count, sides, modifier) normalises the limited shorthand below; no second message-envelope implementation. Developer may choose frozen dataclasses or equivalent with static typing.

**Field** | **Contract (v0.2)**  
---|---  
RollRequest.count | Positive integer number of dice, default 1; safety cap 100 dice (engineering cap, not game rule).  
RollRequest.sides | Uniform faces 1..sides; integer 2..1000, rules profile DES-003 decides allowed die for procedure; reject boolean/noninteger.  
RollRequest.modifier | Integer added ONCE to sum; default 0; \|modifier\| ≤ 1,000,000; no clamping or assumed game mechanics.  
RollRequest.request_id / correlation_id | Required caller-supplied nonblank identifiers, preserved without implying committed game action.  
RollRequest.purpose / actor_id | Optional opaque rule/purpose and character/actor identifiers supplied by caller; not interpreted as permissions.  
RollRequest.die_ids | **NEW:** Optional ordered tuple of stable physical/virtual die instance IDs, **one per rolled face**. Length must equal count when present. Repetition allowed (one physical d6 may be rolled twice). Caller/collection authority validates existence and matching number of sides; don't fabricate a named die when missing.  
DieResult | Each result has 1-based index, rolled value, sides, RNG provenance FIXED/SYSTEM_RANDOM, optional 0-based fixed queue offset, and the corresponding **die_id** (or explicitly UNASSIGNED/none). Identity of the die and randomness source are independent axes.  
RollResult | Immutable ordered DieResult records; count, sides, modifier, raw_sum, total, request/correlation IDs, purpose/actor, and source metadata. Serializable by a caller; at most source/identity metadata, never a claim of a committed event.  
Die descriptor / DiceCollection | **Designed now, built later:** stable die_id; sides; descriptive name; color(s); material/finish/translucency; visual characteristics; user/collection association; sentimental story; image/3D optional; character preferences. See §8. Not part of isolated 005.2 utility.  
Errors | InvalidDiceRequest / FixedRollsExhausted / FixedRollOutOfRange or equivalent; reject incorrect die_ids cardinality before RNG/queue consumption. Unknown/mismatched IDs must be blocked by a future trusted collection resolver, not accepted as verified.  
  
**Source control:** The RollSource abstraction has one roll_many(count:int, sides:int) operation returning an ordered tuple of faces and sufficient metadata to identify the roll source. The production implementation uses a local unbiased random integer generator (e.g. Python secrets.randbelow(sides)+1 or equivalent); tests use FixedRollSource(\[...\] ). Neither type calls any LLM, network service or database. An optional seeded source might be useful for broader simulations later, but a seed **alone** does not substitute for recording exact outcomes for replay.

## 3. Supported notation and validation

**Small syntax only:** dS, NdS, dS+M, NdS+M, NdS-M, with base-10 positive integer N and S and nonnegative integer M; uppercase D accepted. Trim only surrounding whitespace; whitespace inside expression is not supported. Examples: d20, 2d6, 3d4-2, d100, 1d8+1. Parsed notation resolves into exactly the typed count,sides,modifier; modifier is applied once, not to each die. No arithmetic or dynamic expression evaluation (eval prohibited).

**Explicitly unsupported:** bare numeric constants; concatenated sums such as 1d6+1d4; exploding dice, rerolls, keep/drop-highest, comparisons, parentheses, percent shorthand d%, dice pools beyond one type per request, float modifiers and free-form language. Future rule-specific expression support requires explicit design/test extension. Rule profiles may authorise/deny particular standard notation, such as 2d6 for an appropriate game procedure, but no game-specific rule is embedded in this parser.

Validate all typed fields, numeric bounds and the entire expression **before** consuming the random source; reject 0 or negative count, fewer than 2 sides, oversized inputs, booleans, malformed notation, absent/blank IDs, and non-integer modifiers with a clear typed exception. Roll faces must be integers between 1 and sides, inclusive; reject out-of-range generated or supplied values.

## 4. Deterministic fixed-roll queue

**FixedRollSource** is an injectable ordered list/tuple of exact die face values; the nth draw consumes the nth queued value regardless of call boundaries, with a monotonic 0-based cursor. It must **never** fall back to live random generation when exhausted, nor substitute zero, reroll values, wrap around or silently clamp an illegal face. Before a roll_many(count,sides) request commits a cursor advance, preflight both sufficient remaining values and every next value's range for this particular die. On an insufficient/invalid batch, reject **without consuming any values** , so a failed request cannot desynchronise later deterministic tests.

For FixedRollSource(\[4, 3, 6\]), first request 1d6 consumes queue offset 0 and yields 4; second 2d6 consumes offsets 1–2 and yields (3,6), total 9. A subsequent d6 raises exhaustion; no randomness or partial RollResult. If fixed queue supplies \[7\] to d6, reject the whole request and keep cursor at 0; that same 7 is valid for a future d8 test. Every returned RollResult includes ordered faces and identifies FIXED versus SYSTEM_RANDOM so a transcript cannot falsely describe a synthetic roll as a live random one.

## 5. Provenance and game-state authority

Store/emit a fully machine-readable **RollResult including the identity of each die used** (when a selected die was supplied), besides the rolled face, RNG source, order, request/correlation IDs and purpose. The application records a stable die_id (e.g. distinct red d20 owned by the player and selected for Alho, or gold d20 selected for Evro). The die's stable identity is NOT the same as FIXED/SYSTEM_RANDOM provenance: both must be recorded independently. DES-006 state, DES-007 event/replay and DES-017 Bookkeeper persist the roll event and maintain/associate any collection revisions. At event commitment, log selected die_id, optional stable descriptor/version or small historical visual snapshot, actor, face and RNG provenance, enabling later display even if the die's name/appearance changes. This tool neither allocates the global encounter-event number nor persists state. On replay, use the recorded face with the recorded die identity—not a new RNG draw. Roll request IDs alone are not a source of idempotence; domain owners ensure no double commits.

Never let LLM narration, browser rendering or a model proposal fabricate or replace a die outcome. Provenance distinguishes FIXED fixtures from genuinely generated SYSTEM_RANDOM. The roller may return a raw negative total after a penalty; whether the game clamps, succeeds, fails or applies another mechanic belongs to the approved rules profile and deterministic rules engine.

## 6. Minimum developer tests — explicit oracles

**Case** | **Input / fixture** | **Expected outcome**  
---|---|---  
D01 typed single-die minimum and maximum | d20 fixed \[1\], then d20 fixed \[20\] | Faces and totals 1 and 20, with valid 1..20 inclusive bounds  
D02 compound sum + modifier | 2d6+3 fixed \[2,5\] | Faces (2,5); raw_sum 7; total 10; modifier applied once  
D03 negative modifier without clamp | 3d4-2 fixed \[1,4,2\] | Faces (1,4,2); raw_sum 7; total 5  
D04 other face and case parsing | d100 fixed \[100\]; 1D8+1 fixed \[8\] | 100 and 9 respectively; uppercase D supported; outer whitespace harmless  
D05 ordered calls and provenance | one shared queue \[4,3,6\], first 1d6 then 2d6 | First face 4 at queue offset 0; next faces (3,6) offsets 1,2; per-request die_index 1..count, preserved IDs/purpose, FIXED source indicated  
D06 queue exhaustion atomic | queue \[5\], request 2d6 | Exhaustion error; no partial result; cursor stays 0; next 1d6 returns 5  
D07 illegal queued face atomic | queue \[7\], request d6 then d8 | d6 rejects out of range, leaves cursor 0; d8 accepts 7  
D08 malformed/excessive request | 0d6, d1, d0, 101d6, 1d6+1d4, 2d6++1, d6.5, boolean typed input, missing IDs | Each rejects before source consumption; clear safe error; no value generated  
D09 multiple calls and negative total | 2d6-8 with fixed \[1,1\] | Total -6 (no mechanic invented by clamping), explicit individual faces  
D10 source injection and offline safety | Fixed source with test monkeypatch guarding real RNG/network | Never accesses live randomness, provider, database or network in fixed mode; import has no roll side effects  
D11 replay-ready result | Known request_id/correlation_id/purpose and fixed faces \[4,6\] | Exact ordered faces/source/context in result; serialise and reconstruct without executing new randomness; no event claimed committed  
  
**Minimum Technical tests:** D01–D11 in the table above, plus **D12–D16 in §8** covering named die identity, ordered multi-die identity/repeated use, missing/default identity, length mismatch and deterministic history without visual/physical simulation. Run focused tests and python -m aidm.test_runner full regression; log source SHA, report ID, counts and coverage. COSTA Technical developer TEST → Complete/ALEK, no BON Functional UAT. The expanded scope must be re-estimated with ALEK rather than assuming the original 0.5h remains sufficient.

## 7. Build handoff and dependencies

**Existing Build only:** AIDM-DES-005.2 — Injectable dice roller/fixed-roll test source (COSTA, Sprint 2/Iteration 2.1, initial 0.50h **now at risk due to added die identity**). Revise same Airtable Story. First implementation should produce numeric dice results plus optional ordered stable die_ids aligned with individual outcomes, not a full collection data model or GUI. Full DiceCollection and character preference management are future domain Build/design decisions under DES-005/DES-017; graphic appearance belongs in future UI design. Developer checks current repo and explains proposed module, identity-field provenance and tests before coding. Owner/ALEK must re-estimate if work does not fit existing capacity; do not silently add all graphics/collection functionality to this Build.

**Not prerequisites to build a pure roller:** full completion of DES-003 rules profile, DES-005 broader catalogue or DES-006/007 event history. They govern legal call sites and durable use. **Dependencies to consider for later integration:** DES-033.1 message contract supplies request/correlation when calls cross agent/service boundaries; no duplicate envelope in roller. DES-010 golden fixture harness consumes a fixed-roll source. Engineering Standards §6.5 controls randomness in tests.

**Owner review:** Initial expression grammar/bounds remain engineering caps rather than a verified Mentzer ruleset. Physical-die appearance and sentimental attachment are genuine product requirements, not mechanical modifiers; a red die and gold die of the same type must have identical fair random distribution unless explicitly approved as a future game mechanic. Player's choice of die identity is logged; RollResult cannot claim a specific named physical die if none was chosen/supplied. Design pending Project Owner acceptance, and no code or executed tests are claimed.

**Change history:** 2026-11-20 — BON — proposed typed DiceRoller/RollRequest/RollResult, minimal notation, atomic fixed queued outcomes, explicit source/ordering provenance and offline test oracles, scoped to DES-005.1/005.2. Source-based game mechanics and actual Build remain unimplemented and are governed by existing Design Stories.

## 8. Player dice collection, die identity and future physical rendering (Owner requirement — 20 November 2026)

**Player requirement:** A physical D&D die is a distinctive, collectible object. Dice may carry personal significance, memories and habitual associations with individual characters. In the owner's playthrough, **Alho 's red d20** and **Evro 's gold d20** are separate named die instances, despite both having 20 faces. The system should remember which particular die was actually chosen for each roll and eventually present that die visually on the game screen. **This is a first-class product/domain requirement, not merely UI styling.**

### 8.1 Three deliberately separate concepts

**Concept** | **Meaning and ownership**  
---|---  
**DieInstance** (physical/digital collectible) | A stable die_id, a type such as d20, collection membership, appearance and personal history. Collection owned by player/account rather than requiring every die to be fixed to one character. Persistent model coordinated with DES-017 Bookkeeper; full implementation deferred.  
**CharacterDicePreference** | A user-selectable preference that e.g. character Alho normally selects the red d20 and character Evro normally selects the gold d20 when a d20 is needed. Can change over time, vary by roll type if needed and be overridden on a given roll. Owned by future character/collection settings, not random number generation.  
**RollOccurrence / DieResult** | Each outcome records the **specific die_id actually used** for that individual draw (or explicitly no selected identity), as well as number rolled, die sides, position in group, source FIXED/SYSTEM_RANDOM, correlation and later authoritative event reference. A die preference is not proof it was used: log the resolved roll-time selection, not merely the character's default.  
  
### 8.2 DieInstance descriptor — design-level fields, not mandatory 005.2 implementation

**Core immutable identity:** stable opaque die_id (unique across the relevant persistent player's collection, not derived from colour/name), sides / die type, collection/player association. **User-facing naming:** personal name/nickname, optional labelled character association, acquired/gifted origin, optional sentimental story or memories. **Appearance:** main/secondary colours, material/finish (e.g. opaque/translucent/metallic), size, shape/geometry family, edge shape, numeral colour/style/font, visible wear, pattern, image/asset reference; potential future weight/surface parameters solely for rendering/simulation, with no implied mechanical or probability advantage. **History:** optional creation/acquisition timestamp and collection/catalogue revision to support changes over time. None of these attributes are imposed as required input to a basic roll; the first increment only logs die_id.

**Stable identity versus editable properties:** a user may rename, repaint in the UI, group or reassign a die; die_id must remain stable. Historic rolls should show what die was used. When authoritative event persistence is implemented, store the die_id and a small historical display snapshot (name/colour) or descriptor revision alongside the event; this avoids misrepresenting an old roll after an appearance or preference change. Personal memories and complete collection descriptions live in a private collection record, **not copied into every technical or LLM trace**.

### 8.3 Selection and grouping contract

**Explicit per-face selection:** Add optional RollRequest.die_ids: tuple\[str,...\] | None and per-face DieResult.die_id, aligned to roll count. Within a homogeneous 2d6 request, the same physical d6 may be rolled twice or two different d6s selected. For **heterogeneous** groups (e.g. d8, d6 and 2d4), create an ordered RollBatchRequest of separate RollRequests as defined in §9, in follow-on DES-005.3. The first DES-005.2 Build remains single-expression only. Future trusted collection resolver validates selected IDs exist and match the requested faces, as well as ownership/permissions; caller-supplied IDs in first utility are merely asserted selections. Reject blank/mismatched IDs before fixed-source consumption, and do not introduce collection CRUD in the roller.

**Fallback:** When a character has no preference or no die is explicitly selected, use system/default virtual dice if the game's rules permit the roll, but mark the identity UNASSIGNED/null or a genuine stable default virtual die_id registered by the collection service. Never silently say 'Alho's red die' when it wasn't actually selected. Once preferences exist, selecting Alho's red d20 for a d20 roll should work automatically, but player override remains available.

**Randomness separation:** A die's colour, name, collector status, memories and virtual/physical appearance do not affect the fair numeric RNG. FIXED versus SYSTEM_RANDOM identifies _how the face was generated_ , whereas die_id identifies _which die object was used_. Both independent axes must survive history/replay. Later 3D visualization should display/animate the selected die showing the already-resolved authoritative result unless a separately approved, verified and deterministic physical-simulation roll engine is explicitly introduced.

### 8.4 Owner examples and roll-event examples

**Who / selection** | **Stored metadata concept** | **Recorded roll occurrence**  
---|---|---  
**Alho 's red d20** | die_id='d20-alho-red-001' (illustrative synthetic ID), sides=20, display name 'Alho's Red d20', main_colour red; preferred for Alho | On fixed 14: actor='Alho', die_id='d20-alho-red-001', sides=20, face=14, RNG source FIXED, request/correlation, future event reference  
**Evro 's gold d20** | die_id='d20-evro-gold-001' (synthetic ID), sides=20, main_colour gold; preferred for Evro | On fixed 14: actor='Evro', die_id='d20-evro-gold-001', sides=20, face=14, RNG source FIXED, distinct per-die identity  
**Two dice or one twice** | d6 instances A and B, or A reused | 2d6 with faces \[2,5\] logs ordered \[A,B\] or \[A,A\], never loses die-to-face association  
  
**The above IDs/results are synthetic examples, not claims about actual user inventory, nor evidence that the owner rolled those results.**

### 8.5 Additional first-Build tests (D12–D16)

**Case** | **Given** | **Expected observable outcome**  
---|---|---  
D12 — Distinct same-size die identities | Fixed source \[14,14\]; first 1d20 selected 'red-001', second 1d20 selected 'gold-001' | Both numeric faces 14, but each DieResult retains its distinct die_id; no UI-generated renaming or RNG change  
D13 — Ordered multi-die identity and repeat | 2d6 fixed \[2,5\], requested die_ids ('blue-d6','green-d6'), then ('blue-d6','blue-d6') with reset fixture | Each face maps to correct ordered die_id; repeated ID valid for sequential use of one physical die  
D14 — Identity missing | Fixed 1d20 with no die_ids | DieResult.die_id explicitly absent/UNASSIGNED; no fabricated collection preference or claimed 'red die'  
D15 — Invalid selector atomic | 2d6 fixed \[2,5\] and die_ids with only one ID (or blank ID) | Typed input rejection before RNG draw/queue movement; next valid request still yields \[2,5\]  
D16 — Identity independent of RNG and metadata | One die_id and fixture face 7; same die_id used with another known result, no visual data supplied | Die identity always preserved without altering roll distribution, requiring a graphics engine, carrying personal story in logs or asserting that catalogue membership has been verified  
  
### 8.6 Build staging and ownership

**DES-005.2 (COSTA) — implement NOW, if approved:** simple optional ordered stable die identity in each per-die roll result, tuple-length validation, and D12–D16 tests alongside the previous D01–D11. This is the narrow compatibility seam that avoids retrofitting anonymous dice events later; no collection persistence or renderer required. Existing 0.50h estimate likely needs adjustment; inform ALEK rather than silently treating all requested functionality as inside 30 minutes.

**Future, NOT in DES-005.2:** Player DiceCollection, personal/descriptive metadata, character-to-die preferences, collection CRUD and preservation of sentimental provenance under DES-005 parent and Bookkeeper DES-017; event persistence/query and die-descriptor historical snapshot under DES-007; future on-screen selection, meshes/materials/textures and physics/animation under DES-014 UI/graphics expansion. These require explicitly scoped future Build/design Stories when prioritised, not untracked implementation. Roll-history query by die_id across characters/campaigns is an intended future feature.

**Decision record:** 2026-11-20 — Owner rejected anonymous dice as a complete product abstraction; specific red d20 for Alho and gold d20 for Evro establish die identity and personal collection as first-class future state, with stable ID recorded for each roll. BON revised DES-005.1 Design version 0.2 accordingly. Detailed persistence/rendering approach remains uncommitted; changes await owner approval before closing Design and assigning revised scope to COSTA.

## 9. Mixed-dice roll groups and party damage batches (Owner requirement — 20 November 2026)

**Owner requirement:** The user wishes to roll **any combination of dice together** , e.g. all the damage dice required after different party members hit with different weapons. A roll group may contain heterogeneous die types, counts and modifiers (d8, d6 and 2d4, etc.) and multiple selected collectible die instances. The system must associate every die face, subtotal and result with its original character/action/weapon/target; it must not discard individual identity or collapse unrelated damage into an unexplained total. This is a feature of the dice tool, not an invented combat mechanic or a claim that all attacks happen simultaneously under Mentzer Basic.

### 9.1 Distinguish single expression, roll group, and combat resolution

**Unit** | **Semantics**  
---|---  
Individual DieResult | One physical/virtual die instance (die_id if selected), N-sided face, face outcome, ordered index and FIXED/SYSTEM_RANDOM provenance.  
RollRequest / RollResult (DES-005.2) | One homogeneous expression such as 2d4+1, with ordered individual faces and one modifier/total. Multiple die IDs can be provided, one for each face. Preserve single-roll API unchanged.  
**RollBatchRequest / RollBatchResult** (future DES-005.3) | One deliberate roll-group action containing an **ordered sequence of distinct RollRequests** , each potentially using different die faces, counts, modifiers and named die instances. Results are an equally ordered sequence of RollResults; a batch ID and correlation link the group.  
Combat/rules orchestrator | Separately validates that each hit/weapon is allowed and which dice/bonus are required, identifies actor, action, target and initiative/phase timing, then asks for numeric outcomes. Each roll remains associated with its action. The batch API does not choose weapon damage, invent damage rules, commit HP or assume simultaneous resolution.  
Future graphical roll tray | A player may trigger 'Roll All' and see the selected physical-style dice appear together. Results displayed/grouped per character. If one die_id is used repeatedly, presentation must not falsely animate the same physical object in two places at once; animation choice is future UI scope.  
  
### 9.2 Typed batch contract — future technical Build, not DES-005.2

**Conceptual API:** DiceRoller.roll_batch(request: RollBatchRequest) -&gt; RollBatchResult, where RollBatchRequest holds batch_id (opaque unique identifier), correlation_id and an ordered nonempty tuple of RollRequests (the unchanged DES-005.2 typed contract). Each item has its own request ID, optional purpose, actor_id, target_id, optional action_id/weapon_ref as uninterpreted caller-supplied metadata. These identifiers are labels for reconciliation, not proof of legal combat or state. RollBatchResult preserves group ID/correlation and ordered per-item RollResults and immutable per-die identity/provenance. Do **not** invent a global batch damage total aggregating unrelated actors; consumers can explicitly produce a presentation-only sum if they have a justified use. Require matching correlation and unique item request IDs; reject empty or overlarge batches using an explicit engineering limit (cap TBC for DES-005.3, independent of game rules).

**Expression scope:** 'Any combination' means an arbitrary list of **supported** single-roll requests, each with its own dice notation and die identities. It does not require extending the initial one-expression parser to arbitrary algebra such as 1d8+1d6+2d4 with combined semantics. Preserve the simple single-roll parser from DES-005.2 and compose requests explicitly.

### 9.3 Group example and traceability

**Item** | **Approved roll request (illustrative)** | **Fixed faces** | **Separate result**  
---|---|---|---  
1 — Alho | actor='Alho', purpose='damage', dice='1d8+1', selected die_id='alho-d8-001', target='foe-a' | \[6\] | 7 damage proposed to the calling combat resolver  
2 — Evro | actor='Evro', purpose='damage', dice='1d6', die_id='evro-d6-001', target='foe-b' | \[4\] | 4 damage proposed to the calling combat resolver  
3 — Third party member | actor='party-003', purpose='damage', dice='2d4', die_ids=\['blue-d4-001','green-d4-002'\], target='foe-a' | \[2,3\] | 5 damage proposed to the calling combat resolver  
  
The group consumes the fixed queue in **request order, then die index order** : expected side sequence \[8,6,4,4\] and faces \[6,4,2,3\]. Results \[7,4,5\] remain separate, with each die_id and actor/target association. These are synthetic engineering examples, **not assertions about the owner 's weapon equipment or Mentzer weapon damage rules**. Future GUI may render the four selected virtual/physical dice but mechanical resolution remains authoritative elsewhere.

### 9.4 Validation, fixed batch atomicity and history

**Prevalidation:** Before any randomness, verify group nonempty, batch/correlation IDs, unique item IDs, each request expression/bounds, per-face die_ids cardinality/nonblank values, and permitted metadata structure. The trusted combat selection layer validates weapons, attacks, rules profile and actual die collection membership. Invalid entries must not generate partial rolls.

**Atomic FIXED queue semantics:** A deterministic queue must preflight the _entire flattened sequence_ of required die sides (possibly mixed) against remaining queued faces, without advancing cursor. If any face is missing or invalid for its corresponding sides, reject the whole batch, returning no completed RollBatchResult and leaving the cursor where it was. On success consume once, in order, and assemble RollResults. This may require a small transactional roll_sequence(sides_sequence) batch source method or an equivalent peeking/preflight source wrapper; **do not break or silently overload the DES-005.2****roll_many(count,sides)****primitive**. For live RNG, validate all deterministic inputs first and treat generated batch results as one result bundle; one cannot physically undo already consumed real entropy if the RNG raises unexpectedly, so do not promise rollback of live random state. No partial combat state/event changes originate in the dice tool in either mode.

**Event/replay:** Persist or pass to the event owner one batch grouping identifier and the ordered per-roll/per-die results, actual selected die_ids, source types, actor/action/target associations and rule provenance (where the rules engine supplies it). On replay, reproduce the committed individual faces and grouping without running RNG again. Retries and idempotency remain with Bookkeeper/orchestrator, not roll_batch.

### 9.5 Additional deterministic test oracles — B01–B07

**Test** | **Given** | **Expected**  
---|---|---  
B01 mixed faces | Batch 1d8+1, 1d6, 2d4; fixed queue \[6,4,2,3\] | Ordered RollResults totals 7, 4, 5 and faces \[6\],\[4\],\[2,3\], with one batch ID and three distinct item IDs  
B02 per-die identity | Three items with die_ids \[red-d8\], \[gold-d6\], \[blue-d4, green-d4\] | All four specific die identities retained in exact order despite heterogeneous sizes  
B03 actor/action/target separation | Alho, Evro and third actor; two target IDs; approved synthetic purpose='damage' | Results preserve metadata item-by-item; no unexplained global damage total, automatic hit resolution or HP updates  
B04 whole-group exhaustion atomic | Only \[6,4,2\] in queue for sides \[8,6,4,4\] | Batch fails without any faces consumed; a subsequent valid single roll receives the original first face  
B05 later invalid face atomic | Queue \[6,4,9,3\] for sides \[8,6,4,4\] | Batch rejected for third face; cursor unchanged, not a partly consumed batch  
B06 invalid request | One item malformed, blank/duplicate request ID, mismatched die ID length, empty group or inconsistent correlation | Reject before any source call, no partial batch result or rollback-fabricated game events  
B07 replay and other modes | Known batch with fixed dice and selected physical-style IDs; separate source-backed live random test with outcomes in range | Serializable order/identity/source/batch grouping retained; replay uses logged results; no LLM/SQL/rendering required and no claim of simultaneous rules resolution  
  
### 9.6 Delivery/Story scope

**DES-005.1** owns this Design and cross-references DES-003 versioned rules, DES-005 parent tool catalogue, DES-006 authoritative combat state, DES-007 event history, DES-017 Bookkeeper and DES-014 future graphical dice presentation. **DES-005.2** retains its first single-expression roller, fixed source and per-face die identity; it should **not** be silently expanded to add heterogeneous batched rolls inside its already-risky 0.5h estimate. A distinct **DES-005.3** Technical Build candidate may implement roll_batch and B01–B07 _after_ DES-005.2, subject to ALEK/Owner backlog prioritisation, developer estimate and Sprint capacity. This batch capability is a **design requirement** now, not existing functionality or a claim that the initial Sprint 2 estimate covers it. No GUI, rule-adjudication or dice-collection database is delivered in either first Build.

**Change record:** 2026-11-20 — Owner requested the ability to roll an arbitrary mixture of dice at one time for different party members' weapon damage. BON added ordered mixed-die roll groups, preserved per-actor/per-die identity, deterministic mixed-source preflight and distinct Build boundary. Owner review still pending; no batch implementation executed.

## 10. OWNER DESIGN CORRECTION — physical Die and raw Roll only (proposed v0.4, 20 November 2026)

**STATUS: CHANGE REQUEST UNDER OWNER REVIEW, NOT YET ACCEPTED AS REPLACEMENT FOR SIGNED-OFF v0.3.** The Owner explicitly rejects a modifier parameter or raw_sum + modifier calculation as responsibility of the Dice Roller. A physical die is a collectible object with inherent identity, colour, physical characteristics and number of faces. It is agnostic to Mentzer Basic, attacker Strength, enchanted weapons, target armour class, damage, saving throws and any mathematics applied to its outcomes. **This section is the proposed superseding contract once accepted; the original §2–§9 v0.3 modifier API is historical, not to be silently used as the new intended design.**

### 10.1 Three independent responsibilities

**Layer** | **Owns and returns** | **Must NOT own**  
---|---|---  
**Die / DiceCollection** | A stable unique die_id, immutable face count (sides), descriptive colour, material/finish, name, distinct personal history and future 3D appearance. A DieInstance itself identifies the die being rolled; a collection resolves and validates selected identity against its sides. A default virtual die is still a first-class virtual DieInstance with its own identity. | Actor Strength, weapon damage modifier, attack phase, effect or transient outcome. Die identity must persist across rolls; its current face outcome must NOT be permanently stored as an intrinsic physical property.  
**RawDiceRoller** | Take one or more selected DieInstances/descriptors (or validated references resolved by trusted collection), call an injected unbiased/fixed RollSource, and return one immutable raw face per selected die with die_id, sides, roll ID, source FIXED/SYSTEM_RANDOM, timestamp/order or fixed queue offset. Never fabricate die_id. Batch mode is merely an ordered collection of raw individual rolls, possibly mixed dice sizes. FixedRollSource retains atomic queue prevalidation. | Any modifier input, computed modified total, NdS+M rule expression parsing, addition of dice faces as a combat operation, hit/miss/damage interpretation, status effects, HP/state/event commit, any knowledge of who the attack belongs to.  
**Combat Rules / Resolution** | Determine action, which dice to request, applicable profile and source-identified modifier contributions. For attack on AC: request raw d20, apply applicable STR/weapon/situation bonus, compare by verified table, and log attack math. On verified hit: request raw weapon dice and calculate raw sum, modifiers and rule-dependent minimum/other effects. Resolve HP/status through authority. Can group per-actor dice rolls while preserving each action linkage. Save raw and derived results separately. | Changing a die's intrinsic identity, colour, physical representation or RNG distribution. Must never rewrite the raw face as if the die itself rolled an adjusted number.  
  
### 10.2 Minimal conceptual Python interface (illustration, not executable delivery)

￼@dataclass(frozen=True)￼class Die:￼ die_id: str￼ sides: int￼ colour: str￼ \# physical description may expand; no modifiers, no combat rules￼￼@dataclass(frozen=True)￼class RawDieResult:￼ roll_id: str￼ die_id: str￼ sides: int￼ face: int￼ source: str \# FIXED or SYSTEM_RANDOM￼ source_offset: int | None￼￼class DiceRoller:￼ def roll(self, die: Die, roll_id: str) -&gt; RawDieResult: ...￼ def roll_many(self, dice: Sequence\[Die\], roll_group_id: str) -&gt; tuple\[RawDieResult, ...\]: ...￼￼\# Combat Rules/Resolution owns the following AFTER the dice return:￼\# raw = roller.roll(evro_d20, "attack-001").face \# 12￼\# contributions = rules.modifiers_for(evro, attack) \# STR +3￼\# modified_attack = raw + sum(c.value for c in contributions) \# 15￼ 

**API principle:** A die knows its own sides and colour, not its purpose or the number to add. roll() may live on the die object with an injected RollSource, or in a stateless DiceRoller given a DieInstance—the public contract matters more than implementation style. If CLI shorthand d20, 2d6 is desired, resolve that into a list of appropriate virtual dice in a _selection/adapter_ layer first; grammar such as 1d8+3 belongs to rules expression/calculation logic and is NOT interpreted by the raw roller. No need to build the entire persistent collection in the first increment: minimally instantiate/resolve a Die with ID, colour, sides. No API parameter may contradict the selected die's own sides.

### 10.3 Traceability and illustration

Evro's **gold d20** (illustrative actual die selection ID, not a claim of registered inventory) rolls 12. **RawDieResult.face=12** , never 15. Combat Rules/Resolution sees the acting combatant's scenario STR18 and records separate ModifierContribution(source='ability.strength', value=+3), applying it to the appropriate _attack calculation_ to obtain 15. On successful hit, request Evro's actual selected raw d8 for longsword damage; if it rolls 5, record raw face=5 and the external damage total 5+3=8 (if that is the approved rule). A +1 shield instead affects calculated defender AC and is NEVER sent to the die. For group rolls such as dice \[red d8, blue d6, gold d4, green d4\], the roller returns \[rawFace1,rawFace2,rawFace3,rawFace4\] in selected order; the combat rules decide whether and how to group faces and add modifiers for individual attacks. Distinct physical die IDs/colours remain preserved.

### 10.4 Proposed acceptance tests replacing obsolete numeric-modifier assertions

**Test** | **Oracle**  
---|---  
RAW-01 single collectible | Die(die_id='blue-d20',sides=20,colour='blue') plus fixed source \[12\] returns face=12 and identity blue-d20; no modifier or combat context accepted.  
RAW-02 two identical outcomes, distinct dice | Gold d20 and red d20 each fixed 14 produce distinct die_ids, colours in their descriptors and the same unmodified raw face=14.  
RAW-03 heterogeneous handful | Selected \[blue d8,red d6,gold d4,green d4\] fixed \[6,4,2,3\] returns four independent raw faces in order, without implicit sum, derived damage or player mapping.  
RAW-04 source independent | Fixed source determinism and no fallback/no partial queue consumption on exhaustion/bad face; system source unbiased; colour/name do not alter random distribution.  
RAW-05 type integrity | Die ID, sides, colour/descriptor valid and immutable during a roll; no unknown/mismatched die_id vs sides; no fabricated die selection. Unknown aliases resolved by collection or rejected.  
RAW-06 strict boundary | Neither RollRequest nor RawDieResult has modifier, modified_total, weapon_ref or attack/damage rule ID. Passing +3 to raw roller is invalid rather than ignored.  
RULE-01 downstream math (DES-001.2) | Given returned raw 12 from d20, external Strength +3 produces attack value 15; raw result unchanged, audit log separately lists 12, Strength +3, total 15 and combat effect. On raw damage 5, external bonus +3 yields damage 8, but roller still reports 5.  
  
### 10.5 PR and governance / migration

**Existing PR \#12, DES-005.2** : The initial code already includes RollRequest.modifier, RollResult.total and parser support for NdS+M. GitHub PR \#12 was OPEN and NOT MERGED when this owner correction was raised; it contains 84 focused tests and verified full PEQUOD regression under the previously accepted v0.3 design. **Do not merge this PR as conforming to the new proposed contract until COSTA and Owner decide the correction**. This is a breaking _design requirement change_ , not a pre-existing implementation bug. COSTA should propose smallest refactor of dice.py and its tests, update docs/DICE.md, preserve fixed queue/source/provenance and physical identity, remove rules-related modifier logic, rerun full source-matched regression and report revised effort to ALEK. Do not silently edit/merge tested source without review. Distinct future DES-005.3 heterogeneous group rolls should adopt the same raw-only contract; not committed to this immediate increment. DES-001.2 owns all modified hit/damage arithmetic and its auditable contributions.

**Approval:** The Owner stated clear dissatisfaction with modifier semantics; this text records BON's proposed corrected architecture pending explicit review/approval. The historical DES-005.1 v0.3 remains Complete with 0.50 owner-confirmed hours; no work is represented as accepted v0.4, no Build is marked complete, and no extra Actual Time is fabricated. An approved change must be communicated to COSTA and reflected in existing 005.2 acceptance (without silently pretending the previous acceptance covered it) before code/PR merge.

## 10.6 Owner approval addendum — raw-only architecture (20 November 2026)

**Status: APPROVED BY PROJECT OWNER for DES-005.2 implementation.** Following the explicit owner correction and review of COSTA's revised interface, the Project Owner stated: “ok i like it....so we can roll a handful of dice. awesome. and this all gets logged? if so, lets close this out... it took 90 mins”. This confirms acceptance of the raw-only Die/DiceRoller interface in §10 as the intended replacement for the historical modifier-bearing v0.3 contract. It approves rolling a selected mixed-sided handful as ordered independent raw faces, with no modifier/total interpretation. The richer actor/action/target batch contract remains DES-005.3.

**Persistence boundary:** Each returned RawDieResult carries the selected die ID, sides, raw face, fixed/random source and provenance needed for future logging/replay, but the roller does **not** itself persist rolls to the Bookkeeper, database, or event journal. Persistent logging and authoritative event commitment remain future work under the existing event/state workstreams. Completion of DES-005.2 must not be represented as delivery of durable roll history.

**Implementation evidence:** COSTA PR \#12 on GitHub, refactored commit 6a2d1f666f7d6314541ecdbc0416a58443166afa, passed clean Windows PEQUOD full regression, run 20261120T195847320332Z-04b8b15f, 303 JUnit outcomes passed, 94.45% application line coverage, 100% dice.py coverage. Owner confirmed 90 minutes actual implementation time for DES-005.2. Historical DES-005.1 v0.3 design time of 0.50h stays unchanged. BON to reconcile the introductory proposed v0.4 header/old example text with this signed-off addendum, without erasing historical design provenance.

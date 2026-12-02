# DES-001.4.1 — Read-only spell catalogue and synthetic Combat boundary

Functional scope as agreed 1 December 2026. Existing PEQUOD DnD SQL tables are the only master source. No migration, seed, permission grant or other data write is included. BON's preflight confirmed the existing keys and Ralt's two known spells. Actual restricted-reader permissions and complete source prose still need the independent live readback.

## Provider
`aidm.spell_catalogue.SpellCatalogue` reads immutable versioned definitions by ruleset/class/level and exact five-part key. Four fixed bound SELECTs extend the existing SqlServerReader allowlist (11 total). Active logical keys and positions must be unique; pinned reads must agree with the active source. Character lookup distinguishes unknown from an existing empty book. CharacterSpell membership uses the exact SpellRecordDate and validates the exact CharacterRecordDate FK, including historical character parents, not the current character version substituted into the membership. Acquisition metadata and complete source markdown are retained. No use of the view which omits the spell version.

The six planned combat capabilities are a trusted capability registry, NOT implemented effects. Magic Missile raw one-round numeric/text conflict remains intact; selected one-turn interpretation is separately identified by owner decision 21 Nov 2026. Sleep original 40x40ft square retained; selected HR-001 v1 22.5ft radius only when explicitly enabled. Other definitions remain available without an assertion of playability. No actual character preparation is inferred.

## Synthetic Expedition / Bookkeeper
`MockExpedition` receives a validated known book and an explicit tuple of distinct prepared instance IDs, with source-versioned spell refs. It returns immutable CombatSpellInput for one actor/expedition/encounter, with version, known and available separate. Only prepared, unspent, planned combat instances are supplied; six deferred definitions never become castable. SyntheticSpend is a trusted test-only receipt input, not a player/LLM/engine API. Valid spend removes one instance immediately, increments resource version, and is exactly-once by action ID. Reconcile requires exact ordered receipts and supports idempotent retry. Next encounter retains spent state; separate actors isolated. No auto-prepare, replenishment, spells, persistent ledger or real Expedition/Bookkeeper integration. Actual implementation belongs to DES-001.4.2, DES-021.2 and DES-017.4.

## Live BON U01
Stage exact PR SHA in the existing protected reader runtime (not the normal privileged Windows shell); use the owner's existing AIDM_Reader account, Python and ODBC. From the candidate checkout, use the same validated source/dependency loading arrangement as DES-037.1; for an ordinary installed interpreter:
```bash
python -m aidm.spell_readback --driver "ODBC Driver 17 for SQL Server" --report "$TEMP/SpellReadback.json"
```
The command validates local Windows token and existing SQL reader controls, then effective SELECT and denied INSERT/UPDATE/DELETE/ALTER/CONTROL on Rules.Spells, characters.Character and characters.CharacterSpell. A missing permission blocks with object name; no automatic grants. If blocked, BON obtains the owner's approval for narrowly scoped SELECT grants to the reader, without modifying data. It verifies 12 active first-level Magic-User logical codes, exact pinned definitions, actual Ralt MAGIC_MISSILE + READ_MAGIC, and emits a private full readback report for BON source comparison. No assertion of actual prepared spells. Do not upload raw report publicly. Capture exact clean checkout SHA separately; no UAT PASS merely from CI.

## BON U02–U04
Use the included synthetic tests for two distinct books/actors, explicit prepared vs known, duplicate same-spell instances, deferred/expended exclusion, synthetic spend and exactly-once mock reconciliation, next encounter and actor isolation. Independently review observed outcomes and register four concise UAT cases; actual PEQUOD permission/source verification remains mandatory. No live gameplay, LLM or duplicate SQL registration.

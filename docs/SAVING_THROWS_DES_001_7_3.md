# AIDM-DES-001.7.3 — Shared saving throw tool

Scope: generic source-backed saving throw lookup, signed modifier arithmetic,
idempotent d20 receipt and a bounded Combat Agent interpretation seam. This is
a Functional build; BON independent UAT remains mandatory.

## Source and approved ruling

Owner-held Mentzer 1983 Basic Set: DMRB printed p49 (combined PDF p119)
saving throw chart; PM printed pp23,36,51 (PDF pp25,38,53) for successful
threshold comparison, starting values and Wisdom adjustments against spells.
All explicit class-level bands on DMRB p49 are represented, with no inferred
higher-level rows. Normal Man Rods/Staves/Spells: PM p36 prints 17, DMRB
p49 prints 18. Owner-approved RI-001 v1.0 (29 Nov 2026) selects 18; owner
confirmed on 30 Nov that the Dungeon Masters Rulebook takes precedence
over the Players Manual. The threshold receipt preserves both source
references and the RI-001-v1.0 interpretation. Raw 17 fails; raw 18 succeeds
without modifiers. All other saving throw values remain unchanged. The
table_ref continues to identify the same printed DMRB table; the ruling
is recorded separately, not as a new mechanic or a new table edition.
Exact imported SaveAs (e.g. F1, T1, NM) or trusted class-level ref is normalised;
never infer SaveAs from HD or monster name.

The tool applies explicitly supplied source-bound modifiers; ability effects,
equipment and situational applicability must be determined using approved
guidance and actor facts. A Wisdom modifier for a spell is not silently
applied to every member of the broad Rods/Staves/Spells category. No new
natural-1/20 rule, no duration or condition mutation.

## Contracts

- aidm/saving_throws.py: immutable SaveActor, SaveGuidance, SaveContext,
  SaveRequest, SaveModifier, SaveThreshold, SaveReceipt; SavingThrowTool
  uses existing DiceRoller and explicit actor-to-d20 selection. Source IDs and
  actor/profile are checked against context. One source contribution per save;
  context and reasons retained in private receipts. Separate event IDs for
  successive saves; exact replay returns the original receipt; conflicting
  replay and uncertain roll attempts block. No public/browser endpoint.
- aidm/combat/save_agent.py: dedicated strict structured-output task; SAVE,
  NO_SAVE or NEEDS_RULING. LLM selects whether to save, permitted actor,
  category, source and signed adjustments, never target number, roll or
  consequences. Python binds the immutable actor profile, validates exact
  response fields, source membership, duplicates and types. Trusted caller
  supplies event/source/facts; semantic interpretation is still model output,
  not independently proven by structural validation.
- CombatRoundAgent.create_save_resolver(engine) creates a server-side resolver
  with the existing model transport. Keep one resolver per encounter. It
  uses current authoritative Combatant references, current condition codes,
  engine version/round and shared raw roller/d20. Same request ID cannot be
  reinterpreted when facts change; new potential save events are reevaluated.
  Engine owns the deterministic tool; the Combat Agent never writes HP/status.
  Unknown/ambiguous decisions raise SaveError; caller must halt the owning
  mechanic for ruling. No automatic trigger from every melee attack.
- Non-combat callers can construct a trusted SaveRequest and use the same
  tool without any LLM or CombatEngine.

## Integration limits and handoff

The DES-001.4.2 spell runtime is not implemented on accepted main (story
Sprint Backlog). Charm Person and targeted Light design calls can use the
same RODS_STAVES_SPELLS contract; tests exercise these prospective call
seams, not real spell casting/effects. DES-001.4.2 must call this tool after
spell legality is verified; Sleep's no-save path remains distinct. Monster
special-trigger, saving-throw consequences, state mutation, full campaign
persistence, and production rules catalogue migration remain separate.

Developer tests: pytest aidm/test/test_saving_throws.py and
aidm/combat/test/test_save_agent.py. Full canonical Python/Node gate required.
BON should use approved source references and fixed dice, verify current
actor/circumstance changes, signed positive/negative/zero contributions,
source/target validation, tool journal, repeated request id, no-save,
missing/ambiguous profiles, actual combat seam and independent non-combat
caller; verify exact source-table values including RI-001 and both boundary
rolls. Genuine provider optional demonstration
must not be reported from scripted tests. Existing seven functional UAT
cases remain; U06 actual Charm/Light integration cannot be claimed until
DES-001.4.2 exists.

## The saving throw in the combat journal — 1 January 2027 (DES-001.4.2)

`CombatSaveResolver` enters each throw in the combat journal once, as `SAVING_THROW`.
`aidm.combat.calculation` keeps the record (category, natural roll, every modifier with
its source, sum, number needed, outcome) and writes the line, for spells and for any
later monster ability alike. Players read the throws of their own characters, the
referee reads all. See [what the journal shows](requirements/des-001-4-spell-phase.md#what-the-journal-shows).

## BON remediation — 30 Nov 2026

BON's fresh-process standalone import exposed the eager combat package ->
engine -> shared saving throw module cycle (U07). The shared module still
uses the existing raw dice; engine now imports the tool only at composition
in its constructor. Public exports and the independent BON import order are
unchanged. Fresh subprocess tests import saving_throws first and combat
first, execute a real independent fixed-dice request, verify RI-001 and replay,
and then instantiate the existing combat engine. No new spell functionality.

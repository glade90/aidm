# DES-018.7 — side-phase execution correction

Base: internal 0.3.5.4, main 2722512d917aaf55903a0b596df7eb675eb569c0.
Authority: owner directive and BON source review of Mentzer Basic (1983)
DMR p3, PM p58; existing approved profile v1.2 / HR-003 v1.1,
HR-007 v1.1, HR-008 v1.0, HR-009 v1.1.

## Normal unequal initiative

- Freeze all human and independent intentions before the initiative dice.
- Winner morale checkpoint, movement, missile, magic, ordinary melee.
- Commit actual outcomes before loser morale checkpoint and movement. Do not
  precompute either side's movement receipts against a future graph.
- Loser morale checkpoint, movement, missile, magic, ordinary melee.
- Approved delayed melee lane (original winning side then losing side), then
  reserved defence, subject to current living eligibility and contact.
- Every movement uses current graph snapshot and the previously pinned round
  allowances. Killed, escaped or verified unable-to-act movers are skipped;
  no move receipt or dice for that actor. Source-backed dead occupancy refresh
  retains body nodes and removes corpse collision/LOS when HR-009 v1.1 applies.
- Current target/weapon eligibility is rechecked; ordinary named preferences
  and target-only semantics remain unchanged.

The scheduler stores phase checkpoints and attack lanes, not already-applied
outcomes. It advances a checkpoint only when the prior lane has been consumed.
No reporting-only workaround. The magic checkpoint opens for spells in a battle
with a caster ([DES-001.4.2](requirements/des-001-4-spell-phase.md)); in every
other battle nothing happens there.
Existing verified morale triggers remain authoritative; they can change
eligibility before a subsequent movement checkpoint.

## Exceptions and scope

- Tied initiative: both sides' existing simultaneous movement batch,
  normal/delayed attack lanes, atomic tied damage commits, no new cancellation
  of attacks staged in the same lane.
- Surprise: only entitled side acts; no normal initiative roll.
- Delayed attacks: HR-003 normal before delayed, original side dice. Winning
  delayed missile resolves before losing movement when no losing ordinary
  missile exists; otherwise wait for losing ordinary missile. If a winning
  ordinary melee must also execute, these instructions impose contradictory
  precedence (winner melee before loser movement; loser normal missile before
  winner delayed missile; winner missile before winner melee). The candidate
  pauses with explicit PHASE_ORDER_RULING_REQUIRED before movement; owner/BON
  must adjudicate. No DB/profile change or hidden exception. This is a narrow
  unsupported mixed-attack case, not a claim of complete rule compatibility.
- Reserved DEFEND_POSITION response remains behind approaching ordinary and
  delayed attacks. Record actual moving actors across both checkpoints.
- Stationary prototype/legacy lane behavior preserved; correction applies to
  movement-enabled encounters. No source-backed spell mechanics added.

## Clarification

A latest explicit declaration is not subordinate to an earlier provisional
order or clarification. Preserve unrelated valid human rows. Only a current
explicitly addressed actor or explicit group correction may replace a draft;
automatic repair/inheritance may not change the accepted intent. Source-bound
movement context supplies actual engagement, current eligible targets and the
versioned latest-utterance guidance.

While a pending movement clarification exists, the host recognises a narrow
unambiguous stationary melee command using current visible actor labels and
the current wielded melee weapon, an exact legal target or relative nearest.
A named enemy category is admitted only if all prospective targets are in that
category, so mixed categories cannot silently broaden the target. No movement
or weapon changes are guessed. All orders still pass the same typed preflight;
ambiguous or free-form language remains with the specialist. A complete valid
corrected plan advances immediately instead of asking the stale question.
Genuine movement out of melee still requires the approved withdrawal/retreat
rules.

## Regression

- Both ordinary initiative winners: lethal attack before losing movement;
  killed mover cannot move/attack, no extra dice or clock increments.
- Source-pinned HR-009 graph refresh lets living loser end on the retained
  corpse position after the kill.
- Winning shot before losing movement; opposing melee before losing shot/move;
  explicit delayed-missile precedence conflict.
- HR-003 delayed winner vulnerable to losing ordinary attack; existing tied,
  surprise, defend-position, casualty/LOS, missile and stationary controls.
- Generic multi-turn clarification replay and exact BON R2 player utterances
  on offline reviewed S25 roster; preserve other draft, no premature dice,
  superseding stationary attack advances round. Transport doubles, not live
  provider observations.
- Two older retreat oracles updated to distinguish winner attack before loser
  retreat vs losing attack after winning retreat/tied simultaneous movement.
- Previous performance benchmark is opt-in: its mechanical-equality baseline
  intentionally predates this rules correction, so it is not valid as a
  mandatory equality gate across changed scheduling semantics.

No SQL changes, merge, deployment or live UAT are implied by this document.

**DES-001.3.2 (27 Dec 2026):** a missile lane also re-checks the shooter. A combatant engaged in melee at that moment loses the shot without dice or ammunition; see [the missile UAT recovery](MISSILE_UAT_RECOVERY_DES_001_3_2.md).

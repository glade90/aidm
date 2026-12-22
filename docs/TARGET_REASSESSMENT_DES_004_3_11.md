# DES-004.3.11 — Intra-round target reassessment and player replacement decision

Story AIDM-DES-004.3.11 (Combat Engine, Iteration 4.7). Owner direction of 22 December 2026 confirms the 17 December 4.6.2 corrective and the 19 December owner ruling recorded in the Story. The policy is an AIDM targeting interpretation, not Mentzer's original retarget procedure.

## Owner rulings in force

1. The 17 December direction supersedes the 24 November rules where they conflict for this behaviour. The exact supersession is recorded in `docs/requirements/des-004-combat-agent.md` (22 December section).
2. A target is *unavailable* when the engine already treats it as ineligible: dead, withdrawn from the fight, out of melee contact, or (missile) out of range/sight or not verifiable. No new eligibility concept is introduced.
3. Scheduling is not a concern; the Story stays in 4.7.
4. The DES-004.4 part is **deferred** (voluntary hold/withdraw/retreat design Story, not yet written). This Story handles only the forced case. A voluntary change of target behaves exactly as before. BON's UAT step comparing voluntary and involuntary changes moves to DES-004.4.
5. Movement re-aim is deterministic with no model call.
6. Owner-accepted defaults: one alternative still prompts the PC; several PCs needing a choice in one phase are asked one at a time in initiative order; a reply other than *nearest*, a candidate name or *forfeit* is invalid and re-asks the same pending decision; no prompt at the movement checkpoint; melee and missile share one policy; magic is out of scope (not implemented); ties are broken by encounter order (ADR-004-03A).

## Root cause

At the attack checkpoint a *living* named target was binding even when it was no longer in contact. An actor with another eligible opponent in reach therefore lost its attack (`NO_LEGAL_MELEE_TARGET`, `DECLARED_TARGET_NOT_IN_CONTACT`); in managed missile rounds the same situation paused the round (`NO_VERIFIED_MISSILE_TARGET`). Only death released a named target. Separately the session substituted the nearest opponent silently for every dead target, including for player characters, which contradicted the 17 December direction that a PC with alternatives is asked.

## Resolution

Reassessment happens only at the attack checkpoint of a managed round with movement, for an actor that is not a reserved defender, in the MELEE phase for `ATTACK_MELEE` and in the MISSILE phase for `ATTACK_MISSILE`. It uses the current graph and eligibility, never the plan-time picture.

| Situation at the checkpoint | Outcome |
|---|---|
| No named target (relative / nearest order) | Unchanged. |
| Named target still eligible | **Kept**, even if another opponent is nearer. No event. |
| Named target unavailable and the order is target-only | Attack forfeited, `NO_LEGAL_MELEE/MISSILE_TARGET` with `policy=TARGET_ONLY_FORFEIT`. |
| Unavailable and no eligible alternative | Attack lost and logged (`policy=NO_ELIGIBLE_ALTERNATIVE`). No prompt, no movement, no dice, no ammunition. |
| Unavailable, alternatives exist, controller autonomous | Nearest eligible living opponent chosen in code, `TARGET_REASSESSED`, no model call. |
| Unavailable, alternatives exist, controller human | Round pauses at that actor (`REPLACEMENT_TARGET_REQUIRED`); the player answers; the same phase, actor and action cursor resume. |
| Named target's contact cannot be read (unknown) | Fails closed (`Unknown post-movement melee eligibility`). Unreadable geometry for a candidate also pauses (`NO_VERIFIED_CURRENT_TARGET`). |

Candidates are opposing, living, not withdrawn, visible to a human actor, phase-eligible and legal for the declared weapon, ranked nearest first by the current graph's centre distance with line of sight required, equal distances by encounter order. The reason codes are `TARGET_DEFEATED`, `TARGET_WITHDRAWN`, `TARGET_NOT_IN_CONTACT` and `TARGET_NOT_IN_RANGE_OR_SIGHT`.

Nothing in reassessment rolls dice, spends ammunition, moves anyone, changes the weapon, rerolls initiative, adds an attack or asks for a new declaration. Attack dice and damage are rolled only when the attack is resolved, exactly once, at the chosen target. Initiative order, the tie (simultaneous) exchange and delayed attacks keep their existing timing; a delayed attacker is asked in its own delayed slot.

### Player replacement decision

The paused session returns `NEEDS_PLAYER_INPUT` with `next_decision.input_kind = "REPLACEMENT_TARGET"`: the pending PC, a one-time token, the candidate ids, and a prompt that names the fallen or unavailable target, each candidate with its distance, and the three answers (name or number, NEAREST, FORFEIT). The answer is a normal `DECLARE` carrying that PC's id and token; the client needs no other change. The reply is read **deterministically** (no model call): a candidate by id, name or number, a nearest/closest phrase, or a forfeit phrase. Anything else, or a visible opponent that is not a candidate, changes nothing and the same decision is asked again with a specific message. A reply spoken for a different PC is refused. The engine validates token, actor, command id and candidate membership; a repeated command id, stale token or non-candidate raises and has no effect. `submit()` still validates the resolved target again before any dice are rolled.

The reply is **not** sent to the CB-01 plan prompt and the trace is not labelled CB-01. A model reading of looser phrasings is a possible follow-up.

### Trace and player-visible events

| Event | When | Notable details |
|---|---|---|
| `TARGET_REASSESSED` | autonomous substitution | phase, policy, original and replacement id, reason, ranked candidates with distance, tie-break, graph version, `model_call=false`, `dice_consumed=false` |
| `REPLACEMENT_TARGET_REQUIRED` | PC pause | same, plus decision token and the paused cursor |
| `REPLACEMENT_TARGET_RESOLVED` | answer applied | choice, selected target, candidates, private original player text and correlation id |
| `ATTACK_FORFEITED` | player chose to forfeit | `dice_consumed=false`, `ammo_spent=false` |
| `NO_LEGAL_MELEE/MISSILE_TARGET` | lost or forfeited attack | existing reason codes retained, plus `policy` and private diagnostics (missile: why each opponent cannot be shot) |

Public messages are written only when every actor named is visible to the player (party, or `publicly_visible`); a hidden attacker or target is traced but never named.

### Movement checkpoint

No prompt. Non-coordinated approaches already re-aim every movement checkpoint from the current geometry. The one change: an ordinary (not target-only) named target that has **withdrawn** now releases the approach exactly as a dead one does. Reserved defenders and voluntary maneuvers are unchanged (DES-004.4).

## Out of scope and deferred

- DES-004.4: voluntary hold, withdraw, retreat and any retreat penalty. No behaviour change for a voluntary target change.
- Magic: no magic attack is implemented in the build, so none is reassessed. The policy must be applied when magic attacks exist.
- No engagement-penalty or movement-renewal change: consumed movement is not renewed by reassessment.

## Verification

`aidm/combat/test/test_target_reassessment.py` (48 tests): the PC prompt and resumption with every reply form; dice, version and journal frozen across the pause; invalid, duplicate, stale, tampered-token and wrong-actor replies; command identifiers never reused; engine-level rejection; ranking and tie-break; autonomous substitution on both sides with the planning-call count equal to an uninvolved control round; hidden attacker; no alternative; target-only; original target kept when another is nearer; several PCs one at a time; speaker scoping; target that left reach, including the tie (simultaneous) round; delayed attacker order; withdrawn target; unknown facts fail closed; missile prompt, forfeit, autonomous, out of range, no alternative and target-only with ammunition checked. `aidm/combat/test/test_movement_generality.py` carries the two superseded expectations rewritten to the 17 December behaviour. `aidm/web/test/combat_client.test.mjs` covers the client answering as `DECLARE` with the pending actor and token.

## Known limitations

- The PC's answer is read by fixed rules, not by CB-01. A phrase outside nearest / candidate / forfeit is refused and asked again.
- A missile shot that cannot be verified is treated as not eligible, as in the existing eligibility test; the lost-attack event records the engine's stated reason per opponent. A missile attacker whose named target is alive but ineligible and who has no alternative now logs a lost attack instead of pausing the managed round.
- Distances are the graph's centre distances, as for ADR-004-03A.

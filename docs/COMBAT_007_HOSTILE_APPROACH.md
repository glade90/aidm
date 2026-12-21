# COMBAT-007 — DES-004.3.10

## Evidence and root cause

Live trace `20261219-213911-6d723855fd8b.html`, second comment, CB-02 step 189, tested SHA `5c1dcdadf577894ab10c63a4581ad6d602528f66`, `gpt-4.1-mini`. The rendered prompt instructed ordinary advance using `approach=true, movement=null`, but also offered a generic eight-bearing repositioning menu when no contact was reachable. All five reserve goblins named Alho and gave the same ordinary advance rationale, while setting `approach=false` and selecting the first `NORMAL` reposition option. The provider's extracted proposal was decoded and ROUND_PLAN domain validation PASSED.

| Actor | Available approach ft | Accepted/committed destination | Actual travel ft |
|---|---:|---|---:|
| Goblin 4 | 30 | (55.5, 0, 0) | 16.5 |
| Goblin 5 | 18.8874 | (55.5, 14, 0) | 12.5 |
| Goblin 6 | 30 | (55.5, 28, 0) | 16.5 |
| Goblin 7 | 30 | (43, 40, 0) | 9 |
| Goblin 8 | 20.9589 | (55.5, 40, 0) | 7.5 |

Each committed movement increased distance from Alho. The movement binder only calculated paths for `approach=true`, and the normal geometry validator verified a legal coordinate, not a target-directed ordinary offensive intention. The model's text rationale could not establish a distinct tactical maneuver. Therefore legal but contradictory coordinates were accepted; additional prompt wording alone was insufficient.

## Resolution

- CB-02 chooses weapon, target, action and any genuine alternative maneuver. Normal melee attacks retain the selected target and use the existing target-specific Geometry approach, including partial approaches. The host binds ordinary historical NORMAL coordinate proposals and missing approach flags rather than executing arbitrary destinations. The existing movement checkpoint recalculates the target-bound approach according to existing phase/occupancy rules.
- CB-02's distinct movement schema exposes coordinates only for deliberately typed alternative purposes (flank, ambush, guard, special movement, withdrawal/retreat/defend). Distinct alternative purposes require a rationale. Flank/ambush/guard/special movement are labels for the existing NORMAL geometry, not new mechanics. The preview menu is separated as `alternative_reposition_options`. CB-01 and existing human weapon rules are unchanged.
- Geometry, engine, movement/phase sequencing, morale, clock, modifiers, monster data and formations are unchanged. No species, coordinates or phrase matching in runtime.
- The deterministic regression reproduces step 189's captured destinations and checks target/weapon preservation and legal binding; executes S16, S25 and original reference for both initiative winners and ties; and verifies explicit alternate movement remains legal and separate. The test fixtures use controlled rules/dice and not live SQL.
- LIVE verification remains mandatory (COSTA has no configured live provider in this environment).

## BON / PEQUOD live verification

From a clean checkout of the exact candidate SHA reported in PR #102:

```bash
python -B -m aidm.combat.test.live_combat_007 --approve-live
```

The command makes nine configured live hostile CB-02 planning calls (with bounded repair attempts as needed), using reviewed offline formation snapshots, explicit test-only aggressive source description, real host movement and clock, controlled human/ally holds and dice/modifiers. The smoke fails if every hostile actor chooses an alternative or none makes ordinary offensive progress. It prints the actual model proposals, accepted/committed movement, and a summary. Inspect any deliberate alternative for its actual battlefield justification. It does not replace full integrated live UAT. Re-run S16, S25 and reference using the real configured profile and live app; confirm engaged enemies attack, distant intended attacks advance, legitimate exceptions remain, morale overrides when relevant.

Optional targeted one-call replay of the original packet (not a committed combat round):

```bash
python -B -m aidm.replay_cb02_trace --trace "20261219-213911-6d723855fd8b.html" --comment 2 --step 189 --output "combat007-live-packet.json" --live
```

Do not merge before owner acceptance.

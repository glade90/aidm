# DES-001.3.2 — Missile UAT recovery: COMBAT-012, COMBAT-013 and Ralt

BON's UAT of 27 Dec 2026 on v0.3.6 (`978544d`), trace `20261227-184732-649ada9aef5e`.

## 1. COMBAT-013: no missile attack from inside a melee

**Owner rule (27 Dec 2026):** a combatant engaged in melee cannot make a missile attack, whoever the target is.

**Cause.** The engine checked the distance to the *target* only. Nothing asked whether the *shooter* was in melee.

**Now.** `CombatEngine._engaging_opponents` reads the current graph. A combatant is engaged when a living opponent that has not withdrawn and can act is in melee contact with it, in either direction. The rule covers players, NPCs and monsters, bows and thrown weapons.

| When | What happens |
|---|---|
| Declaration | The order is refused. The player is told who holds the character in melee and is asked for that character only. Other characters keep their orders. |
| Moment of the shot | Checked again after movement, kills and withdrawals. If the shooter is now engaged, the shot is lost: no attack or damage roll, no ammunition. |

Melee, a fighting withdrawal and retreat stay legal. An opponent the party cannot see is never named, and does not cause a refusal at declaration, because that would reveal it. It still counts at the moment of the shot.

**A consequence to expect.** A shot that was legal when declared is lost if an opponent reaches the shooter first. In BON's round 1, Goblin 1 closed to 5 ft before Alho's shot (seq 25). That shot would now be lost too.

Authored test fixtures without computed geometry count contact only at an authored distance of 5 ft or less.

## 2. COMBAT-012: choosing a weapon puts the old one away

**Cause.** Two faults, neither in the hands rule:

1. The models were told how many hands the *currently wielded* weapon takes. With the bow chosen and the flail in hand they read "one hand free, two needed", and refused.
2. The refused order was forgotten. "Alho drops the lantern" removed the only obstacle, but the shot had to be ordered again.

**Now.**

- Hands are counted with the chosen weapon in use and the old one put away. An equipped shield and carried lights still count, so a real conflict is still refused.
- A plain attack that was refused stays pending. If the player's next message only removes the obstacle with a light command, the attack goes ahead exactly as ordered. Any other instruction for that character replaces it.
- When Python knows why an attack is refused, Python writes the question. A question about a state that has since changed is not repeated.
- "Throws" and "stabs" are different orders for a dagger. A refused throw is never turned into a stab.

The separate free weapon switch before initiative (DES-004.3.14) is described in the [conversation guide](READ_ONLY_COMBAT_QUERIES_DES_015_5.md#des-004314--immediate-equipment-changes).

## 3. The three failed DM-01 calls

| Recorded DM-01 calls | Reasoning tokens (limit 800, effort medium) |
|---|---|
| 35 that completed | 35 to 408 |
| 6 that ran out (two messages, three attempts each) | 669 to 800 |

In both messages that failed, the packet held a pending question that contradicted the facts beside it: here "her flail still occupies one hand" next to a chosen shortbow, and on 23 Dec "extinguishing is not available" next to a finished light action. The retries sent the same contradiction again, so they failed the same way.

The fixes in section 2 remove the contradiction seen here. No prompt, token limit, effort or retry count was changed. That this prevents the exhaustion is an inference from the traces; only live use can confirm it. If it recurs, test a lower effort for DM-01 in the Prompt Lab before raising the limit.

## 4. Ralt: S25 with a party of four

Selector: **B1 S25 with Ralt (party of four)**, id `reviewed-s25-ralt-v1`. It is offered only when the private review holds `movement_review_ralt`. The six existing battles are unchanged.

| Fact | Source |
|---|---|
| Abilities, sex, race, class, level, 4 HP | Active `Character` and `CharacterLevel` rows, read exactly |
| Base AC 9, so AC 8 with Dexterity 14 | `Character.BaseAC`; Dexterity from the pinned rules |
| Four daggers | `CharacterExpedition` B1/12: "four daggers, including his distinctive ornate" one |
| Dagger 1d4, one hand, thrown 10/20/30 ft | Pinned equipment reference |
| No proficiency bonus | Both `CharacterWeaponProficiency` rows are NarrativeOnly |
| Magic Missile prepared | The review names it; it must be in his `CharacterSpell` spellbook. Casting it is [DES-001.4.2](requirements/des-001-4-spell-phase.md), on a test server until the owner approves the spell texts |
| Token | Made from his canonical B1 portrait |
| Occupied width 5 ft, depth 5 ft, height 6 ft | Owner, 28 Dec 2026; entered by the owner in `CharacterAppearance` (B1). Not yet read back by COSTA |

A committed throw uses one dagger, hit or miss. A refused throw or a stab uses none. After the last throw he has no dagger to stab with. The Bookkeeper keeps the count, so a later fight of the same expedition cannot refill it.

### Activation

1. Read Ralt's active row, and note its `RecordDate`:

   ```sql
   SELECT RecordDate, Active, OccupiedD1Feet, OccupiedD2Feet, OccupiedZFeet, OccupancyApprovalReference
   FROM characters.CharacterAppearance WHERE CharacterName = N'Ralt' AND Adventure = N'B1';
   ```

   Exactly one row must be active, with 5, 5, 6 and an approval reference that is not empty.
2. Draft the review: `python -m aidm.movement_review_draft --ralt --review <current file> --output <new draft>`. The original is not changed and every new receipt is empty.
3. BON reviews the scene, equipment, coins and shots and records real receipts, then sets `appearance_record_date` to the `RecordDate` from step 1.
4. `python -m aidm.movement_review_draft --check --review <file>` lists anything still missing. Once the entry is in the file it must be complete: an unfinished one blocks every battle at startup, so keep it in the draft until it is approved.
5. Confirm with `python -m aidm.b1_live check --review <file>`, then install the file by the [DES-018.7.3 procedure](B1_ALL_MOVEMENT_DES_018_7_3.md#activation-and-rollback).

**Rollback:** builds without this change refuse a file that contains `movement_review_ralt`. Restore the previous file first, then the previous build.

### Start positions (feet)

Alho (2,14), Sho-Rembo (12,14), Evro (13,25), Ralt (4,25). Goblins 1 to 6: (25,3), (28,14), (26,25), (38,8), (40,20), (38,32).

Checked on the computed geometry at Ralt's size of 5 × 5 × 6 ft:

- Alho to Goblin 2 passes directly over Sho-Rembo and is clear (the approved short-creature rule).
- Ralt to Goblin 3 passes through Evro and is blocked.
- Ralt to Goblin 2 is clear at 26.4 ft, long range. Goblin 1, at 30.4 ft, is out of dagger range.

**Limit for BON's vertical tests.** Creature obstruction uses the approved "taller observer over a halfling or dwarf" rule on a flat plan. It is not a measured height of the arrow's path, and it gives clear or blocked, never partial cover. This Story does not change that.

### The permanent set of party-of-four battles (DES-001.7.1.2)

The approved `movement_review_ralt` entry now offers five battles. No new key, draft or receipt is needed, in this release or a later one.

| Selector | id | Ralt starts at (feet) | Opponents he sees at the start | Use |
|---|---|---|---|---|
| B1 S25 with Ralt | `reviewed-s25-ralt-v1` | From the review | Goblins 1 and 2 | One target in dagger range; Goblin 3 blocked by Evro |
| B1 S12 with Ralt | `reviewed-s12-ralt-v1` | (-5,21) | Gnolls 1 and 2 | 4 stronger opponents, beyond dagger range |
| B1 S15 with Ralt | `reviewed-s15-ralt-v1` | (-7,24) | Hobgoblins 1 and 2 | 5 opponents at 34 to 50 ft, none hidden by a body |
| B1 S16 with Ralt | `reviewed-s16-ralt-v1` | (-6,7) | Goblin 1 | 8 opponents, most hidden by his friends or the dark |
| B1 S20 with Ralt | `reviewed-s20-ralt-v1` | (2,20) | Bandits 1 and 2 | Human opponents; both visible ones in dagger range |

These B1 rooms are dark: he sees what the party's lantern lights and no body hides. The table uses the documented start positions and the reviewed light. Distances and visibility change if BON's private file holds other positions.

The last four are composed at startup by `aidm/movement_live.py` (`compose_ralt_review`):

- **From `movement_review_ralt`:** all four characters, their test loadout, ammunition, the shot approval, and the prepared spell that is shown where Ralt cannot cast.
- **From that battle's own entry in `movement_reviews`:** scene, facts, bounds, monsters and every other start position.
- **From Git (`RALT_STARTS`):** only where Ralt stands. These four positions are test coordinates. The scene receipts were given before he was added, so BON reviews the positions in the UAT of DES-001.7.1.2.

**Test loadout and real inventory.** Every reviewed item is marked `REVIEWED_TEST_LOADOUT`. The counts in the review are the stock a test battle starts with. Nothing is read from or written to `CharacterExpedition`, so play in these battles never changes what a character owns. To change a test count, change the approved entry once; all five battles follow.

**Reset.** The browser's reset starts the same battle again with the reviewed positions, hit points and ammunition, and draws Ralt's spells anew.

**Next release.** Keep the same private file. `python -m aidm.b1_live check --review <file>` prints `SPATIAL READY 6/6` and `PARTY OF FOUR READY 5/5`.

| Situation | Result |
|---|---|
| No `movement_review_ralt` | The six three-character battles only |
| `movement_review_ralt` incomplete, unapproved or invalid | Startup is blocked and names the entry, as before |
| An approved scene is later changed so that Ralt has no legal place in it | That one battle is not offered. `check` prints `NOT OFFERED <id>` and the technical log gives the reason. The others are unaffected |

**Rollback.** v0.3.7 reads the same file unchanged and offers the S25 battle with Ralt only.

#### Two spells at random

The Project Owner, 2 January 2027: Ralt begins each of the five battles with a random set of two spells.

- Python draws two different spells from the six that can be cast: Charm Person, Light, Magic Missile, Protection from Evil, Shield and Sleep. It draws again at every START and every RESET, for each player's battle by itself.
- The first line of the battle names them ("Ralt has prepared Light and Shield"). The journal keeps that line, so a fault can be traced to the spells he had.
- The party status line shows what he can still cast: `Ralt: 4/4 HP (prepared: Light, Shield)`, and after one of them `(prepared: Shield)`.
- A spell he did not draw is refused before the round: "Ralt knows Sleep but has not prepared it."
- To test one particular spell, use the [spell lab](SPELL_TEST_SPEC_DES_001_4_2.md), or RESET until he has it. One draw in three holds it.

**This is a test preparation.** In PEQUOD his spell book holds Read Magic and Magic Missile, and at his level he prepares one spell a day. Neither the record nor the rule is changed. For these battles he only gets a test spell book with all six. His private review still names Magic Missile, and needs no edit.

**When he can cast.** Only on a test server started with `AIDM_SPELL_LAB=1`, until the owner approves the spell texts ([configuration](CONFIGURATION.md)). `check` and `serve` then print one line for each battle: `ralt (2 drawn at each start from CHARM_PERSON, …)`. Anywhere else the status line names the spell of his review, and no spell can be cast.

**Room to cast.** Ralt stands behind his friends, but these are real battles. With 30 ft of movement for every foe, nobody can reach him in the first round of S12, one foe can in S15 and in S16, three in S25, and all four in S20. A foe that attacks him before his magic phase spoils the casting.

The number is `RALT_SPELLS_AT_RANDOM` in `aidm/movement_live.py`. It travels as `BattleFixture.spells_at_random`; `aidm/reviewed_casting.py` makes the test spell book, and the casting desk draws when the battle begins.

**A battle that ends in a tied round.** Until 2 January 2027 such a battle was closed twice. The second time failed, and the page asked for a ruling although the fight was over. It is closed once now, in every battle.

## 5. What BON can inspect

- **Trace:** `CombatEngine._shot_record` for every shot, resolved or refused: distance, range band, each modifier, target mobility, line of sight, cover, graph version, positions, dice, and ammunition before and after.
- **Battlefield panel:** each character's remaining arrows or daggers, and who holds them in melee.
- **Conversation:** "How many daggers does Ralt have left?" is answered from the same count.

## 6. Evidence

`aidm/combat/test/test_missile_uat_recovery.py` and, for the permanent set, `aidm/combat/test/test_party_of_four_scenarios.py` and `aidm/test/test_reviewed_casting.py` (the draw, and each of the six spells in each of the five battles), with SQL and model doubles. The real database, review file and live model have not been used.

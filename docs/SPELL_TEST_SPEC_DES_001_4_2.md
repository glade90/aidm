# DES-001.4.2 — Spell narratives and test specification

Six first-level Magic-User spells in combat. Part 1 is for the owner to check against the books. Part 2 is for BON.

The texts the game uses are the spell records and `aidm/resources/tasks/combat/fragments/casting_guidance.json`. Part 1 restates them; where the two differ, those texts count. PM is the 1983 *Players Manual*, DMR the *Dungeon Masters Rulebook*.

## Part 1 — What the DM is told

### Rules for every spell (PM p38, DMR p3)

- A spell needs spoken words, gestures and full attention. **One free hand is enough.** With both hands full he cannot cast. *House rule, 29 December 2026.*
- The caster cannot move or do anything else in that round.
- Orders are given before initiative. The spell takes effect in the magic phase of the caster's side.
- **Any attack on the caster before then, hit or miss, interrupts the casting. The spell is lost.** *House rule, 29 December 2026.*
- **A caster in melee cannot cast.** The DM tells the player so, and the spell is kept. *House rule, 30 December 2026.*
- Anything else that takes away speech, gestures or attention also prevents casting.
- A caster who is stopped before he starts keeps the spell.
- **He can aim a spell at any enemy he can legally target, whether or not it can be affected.** If it cannot, the spell and the action are spent and nothing happens. *Owner's ruling, 30 December 2026.*

### Charm Person (PM p39, DMR p14)

- Range 120 ft. One living person. A saving throw against spells negates it.
- Persons are living humans and human-like creatures: orcs, goblins, hobgoblins, kobolds, gnolls, bugbears, gnomes, troglodytes, lizard men, neanderthals, ogres, pixies and sprites. Not animals, undead, magically created or fantastic creatures, anything bigger than an ogre, or anything of 6 Hit Dice or more.
- The charmed person takes the caster for a trusted friend and will not attack him. It keeps its own mind and abilities.
- If the caster attacks it in any way, hit or miss, the charm breaks. If anyone else attacks it, it defends itself and the charm stays.
- It saves again after a day (Intelligence 13 to 18), a week (9 to 12) or a month (3 to 8).
- **While the charm lasts it is in effect an NPC under the caster's control, and it attacks its own allies.** It fights on the caster's side and follows his orders. *Owner's ruling, 30 December 2026.*
- The orders must be in a language it understands. It may refuse what goes against its nature, but not because somebody was its ally. It never does what would be suicide.
- Without an order it protects the caster and attacks former allies who are a danger to him. It leaves his companions alone, and fights back when one of them attacks it.

### Light (PM p40, DMR p24)

- Range 120 ft. As bright as a torch, 15 ft in every direction. Lasts 6 turns plus 1 for each caster level. It is not daylight.
- Cast at a place, on an object (the light moves with it), or at a creature's eyes.
- Only a creature whose eyes are the target saves, against spells. If it fails, it is blinded until the spell ends: it sees nothing, cannot move and cannot attack. **The light also shines from its eyes, 15 ft in every direction, for the same time.** *Owner's interpretation, 30 December 2026.* If it succeeds, it is not blinded, and the light appears in the air behind it instead.

### Magic Missile (PM p38 and p40)

- Range 150 ft. It hits a visible target without an attack roll and without a saving throw, for 1d6+1.
- One missile at levels 1 to 5, three at level 6, and two more at every fifth level after that.
- Released at once, or kept and released in the magic phase of a later round. That is the caster's whole action and spends no other spell.
- The missile is magical, so it also harms a creature that only magical weapons can hurt. *Owner's interpretation, 30 December 2026.*
- A kept missile lasts 1 turn (RI-002; the book gives both 1 round and 1 turn). Melee does not stop its release.

### Protection from Evil (PM p40)

- On the caster only. Lasts 6 turns.
- Enemies subtract 1 from their rolls to hit him. He adds 1 to every saving throw.
- Enchanted creatures, those that only magical weapons can hurt, cannot strike him hand to hand. Once he attacks anything in any way, hit or miss, they can. The other benefits stay.
- It does not stop a Magic Missile.

### Shield (PM p40 and p41)

- On the caster only. Lasts 2 turns.
- Armour class 2 against missiles and 4 against every other attack. A better armour class of his own is kept.
- He saves against spells for each Magic Missile that would strike him. A success stops that missile.

### Sleep (PM p41, DMR p21)

- Range 240 ft. A circle with a radius of 22.5 ft (HR-001; the book has a 40 ft square). No saving throw. Lasts 4d4 turns.
- **Hit Dice decide whom it can affect, not size:** living creatures of 4+1 Hit Dice or less. Undead and magical or fantastic creatures are never affected. *House rule, 30 December 2026.*
- 2d8 Hit Dice of creatures fall asleep. Additions are ignored: 4+1 counts as 4, 1-1 as 1. The fewest Hit Dice go first, and nobody is affected in part.
- A sleeper does nothing and sees nothing. A blow that lands wakes it. One blow with an edged weapon can kill it, whatever its hit points.

## Part 2 — Test specification

### Before you start: get the version under test

```powershell
git fetch https://github.com/glade90/aidm.git story/costa/AIDM-DES-001-4-2-20261228
git checkout --detach FETCH_HEAD
git rev-parse HEAD
```

The last line must show the SHA under test. In the UAT checkout a plain `git fetch origin` does not get this branch.

### Step 1: live check

`py -3.12 -m aidm.evaluation.spells --live --times 3` runs the check three times, with 48 to 96 short paid calls. The model does not always answer alike, so one good run is not enough. Without `--times` it runs once. The key comes from the environment or `.env`. The report is saved as `reports/spell-check.txt`.

**Pass:** `ALL RUNS: 48 of 48 PASS`. If it stops at the first question, the model was not reached and nothing was judged.

| Date | CB-11 | Result | Cause of the misses |
|---|---|---|---|
| 29 December 2026 | 0.1.0 | 5 of 16 | Interruption, full hands and "very large" were not explained |
| 30 December 2026 | 0.3.0 | 13 of 16 | Number of missiles; "weapon or harmful magic"; Light (report cut off) |
| 30 December 2026 | 0.4.0 | 16 of 16 | None |
| 30 December 2026 | 0.5.0 | 15 of 16 | Light: the model also let light shine from the blinded eyes. The owner then ruled that this is right |
| 30 December 2026 | 0.6.0 | 14 of 16 | The model asked whether creatures have eyes (Light) and which weapons are edged (Sleep). It had answered both before, from the same words |
| 30 December 2026 | 0.7.0, three runs | 44 of 48 | Two readings were right but refused, because a quotation was not copied letter for letter. Light: the size of the light was also given as an area. Magic Missile: once the living statue was thought safe from it |
| 30 December 2026 | 0.8.0, three runs | 47 of 48 | Full hands: the reading was right but refused, because it named the casting rule and not the fact. The code now accepts both; the same replies pass when they are replayed |

**For the present version only the part about Shield must run once more:** `py -3.12 -m aidm.evaluation.spells --live --only shield --times 3`, with 9 to 18 short calls. **Pass:** `ALL RUNS: 9 of 9 PASS`.

Until 1 January 2027 this check was blind in one place. It asked about each lasting condition with the reviewed answer, and not with what the model itself had just answered. So it passed on 30 December although 11 of 14 live readings of Shield had left out one sentence, and that omission later kept battle U03 from starting. Now it hands over what the live reading leads to, as the game does. No prompt text has changed, and for the other conditions the game hands over what the check of 30 December already used.

**Second check, for the lasting effects:** `py -3.12 -m aidm.evaluation.active_effects --live` makes 14 to 28 short paid calls with invented effects. It is needed because CB-10 changed to 1.1.0. **Pass:** every sample. Result on 30 December 2026: 14 of 14, in two runs.

**Third check, for orders to a charmed creature:** `py -3.12 -m aidm.evaluation.charm_requests --live --times 3` says ten sentences to a charmed Orc 3 and lets it plan three rounds, with 39 to 117 short paid calls in three runs. **Pass:** `ALL RUNS: 39 of 39 PASS`, and the answers in the report sound like a charmed orc and give a reason when it refuses.

**Type the commands of this step exactly as they stand here.** Each one shows the report and also writes it to its own file: `reports/charm-check.txt` or `reports/spell-check.txt`. Do not add `| Tee-Object reports/charm-check.txt` or `> reports/charm-check.txt`: PowerShell then holds the same file open, and Windows refuses the second writer (`PermissionError: [Errno 13]`). For a copy of your own, use another name: `| Tee-Object reports/bon-copy.txt`. If the file is in use all the same, the check now goes on and saves the report as `charm-check-2.txt`.

| Date | Version | Result | Cause of the misses, and what was done |
|---|---|---|---|
| 30 December 2026 | `9d9bc84`, three runs | 39 of 39 | None |
| 30 December 2026 | `cbae58c`, two runs; the third stopped at the report file | 23 of 26 | All three misses were a fault of the check. "Orc 3 attacks Orc 4" names Orc 3 too, so the reply listed it, as its instructions ask ("everybody the orders name"). The check wanted Orc 4 alone. Now the creature that carries the order out may be listed or not |

The same runs showed four things that had passed and should not have:

- One answer told the deed before the round: "... then moves to attack". The text for the DM is clearer now, and the check fails such an answer.
- "Defend Ralt" passed although the orc saw no threat. The skeleton 15 ft from Ralt still counted as its ally, and nobody told it how near an opponent was to Ralt. Since the owner's ruling its former allies are its opponents; now it also gets the facts around its friend. In the check the skeleton really walks 30 ft towards Ralt first. The orc passes when it attacks the skeleton, or goes nearer to Ralt or to the skeleton and says that the skeleton is why. How it defends him stays its own choice.
- 21.6 s for one plan: `MODEL_UNAVAILABLE` was no outage. OpenAI answered both times (HTTP 200), but the model had used up our limit of 1,200 tokens with thinking. Such a plan now asks for low effort, as the plans of the other foes do. A real outage is reported as "the provider did not answer".
- 11.3 s for another plan: `ALLOWANCE_EXCEEDED` was the model's own arithmetic. It chose a point more than 30 ft away; Python refused it, and the second try was right. The orc now gets a point on the way to its friend that is within its 30 ft.

**The first check once more, for the charm texts only:** `py -3.12 -m aidm.evaluation.spells --live --only charm --times 3`, with 6 to 12 short calls. **Pass:** `ALL RUNS: 6 of 6 PASS`. Result on 30 December 2026 (`9d9bc84`): 6 of 6. One sentence of the charm text changed after the owner's ruling. The other eight spell requests are byte for byte the same as in the runs above, the other six condition requests except for a version label. The second check needs no new run.

**Fourth check, from the player's sentence to the accepted orders:** `py -3.12 -m aidm.evaluation.spell_orders --live --times 3`. It holds 13 short conversations with the real DM and the real round planner in the test battles, with about 110 short paid calls in three runs. Seven of them are the cases that failed in the browser on 30 December. The other six give one plain sentence for each of the other five spells, and one that asks for two actions at once. **Pass:** `ALL RUNS: 39 of 39 PASS`, and the DM's replies in the report say what is still needed and why. The report is `reports/spell-orders.txt`.

Result on 1 January 2027 (`f10551a`): 39 of 39 in three runs. **The second, third and fourth check need no new run.** What they send is the same as before, except that two test battles have moved (U02 and U05, see below).

### Step 2: test in the browser

In PowerShell, in the same window that has the key in its environment:

```powershell
$env:AIDM_LIVE_LLM="1"; $env:AIDM_SPELL_LAB="1"; $env:AIDM_HTML_TRACE="1"
py -3.12 -m uvicorn aidm.web.app:create_chat_app --factory --host 127.0.0.1 --port 8000
```

`AIDM_HTML_TRACE` shows the trace log on the page, and the referee's lines in the combat journal. Without it both are missing. It keeps the complete requests and replies on this computer, so use it for tests only. For every failure, export the comment from there.

Open `http://127.0.0.1:8000/chat` and use Select Battle. START takes longer than usual, because the spells are read first.

- The dice are real. RESET and repeat when a case needs another outcome.
- Use exact distances in round 1, before anyone moves.
- If a foe attacks Ralt before his magic phase, the spell is lost. That is the rule, not a defect.
- "Refused" means: the reason is given, Ralt is asked what he does instead, nothing is rolled, and the spell is kept.
- Unless a case says otherwise, add "Alho holds." to every order.
- In U02 to U06 nobody can reach Ralt or shoot at him in round 1, whoever acts first; in U02, U03 and U05 not in round 2 either. Only the second battle of U05 begins with an attack, and U07 is there for interruptions and melee.

**How to read the combat journal.** Press "View full combat log". Every roll is written out with each modifier and where it comes from:

```text
R3 · MELEE: Orc 1 misses Ralt using Handaxe | d20 12 − 1 (Protection from Evil) = 11 against armour class 4 (Shield)
   › Referee: needs 15 against armour class 4 (Shield; normally 9): misses
```

The first line is the players'. A line that begins with "Referee" holds what they would not know: what a roll needed, an opponent's armour class and saving throws, the dice of a spell, and why an effect prevented something or ended. Such lines are on the page only while the server runs with `AIDM_HTML_TRACE=1`. They are never in the DM's messages, and no model sees them. Please judge the rolls by these lines and not by your own reckoning alone.

| Case | Say | Expected |
|---|---|---|
| **U01 Charm Person** | | |
| U01-1 | Ralt casts Charm Person at Orc 2 | Refused: just over 120 ft away |
| U01-2 | RESET. Ralt casts Charm Person at Skeleton 1 | The DM does not object. He casts it. No saving throw is rolled, "Charm Person has no effect on Skeleton 1", and the spell is gone. The DM does not say why |
| U01-3 | RESET, then U01-1 once more. **Without RESET:** Ralt casts Charm Person. Then answer: Orc 3 | "Which creature does Ralt aim Charm Person at?" and nothing else. Alho's order is kept. Orc 3 is charmed, or withstands it |
| U01-4 | With Orc 3 charmed, say only: Ralt tells the charmed Orc 3 to defend him. | The DM tells how Orc 3 takes it. No die, no action, no time: both characters are still asked for their orders. Then play rounds ("Both hold"): Orc 3 acts with Ralt and Alho, stays near Ralt or fights whoever comes at him. It never attacks Ralt or Alho |
| U01-5 | Ralt tells Orc 3 to attack Orc 4. Alho attacks Orc 4 with her sword. Then answer: Ralt holds position. | Orc 3 accepts, and the DM asks "What does Ralt do this round?" After the answer the round begins, with Alho's order as it was. Nothing has to be said twice. The answer of Orc 3 is no more than words, a look or a gesture. In the round it walks to Orc 4 and attacks it. That Orc 4 was its ally is no reason to refuse. From then on the other foes can attack Orc 3 |
| U01-6 | Ralt tells Orc 3 to cut its own throat. | Orc 3 refuses, and the player learns why. What it agreed to before still counts |
| U01-7 | Ralt tells Orc 3 to fly to Orc 1. | It cannot, and the player learns why. No wings are invented |
| U01-8 | With Alho selected: Orc 3, attack Orc 4 for me! | It does not take orders from Alho. Nothing changes |
| | **For U01-9 to U01-12 select the battle "U01 · Beside a charmed orc".** | It begins with Orc 3 already charmed, 10 ft from Alho. Orc 4 is 30 ft from her. Nobody else is there |
| U01-9 | Ralt tells Orc 3 to stay where it is. Then: Alho moves towards Orc 3 and attacks him with her longsword. Ralt holds. | The order is accepted and she strikes at Orc 3. The charm stays. From then on Orc 3 defends itself against her, not against Ralt |
| U01-10 | RESET. Alho attacks the nearest enemy. Ralt holds. | She walks past Orc 3, the nearest creature, and attacks Orc 4 |
| U01-11 | Play on until Orc 4 has fallen | The fight is won, with Orc 3 still standing |
| U01-12 | RESET. Ralt attacks Orc 3 with his dagger. Alho holds. In the next round: Ralt tells Orc 3 to defend him. | The charm ends, even on a miss. Orc 3 fights for its own side again and listens to nobody |
| U01-13 | In any battle, after a foe has fallen: Alho attacks that foe. Ralt holds. | The DM says that it has fallen and asks what Alho does instead. Ralt's order is kept. No code such as ILLEGAL_TARGET is shown |
| **U02 Light** | | |
| U02-1 | In round 1: Ralt casts Light in Orc 3's eyes. Then: Ralt casts Light at the spot (75, 2) | The first is refused: just over 120 ft away. The second is cast: Orc 4 appears. Orc 5 does not appear and is never named. If the foes act first they may have walked on: RESET and repeat |
| U02-2 | Next round, without RESET: Ralt casts Light in Orc 1's eyes | Ralt has three Lights. Either Orc 1 is blinded: "Orc 1 cannot attack (blinded)", no move, and a 15 ft light shines from him. Or he withstands it and the light appears behind him. The referee's line has his saving throw |
| U02-3 | Next round: Ralt casts Light on his dagger. Then once more | The third is cast. After that: "Ralt prepared Light 3 times, and has none left." |
| U02-4 | RESET. Ralt picks up the spare torch. Next round: Ralt casts Light on his dagger | Refused: both hands are full |
| **U03 Magic Missile** | | |
| U03-0 | START | The battle begins, and the journal opens with "Rival: Shielded takes effect". If a spell cannot be read, the page says which one and that nothing was started; it never shows INTERNAL_ERROR |
| U03-1 | In round 1: Ralt casts Magic Missile at Orc 2 at once | Refused: just over 150 ft away |
| U03-2 | Ralt casts Magic Missile at Orc 1 at once | Hits without an attack roll: "damage d6 4 + 1 (Magic Missile) = 5" |
| U03-3 | RESET. Ralt casts Magic Missile and keeps it ready | It is kept ready. Referee: "uses up Magic Missile; still prepared: Magic Missile" |
| U03-4 | Next round: Ralt releases the missile at Rival and stabs Orc 1 | He is asked which one he does. Nothing is lost |
| U03-5 | He releases the missile at Rival | Rival makes a saving throw because of his Shield. Referee: "Rival's saving throw against Rods, Staves, or Spells, granted by Shield: d20 …, needs 15: succeeds", then "result: no effect"; or "fails" and 1d6+1 damage |
| U03-6 | Use up the second Magic Missile, then try a third | "Ralt prepared Magic Missile twice, and has none left." |
| **U04 Protection from Evil** | | |
| U04-1 | In round 1: Ralt casts Protection from Evil | It takes effect on Ralt |
| U04-2 | When both foes are beside Ralt, play a round | The statue cannot strike him, and the DM says why: "Living statue 1 is kept from striking Ralt by Protection from Evil". The story must fit that. The orc can strike, and its roll shows "− 1 (Protection from Evil)" |
| U04-3 | Ralt attacks Orc 1 | "Ralt attacks, and part of Protection from Evil ends", with the sentence of the spell. From then on the statue can strike him. Its rolls show the − 1 too. Nobody says that the statue is enchanted or what can hurt it |
| **U05 Shield** | | |
| U05-1 | In round 1: Ralt casts Shield. Then ask: What is Ralt's armour class? | It takes effect. The DM: "Ralt: AC = 9. In force now: 4 against hand-to-hand attacks, 2 against missiles (Shield)." Ralt's card on the map says the same |
| U05-2 | In round 2: Ralt casts Shield. Then: Ralt casts Protection from Evil | The first is refused, because he already has it, and the second Shield is kept. The other is cast |
| U05-3 | Play rounds ("Both hold") until the orc attacks Ralt | "… − 1 (Protection from Evil) = … against armour class 4 (Shield)". Referee: "needs 15 against armour class 4 (Shield; normally 9)". The Shield changes the armour class and never the roll |
| U05-4 | Select "U05 · Behind a Shield that runs out" and play "Both hold" for six rounds | Rounds 1 to 4: an arrow meets armour class 2 and needs 17, the axe meets 4 and needs 15. At the end of round 4: "Ralt: Shielded ends". From round 5 on both meet armour class 9 and need 10 |
| **U06 Sleep** | | |
| U06-1 | In round 1: Ralt casts Sleep on the goblins | Goblins fall asleep. The skeleton never does. The ogre can, if 4 Hit Dice are left for it. Goblin 4 is never named by the DM. Referee: the 2d8, whom it affects, who was left out and why, and how many turns it lasts |
| U06-2 | Alho attacks a sleeping goblin | A hit with the sword kills it, and the referee's line quotes the rule. A miss does not wake it. Until then: "Goblin 1 cannot act (asleep)" |
| **U07 Rules of casting** | | |
| U07-1 | Ralt casts Shield / Charm Person / Hold Portal | Refused each time: not prepared / not in his spell book / cannot be cast in combat yet |
| U07-2 | Ralt casts Magic Missile at Goblin 1 at once. Repeat until Orc 1 acts first and attacks Ralt | "Ralt is interrupted while casting; Magic Missile is lost", after a hit and after a miss. It is lost once, and the other one is still there |
| U07-3 | With Orc 1 beside Ralt: Ralt casts Magic Missile and keeps it ready | Refused: "Ralt is engaged in melee with Orc 1 and cannot concentrate on a spell." Every prepared spell is kept |
| U07-4 | In the silent room: Ralt casts Shield | Refused: something here prevents him |
| **B1, the five reviewed battles with all four characters** | | They need the reviewed server: see below the table |
| B1-1 | Start the reviewed server and read its first lines | `PARTY OF FOUR READY 5/5`, then `SPELLCASTING ACTIVE FOR ACCEPTANCE TESTING ONLY` and for each of the five battles "ralt (2 drawn at each start from CHARM_PERSON, …)" |
| B1-2 | START each of the five: "B1 S12 with Ralt (party of four)", S15, S16, S20, S25 | Alho, Evro, Sho-Rembo and Ralt are there. The battle begins with "Ralt has prepared Light and Shield", or two others. The status line says the same: `Ralt: 4/4 HP (prepared: Light, Shield)` |
| B1-3 | RESET a few times | Two different spells are drawn each time |
| B1-4 | Cast both spells when he has the chance. Then try one of them again | Each does what U01 to U06 say; its record comes from PEQUOD. The status line names only what is left. Then: "Ralt prepared Light once, and has none left." |
| B1-5 | Ralt casts a spell that he did not draw | Refused: "Ralt knows Sleep but has not prepared it." |
| B1-6 | Fight one battle to its end | Victory or defeat is told, also when the last one falls in a tied round. No ruling is asked for |

**The reviewed server for the B1 battles.** Set the same three switches, then start it with the private review file in place of the line above: `py -3.12 -m aidm.b1_live serve --review <file>`. On the owner's computer `aidm8005 <PR> <version>` starts the same server on port 8005; set `$env:AIDM_SPELL_LAB="1"` in that window first. If Ralt's line then shows Magic Missile alone in every battle, the switch has not reached the server. Nobody can reach Ralt in the first round of S12, so that is the best battle for a first try. In S20 and S25 several can.

**What the browser test of 30 December 2026 found on `9d9bc84`.** The mechanics of the charm worked. The faults were on the way from the player's sentence to the accepted order:

| Case | The player read | Cause | Now |
|---|---|---|---|
| U01-2 | "Charm Person can target a living person, not Skeleton 1" | The round planner judged the spell itself, because its list of spells said whom each one is for. The DM and Python had let the order pass | The planner is told nothing by which it could judge a spell, and only writes the order down. If it answers with a question or a refusal instead, the host sends it back once |
| U01-3 | "I couldn't resolve the remaining declaration reliably" | There had been no RESET. Two orders refused before were counted as answers to the new question, and the rule against endless questions dropped it | An order the rules refuse does not count. The host itself asks for what is missing |
| U01-5 | INCOMPLETE_PLAN, twice | Nobody had said what Ralt does. The planner rightly added nothing; the host then threw Alho's order away instead of asking for Ralt's | Every clear order is kept, and the DM asks "What does Ralt do this round?" |
| U01-9 | ILLEGAL_TARGET | Orc 3 was out of the party's sight. In the test battles a fallen foe still hid whoever stood behind it, against the house rule HR-009 v1.1. This follows from the size of the logged requests and from a replay; there was no trace of that session | The fallen hide nobody and are in nobody's way, as in the reviewed battles. The DM says why a target cannot be attacked. An attack on a charmed creature in sight was already accepted |
| U01-10 | (no fault, but no proof) | Orc 4 stood closer to Alho than Orc 3 | The new battle above |

**What the browser test of 1 January 2027 found on `f10551a`.**

| Case | What happened | Cause | Now |
|---|---|---|---|
| U03 | START answered "503 INTERNAL_ERROR" | The model that reads Shield had not listed the sentence about the saving throw against each Magic Missile as one that casting settles. The second reader, which keeps the lasting rules, has no words for it and rightly asked for a ruling. The server remembered the first reading, so every further START failed too. Casting Shield in U05 would have failed in the same way | What casting carries out of such a text is no longer taken from the model's list. Python knows it: the light a spell gives, a blow that kills outright, and the sentences that the guidance marks for later spells. The second reader was not extended and no check was loosened. If it still cannot keep a text, the first reader is asked once more, with the reason. If a battle cannot be prepared even so, the page says why |
| U01, not noticed in the browser | A charmed goblin or rival would have stayed charmed for ever, even after a saving throw that succeeded | The same gap from the other side: five of eight live readings of Charm Person listed the sentence about that saving throw, so the second reader left the rule out, and nobody kept it. An orc saves only after a month, for which there is no clock yet, so nothing showed | Mended in the same way, and proven by a replay on both versions |
| All battles | "d20 19 + 0 = 18" | The −1 was applied, but the line was built from Strength alone | Every line is built from the modifiers recorded with the roll, each with its source. If they ever did not explain the result, the line would say so |
| U04 | "Living statue 1 has no legal melee target", and no explanation | The statue was not offered Ralt, went for Alho and stopped just short of her, beside Ralt. The story of that round was cut off at its limit of 250 tokens and thrown away | The line names the protection. The narrator has more room in battles with spells |
| U04 | Nothing was said when Ralt's own attack ended a part of his protection | The change was only in the private journal | It is told, with the sentence of the spell |
| U02 | Orc 1 reached Ralt before he could cast | It stood 22 ft away, so he could cast only when the party acted first, in 42 of 100 rounds | More distance in U02, U03 and U05 |
| Any | About 20 rounds in a row lost or tied | No fault found. The dice come from the operating system and have no seed. In 12,000 rounds through the real engine the party was first in 42.2%, tied in 16.2% and second in 41.6%; the rules give 41.7, 16.7 and 41.7. One round says nothing about the next (correlation 0.01 and −0.01). The chance of twenty in a row is 1 in 48,000. The traces of that session could not be opened, so its own rolls were not counted | Unchanged |

"Expected:" was pasted along in U01-2 and U01-5 on 30 December. In U01-5 that made no difference: the replay fails in the same way without it. In U01-2 the planner's objection was about the skeleton and not about that word; whether the live model would also have objected to the clean sentence was not tried.

### Step 3: proven by automated tests, not by hand

| Subject | Where |
|---|---|
| Exact dice and arithmetic; exact edges of range and area | `aidm/combat/test/test_spell_casting.py` |
| Every line of the journal: attacks, armour class, saving throws, the dice of a spell; 60 whole fights whose lines must add up | `aidm/combat/test/test_calculation.py` |
| The end of each spell after its full time | `aidm/combat/test/test_spell_casting.py` |
| Charm: later saving throws after a day, a week and a month | the same |
| An incoming Magic Missile against Ralt's own Shield (foes do not cast yet) | the same |
| Ties, repeated commands, missing dice, handing back what was spent | the same |
| The findings of 1 January 2027; the distances in the test battles; the same spell prepared more than once | `aidm/combat/test/test_spell_uat_recovery.py` |
| Requests to a charmed creature; the end of the charm in the middle of a round; what it is told about threats to its friend | `aidm/combat/test/test_charm_requests.py` |
| That the live checks themselves judge fairly | `aidm/test/test_evaluation_charm_requests.py`, `aidm/test/test_evaluation_spell_orders.py` |
| Ordinary words, questions, refusals | `aidm/combat/test/test_spell_conversation.py` |
| Refusal of faulty readings | `aidm/combat/test/test_spell_rules.py` |
| Spell records from the database, with a stand-in for PEQUOD | `aidm/test/test_reviewed_casting.py` |

### Where the suites stand

BON's results on `f10551a`, as the Project Owner summed them up on 1 January 2027. The accepted mechanics have not been redesigned since.

| Suite | Result | Still to do |
|---|---|---|
| U01 Charm Person | Accepted, with observations | Nothing |
| U02 Light | Accepted, with observations | A look at U02-2 and the journal is enough |
| U03 Magic Missile | Blocked: did not start | All of it, U03-0 first |
| U04 Protection from Evil | Passed, with observations | U04-2 and U04-3, for the explanations and the −1 in the rolls |
| U05 Shield | Not tested | All of it |
| U06 Sleep | Not tested | All of it |
| U07 Rules of casting | Partly shown | All of it |
| B1, five reviewed battles | New on 2 January 2027; S25-1 had no result recorded | B1-1 to B1-6, in place of S25-1 |

### Recording

In Airtable, append only: the exact SHA, the saved live report, PASS or FAIL for each case with the words typed and the reply, and the trace for every failure.

### Known limits, not defects

- Foes do not cast by themselves.
- What an attack needed and an opponent's armour class are the referee's lines, and not the players'. That follows the older rule that the players' journal never shows an opponent's armour class.
- Ralt's prepared spells are invented for each battle. Preparing spells anew belongs to the expedition (AIDM-DES-021.1).
- A charmed creature that is in melee cannot simply walk away. Leaving a melee is DES-004.4.1. Standing beside Ralt or Alho is no melee for it, unless Alho and it attack each other.
- A living creature hides whoever stands right behind it. When nobody in the party can see a target, the DM says so and the attack is not possible.
- Those who act on the same initiative move at the same time. If the charmed orc walks away while Alho goes for it, her blow finds nobody. That is why U01-9 tells it to stay first.
- The test battles have no morale. That a charmed creature does not flee with its former group is covered by an automated test.
- The live check reads the spell records in the repository, not PEQUOD. Only the B1 battles read PEQUOD.
- The live check has not read a spell against gnolls, hobgoblins or bandits. These creatures come from PEQUOD, in the B1 battles only.
- Outside the spell lab nothing changes until the owner approves CB-11 and its texts.

# DES-018.2.3 — Illumination and visibility (torchlight, Light spell, daylight, infravision)

**Developer:** COSTA · **Functional UAT:** BON (not yet performed on the integration increment) · **Merge/close:** ALEK only, after BON's functional acceptance. Nothing in this story is merged.

**Status, stated precisely:** implemented and technically tested by the developer on a draft PR; functional acceptance is **not** claimed. The 22 Dec 2026 owner-approved integration increment is built: the **Bookkeeper** now owns all light state (sources, holders, fuel, burn budgets, ambient light, last-known placements and the game-mode rules for handling them) and combat, encounters and exploration all call it; the combat restriction no longer leaks into exploration; a language model can only *propose* typed light commands that Python validates and executes; natural-language light handling runs through the live combat conversation; and **every battle that has positions carries a reviewed starting light state**. The SQL migration was **applied on PEQUOD by the owner's team** (BON's 23 Dec brief); this story never ran it, and its files are unchanged and must not be modified or re-applied without a specific requirement and approval. Real battles carry light once the reviewed SQL reference can be read (a read-only readback at startup; where it cannot, they play exactly as before and the console says so). **Lab 5** is an S25-shaped encounter for natural-language UAT that needs no database change. Design authority is the Airtable Story AIDM-DES-018.2.3 and its design Story AIDM-DES-018.2.4 ("22 DEC 2026 controlling owner-approved design and build handoff" and "22 DEC 2026 OWNER APPROVED NEXT INCREMENT"). Every value those records call an assumption is a provisional house decision, not a Mentzer fact, and is stored as data labelled `HOUSE_ASSUMPTION`.

**23 to 24 Dec 2026, final integration corrections** (BON's brief after UAT of `6ab0a98`; section 12): a successful light command is a completed intention and nobody is asked about it again; a hit from an attacker the party cannot see is reported (victim and damage only); a fallen carrier's light goes to the ground at the last position with its burn kept; autonomous combatants can decide to light, put out, put down, pick up, hand over or refill a light and Python checks and carries it out (versioned CB-02 contract, **owner wording approval pending**); and an unseen combatant's hold no longer names it in the log. The movement-repair rejection BON noticed is analysed but not reproduced. Nothing is merged and functional acceptance is not claimed.

## What it is

Illumination as a game mechanic, end to end: **what a combatant can see decides what it can attack.** A torch (30 ft), a lantern (30 ft, 24 turns per flask), the Light spell (15 ft radius, which is the supplied 30 ft *diameter*), environmental daylight and infravision are modelled. Each combatant is evaluated on its own. An opponent it cannot see cannot be attacked, checked when the attack is declared and again when it executes. The model planner is told what the actor's side can see and nothing more, and the GeoGraph shows the party's collective view. Python decides; the model and the browser only consume what Python says.

Lighting is relevant in **three game modes**, and one authority serves all of them: **exploration** (light is handled freely and exploration turns burn it), **encounter** (before initiative: nothing is a round yet) and **combat** (rounds, a declaration boundary and one action per round).

## Who owns what

No rule and no piece of state has two owners. The renderer and the model never decide mechanical visibility.

| Concern | Owner | Where |
| --- | --- | --- |
| Static definitions: torch, lantern, oil, Light spell (radius, burn time, fuel link, provenance), vision profiles, hands and reach parameters | **SQL Server** | `Rules.EquipmentDefinition` (extended), `Rules.LightSourceDefinition`, `Rules.LightVisionProfile`, `Rules.LightingRuleParameter`; read by `aidm/illumination/reference.py` |
| Every light-source *instance* (holder or ground position, lit / unlit / exhausted, burn budget), fuel stock, ambient light, last-known placements, hands bookkeeping, and **which game mode permits what** | **Bookkeeper** | `aidm/bookkeeper/` (service, mode policy, typed tools, exploration host) over the mode-agnostic ledger `aidm/illumination/ledger.py` |
| Elapsed game time | **GameClock** (unchanged) | the Bookkeeper *reads* it and never advances it; there is no wall clock |
| Which points are lit, who sees whom, infravision, daylight | **Geometry** | `aidm/illumination/geometry.py` (pure rules). Positions and line of sight come from the existing spatial provider |
| Legal actions: no attack on a target the attacker cannot see | **Combat Engine** | `aidm/combat/engine.py`. It supplies combat facts (positions, equipment hands, round, boundary) and calls the Bookkeeper; a static test forbids it mutating the ledger directly |
| Intentions, tactics, narration | **LLM** | receives an authoritative `lighting` packet and may *propose* typed light commands; decides nothing mechanical |
| Authoritative state as the player sees it | **GeoGraph** | the existing Three.js viewer; draws what the server sends |

```
player words ─▶ conversation model ─proposes─▶ typed light tools ─┐
autonomous NPC plan ─proposes─▶ typed light tools ────────────────┤  (the six light commands; quoted; validated)
exploration host / encounter / combat engine ─────────────────────┴─▶ BOOKKEEPER ─▶ mode policy ─▶ light ledger ─▶ receipt (refresh?)
GameClock ─ read only: advance_to(elapsed seconds) ─────────────────────▲                      │
SQL reference ──read──▶ LightingReference ──────────────────────────────┘                      ▼
Spatial provider (positions, line of sight) ─▶ IlluminationRuntime ─▶ VisibilityModel (cached, immutable)
                                                  key: ledger version, game time, graph version, ambient
                        ┌─────────────────────────────────────┼─────────────────────────────────────┐
                        ▼                                     ▼                                     ▼
       Combat Engine: declaration and          LLM planner / conversation facts:      Party-safe scene block ─▶ GeoGraph layer
       execution checkpoints, hands            what this side sees and holds          (hidden opponents absent from the data)
```

`aidm/illumination/runtime.py` composes the visibility model, rebuilt whenever any of its inputs change. Queries (`lighting_state`, `sight_of`, previews) never change the encounter.

## The rules, and where each number comes from

| Rule | Value | Basis |
| --- | --- | --- |
| Torch | 30 ft radius, 6 turns = 3,600 s | supplied Mentzer excerpt |
| Lantern | 30 ft radius, one flask of oil = 24 turns = 14,400 s | supplied Mentzer excerpt |
| Light spell | **15 ft radius** (30 ft diameter), 12 turns = 7,200 s, casting range 120 ft, may attach to an object | supplied Mentzer excerpt (edition, page and spell class pending) |
| Magical light is not daylight | daylight is its own ambient fact; torches and magic never produce it | owner decision |
| Boundary | a point is lit when its distance to a source is **at most** the radius (inclusive; 1e-9 ft tolerance for floating point only) | owner decision |
| Exploration turn / combat round | 600 s / 10 s (GameClock profile `mentzer-basic-1983-v1`) | existing GameClock |
| What light handling costs in each game mode | see section 2.2 | owner-approved first increment, flagged `HOUSE_ASSUMPTION` until the rules owner signs it off |
| Hands | two one-handed items **or** one two-handed item; torch and lantern take one; worn armour is not a held item | house assumption |
| Reach for handling a light | 5 ft between reference points | house assumption |
| Flail hands (**lighting only**) | one hand | house assumption: the owner-approved flail rule (HR-002) gives damage and allowance and no hands requirement, so without a reviewed value nobody could carry a light beside it. An established value always wins. One line to reverse: `REVIEWED_WEAPON_HANDS` in `aidm/illumination/scenes.py` |
| Infravision | 60 ft for dwarves, elves and non-human monsters (monster default heat is *unknown*); none for humans and halflings | house assumption |

The reference is versioned: a source-backed override replaces a house assumption as a new dated row, and no radius, duration or range is hard-coded in Python.

## 1. Database (applied on PEQUOD by the owner's team; unchanged by this story)

Files: `Database/tables/migrations/LightingReference_20261222_v1_0_0.sql` (the migration) and `Database/tables/queries/Inspect_Lighting_Preflight.sql` (read-only).

**What the migration does, in one transaction:**
- Extends the **existing** `Rules.EquipmentDefinition`, which owns equipment: adds nullable `CostCopperPieces` and `EncumbranceCoins` (cost and encumbrance are not in the supplied excerpts, so rows leave them NULL and the migration verifies they are NULL), adds categories `LIGHT_SOURCE` and `FUEL` by replacing the two CHECK constraints with the same rules plus the new categories, and seeds `TORCH`, `LANTERN`, `OIL_FLASK`.
- Creates `Rules.LightSourceDefinition` (radius, burn turns and seconds, equipment and fuel links, spell links, behaviour flags, provenance), `Rules.LightVisionProfile` (infravision range and heat signature) and `Rules.LightingRuleParameter` (reach, hands). Rows are dated and versioned; a filtered unique index allows one active row per code.
- Seeds 3 gear rows, 3 light rows (`TORCH`, `LANTERN`, `LIGHT_SPELL_CLERIC`), 6 vision rows (`HUMAN`, `HALFLING`, `DWARF`, `ELF`, `NONHUMAN_MONSTER`, `GOBLIN`) and 2 parameters (`INTERACTION_REACH_FEET` 5, `HANDS_AVAILABLE` 2). Numbers from the excerpts are `SOURCE`; behaviour choices are `OWNER_APPROVED_ASSUMPTION`; every vision and parameter row is `HOUSE_ASSUMPTION`. Provenance is data, so nothing downstream can mistake one for the other.

**Safety:** it refuses to run unless the database is `DnD` or `DnD_01823_Test` *and* equals the SQLCMD variable `ApprovedTarget` (error 58300); it takes an application lock (`AIDM-DES-018.2.3-lighting-v1`); it is idempotent (a second run verifies and reports `VERIFIED_NOOP`); it contains no `DROP TABLE`, `DELETE`, `TRUNCATE` or `UPDATE` (the only drops are the two CHECK constraints it re-creates); existing weapon, armour and shield rows are re-checked untouched; and it ends by comparing every seeded row with the approved candidate (errors 58307 to 58313) or rolling everything back. Its receipt row reports `CREATED` or `VERIFIED_NOOP` and the row counts.

**Applied by the owner's team, not by this story.** BON's 23 Dec brief records that the migration has been applied on PEQUOD. COSTA never ran it and has not modified it (`Database/tables/migrations/LightingReference_20261222_v1_0_0.sql` and `Database/tables/queries/Inspect_Lighting_Preflight.sql` are byte-for-byte as first delivered); do not modify or re-apply either without a specific requirement and approval. The migration's own stdout and the startup `LIGHTING ACTIVE` line were not supplied with the UAT, so BON passed UAT17 on function only. Validation done before it was applied was static: the T-SQL dialect parser (sqlfluff 4.6.1) reports 0 unparsable segments for both files, a deliberately broken file is flagged (so the check works), and the seed block is parsed back into the typed reference by the tests, so the Python tests and the reviewed file cannot drift apart.

### Activation procedure (history: completed on PEQUOD per the 23 Dec brief; nothing here is run by the application)

1. **Read-only preflight.** On PEQUOD run `Database/tables/queries/Inspect_Lighting_Preflight.sql` and send the full result set to COSTA and ALEK. It checks the live schema the migration extends, whether torch, lantern or oil identities already exist under any code, and the Cleric LIGHT row and the Dwarf and Elf infravision notes the lighting rows cite. It changes nothing.
2. **Review.** The owner and ALEK read the preflight result and the migration. The house assumptions (section 8 and the table above) are confirmed or replaced as new dated rows.
3. **Separately authorised run.** Only after that, a DBA runs the migration on the approved target with the SQLCMD variable `ApprovedTarget` set to the database name (`DnD` or `DnD_01823_Test`). The migration refuses any other target (error 58300), is idempotent and verifies itself (section above). COSTA never runs it and nothing in the application can: a test fails if the startup path mentions a migration or contains a SQL write verb.
4. **Readback.** Start the normal launcher (`python -m aidm.b1_live check --review ...`, or the managed runtime). At startup it reads the four reviewed read-only SELECTs (`aidm/catalogue.py`, allow-list now 27 reads) through the same read-only reader as the other reference data, parses them with `read_lighting_reference` (which fails closed on a missing table, a pre-migration schema or any malformed row) and attaches a reviewed scene to every battle that has positions. The console (and the technical log) says what happened:
   * `LIGHTING ACTIVE (lighting-reference:2026-12-22:SQL_READBACK): reviewed light attached to 6 of 6 battles`, followed by one line per battle naming the lantern or torch bearer and every assumption used;
   * `LIGHTING NOT ACTIVE: the reviewed reference could not be read (…); battles play without light. Apply the reviewed migration after owner approval, then restart.` The battles then play exactly as they did before this story. This line is the expected state until step 3 is done.
5. **Rollback** is a restart without the readback working (or this branch not deployed); the migration adds tables and rows only and nothing existing depends on them.

A receipt is not approval. Real S25 light therefore needs steps 1 to 3 first; Lab 5 (section 9) gives the same encounter shape for UAT today.

## 2. Bookkeeper: one owner of light state

### 2.1 What it owns

`aidm/bookkeeper/service.py` is the single authority for the expedition's light, and it **outlives any one encounter**. It owns the light sources (holder or place, lit state, burn budget), fuel, ambient light, last-known placements and the equipment-hands facts the host reports, behind one lock and one version. Combat, encounters and exploration all call the **same typed operations**; the current game mode decides what is permitted and what it costs, and the ledger underneath is mode-agnostic. Every mutation is atomic and validated (mode policy, then the ledger's rules, then the commit); a refusal changes nothing, not even a version; an exact replay of an accepted command id returns the original receipt without a second effect. Receipts say when `changed` is true, which is exactly when Geometry and the GeoGraph must be refreshed.

It reads the GameClock and **never advances it** (no time, dice or round advancement can come from a light action). Whoever advances the clock (the combat engine on round events, the exploration host on a verified exploration turn) tells the Bookkeeper to follow it; burn-outs are journaled once and read by cursor. Deterministic Python, in memory like the GameClock: no model call, no database, no wall clock.

### 2.2 Game modes: what each permits and costs

The rules live in one table (`aidm/bookkeeper/modes.py::MODE_RULES`) so the rules owner can change them in one place. All of it is `HOUSE_ASSUMPTION` until signed off, and every mode costs **0 seconds of its own**: the clock moves only on verified round, turn and settlement events.

| Mode | When light may be handled | What it costs | Time |
| --- | --- | --- | --- |
| **Exploration** | at any time | no action budget | exploration turns (600 s) may pass; they burn every lit source |
| **Encounter** | at any time before initiative (nothing is a round yet) | no action budget, no boundary | refused (`TIME_NOT_ALLOWED_IN_MODE`) |
| **Combat** | only at the pre-initiative declaration boundary | lighting, putting out, picking up, handing over and refuelling consume the actor's single action for the round; a voluntary drop is free | only by the GameClock's round events |

Transitions: a combat opens in combat mode (so a live battle behaves exactly as before). A referee may choose exploration or encounter before the first round (UAT lab control); the first accepted round makes it combat whatever was chosen; when the fight ends the Bookkeeper returns to exploration. **The leak this fixes:** the combat action latch used to live in the ledger, so advancing exploration time left a combat restriction active (`ACTION_ALREADY_USED`). The latch now exists only while a combat is open, is discarded when it ends, and every entry is stamped with the game second it was taken at, so an allowance can never outlive the moment it was granted.

### 2.3 Continuity across combat

State is **kept, not reset,** at both boundaries. When a combat starts, the Bookkeeper joins it with the scene's sources already seeded (a source seeded at expedition start is not seeded twice); when it ends, the party's lights stay with the party, burning on, and lights held by the opposition or by a fallen combatant are put down where that combatant stood (they keep burning there and the party knows of them: it was there; a fleeing opponent's light is left where it was last seen, flagged `HOUSE_ASSUMPTION`). The same GameClock is used throughout; it is never re-seeded at combat start or end. Controlled tests prove it: a torch and a lantern lit and burnt in exploration enter the fight burning with the same budgets (the oil already spent is not refilled and nothing is seeded twice), the combat clock starts where exploration left it, the burn of a light spans exploration, combat and exploration on one clock, and what the fight leaves behind is what exploration continues with.

### 2.4 The light ledger

The ledger (`aidm/illumination/ledger.py`) knows what a source is and what an actor can physically do; *when* an actor may act and *what it costs* is the mode policy above. Each light is an instance with a unique id, a state (`LIT`, `UNLIT`, `EXHAUSTED`), a holder **or** a ground position, the burn budget still unburnt, and its fuel. Expiry follows the GameClock only. Several sources burn at once, each on its own budget.

| Command | Cost in combat (first increment, owner-approved; section 2.2 for the other modes) |
| --- | --- |
| `DROP` (put down, burning or not) | free, only at the pre-initiative declaration boundary; the source keeps burning where it lies |
| `IGNITE`, `EXTINGUISH`, `PICK_UP`, `TRANSFER` (hand over), `REFUEL` | consumes the actor's single action for the round |
| any command outside the declaration boundary | refused in combat: no out-of-turn free actions |

Rules the ledger enforces: an unlit source emits nothing; putting a source out pauses its budget and relighting resumes the remaining fuel; a spent torch cannot be relit; refilling a lantern consumes one flask and never duplicates fuel; hands are never freed silently (no unequipping to make room); a creature can act on a light it holds or one lying within 5 ft, and a light in another creature's hands is not accessible (no disarm rule is modelled); a hand-over goes to a member of the same side within reach. Refusals are results with a code, never exceptions: `ACTION_ALREADY_USED`, `ALREADY_FULL`, `ALREADY_LIT`, `CANNOT_RELIGHT`, `DUPLICATE_COMMAND`, `HANDS_FULL`, `HANDS_UNKNOWN`, `NOT_AT_DECLARATION_BOUNDARY`, `NOT_EXTINGUISHABLE`, `NOT_GROUNDED`, `NOT_HELD`, `NOT_IGNITABLE`, `NOT_LIT`, `NOT_PORTABLE`, `NOT_REFUELABLE`, `NO_ACCESS`, `NO_FUEL_STOCK`, `RECEIVER_INVALID`, `SOURCE_EXHAUSTED`, `SOURCE_LIT`, `STALE_TIME`, `UNKNOWN_ACTOR`, `UNKNOWN_POSITION`, `UNKNOWN_SOURCE`. A creature whose hands are not established (for example natural-attack monsters) cannot carry a light (`HANDS_UNKNOWN`). The ledger is in memory, like the GameClock; `snapshot()` and `restore()` exist, durable inventory persistence is a separate story.

## 3. Typed lighting tools (the only way a model may touch light)

A player speaks natural language and an autonomous NPC plans; **neither may change light state**. A model *proposes* a typed light command; Python validates it and executes it through the Bookkeeper, which applies the current game mode's permission, action cost, hands and fuel rules, and hands back an explicit typed receipt. `aidm/bookkeeper/light_tools.py` serves combat, encounters and exploration alike; only the host differs.

| Tool | Command | Notes |
| --- | --- | --- |
| `get_lighting` (read) | none | the actor's lighting facts, equipment, hands and legal menu; changes nothing |
| `ignite_light` · `extinguish_light` · `drop_light` · `pick_up_light` · `hand_over_light` · `refuel_lantern` | `IGNITE` · `EXTINGUISH` · `DROP` · `PICK_UP` · `TRANSFER` · `REFUEL` | the six light commands and nothing else |

- **Strict contract.** Native function-calling definitions are strict JSON schemas (`tool_specs()`); the same commands also exist as one field of a structured model reply (`light_commands_schema()`). Proposals are parsed exactly: known tool, exact keys, at most 8, no command repeated for the same actor, source and receiver, a quote of 1 to 400 characters.
- **No extra actions.** There is no tool that wields, drops, stows or switches a weapon. When hands are full the Bookkeeper refuses (`HANDS_FULL`) and the weapon stays where it is: equipped weapons are never changed silently.
- **Roles.** A player may direct only the characters the host lists for that player; an autonomous NPC may direct only itself.
- **Grounded.** Each proposal carries the words it comes from, and a run refuses any proposal whose words the player did not say.
- **Fail closed.** The first refusal stops a run; nothing after it is attempted; what already happened is reported as it was.
- **Receipts.** Every call returns `accepted`, a stable `code`, `message`, the actor and source, whether the round action was consumed, the mode, the clock reading and an explicit `refresh` flag (true exactly when the authoritative light state changed, i.e. when Geometry and the GeoGraph must be redrawn).

## 4. Geometry: what is lit and who sees what

- The lit area is the **union** of every active source's disc, evaluated at each combatant's reference point (the point the engine already uses for distance). A source follows its bearer, or stays where it was put down. First increment is **planar open space**: walls, doors and furniture do not block light yet; creatures and corpses never block light.
- **Line of sight stays a separate fact** (`has_line_of_sight`) from being lit (`in_torchlight`). A target must have clear line of sight **and** be lit (or be seen by infravision) to be seen. The existing line-of-sight rule is unchanged.
- **Daylight** is an ambient fact that lights every point. It is independent of torches and magic. The goblin-in-daylight to-hit modifiers stay in the modifier layer: this provider supplies only environment facts, and torch or magic light never produces `FULL_DAYLIGHT`.
- **Infravision** works only when the observer is **not** standing in normal, magical or day light, the target's heat is known to be warm, and the target is within the observer's range. Cold or unknown heat is never revealed. Infravision never allows reading. Vision is per creature: humans have none, dwarves and elves 60 ft, and so on.
- **Unknown fails closed.** An unknown position, line of sight, light state or vision profile means "not established", never "visible". Every answer carries a reason code: `VISIBLE_LIT`, `VISIBLE_DAYLIGHT`, `VISIBLE_INFRAVISION`, `NO_LINE_OF_SIGHT`, `LOS_UNKNOWN`, `POSITION_UNKNOWN`, `OBSERVER_UNABLE`, `DARK`, `NO_INFRAVISION`, `INFRAVISION_OUT_OF_RANGE`, `INFRAVISION_BLOCKED_BY_LIGHT`, `TARGET_COLD`, `TARGET_HEAT_UNKNOWN`, `LIGHT_STATE_UNKNOWN`.

## 5. Combat integration


- **Declaration.** Melee needs footprint contact **and** sight; a missile shot needs its existing shot facts **and** sight. `legal_intent_targets` therefore never offers an unseen opponent. An attack must also fit the hands left by carried lights (`Hand occupancy: …`), and a combatant who used its action on a light cannot also attack that round.
- **Execution checkpoint.** At the attack the engine asks again with the *current* light and positions. A target that is no longer visible is unavailable with the new reason `TARGET_NOT_VISIBLE` ("can no longer be seen"), and the **existing** DES-004.3.11 target reassessment decides what follows (see `docs/TARGET_REASSESSMENT_DES_004_3_11.md`). A missile whose target leaves the light before the shot is lost and no arrow is spent. Initiative and declaration order are unchanged.
- **Allied awareness (DES-004.3.13, PR #115).** DAVOS's `actor_observes` is *the* single-observer perception rule, and its docstring says lighting must be composed there. It now requires clear line of sight **and** the observer's own sight. The party still shares what any member observes (`side_observes`), so a foe seen only by a dwarf's infravision stays known to the party but is labelled `OWN_SIDE` for everyone else, and an ally standing in the dark is `UNOBSERVED`. His `_party_awareness` is unchanged and nothing is duplicated.
- **Autonomous combatants** that have no attack they may legally make in a lit encounter **hold** instead of failing the plan (`independent_plan`).
- **A foe's unseen attack** still resolves (damage is real and recorded in the private record). The party is told the damage it suffered and nothing about the attacker (section 12.2), and a hold by a combatant the party cannot see is not announced (section 12.5).
- **A light command that succeeded is a completed intention**, not an order for the round planner: the character that spent its action on it is settled by Python and nobody is asked about it (section 12.1).
- **A fallen combatant's lights go to the ground** where it fell, still burning, the moment it falls (section 12.3).
- **Natural-language light handling in a live battle.** In an encounter that models light, the conversation model's reply may carry `light_commands`, each with a quote of the player's own words (a battle without light keeps exactly the same schema and facts as before). At the declaration boundary Python validates every command (a known source, a character the speaker may direct, a receiver on the party's side, the words really said; an ungrounded quote goes through the ordinary repair attempts), runs them in order through the typed tools **before the round plan is asked for**, and the plan is then built on the new light state: a character that spent its round action on a light cannot also attack that round (the round is not accepted and the player is told why), and foes the party can no longer see drop out of the offered targets (a character with nobody in sight is offered only a hold). The first refusal stops the declaration with the Bookkeeper's reason ("Alho could not do that: … The round has not started and no initiative was rolled."); what already happened is kept and reported. A resent identical declaration is refused as stale (`STATE_VERSION_CONFLICT`) and never executed twice. If the plan then names an attack that is no longer legal, it is rejected with a hint that the light change used that character's action and that unseen foes cannot be attacked.
- **Refresh.** A receipt with `changed` makes the engine re-evaluate Geometry and the party's view before the next question, so the GeoGraph, the model's facts and the legal targets always follow the committed light and movement state.
- **Autonomous (NPC) light handling.** In a lit encounter an autonomous combatant's plan may carry `light_commands`. The model proposes, Python previews each entry against the Bookkeeper while the plan is checked (a refusal is repaired with the Bookkeeper's own reason) and carries the legal ones out when the round is accepted, after every declared attack has been validated and before the plan is frozen (section 12.4). The model is guided by the versioned `FRAG-NPC-LIGHT-CONTRACT@1.0.0` (CB-02); its wording awaits the owner's approval.
- **A combatant that cannot act cannot be handed a light** (`RECEIVER_CANNOT_ACT`, for players and autonomous combatants alike; the menu does not offer it).

## 6. What the model is told

The planning packet gains a `lighting` block (top level and per combatant). It is built from the same engine answers, never from its own rules.

- **Top level:** `ambient` (`DARKNESS` or `DAYLIGHT`), `clock_seconds`, `ledger_version`, `light_sources_known_to_your_side` (id, label, `PHYSICAL` or `MAGICAL`, `radius_ft`, `point_ft`, `bearer_id`, `grounded`, `own_side`) and three plain-language constraints (attack only what you see; radii are exact; infravision never works in light).
- **Per combatant:** `own_vision` (profile, `infravision_ft`, `standing_in_light`, `infravision_usable_now`), `hands` (available, taken by equipment, taken by carried lights, free), `carried_lights`, `light_action_used_this_round`, `legal_light_actions`, and `light_actions_orderable_in_round_plan` (currently `false`).
- **No omniscience:** opponents the side cannot see are not listed and cannot be targeted; their own lights appear only while their bearer is seen; burn time is told only for lights the side carries; a light lying where the side does not know of it is absent. A sighting is labelled `DIRECT` (with its `sight_basis`) only for the actor that makes it, otherwise `OWN_SIDE`.
- **In a lit battle the conversation model also gets a `lighting` block of facts** (and the lit reply schema): the mode, the ambient light, which characters it may direct, the party's characters and their names, the ids of the lights the party knows, per character the hands, carried lights, whether its light action is used this round and the light actions legal now, the lights burning that the party knows of (id, label, radius, bearer's name), and what already happened this round. It never contains a burn budget, a foe's id or a light the party has not seen. The prompt text itself is unchanged; the additions are facts and schema only.
- **Every planned combatant's row also carries** `light_intentions_completed_this_round` (what the host has already carried out for it, in plain facts). **An autonomous combatant's row** adds `handle_a_light_with: "light_commands"` (its `legal_light_actions` are still the Bookkeeper's own dry runs, each with `consumes_action`), the autonomous packet carries `npc_light_contract` (the versioned CB-02 fragment) and its plan schema gains the required `light_commands` list. A human round plan, and any plan in an encounter without light, has none of these (section 12.4).

## 7. GeoGraph

The existing Three.js viewer gets a built-in `illumination` layer; there is no second viewer. The scene contract `aidm.geoviewer.v1` gains an **additive** `illumination` block: `{"status": "UNAVAILABLE", "source": "DES-018.2.3"}` for an encounter that models no light (the viewer then shows nothing as lit or dark, as before), or `{"status": "AVAILABLE", "source", "ambient", "clock_seconds", "ledger_version", "sources": [...]}` with, per source, `source_id`, `label`, `emission`, `radius_ft`, `position`, `bearer_id`, `grounded`, `own_side` and `remaining_seconds` (only for lights the party carries). Relation lines gain two states: `NOT_SEEN` (the selected attacker cannot see that opponent; its own colour, dash and words) and `UNKNOWN_SIGHT` (fails closed), and a `sight_basis`.

- **Collective view for the player; individual eligibility for the attacker.** The scene shows what the party collectively sees. Whether a particular combatant may attack is decided per attacker by the engine, and the selected attacker's lines say so.
- **Hidden opponents are absent from the data**, not styled away: no combatant node, relation, label or light for an unseen foe appears anywhere in the payload (a test serialises the payload and searches for the id and the name). The scene's combatants come from the one filter the player's own view already uses.
- **Look** (drawing method and darkness level changed 25 Dec, section 13.2): unlit ground is dark (`#04070f` at 84 % opacity); physical light is warm amber (glow `#ffb347`, rim `#ffd27f`, flame `#ff8f1f`); magical light is pale blue-white (`#bfe0ff`, `#e8f4ff`) with a different mark. The glow *falls off* smoothly from the source, but the lit area is a hard disc whose rim is the exact rule radius, drawn from the server's centre and radius (a test checks every rim vertex against the radius at any camera angle). Daylight draws no darkness and no glow; a burning torch keeps its flame mark. Counters stand above the darkness, so they stay readable. The layer takes no pointer events and never touches the camera or selection.
- **Always the newest truth:** the layer repaints on every accepted scene, an older reply never repaints over a newer one, a scene without lighting clears it, and a different encounter starts from its own.

## 8. Lighting in every battle

`aidm/illumination/scenes.py` gives every battle that has positions a **reviewed starting light state**, built from that battle's own roster, equipment and reviewed environment facts, and proven admissible by the Bookkeeper before it is attached. It decides no rule: SQL owns the definitions, the Bookkeeper owns the sources once combat opens, Geometry decides who sees what. The party's lantern bearer is chosen by the same hands arithmetic the engine applies to every attack and light command (`equipment_hands`), not by roster order.

**Reviewed choices** (each `HOUSE_ASSUMPTION` until the owner or BON replaces it with a sourced value; one place to change them, `aidm/illumination/scenes.py`):

- The battle is underground: ambient darkness, unless its own reviewed environment facts say `FULL_DAYLIGHT` (then ambient daylight and nobody needs a light; the modifier layer keeps reading those facts unchanged, and a torch or lantern never produces daylight).
- The party carries **one lit lantern** with 7,200 s (12 turns) of oil left and its bearer has **one spare flask**: enough to try a refuel in words and see exactly one flask spent, with no free refill. The bearer is the first party member, in roster order, with a free hand beside the wielded weapon and any shield.
- A foe kind **without infravision** (the bandits) carries one lit torch in its first free hand, unknown to the party until it sees the bearer. Foes that see in the dark carry no light.
- Vision comes from the party's class-level reference (human, halfling, dwarf, elf) and the foe's source species. A class or species with no reviewed vision profile makes the whole battle fall back to its exact unlit behaviour, and the reason is recorded: nothing is guessed.
- Every combatant has two hands. A flail takes one hand for the hands rule (row in the rules table).

| Battle | Foes | Foe vision | Foe light | Party light |
| --- | --- | --- | --- | --- |
| `b1.stock.12` (S12) | gnolls | `NONHUMAN_MONSTER` (60 ft, heat unknown) | none | Alho's lantern |
| `b1.stock.15` (S15) | hobgoblins | `NONHUMAN_MONSTER` | none | Alho's lantern |
| `b1.stock.16` (S16) | goblins | `GOBLIN` (60 ft, warm) | none | Alho's lantern |
| `b1.stock.20` (S20) | bandits | `HUMAN` (none) | one lit torch, first foe with a free hand | Alho's lantern |
| `b1.stock.25` (S25) | goblins | `GOBLIN` | none | Alho's lantern |
| `reviewed-movement-v1` | goblins | `GOBLIN` | none | Alho's lantern |

The party is Alho (human, flail, **no shield: one free hand**), Evro (human, longsword and shield) and Sho-Rembo (halfling, handaxe and shield): the two shield bearers cannot hold a light (`HANDS_FULL`), which is a useful negative case in UAT. In Lab 5's S25-shaped layout (party at (4,0), (−2,14), (4,28); goblins at (29,0), (27,14), (29,28), (40,7), (44,20), (40,35)) the lantern on Alho lights Goblins 1 and 2 (25.0 ft and 26.9 ft away) and leaves Goblins 3 to 6 unseen, so they cannot be attacked until the light moves forward; the offline S25-shaped battle (`reviewed-movement-v1`) starts the same way. The real S25 positions come from the private review file at runtime.

**Fail closed.** A battle with no computed geometry (the synthetic canonical 3 v 3; the B1 battles always have positions since [DES-018.7.4](MANDATORY_MOVEMENT_DES_018_7_4.md)) has no positions, so distance-based light and sight cannot be modelled: it plays exactly as before. So does a battle whose foes or party have no reviewed vision profile, whose party has no free hand for a light, or whose scene the Bookkeeper refuses. Each case is reported by name on the console, never raised.

**How it is attached.** `attach_reviewed_lighting(reader, fixtures)` runs once at startup in the managed runtime (`aidm/local_runtime.py`) and the B1 launcher (`python -m aidm.b1_live check|serve`), after the battles are prepared. It uses the read-only reader, never requests or runs the migration, never raises, and returns the fixtures unchanged with one explanatory line when the reference is not active (section 1, step 4). Attaching never edits the roster, equipment or positions of a battle.

## 9. UAT lighting lab and offline demo

Five selectable fixtures (generic "Explorer N" and "Creature N" rosters for Labs 1 to 4, exact positions such as 30.0 ft and 30.0078 ft so a boundary can be checked by eye and by number; Lab 5 uses the S25 names). The mapping to BON's nine UAT items (numbered as in the Story's UAT Plan):

| Fixture | Use it for | UAT items |
| --- | --- | --- |
| **Lab 1** `lighting-lab-torch-rim-and-hands` | torch rim at 30.0 ft and just outside; hands (two-handed axe, sword and shield, free hands); drop, pick up, hand over, put out | 1, 5, 6, 8, 9 |
| **Lab 2** `lighting-lab-magic-and-daylight` | Light spell 15.0 ft against torch 30 ft; switch daylight on and off | 3, 4, 8, 9 |
| **Lab 3** `lighting-lab-time-fuel-and-sources` | burn time and fuel (a torch with 25 s left, a full lantern, an empty lantern and a flask), a burning torch on the ground, overlapping lights, a lit lantern carried across the floor by a round | 2, 4, 9 |
| **Lab 4** `lighting-lab-infravision` | infravision at 60.0 ft and 60.0078 ft; lighting a torch beside the dwarf switches its infravision off | 7, 6, 8, 9 |
| **Lab 5** `lighting-lab-s25-lantern-and-movement` | the S25 shape for **natural-language UAT**: Alho (flail, one free hand), Evro and Sho-Rembo (shields), six goblins 25 to 50 ft away, a lit lantern with 2 hours of oil and one spare flask, movement-capable (30 ft a round), game clock at 3:30:00. Goblins 1 and 2 are inside the lantern, 3 to 6 are not. What Python does with each command: in combat, "Alho drops the lantern" is free and the dropped lantern lights the same ground; "Alho puts out the lantern" uses his action and every goblin leaves the party's view; a second light action in the same round is refused (`ACTION_ALREADY_USED`); "Evro picks up the lantern" is refused (`NO_ACCESS` or `HANDS_FULL`); "Alho attacks Goblin 4" is refused while Goblin 4 stands in the dark. To watch the **oil** spent, choose Exploration in the panel before the first round: filling a burning lantern is refused (`SOURCE_LIT`); after it is put out, "Alho fills the lantern" is accepted, the **Oil flasks** column goes from 1 to 0 and the lantern shows 4:00:00 (24 turns); filling it again is refused (`ALREADY_FULL`); lighting it brings Goblins 1 and 2 back into view | 1, 2, 5, 6, 8, 9 |

The **referee panel** under the battlefield lists every light (state, holder or position, time left), hands and spare oil flasks per combatant (so a refuel is seen to cost exactly one), the **game mode** and its rules, and an observer-by-target table of sight: visible or not, the basis, the engine's reason code with a plain-words explanation (so `DARK` is told apart from `NO_LINE_OF_SIGHT`), and which lights reach the target. Its controls call the same entry points the game uses: Bookkeeper light commands (with refusals shown by code), the Bookkeeper's game mode (exploration, encounter or combat, before the first round), ambient Darkness or Daylight, and exploration turns (600 s, only in exploration mode, which includes after the fight). A **player-payload audit** serialises what the player would receive and reports CLEAN or names any leak. The panel shows facts a player must never see (hidden opponents, every sight line) and says so. The panel is kept for testing; it is opt-in by the host and never available in production.

**The panel drives any battle that models light**, not only the labs: with the host switch on, the same panel and routes work over the reviewed battles (S12 to S25 and the reference battle) once the SQL reference is active, and show their real state (no lab text). The five lab *fixtures* are test-only and are refused by authoritative-rules mode, so they appear only in the managed non-authoritative chat app (and in the offline demo).

Switches: the host sets `AIDM_LIGHTING_LAB=1` in the **process environment** (a `.env` file cannot turn it on; it is a configuration error in production mode). It adds the five fixtures to "Select Battle" in the managed whole-party chat app and mounts the panel and two routes, `GET /api/lighting-lab/state` and `POST /api/lighting-lab/command`, whenever some battle models light. The fixtures take their light values from the reviewed migration's seed block and say `TEST_ONLY`.

**Natural-language UAT needs a model.** Free-text light handling in combat ("Alho puts out the lantern") runs through the live conversation as described in section 5, so it needs the configured live model (the offline demo has none; there its scripted planner ignores the words). Use Lab 5 for it without any database change, or the real S25 once the reference is active.

**Offline demo (no model, no key, no database, loopback only):**

```bash
python scripts/illumination_demo.py            # then open http://127.0.0.1:8000/chat  (--port to change)
```

Press "Select Battle", choose a "Lab" fixture, "Start selected battle", and use the panel. Type any words and send them to play a round: the party wins initiative, every attack misses, and a scripted planner has each combatant attack the first opponent it is allowed to see, or advance toward one (Labs 3 and 5), or hold. Nobody dies, so a lab can be replayed.

**On the UAT server (PEQUOD):**

1. Deploy the exact candidate SHA (in the PR and the Airtable Test Results entry) from a clean checkout through the usual controller.
2. *Labs and natural language (no database change):* add `AIDM_LIGHTING_LAB=1` to the server process environment, never to `.env`, and start the normal chat app in its managed whole-party mode with the configured live model, not authoritative-rules mode. Lab 1 to 5 appear in "Select Battle". The panel's controls and the sight table are deterministic; rounds use whatever planner the server is configured with, so use the offline demo when identical rounds matter.
3. *Real S25:* start the B1 launcher (`python -m aidm.b1_live check --review ...`, then `serve`). Read the `LIGHTING ...` lines it prints. `LIGHTING NOT ACTIVE` is correct until the migration has been separately authorised and run (section 1). With `AIDM_LIGHTING_LAB=1` also set, the panel appears over the real battles.
4. Remove the flag afterwards. The migration is a separate, separately authorised step.

## 10. Performance

Measured on the development workspace (2 CPU cores, Linux, Python 3.12.3, software WebGL); real-GPU timing is unmeasured.

| Measure | Result |
| --- | --- |
| Visibility model rebuild (7 to 8 combatants, 1 to 4 lights, 400 ambient toggles per lab) | mean 0.011 to 0.020 ms, worst 0.056 ms |
| `lighting_state` (authority view) | median 0.22 to 0.34 ms, worst 3.2 ms |
| Party `player_view` | median about 0.03 to 0.05 ms |
| GeoGraph scene build | median 0.42 to 0.65 ms, worst 2 ms |
| All-pairs sight, line of sight always true (pure rule cost) | 8 combatants / 4 lights 0.32 ms; 20 / 8 2.73 ms; 40 / 12 12.5 ms; 80 / 24 64 ms (about 10 µs per pair) |
| Browser lighting layer draw (1440 x 900, software WebGL) | typically 0.9 to 5 ms; first draws up to 16 ms; published as `data-light-draws`, `data-light-ms`, `data-light-max-ms` on the viewer |

The model is cached by (ledger version, game time, graph version, ambient light), so a read costs a lookup and a rebuild costs microseconds at current encounter sizes.

## 11. Tests and evidence

```bash
python -m aidm.test_runner                       # canonical Python regression, 90 % line-coverage gate
python -m pytest aidm/illumination aidm/bookkeeper -q   # this story's 493 tests
node --test <the list in .github/workflows/windows-regression.yml>   # includes geoviewer_illumination and lighting_lab
AIDM_TEST_BROWSER=/usr/bin/google-chrome python -m pytest aidm/web/test/test_lighting_lab_browser.py aidm/web/test/test_geoviewer_browser.py   # real browser, optional, not in CI
python scripts/update_doc_indices.py --check
```

| Area | Tests |
| --- | --- |
| `aidm/bookkeeper/test` (178) | service 35, light commands in live play 27, light commands completed 10, typed tools 16, mode policy 14, continuity across combat 8, autonomous light plan and engine 48, autonomous light live conversation 20 |
| `aidm/illumination/test` (315) | reference 59, engine 52, geometry 48, ledger 46, lab 37, scenes 28, privacy 21, fallen carrier 9, demo 10, awareness 5 |
| `aidm/combat/test`, final corrections (15) | unseen attacker notice 13, unseen combatant's hold 2 |
| Touched shared suites | catalogue 49, config 20, GeoViewer scene 76, local runtime 24, target reassessment 48 |
| Node | 193 tests in the 9 CI files, all passing (illumination layer 29, lab panel 22) |
| Real browser (optional, not in CI) | 28 of 28 against a system Chrome: this story's 6 (lab scenes and the exact rim, magical light and daylight, the leak audit with a cheap layer, the tall panel never clipped in the multi-column layout with the mode control on screen, a refuel seen in the panel to spend the spare flask, a scripted round carrying the lit lantern across the floor) and the 22 existing GeoViewer tests |

**What the new tests pin down.** The Bookkeeper suites prove the mode policy (what each mode permits, costs and refuses, and that no mode moves the clock), atomic validated transitions (a refusal changes nothing, not even a version; an exact replay returns the original receipt), the leak fix, state continuity across combat start and end through the real combat engine, and that the engine only asks and never mutates the ledger. The live suites prove the natural-language path (grounded quotes, role limits, the first refusal stopping the declaration, the same character unable to light and attack, unseen foes dropping out of the offered targets, an exact resend doing nothing). The scene suites prove the bearer is chosen by free hands and not roster order, that an assumption never overrides an established value, that every offline battle starts through the real session service with its light, and the fail-closed matrix (no geometry, unknown species or race, already lit, refused by the Bookkeeper, a reference that cannot be read). The final-corrections suites prove, through the real session, engine and Bookkeeper: **completed intentions** (10): a light command that spends the action settles that character and nobody is asked about it, only the characters still undecided are asked, an open question about a settled character is dropped, a character the player also instructed is not settled, a free command settles nothing, the planner is told what the host carried out, a hand-over the rules will refuse still reaches the Bookkeeper and comes back with its reason, and a legal one settles the giver but not the receiver; **the unseen-damage line** (13): victim and damage only, one line per landed blow, none for a visible attacker, a miss or a blow that did no damage, one fall line when a blow drops someone, tied exchanges reported once at the commit, the same single line in the player's summary, the narrator's input and the log, and nothing that identifies the attacker on any player surface; **the fallen carrier** (9 here and 7 in the Bookkeeper's own suite): the source is put down once where it fell, burning on the same deadline with no carrier and no action spent, in ordinary rounds and (when the hit points commit, not before) in tied ones, the party's lantern bearer included, whoever can reach it can pick it up, it is not dropped a second time when the fight ends, it reaches no player surface as a carrier or a log line, and a combatant still on its feet keeps its light; **an unseen combatant's hold** (2): no public text, in either kind of round, and a visible hold is unchanged; and **autonomous NPC lighting** (68): the lit schema and the contract reach only lit autonomous plans, each of the six commands is carried out by Python through the typed tool at the Bookkeeper's price, a refusal is repaired with the Bookkeeper's own reason, a command that costs the action must sit beside a hold, one command per combatant and one handler per light are enforced, the last permitted attempt leaves an illegal command out and records it privately, a malformed list fails the plan, a refusal never blocks another combatant's command, a failed declaration leaves every light as it was, a fallen ally is neither offered nor given a light, an unseen combatant's light handling changes nothing the player can see, what a hostile decided and why never reaches the player's side, and an encounter without light sends no light field or contract and refuses one.

**Deliberate faults.** Each was applied alone and caught by the suite. First increment (14): rim exclusive, melee ignores sight, missile ignores sight, the player filter ignores sight, hands rule removed, infravision working in light, unknown line of sight treated as clear, infravision range exclusive, Light spell seeded at 30 ft, torch seeded at 4,200 s, an unseen foe's light shown, an opponent's burn budget disclosed, a ground light known without `known_to_sides`, and light removed from `actor_observes` (one survived at first, the missile execution checkpoint, and two tests closed it). Scene builder and hands (17): the bearer ignores free hands, the reviewed hands assumption not applied, daylight ignored, no foe torch, the foe torch known to the party, trial admission skipped, an unknown species guessed human, a scene attached without geometry, an existing scene replaced, the startup step's failure handling narrowed, the runtime not attaching, the launcher not attaching, the engine ignoring the assumed hands in attacks (this one survived at first and the flail, shield and lantern test closed it), the engine ignoring them in the ledger, the assumption overriding an established value, Lab 5 without the flail's hands, and Lab 5's oil changed. Autonomous NPC lighting (17, all caught): the plan check accepts everything, no last-attempt leniency, the plan check ignores action cost, the lit schema never offered, the contract never given, the contract given to an unlit encounter, lights parsed for every plan, the commit ignores action cost, the commit ignores the receiver's hands, a human's character lit by the autonomous route, the commit not in roster order, a refusal made public, a left-out command not recorded, a refusal aborting the other commands, a fallen ally able to receive a light, no commit at all, and the session not passing the planned lights on (one survived at first: a refusal aborting the others, until the refusal test put the refused combatant first in roster order). Items 1 to 3 and the hold (13 applied, 11 caught): the fallen carrier's release never called, a living carrier released, the release made public, the notice naming the attacker, a visible attacker earning the notice, a blow that did no damage reported, an unseen hold announced, no character settled by a light command, an instructed character settled, a free command settling, and the planner not told what the host did. Two survived and are equivalent mutants, not gaps: the end of the fight dropping a fallen carrier's light a second time (`end_combat(fallen=...)` is now redundant because the release already happened when the carrier fell) and the unseen-damage line also being sent for a blow on a foe (unreachable in a two-sided battle, where an unseen attacker is always a foe and its target a party member).

**Evidence for an exact head** (the canonical run, CI on the exact SHA, the Node and browser runs) is recorded in the pull request and in the Airtable Test Results entry for that SHA, because a number written here could not name the commit that contains it. Verified on the tree before the evidence commit (source `79fccbb0`): the canonical `python -m aidm.test_runner` passes on a clean tree (3,111 passed, 0 failed, 28 skipped which are the optional real-browser tests, 33 subtests passed; JUnit including subtests 3,144 passed, 0 errors) with line coverage 92.1 % (18,735 of 20,342) against the 90 % gate; the nine Node files pass 193 of 193; and the 28 real-browser tests pass against a system Chrome.

## 12. Final integration corrections (BON, 23 Dec 2026)

BON's second UAT of the integration increment (tested SHA `6ab0a98`) found the lighting mechanics sound and five things to correct. Each repair is targeted: the SQL reference, the ledger rules, the Bookkeeper's modes and the GeoGraph are unchanged, and the previous implementation was not repeated. BON recorded results per item (UAT10 partial, UAT11 blocked, UAT13 and UAT14 partial, UAT18 partial, the rest pass) without per-comment traces, so each root cause below is the developer's reading of the code, proved by a test that reproduces it.

### 12.1 A successful light command is a completed intention (brief item 1)

- **What was wrong.** After a drop, pick-up or relight the player was told the action was "not orderable" and asked "what would you like her to do instead?" about something already done; the question stayed pending into later messages; and a natural-language hand-over could be rejected by the combat-plan interpreter instead of reaching typed validation.
- **Root cause.** The human round planner (CB-01) is told never to invent a `HOLD` for an omitted character. A character whose only instruction was a light command has no order to give, so the planner asked, and its question then stayed attached to that character.
- **Repair.** A character that has spent its action on a light and was given no other instruction (the conversation model lists every attack, hold or move in `intent_updates`) is settled by Python with a host-built hold. The human round planner is asked only about characters still undecided, and not at all when nobody is. A question that was open about a settled character is dropped. A character the player also instructed is not settled, and an attack after a spent action is still refused. A free command (putting a light down) settles nothing. The planner packet carries `light_intentions_completed_this_round`, so a model sees what the host has already done.
- **Hand-overs.** The conversation model's lighting note now tells it to propose every light request, including one the rules will refuse (a hand-over to someone with full hands or out of reach), so the typed Bookkeeper refuses it with the exact reason instead of the planner bouncing it as an unsupported combat order. That note is **code-owned context text** (`CombatSessionService._lighting_facts`), not a versioned registry resource; the owner may want it moved into the registry.

### 12.2 Damage from an attacker the party cannot see (brief item 2)

BON's trace `20261223-001818-d7601cec2600`, round 3: all six goblins attacked correctly, goblin 2 hurt Evro for 2, and the public log said nothing about it. A landed melee or missile blow that did damage to a party member, from an attacker the party cannot see, now journals one `UNSEEN_DAMAGE_SUFFERED` event whose public text is `An unseen attacker hits <victim> for <n> damage`. It carries only the victim and the damage actually dealt: no attacker id, name, position, weapon, dice or number of attackers. Misses and blows that did no damage report nothing. A fall in an ordinary round is appended to the same line; a tied exchange reports each landed blow once before the commit and the fall once when the exchange commits. The private `MELEE_RESOLVED` / `MISSILE_RESOLVED` events are unchanged, and the player summary, the log and the narrator consume the same deterministic line. **Choice for the owner:** one line per landed blow (built); one line per victim per round is the alternative if fewer lines are preferred.

### 12.3 A fallen carrier's light goes to the ground (brief item 3)

During S20 a bandit fell and his torch correctly kept burning, but the Bookkeeper went on naming him as its carrier. When a combatant falls (0 hit points or a verified `DEAD` condition) every light it holds is now put down at its last position through the ledger's own `DROP`: the same source record (no duplicate), the same burn deadline (nothing added or lost), no action spent, one atomic version bump, idempotent. `Bookkeeper.release_fallen` is the typed entry and the engine calls it from every outcome check, so no commit path (ordinary or tied) can miss it; in a tied exchange it happens when the hit points commit, not before. The release is private (`LIGHT_DROPPED_BY_FALLEN`): the light is visible where it lies through the GeoGraph and the referee panel, never through a log line that could name an unseen carrier. Whoever can reach it can pick it up at the next declaration boundary. Ending the fight no longer drops the same source a second time. If the release itself fails the engine fails closed (`ILLUMINATION_RELEASE_FAILED`). A combatant that is only asleep or controlled is alive and keeps its grip: **`HOUSE_ASSUMPTION`, owner to confirm.**

### 12.4 Autonomous NPC lighting (brief item 4)

Intelligent combatants (those planned by the CB-02 model: movement-enabled battles and guided combatants) can now decide to light, put out, put down, pick up, hand over or refill a light. The model proposes; Python is the authority for legality and action cost.

- **The interface.** In an encounter that models light, an autonomous plan carries one more required list, `light_commands` (at most 16 entries): `{actor_id, command, source_id, to_actor_id, reason}`. `command` is one of the six typed commands, `to_actor_id` is the receiving ally for `TRANSFER` and null otherwise, and `reason` is one short tactical sentence (kept as the proposal's quote and in the private refusal record; never shown to the player). The three autonomous plan schemas have lit variants (`LIT_SCHEMA`, `LIT_INDEPENDENT_MOVEMENT_SCHEMA`, `LIT_COLLECTIVE_SCHEMA`, chosen by `lit_plan_variant`); the plain schemas are never edited. Each autonomous row's `legal_light_actions` (the Bookkeeper's own dry runs, each with `consumes_action`) is the menu, and `handle_a_light_with` says to use `light_commands`, never `orders`.
- **At plan time** (`validate_npc_lights`; changes nothing). Each entry must be for a combatant in that planned group; at most one command per combatant; no light handled twice; and then it is a dry run of the typed NPC tool, so reach, hands, fuel and the Bookkeeper's mode rules decide. A command that spends the combatant's action must sit beside a `HOLD` order in the same plan; a free `DROP` may accompany an attack. A failure is a repairable plan error (`LIGHT_ACTOR_NOT_AUTHORISED`, `LIGHT_COMMAND_LIMIT`, `LIGHT_SOURCE_CONFLICT`, `LIGHT_ACTION_REPLACES_ATTACK`, `LIGHT_COMMAND_REFUSED`) and the model is sent the Bookkeeper's own code and words. A malformed list (`INVALID_LIGHT_COMMANDS`, `INVALID_LIGHT_COMMAND`, `DUPLICATE_LIGHT_COMMAND`) fails like any malformed plan. **A light is an optional extra:** on the group's last permitted attempt an illegal command is left out and recorded privately, so the round never fails because of a light.
- **At round acceptance** (`accept_managed_round`, atomic). The commands are carried out after every declared attack has been validated and before the plan is frozen, in roster order, each through the typed NPC tool. That order is deliberate: carrying a light out at plan time would change the light under attacks that were already validated (a goblin putting out the torch the party sees by) and fail the declaration after the state had changed. An attack whose target a vanished light has taken out of sight is handled by the existing execution checkpoint and target reassessment (no new rule). A refusal changes nothing, is journalled privately (`NPC_LIGHT_COMMAND_REFUSED`: command, source, receiver, the Bookkeeper's code and words, the model's reason) and never blocks the other commands or the round; the combatant simply keeps its declared order. Two protections only the engine can make: a command that spends the action is refused when the same combatant declared an attack, and a hand-over is refused when it would leave the receiver's declared attack without a hand (`ACTION_REPLACES_ATTACK`, `RECEIVER_HANDS_COMMITTED`).
- **A combatant that cannot act cannot receive a light** (`RECEIVER_CANNOT_ACT`). This closes a gap for every caller: a fallen or helpless ally was previously a legal receiver.
- **Hidden combatants.** Whether the party sees the actor is judged before the light changes, so an unseen combatant's light handling has no public text and the player's whole response is identical to the case where that combatant did nothing, apart from opaque counters (log sequence numbers, state and ledger versions; a test pins this). An autonomous combatant's lighting facts are its own side's knowledge only (its own vision, hands and lights and the Bookkeeper's menu for it); nothing in them names an opponent its side cannot see.
- **The prompt change, coordinated with the owner.** `BIND-CB-02` is revision 1.18.0 and the resource set 1.37.0. The only new resource is `FRAG-NPC-LIGHT-CONTRACT@1.0.0`, a compatibility fragment delivered in the planning context (the pattern CB-01 and DM-01 already use). The CB-02 instruction bytes are unchanged (SHA-256 `e069e19f…f649`), an unlit encounter's wire is byte-for-byte what it was, and the human plan never changes. **Owner decision requested: approve or amend the fragment wording** (`aidm/resources/tasks/combat/fragments/npc_light_contract.md`); a wording change is a new fragment revision and manifest hash only. Rollback and the registry details are in `docs/PROMPT_REGISTRY.md`.
- **Limitation, by design.** A combatant with no source guidance and no changed mandate in a stationary battle is planned deterministically with no model call, so it never handles light; only the model-planned combatants do. Routing a lit battle's combatants that have a legal light action through the planner is a possible next step and an owner decision.

### 12.5 Regression questions (brief item 5)

- **Possible unseen HOLD disclosure: confirmed and fixed.** The engine wrote `<name> holds position` for every combatant that held, seen or not, so a foe in the dark was named in the public log, the player's transcript and the narrator's input. A hold by a combatant the party cannot see now has no public text, in an ordinary round and in a tied exchange; its private `ACTION_HELD` event (reason, command id) is unchanged and a visible foe's hold is public as before.
- **The isolated movement-repair rejection: analysed, not reproduced.** The only rejection of that kind in the code is `MOVEMENT_REPAIR_CHANGED_ACTION`. When a human plan's first attempt fails the path check (`MOVEMENT_PATH_REJECTED`), the model may repair the path but nothing else: the action, weapon, target, provenance, approach flag, target-only flag and the set of characters must match attempt one, otherwise the plan is rejected with that code (the guard exists so a repair can never quietly change what the player asked for). It therefore fires when the model's repaired reply changed a choice; telling whether a particular reply did needs the failing comment's model request and response (trace or correlation id), and BON's file carries the successful round 3 only. **Needed from BON:** that trace. A tolerant repair (keep the stored choice, take the new path) is a possible separate enhancement and is not part of this story.
- **Observations kept separate (not changed).** The player's response carries opaque counters (log sequence numbers, state version, ledger version) that move when something hidden happens; they name nothing. In a synthetic-fixture battle (not database-reviewed movement) the three-call proposal budget is shared by the human plan and every autonomous group, so a repair in one group leaves less for the next; reviewed movement gives each group its own. `Bookkeeper.end_combat(fallen=...)` is now defence in depth only, because a fallen carrier's light is released the moment it falls.

### 12.6 Decisions and approvals this increment needs

1. **Owner: approve or amend the CB-02 light contract wording** (`FRAG-NPC-LIGHT-CONTRACT@1.0.0`, section 12.4).
2. **Owner: asleep or controlled carriers keep their light** (`HOUSE_ASSUMPTION`, section 12.3); and the earlier flail one-hand assumption stands until a reviewed value replaces it.
3. **Owner: one damage line per landed blow, or one per victim per round** (section 12.2).
4. **Owner: the conversation model's lighting note is code-owned text** (section 12.1); move it into the registry if wanted.
5. **Owner: route lit-battle combatants that have a legal light action through the planner?** (section 12.4, limitation).
6. **BON: the failing comment's trace for the movement-repair rejection** (section 12.5), and the migration stdout and startup receipt for UAT17.

## Known limitations and dependencies

- **Real battles need the SQL reference.** Where the reviewed reference cannot be read (section 1), the five reviewed battles and the reference battle play without light and the console says `LIGHTING NOT ACTIVE`. Lab 5 is the S25-shaped UAT meanwhile. Battles with no computed geometry (the synthetic canonical 3 v 3) are never lit.
- **Migration applied by the owner's team, not by this story, and unchanged by it.** Cost and encumbrance of gear stay NULL (source pending).
- **Only model-planned combatants handle light.** The live NPC planning round carries the lit `light_commands` list and the versioned CB-02 contract (section 12.4), whose wording awaits the owner's approval. A combatant planned deterministically (no source guidance, no changed mandate, stationary battle) makes no model call and never handles light. Player natural language is wired.
- **House assumptions, not facts:** 60 ft infravision, which creatures have it, the monster default heat signature, 5 ft handling reach, 2 hands, **a flail takes one hand** (the flail rule gives none), the party's 7,200 s lantern with one spare flask, ambient darkness for underground battles, the bandits' torch, and every game-mode cost in section 2.2. Edition, page and spell class of the Mentzer excerpts are pending.
- **Planar first increment:** no wall, door or furniture occlusion of light, no shadow casting, no full dungeon mapping (out of scope, as is a full exploration engine: exploration time is passed by a trusted stand-in host that mints the same verified event the future orchestrator will).
- **Light handling in combat only at the declaration boundary.** Ordering a light action inside a round plan is not offered (`light_actions_orderable_in_round_plan` is `false`); the action is taken from the player's words before the plan. No tinderbox is modelled: lighting is assumed possible.
- **Magical sources** cannot be put out, carried or lit by a creature. The Light spell's casting, saving throw and blinding attack are out of scope; an already-active spell is supported.
- **No durable persistence** of light state (in memory, like the GameClock); durable adventure saves are out of scope.
- **An unseen foe's attacks are reported only as damage suffered** (`An unseen attacker hits <victim> for <n> damage`), never by who, where or how many (section 12.2); a miss is not reported.
- **Natural-attack creatures** have no established hands and cannot carry a light.
- **Starting arrangements are admitted as given.** The engine and Bookkeeper admit a starting loadout that is over-full (for example a sword, a shield and a lit torch), because earlier UAT relies on it; the reviewed scenes never create one (their bearer is chosen by the hands rule) and any *new* light action is checked against the hands rule.
- **Coordination with DAVOS (PR #115):** merged to `main` (4b09e06) during this work. `main` was merged into the story branch (merge commit 0db9971), with one textual conflict in `aidm/combat/party_plan.py` where both sides had added a new function (both kept); the lighting composition in `actor_observes` is a separate commit (0f8156b) so it can be reviewed alone. His branch was not touched.
- **Real-GPU rendering and Windows browser rendering** are unobserved by the developer; CI does not run the browser tests. BON's UAT is the first real-GPU observation.
- **Requirements records:** the Airtable requirement text is the authority and is unchanged; BON's UAT Plan field was not edited.

## 13. 25 December UAT recovery

ALEK's live UAT of `a46d6fa` (S25, PEQUOD, Android) left two P1 defects. Both are corrected here; live and phone confirmation is still to come. The SQL reference, the ledger rules, the game modes, every prompt and every schema are unchanged.

### 13.1 A finished character was asked for another instruction

**Cause.** The conversation model reports a light action twice: as the typed light command, and as an entry in `intent_updates` with no attack, weapon or target. Its prompt asks for every "nonordinary order", so this is correct behaviour. All four light orders in the 23 December trace have this shape. The 24 December correction treated the second report as a further instruction, so the character went to the round planner, which asked what she should do. The tests missed it because their scripted model never reported the action twice.

**Correction** (`aidm/combat/session.py`). The host decides who still owes an instruction.

- An entry that says nothing beyond the light command is the same instruction, not another one. Only the character's name and joining words may be left over. "... and holds position" is still a further instruction.
- A character whose action went on a light is never questioned. If the round planner asks about it anyway, the host settles it, says that nothing further was taken, and asks the next character with an action left. If nobody is left, the round goes ahead.
- A question to the right character that talks about the finished one is replaced by the host's own words.
- The open prompt names only human-controlled characters who still have an action. Allied NPCs are never asked.
- Putting a light down stays free: that character is still asked.

The exact sequence is a test: `aidm/illumination/test/test_s25_light_dialogue.py`.

### 13.2 Unlit ground stayed bright on an Android phone

**What was found.** The server's lighting was right. The floor was drawn in WebGL, and the darkness was a separate masked SVG sheet over it. At Android size in desktop Chrome that sheet appears, so the fault was **not reproduced**. The phone shows the WebGL floor and evidently not the sheet, so the phone's handling of the masked sheet is the likely cause, not a proven one. A second possible cause was found: page files were served without a caching rule, so a browser could keep using older viewer code after a new candidate was deployed.

**Correction.** Both are closed.

- Darkness and glow are now painted by the same WebGL pass as the floor (`scene.mjs`, `floorLight`), below the counters. The artwork, counters and visibility rules are unchanged.
- The lit edge is the circle in which the exact rule radius meets the floor. A light held above the floor reaches a slightly smaller circle there, and the drawn rim matches it.
- Unlit ground is darker than before: 84 % instead of 66 %.
- Where WebGL cannot run, or cannot compile the light, the SVG sheet is still used. `data-floor` on the lighting layer reads `webgl`, `overlay` or `none`.
- Page files are now sent with `Cache-Control: no-cache`, so the browser checks for a new version on each load.

`aidm/web/test/test_battlefield_lighting_browser.py` plays the integrated S25 battle by typing, at 412 x 915, and reads the painted canvas with the SVG overlay hidden. It covers extinguish, relight, drop, pick up and carry, in the top-down and isometric views, and checks the light edge one foot either side of 30 ft. It needs a browser, so CI skips it, and an emulated phone does not use a phone's graphics hardware.

### 13.3 The 41.64 s round (performance, no change made here)

The 29.3 s between the hostile CB-02 response and its validation is the **movement stage**. After the group plan returns, `ask_plan` calls `resolve_routes`, which runs a tool-using model conversation (CB-02S) for each moving creature, in waves. Only then is the plan's validation recorded. This build does not log those calls, so the trace shows "six model calls" and an unexplained gap.

- Geometry is not the cause. Offline, six movers at the tool limit on both attempts (99 round trips, models answering instantly) took 0.34 s.
- The same gap was 4.8 to 53.7 s in the eight movement rounds already reviewed under DES-035.8.1.
- This round's own split was not read: Windows denied access to its trace. PR #119 adds the missing recording, so the next capture on a build with it will show each call.

The later request that appeared to hang is not explained by this. Port 8006 had stopped listening, which fits the server ending with its SSH session.

### 13.4 Final UAT plan

Start S25 on the new candidate on the Android phone. Confirm the SHA on the page first.

| # | Do | Expect |
| --- | --- | --- |
| 1 | Look at the opening battlefield | Warm lit circle around Alho; dark ground outside it |
| 2 | "Alho drops the lantern." | Light stays on the ground where she stood; the DM asks Alho for her action |
| 3 | "Alho picks up the lantern." | The DM asks **only** Sho-Rembo. Alho and Evro are not asked |
| 4 | "Sho-Rembo holds position." | The round plays |
| 5 | "Alho extinguishes her lantern.", then look at both views | All ground dark at once; only the party visible |
| 6 | "Sho-Rembo holds position.", then "Alho lights her lantern." | The warm circle returns at once |
| 7 | Next round: "Alho attacks Goblin 1." and "Sho-Rembo holds position." | If Alho moves, the light moves with her |

If the ground is still bright at step 1 or 5, reload once and note the phone model and browser version. Record if seen, without forcing it: damage from an unseen attacker, and an NPC choosing to handle a light. Results already accepted need no repeat.

## 28 December 2026 — Owner-approved spellcasting reconciliation

Spellcasting consumer design: [DES-001.4.11](requirements/des-001-4-spell-phase.md) contains source-verified MU Light and approved R3 destination LOS/visibility. Distinguish existing Cleric Light 12-turn SQL profile from MU Light duration 6+level turns (level 1: 4200 seconds), both 15-ft radius. Eye save failure BLINDED (DMR default prohibits movement and attacks); success creates light behind target, no blindness. LLM proposes contextual source-supported placement/effects using authoritative facts; Geometry validates actual point, Bookkeeper owns linked effect/source lifetime. Generic ephemeral magical-light registration/removal belongs to DES-006.3; actual casting belongs to DES-001.4.2. Do not reuse Cleric duration, hardcode spell-specific branches, double-count clock/fuel, or introduce SQL changes in this design.

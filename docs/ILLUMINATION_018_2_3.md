# DES-018.2.3 — Illumination and visibility (torchlight, Light spell, daylight, infravision)

**Developer:** COSTA · **Functional UAT:** BON (not yet performed) · **Merge/close:** ALEK only, after BON's functional acceptance. Nothing in this story is merged.

**Status, stated precisely:** implemented and technically tested by the developer on a draft PR. Functional acceptance is **not** claimed. The SQL migration is **prepared and statically checked, never executed**: the development workspace has no SQL Server and no database was touched. Illumination is live today only for encounters that carry a reviewed lighting scene, which means the four UAT lighting labs and the tests. The live encounter builder does not supply one yet (see "Known limitations and dependencies"). Design authority is the Airtable Story AIDM-DES-018.2.3 and its design Story AIDM-DES-018.2.4 ("22 DEC 2026 controlling owner-approved design and build handoff"). Every value that handoff calls an assumption is a provisional house decision, not a Mentzer fact, and is stored as data labelled `HOUSE_ASSUMPTION`.

## What it is

Illumination as a game mechanic, end to end: **what a combatant can see decides what it can attack.** A torch (30 ft), a lantern (30 ft, 24 turns per flask), the Light spell (15 ft radius, which is the supplied 30 ft *diameter*), environmental daylight and infravision are modelled. Each combatant is evaluated on its own. An opponent it cannot see cannot be attacked, checked when the attack is declared and again when it executes. The model planner is told what the actor's side can see and nothing more, and the GeoGraph shows the party's collective view. Python decides; the model and the browser only consume what Python says.

## Who owns what

No rule and no piece of state has two owners. The renderer and the model never decide mechanical visibility.

| Concern | Owner | Where |
| --- | --- | --- |
| Static definitions: torch, lantern, oil, Light spell (radius, burn time, fuel link, provenance), vision profiles, hands and reach parameters | **SQL Server** | `Rules.EquipmentDefinition` (extended), `Rules.LightSourceDefinition`, `Rules.LightVisionProfile`, `Rules.LightingRuleParameter`; read by `aidm/illumination/reference.py` |
| Each light-source *instance*: holder or ground position, lit / unlit / exhausted, burn budget left, fuel, hands, action timing | **Bookkeeper** | `aidm/illumination/ledger.py` |
| Elapsed game time | **GameClock** (unchanged) | the ledger only receives `advance_to(elapsed seconds)`; there is no wall clock |
| Which points are lit, who sees whom, infravision, daylight | **Geometry** | `aidm/illumination/geometry.py` (pure rules). Positions and line of sight come from the existing spatial provider |
| Legal actions: no attack on a target the attacker cannot see | **Combat Engine** | `aidm/combat/engine.py` |
| Intentions, tactics, narration | **LLM** | receives an authoritative `lighting` packet; decides nothing mechanical |
| Authoritative state as the player sees it | **GeoGraph** | the existing Three.js viewer; draws what the server sends |

```
SQL reference ──read──▶ LightingReference ┐
Bookkeeper ledger (holder, burn budget) ──┤
GameClock.advance_to(seconds) ────────────┼─▶ IlluminationRuntime ─▶ VisibilityModel (cached, immutable)
Spatial provider (positions, line of sight)┘          key: ledger version, game time, graph version, ambient
                                                              │
                         ┌────────────────────────────────────┼───────────────────────────────────┐
                         ▼                                    ▼                                   ▼
        Combat Engine: declaration and          LLM planner packet:                 Party-safe scene block ─▶ GeoGraph layer
        execution checkpoints, hands            what this side sees and holds       (hidden opponents absent from the data)
```

`aidm/illumination/runtime.py` composes the first four boxes into one model, rebuilt whenever any of the four inputs change. Queries (`lighting_state`, `sight_of`, previews) never change the encounter.

## The rules, and where each number comes from

| Rule | Value | Basis |
| --- | --- | --- |
| Torch | 30 ft radius, 6 turns = 3,600 s | supplied Mentzer excerpt |
| Lantern | 30 ft radius, one flask of oil = 24 turns = 14,400 s | supplied Mentzer excerpt |
| Light spell | **15 ft radius** (30 ft diameter), 12 turns = 7,200 s, casting range 120 ft, may attach to an object | supplied Mentzer excerpt (edition, page and spell class pending) |
| Magical light is not daylight | daylight is its own ambient fact; torches and magic never produce it | owner decision |
| Boundary | a point is lit when its distance to a source is **at most** the radius (inclusive; 1e-9 ft tolerance for floating point only) | owner decision |
| Exploration turn / combat round | 600 s / 10 s (GameClock profile `mentzer-basic-1983-v1`) | existing GameClock |
| Hands | two one-handed items **or** one two-handed item; torch and lantern take one; worn armour is not a held item | house assumption |
| Reach for handling a light | 5 ft between reference points | house assumption |
| Infravision | 60 ft for dwarves, elves and non-human monsters (monster default heat is *unknown*); none for humans and halflings | house assumption |

The reference is versioned: a source-backed override replaces a house assumption as a new dated row, and no radius, duration or range is hard-coded in Python.

## 1. Database (prepared, not applied)

Files: `Database/tables/migrations/LightingReference_20261222_v1_0_0.sql` (the migration) and `Database/tables/queries/Inspect_Lighting_Preflight.sql` (read-only).

**What the migration does, in one transaction:**
- Extends the **existing** `Rules.EquipmentDefinition`, which owns equipment: adds nullable `CostCopperPieces` and `EncumbranceCoins` (cost and encumbrance are not in the supplied excerpts, so rows leave them NULL and the migration verifies they are NULL), adds categories `LIGHT_SOURCE` and `FUEL` by replacing the two CHECK constraints with the same rules plus the new categories, and seeds `TORCH`, `LANTERN`, `OIL_FLASK`.
- Creates `Rules.LightSourceDefinition` (radius, burn turns and seconds, equipment and fuel links, spell links, behaviour flags, provenance), `Rules.LightVisionProfile` (infravision range and heat signature) and `Rules.LightingRuleParameter` (reach, hands). Rows are dated and versioned; a filtered unique index allows one active row per code.
- Seeds 3 gear rows, 3 light rows (`TORCH`, `LANTERN`, `LIGHT_SPELL_CLERIC`), 6 vision rows (`HUMAN`, `HALFLING`, `DWARF`, `ELF`, `NONHUMAN_MONSTER`, `GOBLIN`) and 2 parameters (`INTERACTION_REACH_FEET` 5, `HANDS_AVAILABLE` 2). Numbers from the excerpts are `SOURCE`; behaviour choices are `OWNER_APPROVED_ASSUMPTION`; every vision and parameter row is `HOUSE_ASSUMPTION`. Provenance is data, so nothing downstream can mistake one for the other.

**Safety:** it refuses to run unless the database is `DnD` or `DnD_01823_Test` *and* equals the SQLCMD variable `ApprovedTarget` (error 58300); it takes an application lock (`AIDM-DES-018.2.3-lighting-v1`); it is idempotent (a second run verifies and reports `VERIFIED_NOOP`); it contains no `DROP TABLE`, `DELETE`, `TRUNCATE` or `UPDATE` (the only drops are the two CHECK constraints it re-creates); existing weapon, armour and shield rows are re-checked untouched; and it ends by comparing every seeded row with the approved candidate (errors 58307 to 58313) or rolling everything back. Its receipt row reports `CREATED` or `VERIFIED_NOOP` and the row counts.

**Not run anywhere.** Validation so far is static: the T-SQL dialect parser (sqlfluff 4.6.1) reports 0 unparsable segments for both files, a deliberately broken file is flagged (so the check works), and the seed block is parsed back into the typed reference by the tests, so the Python tests and the reviewed file cannot drift apart.

**Sequence for PEQUOD and the owner:** (1) run `Inspect_Lighting_Preflight.sql` read-only and send the full result set to COSTA and ALEK (it checks the live schema the migration extends, whether torch, lantern or oil identities already exist under any code, and the Cleric LIGHT row and the Dwarf and Elf infravision notes the lighting rows cite); (2) owner and ALEK review; (3) only then a separately authorised run on the approved target; (4) readback is the same four reviewed read-only SELECTs the engine would use (`aidm/catalogue.py`, allow-list now 27 reads) parsed by `read_lighting_reference`, which fails closed on a missing table, a pre-migration schema or any malformed row, so what is read back is exactly what play would consume. A receipt is not approval.

## 2. Bookkeeper: the light-source ledger

Each light is an instance with a unique id, a state (`LIT`, `UNLIT`, `EXHAUSTED`), a holder **or** a ground position, the burn budget still unburnt, and its fuel. Expiry follows the GameClock only. Several sources burn at once, each on its own budget.

| Command | Cost (first increment, owner-approved) |
| --- | --- |
| `DROP` (put down, burning or not) | free, only at the pre-initiative declaration boundary; the source keeps burning where it lies |
| `IGNITE`, `EXTINGUISH`, `PICK_UP`, `TRANSFER` (hand over), `REFUEL` | consumes the actor's single action for the round |
| any command outside the declaration boundary | refused: no out-of-turn free actions |

Rules the ledger enforces: an unlit source emits nothing; putting a source out pauses its budget and relighting resumes the remaining fuel; a spent torch cannot be relit; refilling a lantern consumes one flask and never duplicates fuel; hands are never freed silently (no unequipping to make room); a creature can act on a light it holds or one lying within 5 ft, and a light in another creature's hands is not accessible (no disarm rule is modelled); a hand-over goes to a member of the same side within reach. Refusals are results with a code, never exceptions: `ACTION_ALREADY_USED`, `ALREADY_FULL`, `ALREADY_LIT`, `CANNOT_RELIGHT`, `DUPLICATE_COMMAND`, `HANDS_FULL`, `HANDS_UNKNOWN`, `NOT_AT_DECLARATION_BOUNDARY`, `NOT_EXTINGUISHABLE`, `NOT_GROUNDED`, `NOT_HELD`, `NOT_IGNITABLE`, `NOT_LIT`, `NOT_PORTABLE`, `NOT_REFUELABLE`, `NO_ACCESS`, `NO_FUEL_STOCK`, `RECEIVER_INVALID`, `SOURCE_EXHAUSTED`, `SOURCE_LIT`, `STALE_TIME`, `UNKNOWN_ACTOR`, `UNKNOWN_POSITION`, `UNKNOWN_SOURCE`. A creature whose hands are not established (for example natural-attack monsters) cannot carry a light (`HANDS_UNKNOWN`). The ledger is in memory, like the GameClock; `snapshot()` and `restore()` exist, durable inventory persistence is a separate story.

## 3. Geometry: what is lit and who sees what

- The lit area is the **union** of every active source's disc, evaluated at each combatant's reference point (the point the engine already uses for distance). A source follows its bearer, or stays where it was put down. First increment is **planar open space**: walls, doors and furniture do not block light yet; creatures and corpses never block light.
- **Line of sight stays a separate fact** (`has_line_of_sight`) from being lit (`in_torchlight`). A target must have clear line of sight **and** be lit (or be seen by infravision) to be seen. The existing line-of-sight rule is unchanged.
- **Daylight** is an ambient fact that lights every point. It is independent of torches and magic. The goblin-in-daylight to-hit modifiers stay in the modifier layer: this provider supplies only environment facts, and torch or magic light never produces `FULL_DAYLIGHT`.
- **Infravision** works only when the observer is **not** standing in normal, magical or day light, the target's heat is known to be warm, and the target is within the observer's range. Cold or unknown heat is never revealed. Infravision never allows reading. Vision is per creature: humans have none, dwarves and elves 60 ft, and so on.
- **Unknown fails closed.** An unknown position, line of sight, light state or vision profile means "not established", never "visible". Every answer carries a reason code: `VISIBLE_LIT`, `VISIBLE_DAYLIGHT`, `VISIBLE_INFRAVISION`, `NO_LINE_OF_SIGHT`, `LOS_UNKNOWN`, `POSITION_UNKNOWN`, `OBSERVER_UNABLE`, `DARK`, `NO_INFRAVISION`, `INFRAVISION_OUT_OF_RANGE`, `INFRAVISION_BLOCKED_BY_LIGHT`, `TARGET_COLD`, `TARGET_HEAT_UNKNOWN`, `LIGHT_STATE_UNKNOWN`.

## 4. Combat integration

- **Declaration.** Melee needs footprint contact **and** sight; a missile shot needs its existing shot facts **and** sight. `legal_intent_targets` therefore never offers an unseen opponent. An attack must also fit the hands left by carried lights (`Hand occupancy: …`), and a combatant who used its action on a light cannot also attack that round.
- **Execution checkpoint.** At the attack the engine asks again with the *current* light and positions. A target that is no longer visible is unavailable with the new reason `TARGET_NOT_VISIBLE` ("can no longer be seen"), and the **existing** DES-004.3.11 target reassessment decides what follows (see `docs/TARGET_REASSESSMENT_DES_004_3_11.md`). A missile whose target leaves the light before the shot is lost and no arrow is spent. Initiative and declaration order are unchanged.
- **Allied awareness (DES-004.3.13, PR #115).** DAVOS's `actor_observes` is *the* single-observer perception rule, and its docstring says lighting must be composed there. It now requires clear line of sight **and** the observer's own sight. The party still shares what any member observes (`side_observes`), so a foe seen only by a dwarf's infravision stays known to the party but is labelled `OWN_SIDE` for everyone else, and an ally standing in the dark is `UNOBSERVED`. His `_party_awareness` is unchanged and nothing is duplicated.
- **Autonomous combatants** that have no attack they may legally make in a lit encounter **hold** instead of failing the plan (`independent_orders`).
- **A foe's unseen attack** still resolves (damage is real and recorded in the private record); it is not narrated to the player. Whether that is the right presentation is an open question for BON and the owner.

## 5. What the model is told

The planning packet gains a `lighting` block (top level and per combatant). It is built from the same engine answers, never from its own rules.

- **Top level:** `ambient` (`DARKNESS` or `DAYLIGHT`), `clock_seconds`, `ledger_version`, `light_sources_known_to_your_side` (id, label, `PHYSICAL` or `MAGICAL`, `radius_ft`, `point_ft`, `bearer_id`, `grounded`, `own_side`) and three plain-language constraints (attack only what you see; radii are exact; infravision never works in light).
- **Per combatant:** `own_vision` (profile, `infravision_ft`, `standing_in_light`, `infravision_usable_now`), `hands` (available, taken by equipment, taken by carried lights, free), `carried_lights`, `light_action_used_this_round`, `legal_light_actions`, and `light_actions_orderable_in_round_plan` (currently `false`).
- **No omniscience:** opponents the side cannot see are not listed and cannot be targeted; their own lights appear only while their bearer is seen; burn time is told only for lights the side carries; a light lying where the side does not know of it is absent. A sighting is labelled `DIRECT` (with its `sight_basis`) only for the actor that makes it, otherwise `OWN_SIDE`.

## 6. GeoGraph

The existing Three.js viewer gets a built-in `illumination` layer; there is no second viewer. The scene contract `aidm.geoviewer.v1` gains an **additive** `illumination` block: `{"status": "UNAVAILABLE", "source": "DES-018.2.3"}` for an encounter that models no light (the viewer then shows nothing as lit or dark, as before), or `{"status": "AVAILABLE", "source", "ambient", "clock_seconds", "ledger_version", "sources": [...]}` with, per source, `source_id`, `label`, `emission`, `radius_ft`, `position`, `bearer_id`, `grounded`, `own_side` and `remaining_seconds` (only for lights the party carries). Relation lines gain two states: `NOT_SEEN` (the selected attacker cannot see that opponent; its own colour, dash and words) and `UNKNOWN_SIGHT` (fails closed), and a `sight_basis`.

- **Collective view for the player; individual eligibility for the attacker.** The scene shows what the party collectively sees. Whether a particular combatant may attack is decided per attacker by the engine, and the selected attacker's lines say so.
- **Hidden opponents are absent from the data**, not styled away: no combatant node, relation, label or light for an unseen foe appears anywhere in the payload (a test serialises the payload and searches for the id and the name). The scene's combatants come from the one filter the player's own view already uses.
- **Look:** unlit ground is dark (`#04070f` at 66 % opacity); physical light is warm amber (glow `#ffb347`, rim `#ffd27f`, flame `#ff8f1f`); magical light is pale blue-white (`#bfe0ff`, `#e8f4ff`) with a different mark. The glow *falls off* visually (four stacked rings), but the lit area is a hard disc whose rim is the exact rule radius, drawn from the server's centre and radius (a test checks every rim vertex against the radius at any camera angle). Daylight draws no darkness and no glow; a burning torch keeps its flame mark. Every counter keeps a soft halo so it stays readable in the dark; the halo is not a light. The layer takes no pointer events and never touches the camera or selection.
- **Always the newest truth:** the layer repaints on every accepted scene, an older reply never repaints over a newer one, a scene without lighting clears it, and a different encounter starts from its own.

## 7. UAT lighting lab and offline demo

Four selectable fixtures (generic "Explorer N" and "Creature N" rosters, exact positions such as 30.0 ft and 30.0078 ft so a boundary can be checked by eye and by number). The mapping to BON's nine UAT items (numbered as in the Story's UAT Plan):

| Fixture | Use it for | UAT items |
| --- | --- | --- |
| **Lab 1** `lighting-lab-torch-rim-and-hands` | torch rim at 30.0 ft and just outside; hands (two-handed axe, sword and shield, free hands); drop, pick up, hand over, put out | 1, 5, 6, 8, 9 |
| **Lab 2** `lighting-lab-magic-and-daylight` | Light spell 15.0 ft against torch 30 ft; switch daylight on and off | 3, 4, 8, 9 |
| **Lab 3** `lighting-lab-time-fuel-and-sources` | burn time and fuel (a torch with 25 s left, a full lantern, an empty lantern and a flask), a burning torch on the ground, overlapping lights, a lit lantern carried across the floor by a round | 2, 4, 9 |
| **Lab 4** `lighting-lab-infravision` | infravision at 60.0 ft and 60.0078 ft; lighting a torch beside the dwarf switches its infravision off | 7, 6, 8, 9 |

The **referee panel** under the battlefield lists every light (state, holder or position, time left), hands per combatant, and an observer-by-target table of sight: visible or not, the basis, the engine's reason code with a plain-words explanation (so `DARK` is told apart from `NO_LINE_OF_SIGHT`), and which lights reach the target. Its controls call the same entry points the game uses: Bookkeeper light commands (with refusals shown by code), ambient Darkness or Daylight, and one exploration turn (600 s, only before the first round, as the clock requires). A **player-payload audit** serialises what the player would receive and reports CLEAN or names any leak. The panel shows facts a player must never see (hidden opponents, every sight line) and says so.

Switches: the host sets `AIDM_LIGHTING_LAB=1` in the **process environment** (a `.env` file cannot turn it on; it is a configuration error in production mode). It adds the four fixtures to "Select Battle" in the managed whole-party chat app and mounts the panel and two routes, `GET /api/lighting-lab/state` and `POST /api/lighting-lab/command`. In authoritative-rules mode the labs never appear. The fixtures take their light values from the reviewed migration's seed block and say `TEST_ONLY`.

Free-text in-combat light actions ("Explorer 1 puts out the torch") are **deferred** until the prompt-registry release; the panel's command form is the reviewed capability for them and says so.

**Offline demo (no model, no key, no database, loopback only):**

```bash
python scripts/illumination_demo.py            # then open http://127.0.0.1:8000/chat  (--port to change)
```

Press "Select Battle", choose a "Lab" fixture, "Start selected battle", and use the panel. Type any words and send them to play a round: the party wins initiative, every attack misses, and a scripted planner has each combatant attack the first opponent it is allowed to see, or advance toward one (Lab 3), or hold. Nobody dies, so a lab can be replayed.

**On the UAT server (PEQUOD):** (1) deploy the exact candidate SHA (in the PR and the Airtable Test Results entry) from a clean checkout through the usual controller; (2) add `AIDM_LIGHTING_LAB=1` to the server process environment, never to `.env`, and start the normal chat app in its managed whole-party mode (the configured live Combat specialist), not authoritative-rules mode; (3) the four labs appear in "Select Battle"; the panel's controls and the sight table are deterministic, while rounds use whatever planner the server is configured with, so use the offline demo when identical rounds matter; (4) **no database change is needed for the labs**; (5) remove the flag afterwards. The migration is a separate, separately authorised step (section 1).

## 8. Performance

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

## 9. Tests and evidence

```bash
python -m aidm.test_runner                       # canonical Python regression, 90 % line-coverage gate
python -m pytest aidm/illumination -q            # this story's 272 tests
node --test <the list in .github/workflows/windows-regression.yml>   # includes geoviewer_illumination and lighting_lab
AIDM_TEST_BROWSER=/usr/bin/google-chrome python -m pytest aidm/web/test/test_lighting_lab_browser.py   # real browser, optional
python scripts/update_doc_indices.py --check
```

| Area | Tests |
| --- | --- |
| `aidm/illumination/test` | reference 59, engine 52, ledger 49, geometry 48, lab 29, privacy 21, demo 9, awareness 5 |
| Touched shared suites | catalogue 49, config 20, GeoViewer scene 76 |
| Node | 190 tests in the 9 CI files, all passing (illumination layer 29, lab 19) |
| Real browser (optional) | this story 4 (lab scenes, exact rim, drop and extinguish, daylight, leak audit, a carried lantern moving with its bearer and the camera unchanged); the 22 existing GeoViewer browser tests also pass against a system Chrome |

Fourteen deliberate faults were each applied alone and caught by the suite: rim exclusive, melee ignores sight, missile ignores sight, the player filter ignores sight, hands rule removed, infravision working in light, unknown line of sight treated as clear, infravision range exclusive, Light spell seeded at 30 ft, torch seeded at 4,200 s, an unseen foe's light shown, an opponent's burn budget disclosed, a ground light known without `known_to_sides`, and light removed from `actor_observes`. One survived at first (the missile execution checkpoint) and two tests were added to close it.

## Known limitations and dependencies

- **Not wired to live play.** Only fixtures that carry a `LightingSetup` model light. The four labs and the tests do; the live encounter builder, and the database-backed `read_lighting_reference`, are not connected to a running encounter yet. Wiring them needs the migration applied and an owner decision on where the starting lights and ambient light of a real encounter come from.
- **Migration not executed**; static validation only. Cost and encumbrance of gear stay NULL (source pending).
- **House assumptions, not facts:** 60 ft infravision, which creatures have it, the monster default heat signature, 5 ft handling reach, 2 hands. Edition, page and spell class of the Mentzer excerpts are pending.
- **Planar first increment:** no wall, door or furniture occlusion of light, no shadow casting, no full dungeon mapping.
- **Light handling only at the declaration boundary**; free-text in-combat light actions and ordering light actions in a round plan are deferred (the panel form is the reviewed capability). No tinderbox is modelled: lighting is assumed possible.
- **Magical sources** cannot be put out, carried or lit by a creature. The Light spell's casting, saving throw and blinding attack are out of scope; an already-active spell is supported.
- **No durable persistence** of light state (in memory, like the GameClock).
- **An unseen foe's attacks are not narrated** (damage is real). Open question for BON and the owner.
- **Natural-attack creatures** have no established hands and cannot carry a light.
- **Coordination with DAVOS (PR #115):** merged to `main` (4b09e06) during this work. `main` was merged into the story branch (merge commit 0db9971), with one textual conflict in `aidm/combat/party_plan.py` where both sides had added a new function (both kept); the lighting composition in `actor_observes` is a separate commit (0f8156b) so it can be reviewed alone. His branch was not touched.
- **Real-GPU rendering and Windows browser rendering** are unobserved by the developer; CI does not run the browser tests. BON's UAT is the first real-GPU observation.
- **Requirements records:** the Airtable requirement text is the authority and is unchanged; BON's UAT Plan field was not edited.

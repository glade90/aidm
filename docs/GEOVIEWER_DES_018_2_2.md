# DES-018.2.2 — GeoViewer v1 (interactive Three.js battlefield)

**Developer:** COSTA · **Functional UAT:** BON; results are in Airtable.

**Status, stated precisely:** merged (v0.3.6). Acceptance is recorded in Airtable. Rendering on a real GPU (Windows desktop, phone) has not been observed by the developer; automated evidence comes from headless Chromium with software WebGL.

## What it is

An interactive 3D picture of the combat the engine is already running, placed beside the DM conversation. It shows every visible combatant at the engine's own X, Y, Z, lets the player select one, and draws the engine's own distance, melee-reach, weapon-range and line-of-sight facts as coloured lines to that combatant's living visible enemies. It is **presentation only**: it adds no rule, no dice, no model call and no client-side adjudication, and nothing in it can change combat state.

Authority is unchanged. Python decides; the browser maps a server-supplied state code to a colour. The viewer never computes a distance, never infers range or line of sight, and never chooses a weapon (a test fails if distance arithmetic appears in the browser modules).

## Layout

| Width | Layout |
| --- | --- |
| 901 px and wider | Left: the existing DM conversation, player input, combat controls and journal (unchanged). Right column: the GeoViewer in the upper part, visible by default (an empty-state message before a battle), and an **empty reserved panel** below it for future character statistics. The private trace sidebar, when armed, remains the leftmost column. |
| 900 px and narrower | Stacked: GeoViewer first (collapsible), then the conversation. The reserved panel is not shown. Controls are touch-sized on coarse pointers. |

All 48 element IDs that existed before this work are still present; the combat log, journal, trace sidebar and diagnostics are untouched.

## Browser to server contract — `aidm.geoviewer.v1`

The combat view returned by `POST /api/turn` gains one optional field, `geoviewer`, built **under the engine lock** from one `state_version` and one `graph_snapshot_version`, and validated by `aidm/meta/geoviewer_view.py` (`extra="forbid"`; anything not on the allow-list is rejected before a player can see it). If the scene cannot be built or validated, the field is `status: "UNAVAILABLE"` with a reason, and combat is unaffected. The browser accepts only a newer `state_version` for the same encounter (or a new encounter), so a late reply cannot move the picture backwards.

Per combatant: `actor_id`, `name`, `role` (`PLAYER_CHARACTER`, `ALLIED_NPC`, `HOSTILE`), `status` (`ACTIVE`, `DOWN`), `position` (feet), `counter` key, and `details` for the **party only** (race, class, level, HP current/max, AC, equipped weapon and mode, conditions). Per ordered pair (attacker to living visible enemy): `distance_ft`, `los` (`CLEAR`, `BLOCKED`, `UNKNOWN`) and one relation `state`.

`distance_basis` says where the distances come from. `COMPUTED_GEOMETRY` means Euclidean separation of the drawn positions (the synthetic computed scene). `AUTHORED_RELATION` means authored pair facts of the legacy fixture, which need not equal the drawn separation; the viewer says so in its caption instead of implying a measured map. At most 120 combatants are projected; larger encounters return `UNAVAILABLE`.

### Privacy

- Hidden or withdrawn opponents are not in the scene at all (no node, no line, no name).
- Opponent `details` are always `null`: no HP, AC, equipment or conditions. There is no tooltip for an opponent.
- Lines from a selected opponent show distance only (`NOT_DISCLOSED`).
- Fallen combatants stay on the field labelled "(down)". No line is drawn to a fallen enemy, and a fallen combatant has no lines of its own.
- Every server string is rendered with `textContent`.

## Relation states and colours

Exactly one state applies to each ordered pair. Colour is never the only cue: each state also has a dash pattern and wording in the card and legend.

| State | Meaning | Line |
| --- | --- | --- |
| `MELEE_IN_REACH` | Melee weapon, target within legal melee reach, line of sight clear | **Orange** `#d9822b`, solid |
| `MISSILE_CLEAR` | Missile weapon, target in range, line of sight clear | **Green** `#3f9b4b`, solid |
| `MISSILE_BLOCKED`, `MELEE_BLOCKED` | In range or reach but line of sight blocked | **Red** `#c0392b`, dashed |
| `OUT_OF_RANGE` | Confirmed outside the equipped weapon's range | **Grey** `#6f6f6f`, dotted |
| `UNKNOWN_RANGE`, `UNKNOWN_LOS`, `UNKNOWN_WEAPON` | Not established; never shown as a confirmed colour | **Violet** `#7a5aa6`, dash-dot, label carries "?" and the reason |
| `NOT_DISCLOSED` | Opponent selected: equipment is private | Dark ink, thin solid, distance only |

Precedence (first match wins, in `aidm/combat/geoviewer.py::classify`): no established weapon mode is `UNKNOWN_WEAPON`; a melee-capable weapon with confirmed reach is `MELEE_IN_REACH`, `MELEE_BLOCKED` or `UNKNOWN_LOS`; a missile-capable weapon with an established range band is `OUT_OF_RANGE` beyond the longest band, else `MISSILE_CLEAR`, `MISSILE_BLOCKED` or `UNKNOWN_LOS`; otherwise confirmed out of reach is `OUT_OF_RANGE`; anything else is `UNKNOWN_RANGE`. Melee therefore wins for a weapon that can do both whenever the target is within confirmed reach. Range and line of sight only: Combat still decides whether an attack is actually legal (for example close-range minimums and ammunition are not shown).

## Interaction

- **Select:** click or tap a counter, or choose it in the combatant list. Selecting another replaces the selection; clicking empty space or pressing Esc clears it. Lines, distance labels and the compact legend appear only for the selected combatant.
- **Distance labels (DES-018.2.6):** the toolbar's Distances toggle starts pressed (labels on) on each page load. Turning it off hides only the floating distance tags and their backgrounds, leaving relationship lines, colours, dash patterns and combatant names unchanged. The display preference is retained for the mounted viewer through selection, combat updates, camera moves, zoom and panel collapse. The card and accessible summary still describe distances and states. All displayed numeric distances use one decimal place (e.g. 25.0 ft, 7.1 ft); unknown values remain unknown, and the received authoritative distance and state stay unrounded internally.
- **Hover (mouse):** party members and allied NPCs show a compact tooltip: name, race/class/level, HP, AC, equipped weapon, conditions. Touch has no hover, so the selection card is expanded by default on touch and carries the same facts.
- **Camera:** Orbit drag is the default (hand with circular rotation arrows). Double-click blank battlefield space or activate the **Orbit drag / Pan drag** toolbar toggle to change modes; pan uses an open hand, closing while pressed. A counter double-click does not change mode, and a single blank click clears selection. Primary drag follows the selected mode (also on touch); Shift/right/middle-drag or two-finger drag still pans. Wheel or pinch zooms. Top-down, isometric and reset buttons remain; keys: arrows orbit and tilt, Shift+arrows pan, `+`/`-` zoom, Home resets. The mode is a viewer preference kept across camera and combat updates; changing it does not move the camera. The camera is kept across accepted combat updates and refitted only for a new encounter.
- **Updating:** the viewer repaints from each accepted combat reply (after a turn, a reset, or a restart). A rejected command changes nothing.

## Visual direction

Subdued stone and parchment, restrained colour, readable name labels on parchment tags (never counter numbers), role shown by ring colour **and** shape (● player, ◆ allied NPC, ▲ hostile). The existing illustrated counters from `assets/images/counters` are used through a new read-only route, `GET /assets/counters/{name}.webp`; combatants without art (currently the orcs) get a role-coloured disc with their initial. No walls, terrain or miniatures are drawn.

## Architecture and extension points

| File | Responsibility |
| --- | --- |
| `aidm/combat/geoviewer.py` | Reads engine facts into the versioned scene; classifies states. No decisions of its own. |
| `aidm/meta/geoviewer_view.py` | Strict HTTP contract. |
| `aidm/web/static/geoviewer/model.mjs` | Pure: validates the scene, orders versions, maps state to style and wording. |
| `.../camera.mjs`, `labels.mjs` | Pure: orthographic orbit camera maths; label and distance-tag placement. |
| `.../scene.mjs` | The only Three.js code: table surface, counters, rings. Loaded lazily. |
| `.../viewer.mjs` | DOM, interaction, overlay (lines, names, hit areas), notices, fallbacks. |
| `aidm/web/static/geoviewer.css`, `index.html`, `chat.mjs` | Layout; one guarded `geoViewer.update(view)` call from the chat. |

The renderer is deliberately modular: `scene.mjs` can later replace the flat counters or table with 3D models without touching the contract, the model or the interaction code.

**Illumination (DES-018.2.3).** Since DES-018.2.3 the scene's `illumination` block is `{status: "UNAVAILABLE", source: "DES-018.2.3"}` for an encounter that models no light (the viewer then says "Illumination: unavailable (DES-018.2.3). Nothing is shown as lit or dark."), or an `AVAILABLE` block of server-supplied sources for one that does. The built-in `illumination` layer is registered through the same seam as before, `viewer.layers.register("illumination", {draw({scene, camera, viewport, project, svg, documentRef})})`; a layer that throws is dropped and cannot break the viewer. The contract, privacy rules, palette and tests are in `docs/ILLUMINATION_018_2_3.md`. Nothing in v1 depends on lighting.

**Three.js** r170 is vendored at `aidm/web/static/vendor/three/` (no CDN, because the Content-Security-Policy is `script-src 'self'`). The file hash, licence, upgrade steps and why r170 are recorded in `vendor/three/README.md`; a test compares the bytes against the recorded SHA-256, and `.gitattributes` stops line-ending conversion from altering the file. `app.py` pins the `.js` and `.mjs` types to `text/javascript`, so module loading never depends on the host's MIME registry (the Windows CI runner reported `application/javascript`; some desktops map `.js` to `text/plain`, which browsers refuse for module scripts). The module is imported dynamically, so the chat works if it fails to load.

**Failure behaviour.** No WebGL, a lost graphics context or a failed module load shows a banner and flat stand-in counters; selection, lines, tooltips and the combatant list keep working. An unavailable or invalid scene shows a message; combat continues.

## How to run and test

```bash
python scripts/geoviewer_demo.py                   # computed scene, fixed dice, offline; open http://127.0.0.1:8000/chat
python scripts/geoviewer_demo.py --legacy          # the default fixture (placeholder positions, authored distances)
python -m aidm.test_runner                         # canonical Python regression and coverage gate
node --test aidm/web/test/geoviewer_camera.test.mjs aidm/web/test/geoviewer_model.test.mjs \
            aidm/web/test/geoviewer_labels.test.mjs aidm/web/test/geoviewer_viewer.test.mjs
python -m pytest aidm/web/test/test_geoviewer_browser.py   # optional real-browser tests
```

The real-browser tests need `python -m pip install playwright` and `python -m playwright install chromium`; without them they are skipped, and the Windows CI job does not run them. They drive the real app in headless Chromium and fail on any console error or Content-Security-Policy violation.

## Known limitations and open decisions

- **Placeholder positions.** The default live fixture places everyone in one column with authored pair distances (Alho to every orc reads "5.0 ft" though they are drawn 15 to 25 ft apart). The caption says so. The computed scene (demo launcher) is the meaningful geometry check.
- **Hostile selection** is distance-only, dark-ink lines (no weapon colours, no statistics). Confirmed by the owner on 21 Dec 2026.
- **Melee in reach with blocked line of sight** is drawn red like a blocked missile. BON to confirm.
- **No orc counter art** exists; the fallback disc is used.
- **Close-range minimums, ammunition and cover** are not shown; Combat owns them.
- **Lighting** (DES-018.2.3) was not a blocker for this story (owner decision, 21 Dec 2026: worked in Iteration 4.7) and is now built as a separate story, also merged: see `docs/ILLUMINATION_018_2_3.md`. Its acceptance is recorded in Airtable. The requirement record still lists lighting as a hard predecessor (AC12); BON and ALEK align the record.
- **Inspector prototype.** The brief refers to an existing rotatable 3D inspector (DAVOS prototype, PR 79). No such code is on `main` (PR 79 is the bounded computed geometry); the viewer was built new. The private trace sidebar's 2D position graph (DES-041.7) is unchanged.
- **Reuse, no parallel copies** (owner direction, 21 Dec 2026: no code ownership, no duplicate code, edit shared code in place and resolve conflicts at merge). Counter art comes from the existing `aidm/counter_assets.py` registry through one added reader, `counter_image`, which serves only manifest-verified entries. The roster and statistics come from `player_view()` and `player_query_actors()`, and the selected-weapon rule is now one method, `CombatEngine._selected_weapon_ref`, shared with them. Race, class and level come from `class_level_parts` (`aidm/combat/rules_reference.py`), the one parser of the class-level reference, which the rules snapshot (`pequod_rules._actor_class`) also uses, so the player sees what the rules resolve. The private trace graph and the viewer read the same spatial snapshot but share no rendering: the trace shows the operator everything, the viewer only what the player may see.
- **Scale.** Encounters of 120 combatants render responsively on software WebGL; real-GPU timing is unmeasured.
- **Browser rendering on Windows** is not exercised by CI (the Windows job runs the Python and Node suites only); BON's UAT on the target machine is the first real-GPU observation.

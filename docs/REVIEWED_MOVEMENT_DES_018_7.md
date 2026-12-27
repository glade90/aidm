# DES-018.7 — Protected reviewed movement battle

> **Superseded in part by [DES-018.7.4](MANDATORY_MOVEMENT_DES_018_7_4.md):** this review is no longer optional. The reference battle and movement reviews for all five B1 selectors are required, and a missing one blocks the start. The statements below about an unchanged stationary five describe PR84 as delivered.

PR84 adds an optional **sixth** battle to the existing protected runtime. The five existing reviewed B1 selectors and their v1.0 profiles remain unchanged. The additional selector is `reviewed-movement-v1`; its label explicitly identifies it as a reviewed DB-backed movement test. It is not a promotion of the original stationary B1 scenario.

## Prerequisites

Complete the accepted DES-018.7.1 isolated and live migration/readback using [the existing runbook](MOVEMENT_OCCUPANCY_DES_018_7_1.md). The normal protected reader must have the existing approved narrow SELECT permissions, including exact character/level and appearance reads. No write permissions are required.

Generate the complete proposed private review directly from the current file (from the candidate checkout on PEQUOD):

```bat
python -m aidm.movement_review_draft --review "<existing-private-review.json>" --output "<new-private-movement-review.json>" --source-id S25 --missile
```

The draft uses the exact manifest roster, a separate proposed bounded room, copies the existing party loadouts, proposes explicit 400/800/1200 mock coins and an optional shortbow loadout. It does not write the original, grant approval or assume that proposed HP/dates/loadout are source facts. BON verifies them against the migrated database and records actual receipt references before the new review is admitted.

Use a **copy** of the current private owner/BON B1 review JSON, retaining all existing fields and the five original reviews. Add one optional `movement_review` object, below. This is a private trusted host input, not a player API. BON/owner must review the new scene and loadout before providing actual review receipts. Do not use the illustrative placeholder strings as approvals.

- `source_id`: one existing READY source scenario whose exact approved monster rows have occupancy readback. Source roster, HP, mechanics guidance and monster equipment are reused, not recalculated or guessed.
- `scene_review_ref`, `party_review_ref`: actual explicit review receipts covering this distinct movement test. The scene is a complete open planar room without objects or unknown cover. Choose actual scene bounds and non-overlapping initial actor positions (x,y,z feet and major axis orientation). The old B1 authored melee edges are not imported. Coordinates are test inputs, not inferred dungeon map data.
- `scene`, `facts`: explicit reviewed environmental narrative and the same fact keys as the source scenario, with freshly reviewed Boolean values; do not declare changing spatial facts as static truth.
- `actors`: one entry per party member, with exact Character, CharacterLevel and B1 CharacterAppearance record dates, reviewed current HP, full selected equipment, explicit override list and guidance. Maximum HP, class, abilities, race, sex and occupied dimensions come from the source records, not the private JSON. Explicit labelled mock coins and review receipt supply RI003 until DES-017.5. The first equipment item is the normal wielded weapon.
- `positions`: one entry per exact party and monster instance ID. No guessed or omitted positions. Bounds must contain the entire footprint.
- `missile`: null for melee-only, or reviewed ordinary character shot/ammunition records. Missile loadout must be present in the reviewed actor's equipment, including compatible shield/hands. Ordinary character shots only; no claim that monster or contextual missile modifier interpretation is implemented. Existing melee modifier interpretation remains mandatory. Ammunition is encounter-local, not a persistent inventory write.

Illustrative fragment (not runnable or approved, complete the actor/position maps and replace placeholders with actual reviewed values):

```json
{
  "movement_review": {
    "source_id": "S25",
    "scene_review_ref": "<actual scene receipt>",
    "party_review_ref": "<actual party receipt>",
    "scene": "Separate open planar test room; ordinary attacks.",
    "facts": {},
    "lower": [-5, -5, -1],
    "upper": [45, 50, 10],
    "actors": {
      "alho": {
        "character_record_date": "2026-10-18",
        "level_record_date": "2026-10-18",
        "appearance_record_date": "2026-12-13",
        "hp_current": 8,
        "mock_encumbrance_cn": 400,
        "mock_encumbrance_ref": "<actual mock receipt>",
        "equipment": [
          {"item_ref": "flail", "label": "Flail"},
          {"item_ref": "plate", "label": "Plate mail"},
          {"item_ref": "shortbow", "label": "Shortbow"}
        ],
        "overrides": [],
        "guidance": "Explicitly reviewed ordinary character melee and missile test."
      }
    },
    "positions": {
      "alho": {"xyz": [0, 0, 0], "orientation_degrees": 0}
    },
    "missile": {
      "ordinary_character_shot_review_ref": "<actual ordinary shot receipt>",
      "ammunition": [
        {"actor_id": "alho", "weapon_ref": "shortbow", "count": 4}
      ]
    }
  }
}
```

The protected launcher accepts the same review path already passed to its existing `--review` argument. Do not edit the live review in place or bypass deployment review/hash controls. Test the candidate using the existing protected release/preflight procedure with the copied reviewed file. Movement absent, invalid or without persisted facts: preflight fails closed with a `SPATIAL_...` code that names the entry ([DES-018.7.4](MANDATORY_MOVEMENT_DES_018_7_4.md)). Complete private review + verified source facts: the five B1 battles and the reference, all with movement. No SQL connection crosses into Combat or reset.

## Independent UAT

BON should use the exact integrated candidate and actual readback receipt. Confirm:
- Existing five selectors and baseline stationary play unchanged.
- Additional READY selector opens the actual source-pinned party and source roster. First-round private MOVEMENT_AUTHORITY_PINNED receipt shows the exact 13 pins, graph version, occupancy sources, state version, RI003 mock coins and catalogue monster allowances. Private receipts do not enter the player log.
- Player and NPC moves commit via existing Combat specialist with current contact and LOS; repeat with tied opposing movement, withdrawal, retreat and reserved defence. No duplicate action or clock tick. Normal attack after movement uses updated graph. Ordinary reviewed character missile consumes one ammunition and uses post-move distance/LOS/current mobility, not stale cover.
- Reset and stale replay preserve isolation. No unverified profile, missing occupancy, wrong actor or arbitrary player ID can activate the fixture.
- Live model/actual browser play and protected DB operator receipts are separately evidenced; offline CI does not substitute for either.

Computed viewer enhancement remains DES-018.2.2. No persistent inventory/encumbrance calculation, movement plus spell execution, or generalized wall/pathfinding/cover capability is introduced by this integration.

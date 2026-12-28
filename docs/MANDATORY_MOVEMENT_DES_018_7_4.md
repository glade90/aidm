# DES-018.7.4 — Movement is mandatory in playable combat

Baseline: v0.3.6, `978544d13aaf14212817212cb9cd54a87a86e2e0`. No database change, no combat rule change, no prompt change.

## What changed

Until v0.3.6 the private review file decided the combat mode. If it had no `movement_reviews` entry, the five B1 selectors were served as stationary battles, labelled READY, with no warning. After the v0.3.5.13 deployment S25 ran that way.

There is now one mode. A battle is playable only with reviewed movement and geometry, so melee needs legal contact. The same rule is enforced in four places:

| Where | Rule |
|---|---|
| `aidm/movement_live.py` | `prepare_playable_fixtures` returns all six movement battles or raises. It never returns a stationary battle. |
| `aidm/local_runtime.py` | A missing or invalid spatial entry blocks the start and preflight. A live game without a review file is also blocked (`AUTHORITATIVE_REVIEW_REQUIRED`). |
| `aidm/combat/session.py` | The authoritative service refuses any battle without reviewed movement, whoever composed it. |
| `aidm/local_release.py` | `deploy`, `start`, `restart` and `rollback` check the file before the running build is touched, then check that the started build really offers all six. |

Unchanged: movement and combat mechanics, geometry validation, source, scene and party approvals, the refusal to change the configured review path, SHA/version/CI provenance, and the lighting step.

## What is still stationary, and why it is not playable

- **The B1 source stage.** `prepare_reviewed_battles` still checks roster, hit points, equipment and mechanics on a stationary definition. Its fixtures now report `TEST_ONLY` and are only the input of the movement builder.
- **The synthetic 3 v 3 and `prepare_test_battle` fixtures.** `TEST_ONLY`, used by regression tests, the offline smoke and the development chat app. An authoritative service cannot reach them, even when no battle is named.
- **The lighting lab** (`AIDM_LIGHTING_LAB=1`, refused in production) stays an explicit test server without a review file. It also lists the synthetic 3 v 3.

## Check and migrate an existing file

Both commands read the private file and never change it.

```bat
python -m aidm.movement_review_draft --check --review "%LOCALAPPDATA%\AIDM\approvals\<current file>.json"
python -m aidm.movement_review_draft --migrate --review "%LOCALAPPDATA%\AIDM\approvals\<current file>.json" --output "%LOCALAPPDATA%\AIDM\approvals\<new draft>.json"
```

| `--check` says | Meaning | Next step |
|---|---|---|
| `COMPLETE` | All spatial data and receipts are present | Confirm it with `python -m aidm.b1_live check` |
| `LEGACY_STATIONARY` | No movement data at all | `--migrate`, then review |
| `LEGACY_REFERENCE_ONLY` | Only the reference battle has movement | `--migrate`, then review |
| `INCOMPLETE` | Some entry is missing or invalid; each one is listed with its fix | `--migrate` adds missing battles; a wrong entry is corrected in a reviewed copy |

`--migrate` copies every existing entry unchanged and adds only what is missing, with **empty approval receipts**. The draft therefore stays blocked until BON or the owner has reviewed the scenes, positions and party data and recorded real receipts. It needs a v1.3 reference review if the file already has a reference; an older one must be reviewed first.

Install an approved file with the existing procedure: [DES-018.7.3, Activation and rollback](B1_ALL_MOVEMENT_DES_018_7_3.md#activation-and-rollback). The path stays the same; only the reviewed bytes change.

## Diagnostics

A blocked start prints `BLOCKED <code> <field>`, then one line per problem with its fix. The controller's receipt carries the same code in `reason` and the lines in `diagnostics`. Only known field names appear, never values from the private file.

| Code | Fix |
|---|---|
| `SPATIAL_REVIEWS_MISSING`, `SPATIAL_REFERENCE_MISSING`, `SPATIAL_SOURCE_MISSING` | Draft the missing reviews with `--migrate` |
| `SPATIAL_SOURCE_UNEXPECTED`, `SPATIAL_SOURCE_MISMATCH` | Keep only S12, S15, S16, S20, S25, each with its own `source_id` |
| `SPATIAL_REVIEW_INVALID` | Restore the entry from the approved file, or draft it again |
| `SPATIAL_PROFILE_UNSUPPORTED` | Approve `profile_revision` v1.3 |
| `SPATIAL_APPROVAL_MISSING`, `SPATIAL_APPROVAL_DUPLICATE` | Record the actual receipt; one scene receipt per battle |
| `SPATIAL_POSITION_MISSING`, `SPATIAL_POSITION_UNEXPECTED`, `SPATIAL_POSITION_INVALID`, `SPATIAL_BOUNDS_INVALID` | Correct the reviewed coordinates |
| `SPATIAL_REVIEW_REJECTED` | The entry disagrees with the approved database rows or the geometry rules; the `reason` line narrows it |
| `REVIEWED_FIXTURES_NOT_READY` | A B1 source review failed; run `aidm.b1_live check` for the blockers |
| `AUTHORITATIVE_REVIEW_REQUIRED` | Set `AIDM_REVIEW_FILE` or pass `--review` |
| `MOVEMENT_SELECTORS_NOT_READY` | The started candidate did not offer six movement battles; it was stopped |

## Release readiness

1. `movement_review_draft --check` reports `COMPLETE`.
2. `python -m aidm.b1_live check --review <file>` prints `SPATIAL READY 6/6` (and `PARTY OF FOUR READY 5/5` when the file holds Ralt's review). `SOURCE REVIEWS READY 5/5` alone is **not** a pass. The `--minimum-ready 2` demonstration option is gone, because a partial set is not playable.
3. After a deploy, the controller's `status` shows `"movement_battles": "6/6"`.

## Upgrade, restart and rollback

- **Check the file before upgrading.** With an incomplete file the deploy is blocked and the running build is left alone.
- **Using this controller with an older build applies the same check.** `restart` or `rollback` of v0.3.6 with a legacy file is refused, because v0.3.6 would then serve stationary battles.
- **A complete file needs no configuration rollback.** The schema is unchanged since v0.3.5.13. A migrated and approved file was run through the unmodified v0.3.6 code and gave the same six movement battles (offline database doubles). Builds before v0.3.5.13 do not know `movement_reviews` and refuse the file.
- `stop` and `status` never depend on the review file.

## Evidence and limits

`aidm/test/test_mandatory_movement.py` covers the 22 missing-or-invalid cases, all five selectors and the reference, distant melee without contact in each of the six, the service gate, the launcher, migration and the controller. These use database doubles. The actual PEQUOD review file, database and a live S25 game have not been checked by the developer; that is BON's and ESTER's part of the Story.

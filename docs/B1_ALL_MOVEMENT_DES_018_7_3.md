# DES-018.7.3 — five reviewed B1 movement encounters

Baseline: 0.3.5.12, 931196e4e9058e042e6c297a10eea7e52a7ce7c2.

## Runtime and protected review

The original five stationary B1 snapshots are still prepared and validated
by `prepare_reviewed_battles` exactly as before; the automated stationary
regression paths are unchanged. The protected local runtime and B1 launcher
then call `prepare_playable_fixtures`. Without a multi-review mapping, the
legacy behavior is unchanged (five stationary, plus the separately reviewed
reference when present). With a complete new mapping, the five original B1
selector IDs are bound to movement-enabled immutable snapshots; the sixth
`reviewed-movement-v1` remains the original reference. Labels distinguish
movement from stationary. There is no automatic upgrade or fallback if a
new review is invalid. No partial new selector set is admitted.

`movement_reviews` is a private trusted host object keyed by the exact five
source IDs. Each value follows the existing `movement_review` schema,
explicitly pins v1.3, and has the same source_id as its key. A separate
actual scene receipt is required for each new scene and an actual party
review receipt covering its facts, equipment and current HP. Original
stationary approvals and the original reference entry must be retained.
Use actual approval references, not invented placeholders. The existing
movement builder independently checks active Character, CharacterLevel,
CharacterAppearance and Monster rows, exact rule/profile pins, approved
occupancy, weapon legality, explicit reviewed mock encumbrance, current
HP, graph, bounds, nonoverlap, and the existing source-specific modifier
plan. No new DB schema, movement algorithm, tactics or combat rules.
No SQL query survives into a selected battle or reset.

## BON — proposal (not yet approved)

Run from a clean exact candidate checkout on PEQUOD using the existing
private review path (shown here as an illustrative filename):

```bat
python -m aidm.movement_review_draft --all-five --review "%LOCALAPPDATA%\AIDM\approvals\B1_Reviewed.json" --output "%LOCALAPPDATA%\AIDM\approvals\B1_Movement_All_DRAFT.json"
```

If the current protected path differs, use the actual configured path from
the managed release state. The draft helper requires the existing current
v1.3 reference review, copies it and the stationary reviews unchanged,
then proposes explicit per-source rooms. It copies the reference party
entries (including exact record dates, HP, loadout, standing orders,
approved mock encumbrance and any ordinary missile allowance) rather than
inventing new character values. Review those facts and the copied missile
scope for each new arena. It leaves new scene and party receipt fields
null. It will not overwrite the original or an existing draft.

The following proposed coordinates are feet in a separate object-free,
open planar test room; no claim about actual B1 dungeon layout. Party at
x=0, y=0/10/20 in the reference party order, orientation 0 degrees.
Opponents at x=25, y=0,10,... in exact source roster order, orientation
180 degrees. All z=0. Lower bounds (-5,-5,-1). Upper x=45, z=10:

| Source | Opponents | Upper y | Last opponent y |
|---|---:|---:|---:|
| S12 | 4 Gnolls | 35 | 30 |
| S15 | 5 Hobgoblins | 45 | 40 |
| S16 | 8 Goblins | 75 | 70 |
| S20 | 4 Bandits | 35 | 30 |
| S25 | 6 Goblins | 55 | 50 |

BON must independently verify scene/environment fact values against the
source-specific review and actual mock test conditions (including daylight
or other special effects), preserve monster roster/HP/equipment and group
morale, and review party current HP/standing orders/loadout/ammunition.
Do not alter the DB to make a proposal pass. The source repository never
contains the actual private file or genuine new approval receipts.

## Activation and rollback

1. BON saves the approved draft as a distinct private file, records exact
   SHA-256 and owner/BON approval receipts, and runs read-only protected
   admission with the exact candidate, ordinary existing integrated-auth
   reader (no model or server start):

   ```bat
   python -m aidm.b1_live check --driver "ODBC Driver 17 for SQL Server" --review "%LOCALAPPDATA%\AIDM\approvals\B1_Movement_All_Approved.json"
   ```

   Require exact source SHA and five READY B1 selectors with MOVEMENT plus
   reviewed-movement-v1 READY MOVEMENT. Retain receipt; do not call a
   successful stationary source assessment alone a movement pass.

2. ALEK integrates accepted candidate with COSTA DES-004.3.12 and authorises
   release of the exact combined SHA. Recheck on that SHA, not just PR head.
   Existing local release controller deliberately rejects changing the
   configured review path. Do not bypass that guard or manually alter
   current.json. Deploy the approved new software with unchanged existing
   single-review file first; check identity and readiness. This preserves
   the legacy behavior until the configuration migration is approved.

3. BON/owner separately authorise installation of the exact approved
   review bytes at the existing protected path. Stop only the managed
   AIDM process using existing idle/stop procedure. Verify protected
   directory ACLs, archive original file byte-for-byte to a separate
   private backup with SHA-256 and retain the approved file. Replace
   the protected review file atomically (same filesystem, preserve private
   ACLs); verify new hash and run the read-only check again. Restart the
   same approved new build via existing PEQUOD controller. Confirm
   /status exact SHA and all six selector labels/READY, then UAT. No
   in-place hand edits, no secret sharing, no DB writes. This is a
   separately authorised host configuration change, not a deployment
   workaround.

4. If readback/start fails, stop any candidate process, restore the exact
   backup review bytes to the existing path and verify the old hash
   before starting or rolling back. The old software does not understand
   the new mapping, so configuration rollback MUST precede software
   rollback. Do not activate an older release using expanded config.
   Record both file hashes, source SHA, receipts and rollback outcome.
   No automatic file edits or live activation are performed by this PR.

## UAT

One independent BON integrated UAT session on the exact released SHA:
all five B1 selectors plus reference available, separate reset and
clock, expected source roster and HP, source-backed dimensions and
movement grants, legal party and hostile movement, current melee
eligibility, normal side-phase sequence across party-first, opponent-first
and tied initiative, source-specific special/morale behavior, coherent
journal and clock. Include observed limitations or blocked cases (do not
count unrun as passed). Unrelated pathfinding/tactical/target-reassessment
defects remain DES-018.7.2, DES-004.3.11 and DES-004.3.12 as appropriate.
Controlled CI is not actual PEQUOD readback or live LLM play.

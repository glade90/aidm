---
title: "AIDM - Local Deployment and Recovery"
notebook: "Courses"
section: "Golden Braid"
created: "2026-11-18T22:10:51Z"
updated: "2026-11-18T22:10:51Z"
---

> **Migration note (20 December 2026):** Imported from OneNote without changing its original approval status. Use Airtable for live Story status and accepted GitHub code/tests for implemented behaviour.

# AIDM - Local Deployment and Recovery

**Design Story:** AIDM-DES-040 · **Document:** AIDM-OPS-001 · **Version:** 1.0 initial design baseline · **Date:** 18 November 2026 · **Design owner:** BON · **Status:** Project Owner approved the preferred PEQUOD local recovery direction ('go for it'), 18 November 2026. Design complete; implementation and detailed Bookkeeper/database choices remain independent and TBC.

## 1. Objective and operating environment

Run AIDM as a single local application on PEQUOD using the existing FastAPI/Uvicorn Meta Service and private browser/Tailscale access. Routine local release/start/smoke/rollback follows Engineering Standards §§8/18 and DES-030.3: one normal-user entry point, exact source identity, pinned dependencies, environment credentials, separate writable runtime state/logs, safe managed-process stop, bounded health and compatible rollback. Protected Reader staging is optional hardened deployment, not a local smoke prerequisite. No public hosting or duplicate lifecycle/state service.

**Key owner preference (18 Nov 2026):** Load an active expedition into Python memory; do not repeatedly fetch all game facts from SQL during every decision. Create a consistent local recovery snapshot **approximately every 60 seconds** (only when changed) and at consequential completed boundaries, such as the end of a resolved combat encounter. On restart, restore the newest valid consistent snapshot; use the last SQL-saved game when more recent/appropriate. Explicit **Save Game** and **End Expedition** persist to PEQUOD's SQL Server. This is the **preferred prototype design** , not a commitment to one file format, ORM or database engine, or a claim that local SQL is slow. Performance and crash-loss assumptions must be measured before production-like guarantees.

## 2. Component responsibilities and scope boundaries

**Component / Design** | **Owns** | **Does not own**  
---|---|---  
Meta Service — DES-013 | One-process startup, DI/service registration, GET /health, GET /status, request routing, ready/fail states and graceful stop; reusable config/logger/build identity | Game state, recovery snapshot semantics, SQL persistence, rules  
Bookkeeper — DES-017 | Single validated mutable expedition state interface, world versions, event IDs, snapshot content, consistency point, restoration, save/restore reconciliation and idempotence | Start/stop HTTP server, deployment platform; unvalidated model side effects  
Persistence/data — DES-037 | Schema/format versions, migrations, test data, backup validation, storage compatibility | Player-facing DM dialogue and game logic  
DES-040 | Operational lifecycle, scheduling/trigger expectations, recovery selection and safeguards, smoke testing, runbook and rollback boundaries | A second runtime/server, duplicate Bookkeeper code, new database/event-sourcing stack or cloud deployment  
Logging / versioning — DES-035 / DES-030 | Technical logs, safe exception context, unique build/release version and full source revision | Canonical game state or unsupported claims of restored progress  
  
## 3. Proposed local state and persistence flow

  1. **Start or resume:** Meta Service initialises approved configuration and dependencies. Bookkeeper finds the latest valid compatible recovery snapshot for the selected expedition and the last explicitly committed SQL save. It selects the most recent _logically consistent, compatible_ state by expedition ID and state revision (not just file modification time) and exposes its chosen source to the user. A mismatched, corrupted or unsupported snapshot is rejected, not silently deserialised.
  2. **During play:** Agents ask Bookkeeper for the current game state and submit validated commands. Bookkeeper's active in-memory state is the current working truth for this running expedition. Neither DM narrative nor an orchestrator cache can directly authorise changes. A controlled command completes before its resulting state can be snapshotted.
  3. **Periodic recovery:** If the expedition has changed, request a **consistent snapshot about every 60 seconds**. Snapshot only at a safe completed-action/transaction boundary; defer if a combat resolution, move or atomic state update is unfinished. After an encounter is completely resolved, create an additional checkpoint if the state has changed. Do not create pointless duplicate snapshots during idle time.
  4. **Explicit Save Game:** Bookkeeper writes the approved game-state/save representation transactionally to PEQUOD SQL Server (or the eventually selected persistent backend) and only reports success after it is durably committed. Record the saved revision and link/retire only superseded recovery files safely. A mere cache write must never be represented as a completed SQL Save Game.
  5. **End Expedition:** Use the same durable save process, including durable character/world consequences and a properly closed expedition marker. Do not discard the working state or cleanup recoverable checkpoints until the commit succeeds.
  6. **Clean shutdown:** Stop accepting new commands, finish/cancel in-flight work safely, make a final recovery checkpoint of any fully committed in-memory actions and flush owned logs/resources. A clean stop is not necessarily a player-requested SQL Save Game. If checkpoint fails, report it visibly; preserve previous valid recovery and SQL save.
  7. **Crash/restart:** Validate and restore the newest compatible, internally consistent snapshot when its revision is later than the SQL save; otherwise restore the SQL save. Clearly say the restored checkpoint time/revision and any possible lost progress. Never automatically execute previous attacks, rolls, SQL saves or inventory changes a second time. Safe fallback to the last valid checkpoint/SQL save is required.



## 4. Recovery snapshot requirements — contract, not file-format decision

**Bookkeeper will define the exact serialization and snapshot schema under DES-017.** Each snapshot must be self-describing enough for safe recovery: expedition/campaign/session ID, snapshot schema version, application/build identity or compatibility range, base ruleset and house-rule versions, logical world revision or last committed action/event sequence, UTC timestamp, current validated party/character/monster/room/position/clock/resources/knowledge state that Bookkeeper requires, and integrity verification. The precise fields/packaging remain TBC, subject to state and copyright/secret boundaries.

**Write safety:** take or serialize a coherent immutable state image and write it to a temporary file in the same storage area; flush/sync as appropriate, then atomically replace/promote it. Retain at least one previous known-good generation instead of overwriting the only recovery file. Prevent partial/corrupt files from becoming the latest valid checkpoint, and exclude private snapshot contents from Git and public logs. The implementation must ensure that the snapshot write does not hold up gameplay unnecessarily; snapshot frequency/size tuning remains empirical.

**Recovery choice:** Use stable expedition IDs, monotonic logical state/event revisions and last-SQL-save markers. Do not choose solely by filesystem timestamp, because clocks, stale snapshots and simultaneous files can be misleading. A file containing unsaved post-SQL progress can validly be newer than the SQL save; this must be clear to the user. After loading, Bookkeeper must prevent accidental reuse of an action/event ID or duplicated effects.

**Loss tolerance:** Prototype target is approximately **60 seconds of progress at risk** during active play, possibly longer if a resolution is intentionally held until a safe boundary, or if storage fails. This is an operational target, **not an unconditional one-minute durability guarantee**. For critical completed events and encounter endings, checkpoint promptly. In a crash after a completed action but before its next checkpoint, that action may need to be performed again by the player, never replayed or invented by AIDM on its own.

## 5. Health, readiness and service recovery

Reuse the approved DES-013 Meta Service lifecycle (BOOTSTRAPPING/INITIALIZING/READY/STOPPING/STOPPED/FAILED or equivalent). **/health** is a safe local liveness/readiness signal and **/status** reports real build identity and capabilities; both exclude secrets and hidden world facts. No false READY when a mandatory service is broken. Absence of optional Combat/DM adapters may be reported accurately as degraded/unsupported. A recoverable request failure must not crash the process; a corrupt or incompatible recovery snapshot must prevent false restoration or unauthorized state mutation.

Recovery must handle: missing snapshot (offer/load valid SQL save or start fresh), incomplete snapshot write (fall back), unsupported snapshot/rules schema (report incompatibility; no silent migration), unavailable SQL during an explicit save (do not claim save succeeded; preserve local recovery), missing configuration (failed startup), and failed rollback compatibility (preserve current data and refuse unsafe downgrade).

## 6. Backup, migration and rollback rules (detailed mechanism deferred)

**Backups:** When durable SQL save and private snapshots exist, retain a documented way to back up a consistent DB save plus required recovery snapshots and matching configuration/ruleset metadata. Verify restoration on a copy before relying on the backup. No cloud backup provider or automatic schedule is mandated now; DES-037 and DES-017 define actual procedure/storage and retention.

**Schema migration:** Preserve a version of DB schema and snapshot format. Never silently load an incompatible old/new snapshot; migration must be tested on a copy with rollback/backup before a destructive change. Migration tooling and frequency remain TBC under DES-037.

Application rollback: restore the previous verified known-good compatible internal patch or formal release through the DES-030.4 entry point; verify actual version/SHA and health after restoration. If snapshot, DB schema or rule/profile versions are incompatible, refuse automatic rollback and follow an approved backup/migration path. Preserve local and SQL state; never represent an unverified checkout as a released build.

## 7. Minimum test and acceptance plan

**Scenario** | **Expected evidence** | **Test owner/dependency**  
---|---|---  
Start, /health, /status, stop twice | One documented local command; truthful READY and version; clean/idempotent stop; no live LLM calls at idle | Existing DES-013.1 Technical Build, not DES-040 duplicate  
Active in-memory game change | Bookkeeper validates a command and updates working state without requiring a fresh SQL read per action | DES-017 Bookkeeper Design/Build (future)  
60-second dirty-state checkpoint | Controlled test clock triggers one coherent snapshot only after completed action; clean/idle runs avoid redundant writes | DES-017 recovery implementation, coordinated with DES-040  
Encounter-complete checkpoint | Encounter results, HP, inventory, position and events agree with snapshot; no intermediate invalid combat state | DES-017 and Combat DES-006/007  
Crash during snapshot write | Temp/partial file ignored; previous valid checkpoint survives and is restorable; no partial authoritative state | DES-017 / DES-037  
Crash after unsaved valid checkpoint | Resume from later checkpoint than SQL save by logical revision, report recoverable progress/loss and never repeat committed effects | DES-017 recovery and DES-040 smoke/UAT  
Explicit Save Game or End Expedition | Database transaction commits and acknowledges only once; SQL failure does not falsely report success or erase recovery file | DES-017 / DES-037  
Corrupt/incompatible snapshot, DB and backup recovery | Safe fallback and error; version compatibility; backup/restore tested against copies, not live data | DES-037 and dependent Bookkeeper Builds  
Local SQL versus memory/cache benchmark | Actual PEQUOD measurements: typical read/write operations, reusable pooled DB connection, snapshot size/time, impact on turn latency and durable recovery tradeoff | DES-017 / DES-037 evaluation; no architecture decision from unmeasured guesses  
  
## 8. Small-slice delivery and dependencies

**Now:** DES-040 documents the operational contract and user preference; Engineering Standards §18 summarises cross-project deployment expectations. **Already owned:** DES-013.1 builds local FastAPI startup/health; DES-030 handles build/release identity; DES-035 handles technical logs. **Deferred until Bookkeeper:** DES-017 must design snapshot contents, safe checkpoint trigger, durable SQL-save interface, reconciliation and replay/idempotence. DES-037 defines migrations/backups and test-data handling. Combat DES-006/007 owns coherent combat-state/events. Do not open an unimplementable parallel recovery-service Build Story before those contracts are designed. When ready, BON decomposes these into narrow Functional/Technical Developer Stories with source-colocated pytest and appropriate Functional BON UAT.

## 9. Explicit decisions versus remaining TBCs

**Accepted operating direction:** locally hosted on PEQUOD; a single browser-facing Meta Service; active expedition working state in Python memory; approximately one-minute recovery checkpoints plus safe completed-encounter boundaries; SQL Save Game and End Expedition as the intended durable-save actions. **Not yet fixed:** snapshot format, file layout/retention, transaction mechanism, SQL pooling performance, precise checkpoint scheduler, cancellation/recovery UI, DB schema and backup technology, migration mechanism, whether SQL should also be updated more frequently when measurements/risk justify it. The owner explicitly allows an evidence-driven adjustment if local SQL performance makes frequent durable writes preferable.

**Related documents/Stories:** AIDM - Architecture & Execution v0.3; AIDM — Meta Service / Runtime Harness Design (DES-013); Engineering Standards §§8, 12, 13, 18; AIDM-DES-017 Bookkeeper; AIDM-DES-037 database/test data; Combat DES-006/007; AIDM-DES-030 versioning; AIDM-DES-035 logging.

**Change history:** 2026-11-18 — BON — initial local deployment/recovery specification covering PEQUOD single-process operation, Python in-memory working state, consistent ~60-second and encounter-boundary snapshots, explicit SQL Save Game/End Expedition, startup/restart, failed writes, backups and rollback. 2026-11-18 — Project Owner — Approved this preferred initial recovery model ('go for it'); DES-040 design closed. Detailed snapshot/Bookkeeper persistence mechanism, file format, SQL performance, migrations and executable tests remain owned by DES-017, DES-037 and their future Builds. No running crash-recovery system is claimed.

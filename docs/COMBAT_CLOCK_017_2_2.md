# DES-017.2.2 — ordinary combat fixture clock

The existing GameClock is composed once per isolated browser test encounter, independently of optional condition rules. Clock initialization is explicit trusted test data, not a completion receipt, and initial version is zero. Snapshot carries the initial offset; old zero-start snapshots remain compatible. A supplied condition runtime owns its existing clock and is never replaced; its condition ledger starts at the original clock baseline and reconciles receipts. RESET continues to forbid discarding an injected condition/campaign ledger; ordinary test reset starts an independent fixture at its declared offset.

## DAVOS interface (.2.3)

PlayerCombatView.clock: null if unavailable, otherwise strict integer fields:
- elapsed_game_seconds
- encounter_initial_game_seconds
- completed_combat_rounds
- clock_version

All read from the same authoritative clock snapshot. Encounter elapsed is the difference of elapsed and initial, not derived from round count. HR-004 terminal time-only round is counted; normal settlement adds the remaining time to reach minimum 600 seconds for the encounter, not another full 600 seconds. Neither reads nor partial declarations advance time. No request-side setter.

Synthetic clock offsets (not B1 world chronology): canonical 4500, shortbow 7200, dagger 9000; B1 S12 4500, S15 7200, S16 9000, S20 10800, S25 12600. Additional synthetic catalogue fixtures declare an initial time (default test baseline 4500, overridable at trusted construction only). No SQL or calendar. Normal test runtime uses existing Mentzer clock profile. No new conditions or rule mechanics.

Technical regression covers clock initialization/restore, HTTP start/reset/replay, independent sessions, partial clarification, read-only inquiry and terminal settlement; existing DES-006.5 tests cover expiry, existing GameClock tests cover long and exceptional endings. Final functional acceptance with DAVOS visible clock and BON is separate, on exact shared candidate before PLAN-031.

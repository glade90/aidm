# DES-001.7.12.1 — B1 gated bootstrap increment, 29 November 2026

This increment is developer integration, not a source approval, PEQUOD deployment, or BON Functional UAT. All five original candidate rows remain draft and no B1 battle is enabled by the default launcher.

## Runtime contract

- `review_first_five(scenarios, catalogue, reviews=...)` uses only the existing first-five source manifest and read-only provider. It returns five individual UNSUPPORTED or READY results with explicit blocker codes. Missing rows, source pins, approvals, cases and mechanics are fail-closed.
- Explicit host-provided `B1Review` requires source ID, scenario revision, approved species record date, BON source receipt, owner scene/loadout receipt, mechanics receipt, authored encounter template, rule profile and capability checker. References must match the reviewed DB scene. No reviews are shipped.
- Candidate count, actor IDs, HP, AC, species, count choice, source reference, normalized case phases and revision must match. Maximum printed count is an explicitly approved **test** choice, not mandatory dungeon stocking. Exact source combat fields must match the pinned catalogue version; unresolved differences are blocked rather than overriding generic species data. Movement mismatch is blocked pending reviewed override support. Roles, weapons, surprise/hostility and fully visible stationary geometry must be explicitly resolved.
- Current first slice requires morale on, verified equipment/AC, no missile/magic, the existing HD1 attack band, and no unsupported special attacks. A caller-supplied capability callback cannot bypass the actual engine provider. Gnoll damage bonus and other HD bands remain blocked. Approved actor state and source snapshot are immutable once prepared.
- A reviewed, prepared fixture can replace **only its own** disabled B1 option in the existing selector. Runtime fixture status READY requires a trusted prepared fixture, never a client request or DB flag alone. Existing synthetic options remain TEST_ONLY. The normal launcher is unchanged. Source metadata/HP/approval references are not sent to the browser.
- Use `tuple(r.fixture for r in results if r.fixture is not None)` as `battle_fixtures` when creating the explicitly configured test app. No DB is queried during browser render, START, RESET or ACTION. No schema change or SQL write.

## Current blockers

| Entry | Unresolved capability |
| --- | --- |
| S12 Gnolls | HD2 attack band; source weapon +1; conditional guidance |
| S15 Hobgoblins | HD1+1 attack band; scene-dependent guidance |
| S16 Goblins | HD1-1 attack band; scene-dependent guidance |
| S20 Bandits | HD1 supported; real skill/role/scene, equipment, version approval and source compatibility unresolved |
| S25 Goblins | Same band/conditional rules as S16, distinct roster |

All five also need actual reviewed source versions, normalized ready cases, owner-approved test count/scene/party equipment, and supported rules. COSTA's merged morale implementation is incorporated; condition-driven death/withdrawal triggers must still be verified for the intended encounter flow. No new rule story is implemented here.

## Verification

`python -m pytest aidm/test/test_b1_bootstrap.py -q` verifies five draft blockers, unsupported bands, inconsistent source/review data, and a **mock** reviewed HD1 Bandit end-to-end round and reset. A mock approval exercises the gate only; it is not evidence that actual B1 bandits are ready. The live PEQUOD smoke, five actual gameplay outcomes, owner browser demonstration and independent BON UAT remain outstanding.

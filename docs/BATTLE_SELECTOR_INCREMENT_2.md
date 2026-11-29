# DES-001.7.1 — Trusted multi-fixture increment (29 Nov 2026)

Developer build, not independent Functional UAT. No authentic B1 fixture is enabled.

- Default canonical synthetic 3v3 stays unchanged.
- Trusted Meta/test bootstrap calls `aidm.battle_registry.prepare_test_battle` with the read-only scenario and catalogue providers, exact scenario code, separately authored scene, confirmed rule profile and verified capability reference/callback. The existing loader must approve the scenario/cases and source versions; the existing adapter checks identities, weapons, roles, specials and scene. The existing attack/weapon provider validates the implemented HD1 subset and selects explicit dice.
- Supply immutable prepared snapshots as `battle_fixtures=(..., )` to `create_chat_app` or `CombatSessionService`. Only explicit bootstrap entries appear in the existing test/admin selector; no new HTTP endpoint, browser SQL, runtime SQL, automatic approvals, or new rule bands. The browser lists safe IDs and labels, not private source data/monster HP.
- START is idempotent for the current fixture; switching requires RESET with the current encounter ID. RESET creates new HP, journal and dice cursor. Unknown, duplicate, unready and unsupported fixtures cannot start; B1 remains blocked pending .7.12.1.
- Target shortcuts use stable visible actor IDs/labels and unique numeric suffixes rather than Orc-only matching. A bare numeric suffix is not a changing list index. Ambiguous or unavailable explicit targets do not silently redirect.
- Test coverage: `python -m pytest aidm/test/test_battle_registry.py -q`, full `python -m aidm.test_runner`, Node browser suite. Mocked SQL data in CI is not deployed PEQUOD data or owner approval. The default launcher still exposes only the canonical fixture until the owner explicitly configures eligible additional fixtures.

Outstanding: live PEQUOD read-only bootstrap, authentic B1 fixture readiness, agreed upper-wandering versus stocked UAT scope, independent BON testing, ALEK acceptance. This increment does not complete the original full story.

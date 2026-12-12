# DES-004.3.2 — Active combat objective (P1 hotfix)

Owner directive 12 December 2026: stop further historical forensic work and fix the reproduced S15 autonomous HOLD problem.

## Evidence and scope

On main 29c3d288, all five reviewed S15 hobgoblins had legal melee short-sword attacks against all three party members. On the configured gpt-4.1-mini model, the original independent request produced five HOLD orders; adding only a combat_objective field produced five ATTACK_MELEE orders with short swords. This was one controlled pair, not proof of historical onset or a statistical guarantee. No private rule text or provider credentials reproduced here.

The active managed battle path now passes a host-established combat objective into CB-02 only. For melee-only options the wording is exactly the successful diagnostic; other action sets receive the same objective without the melee qualifier. The host has already entered an opposed combat session. This is a prototype default, not a permanent objective generator for all encounters. Future Encounter/DM-driven actor goals and DES-004.4 hold-position/defend/withdrawal semantics remain separate. HOLD remains a legal proposal; no forced attacks, changed mechanics, changed prompt/schema, or additional model calls.

## Acceptance

- Existing delayed-attack HTTP regression asserts the exact objective at the actual structured transport boundary, unchanged private source isolation, human request without objective, no additional calls and preserved deterministic initiative.
- Explicit independent HOLD still accepted with no dice or state mutation.
- Frozen DES-042.3 synthetic parity baseline remains unchanged; its direct ask_plan calls intentionally do not assert an active managed battle. Production-path intentional context addition is tested separately. Do not misrepresent historical parity as live validation of the changed request.
- Full CI, independent BON live S15 first-round acceptance and ALEK review required before merge/release. Retain null-target host selection and all preflight/repair limits. No extra paid calls made by preparing this candidate.

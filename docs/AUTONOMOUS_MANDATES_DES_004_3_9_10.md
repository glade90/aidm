# DES-004.3.9 and DES-004.3.10 — autonomous tactical mandates

Merged (v0.3.5.8). **Now:** playable battles require profile v1.3, which contains HR-010
([DES-018.7.4](MANDATORY_MOVEMENT_DES_018_7_4.md)); the activation steps near the end are history.

17 Dec 2026, iteration 4.6. Owner directed pickup. Development increment
on integrated 0.3.5.7. Do not conflate the two causes of the reported HOLDs.
Comment 3 step 85 recorded Evro with a feasible 6.18-foot approach but stationary
HOLD; Comment 1 succeeded with the same absence of immediate melee targets.
The new policy is not an action/geometry workaround and no actor name is special.

## Allied NPC standing orders (.9)

The existing trusted roster can carry optional bounded standing_orders and
commanding_pc_ref (exact character source identity). The commander must be
one allied human-controlled character in the same encounter. No monster or
unrelated character can receive this association. The protected movement
review may include both fields on its existing actor entry. The existing
canonical mock roster now stores Evro\'s standing order next to his other
mock character facts: "Aggressively engage in melee; advance to a suitable
opponent whenever necessary." Alho is the provisional commanding PC in the
mock only, subject to owner confirmation. Existing protected movement
reviews inherit these mocked values unless explicitly overridden; the
bootstrap rebinds the commander reference through the resolved roster.
No name-specific runtime branch or separate standing-order file.
An alternative magic-user/support order can say to remain behind the frontline
and provide only currently supported assistance; no spellcasting is enabled by
this change.

The current engine retains the mandate across rounds and exposes a trusted
set_standing_orders boundary at pre-initiative, verifying the commanding
character association and current eligibility. The source-keyed immutable
export is available to Bookkeeper for continuity. Only a trusted authenticated
character binding may call this boundary; do not trust a raw player/model ID.
No browser route, natural-language order-update route or cross-encounter
database persistence is implemented in this increment. That integration must
use the existing DM/Bookkeeper authority, not a second state store. No
unapproved live character schema write. RESET remains an explicit fixture reset.

CB02 receives the recorded or MISSING mandate, own class/abilities and current
legal actions, weapon, conditions, HP, movement and observations. It does
not receive enemy standing orders or other-side intentions. Missing orders
do not silently default every allied NPC to aggressive melee. Previous
round intentions are evidence, not orders.

Review Mentzer retainer guidance separately before introducing any printed
loyalty or retainer rule. Standing orders here are owner-directed, not a
claim of a printed Mentzer rule.

## Hostile aggressive chaotic creatures (.10)

The selected Rules profile owns the doctrine. HR-010 v1.0 is the candidate
ID after register census (actual DB collision/schema verification still
required). The new versioned CB02 mandate fragment consumes the selected
policy, source-backed own-creature alignment and general description from
the already reviewed catalogue read, plus existing combat guidance and
opposed active encounter facts. Chaotic alignment alone is insufficient;
the LLM must assess aggression from actual source/context. No new
player-visible or opposing-side hidden data, no automatic forced action.
Legitimate stationary HOLD, tactical source exceptions, surrender, morale,
retreat and disabling conditions remain valid. Current and prospective
target eligibility, movement path, initiative, rolls and attack resolution
remain the existing deterministic referee's responsibility.

Candidate migration Database/tables/migrations/HostileMonsterDoctrine_20261217_v1_0_0.sql
adds the exact decision and new immutable profile AIDM_BASIC_APPROVED v1.3
(14 pins, v1.2 plus HR-010 only). It does not alter v1.2 or runtime selection.
BON must verify actual schema, ID/scope availability, source alignment and
description for the reviewed roster, fresh backup and isolated restore,
idempotent application/readback and explicit live authorization per DES-037.
The existing movement readback accepts --profile-revision v1.3.
Only after exact approved readback and separate owner review set
movement_review.profile_revision to v1.3 in the protected review. At the
time of writing the release used v1.2 or earlier. No
SQL execution or profile activation is claimed.

## Acceptance

Offline source and authorization checks, focused and full regression,
actual provider transport context with test doubles. These do not prove
language understanding or the reported HOLD's correction. BON must replay
the actual failing S25 comments with the configured live model and HTML
trace, plus successful Comment 1, different identities, support mandate,
commander changes, absent orders, aggressive and nonaggressive chaotic
creatures, source-supported ambush, blocked paths, morale and conditions.
Record actual requests, proposals, movement/attack and dice receipts.
No acceptance until trusted update/continuity integration and persisted
profile are verified. No unrelated CB02 optimization or combat redesign.

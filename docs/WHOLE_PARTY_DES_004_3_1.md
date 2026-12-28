# DES-004.3.1 — whole-party round declarations

The existing configured Combat Braider and DM read-only semantic route are
reused. Default configured live browser path uses typed DECLARE at a party
boundary. Legacy injected/offline fixture adapters retain the old ACTION seam
for mechanical regression only. No second combat engine. START/RESET stop
before initiative. Human plans are validated as complete against legal
equipment/action/target options; the existing autonomous controller supplies
independent NPC/creature orders. Source-backed creature initiative guidance
from the pinned fixture melee bundles is interpreted privately by the Combat
model, not species lookup. Max three total specialist plan proposal attempts
shared across the human and guided-independent proposals per declaration.
DM read-only routing is the separate existing DES-015.5 call.

Accepted plans drive existing attack phases, dice, modifiers, conditions,
clock and scheduler. Current direct graph facts determine nearest legal
fallback; missing/invalid current target pauses without reroll or HOLD.
A separate private accepted-plan event retains order provenance and input.
Human inheritance is exact against five accepted rounds, revalidated;
material omissions require clarification, no first-round inference of HOLD.
Partial clarification drafts never mutate the engine; token changes prevent
stale draft updates. Weapon selection stays encounter-local; changed damage
die is a virtual fixture die derived from validated weapon sides. Reviewed
modifier fixtures at first rejected a weapon change; the reviewed battles now
allow it (DES-001.3.2, DES-004.3.14). No persistent inventory, shield switching,
real geometry, new magic or general checkpoint/resume is claimed.

Browser typed metadata: PARTY_DECLARATION, PARTY_CLARIFICATION,
ACTOR_CLARIFICATION; round-level actor ID is null. UI label associated with
the text input is driven by the response, not prose. Live selector exposes
the existing synthetic bow/dagger fixtures with their authored spatial
and ammunition facts; original canonical and B1 fixtures remain separate.
Actual configured provider smoke/acceptance remains separate from mocked
structured transport regressions. Use normal configured model/key environment,
start the browser, and issue an unrestricted whole-party declaration.

Initial Windows run exposed missing armour-class authorisation in the synthetic two-handed actor test; corrected only that fixture fact. Added coverage for switching damage dice, earlier-kill retargeting, missing graph pause, tie and actual configured web-factory transport composition (injected provider response doubles).

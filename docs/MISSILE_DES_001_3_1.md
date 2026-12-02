# DES-001.3.1 missile execution (bounded synthetic vertical slice)

Primary source: Mentzer 1983 Basic Player Manual pp.50,58–60; HR-003-v1.1.
Shortbow 50/100/150 ft 1d6, thrown dagger 10/20/30 ft 1d4; longbow and
crossbow bounded profiles; range +1/0/-1, Dexterity, explicit cover 0 to -4.
No Strength contribution to missile rolls. Unavailable/blocked spatial facts
fail closed. Within five feet (<5) ordinary mobile targets are not offered
for missile devices; thrown weapons use the melee phase there. The
source's automatic-miss wording is treated as blocked illegal shot in this
bounded UI; explicit immobile fact permits the device exception. No magic
ammunition or special-attack rule interpretation is claimed.

The existing CombatEngine consumes the typed AttackIntent adapter before
initiative; it schedules missile lanes using the shared HR-003 scheduler
and original side dice, then melee lanes. This follows the phase-local
scheduler already merged in DES-001.6.2; exact cross-side ordering against
the original side-by-side full phase sequence needs BON review. No new
scheduler, player-language parser, movement, cover calculator or spell
implementation. Separate mock ammo counter per actor/weapon per encounter,
decrement once on valid shot (including miss); no persistent inventory.
The selected damage die must match the declared weapon; the new Sho
shortbow/handaxe variant shares a d6, not a general dynamic dice selector.
Ordinary attacks only; reviewed special modifier contexts are fail-closed.
Missile HP/morale and tie effects are executed; the existing melee-only
condition effect adapter is not reinterpreted for missiles.

For a trusted test app, inject:

```python
from aidm.combat.missile_fixtures import missile_test_battle, missile_test_context
from aidm.combat.session import CombatSessionService
from aidm.web.app import create_chat_app
fixtures = tuple(missile_test_battle(extended=x)[0] for x in (False, True))
service = CombatSessionService(battle_fixtures=fixtures,
                              missile_context_factory=missile_test_context)
app = create_chat_app(combat_session_handler=service)
```

These fixture-only round plans hold other actors, permit Sho's bow and
Ralt's dagger at selected phases; generic DM declaration UX remains
DES-015.4 / DES-004.3.1. Current production/B1 launcher unchanged. Ralt HP4
is owner supplied; his DEX/STR/AC/equipment are synthetic. No B1 map claims.

Run python -m pytest aidm/combat/test/test_missile.py -q, then canonical
Windows regression. BON functional UAT remains independent.


Integration with DES-015.5 preserves deterministic exact target selection before the DM semantic router, read-only pending state and verified declared weapon projection. The new cross-story HTTP regression checks question followed by a real missile shot, unchanged ammunition during the query and single spend on execution.

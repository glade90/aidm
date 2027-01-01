"""AIDM-DES-001.4.2 — spell lab: one short, exact test preparation for each castable spell (UAT and automated tests).

Purpose: Give BON one independent battle for each spell suite U01–U06, a second one for U01 that begins with an orc already
         charmed and for U05 that begins behind a Shield, and two for the shared rules U07. In each the test Magic-User Ralt has
         exactly the prepared spells named here. The browser, the conversation, the rules and the dice are the game's own; only
         the people, their places and the prepared spells are invented.
Usage:   fixtures = spell_lab_fixtures()          # selectable BattleFixture snapshots, TEST_ONLY
Change Log: 2026-12-28 COSTA — first version.
            2026-12-31 COSTA — the battle beside a charmed orc; the fallen are in nobody's way, as in a reviewed battle.
            2027-01-01 COSTA — room to cast: in U02 to U06 nobody can reach or shoot at Ralt in the first round, and in U02, U03
                       and U05 not in the second either, whoever acts first. Interruption and melee have their own battle, U07.
                       Arrows against a Shield, and its end, have theirs.

What is invented on purpose
  * Prepared spells: a synthetic Expedition hand-off (DES-001.4.1). They say nothing about Ralt's real spells.
  * Hit points are high, so that a suite is not cut short by a lucky blow; places are exact, so that a limit can be
    checked by number: 120.0 and 120.0078125 ft, 150.0 and 150.0078125 ft, 15.0 ft, 22.5 ft.
  * Spell texts come from the committed, approved catalogue seed; a reviewed battle reads them from PEQUOD.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from aidm.battle_registry import BattleFixture
from aidm.illumination.geometry import AMBIENT_DARKNESS, AMBIENT_DAYLIGHT
from aidm.illumination.lab import FLAIL, HANDAXE, SHIELD, SWORD, LabScenario, build_lab_fixture
from aidm.illumination.ledger import LightSeed, LightState
from aidm.illumination.reference import migration_seed_reference
from aidm.spell_catalogue import CharacterKey, SpellbookEntry, Spellbook, seed_definitions
from aidm.spell_handoff import PreparedInstance

from .casting import CAST, CasterSetup, CastingSetup, SpellOrder
from .missile import MissileScene
from .rules_reference import FLAIL_RULE
from .spell_rules import CreatureKind, RuleText, Ruling
from .state import AbilityValue, EquipmentRef

LAB_PREFIX = "spell-lab-"
LABEL_SUFFIX = "(spell lab, UAT only)"
DAGGER = EquipmentRef("dagger", "Dagger", "test.review")
BOW = EquipmentRef("shortbow", "Shortbow", "test.review")
JUST_PAST = 0.0078125                    # a distance the computer holds exactly

SPELLS = {s.key.code: s for s in seed_definitions()}
# The owner's decisions for these two spells, as the rules profile gives them for a reviewed battle.
RULINGS = {
    "MAGIC_MISSILE": Ruling.lasts("RI-002@v1.0", 1),
    "SLEEP": Ruling.circle("HR-001@v1.0", 22.5),
}
KINDS = {k.kind_id: k for k in (
    CreatureKind("orc", "Orc", "1", "Ugly human-like creatures that live in tribes and carry weapons."),
    CreatureKind("goblin", "Goblin", "1-1", "Small, ugly human-like creatures that live underground in lairs."),
    CreatureKind("ogre", "Ogre", "4+1", "Huge, ugly human-like creatures, 8 to 10 feet tall, in animal skins."),
    CreatureKind("skeleton", "Skeleton", "1", "Undead: animated bones of the dead. They never check morale and are not alive."),
    CreatureKind("wolf", "Wolf", "2+2", "Normal animals that hunt in packs."),
    CreatureKind("living-statue", "Living statue", "3",
                 "A magical construct of crystal. Only magical weapons can harm it."),
    CreatureKind("rival", "Human magic-user, level 1", "1", "A human who studies magic.", 13),
    CreatureKind("fighter", "Human fighter, level 1", "1", "A player character.", 12),
    CreatureKind("magic-user", "Human magic-user, level 1", "1", "A player character.", 16),
)}
# As on Ralt's record: Database/tables/inserts/CharacterLanguage_Ralt_B1_Insert.sql.
RALT_LANGUAGES = ("Common", "Chaotic", "Orc", "Harpy", "Hobgoblin")
SILENT_ROOM = RuleText("spell-lab.silent-room",
                       "Heavy grey felt covers every wall of this room, and no sound can be made in it.", "1")
# The owner's rule HR-009 v1.1 (15 Dec 2026), as in every reviewed battle: the fallen are in nobody's way and hide nobody.
FALLEN = {"block_movement": False, "block_los": False}


@dataclass(frozen=True, slots=True)
class SpellScene:
    """One preparation. A combatant is (id, name, kind, x, y, hit points, armour class, weapon, further items...)."""
    fixture_id: str
    title: str
    purpose: str
    prepared: tuple[str, ...]                               # one entry for each prepared copy
    people: tuple[tuple, ...]                               # the party, Ralt first
    foes: tuple[tuple, ...]
    unknown: tuple[str, ...] = ()                           # spells that are not even in his book
    lights: tuple[LightSeed, ...] = ()
    scene_rules: tuple[RuleText, ...] = ()
    enabled: bool = True
    already_cast: tuple[SpellOrder, ...] = ()               # spells that took hold before the battle begins
    seconds_left: int | None = None                         # what is left of their time then, when it is not all of it
    bounds: tuple = ((-40, -60), (160, 110))

    @property
    def label(self) -> str:
        return f"{self.title} {LABEL_SUFFIX}"


def _person(ident, name, kind, x, y, *items, hp=30, ac=9):
    return ident, name, kind, x, y, hp, ac, *items


RALT = _person("ralt", "Ralt", "magic-user", 0, 0, DAGGER)
ALHO = _person("alho", "Alho", "fighter", 0, 10, SWORD, ac=4)


def _torch(source_id, x, y, label="Torch on the ground", state=LightState.LIT):
    return LightSeed(source_id, "TORCH", label, state, None, None, None, (float(x), float(y), 0.0),
                     frozenset({"expedition"}))


def _foe(ident, name, kind, x, y, *items, hp=8, ac=6):
    return ident, name, kind, x, y, hp, ac, *(items or (HANDAXE,))


SCENES = (
    SpellScene(
        LAB_PREFIX + "u01-charm", "U01 · Charm Person",
        "Ralt has one Charm Person and speaks Orc. In daylight Orc 1 stands exactly 120.0 ft away, Orc 2 a hair beyond 120 ft, "
        "Orc 3 on its own 45 ft away and Orc 4 beside Alho. There is a skeleton, which is not a person: the spell can be cast at "
        "it and does nothing. Once an orc is charmed Ralt can ask it for things in ordinary words.",
        ("CHARM_PERSON",), (RALT, ALHO),
        (_foe("orc-1", "Orc 1", "orc", 120, 0), _foe("orc-2", "Orc 2", "orc", 96.00625, 72.0046875),
         _foe("orc-3", "Orc 3", "orc", 40, 20), _foe("orc-4", "Orc 4", "orc", 5, 10),
         _foe("skeleton-1", "Skeleton 1", "skeleton", 40, -30))),
    SpellScene(
        LAB_PREFIX + "u01-charmed", "U01 · Beside a charmed orc",
        "The battle begins with Orc 3 already charmed by Ralt, who has no spell left. Orc 3 stands 10 ft from Alho and is the "
        "creature nearest to her and to him. Orc 4 stands 30 ft from Alho, so she can reach it in one round. Nobody else is here.",
        ("CHARM_PERSON",), (RALT, ALHO),
        (_foe("orc-3", "Orc 3", "orc", 10, 10), _foe("orc-4", "Orc 4", "orc", 0, 40)),
        already_cast=(SpellOrder("ralt", CAST, "CHARM_PERSON", target_id="orc-3"),)),
    SpellScene(
        LAB_PREFIX + "u02-light", "U02 · Light",
        "Ralt has three Lights, one for each way of casting it. It is dark; Alho carries a torch and two more burn on the "
        "ground. Orc 1 stands 75 ft away in the light of one, Orc 2 exactly 120.0 ft away and Orc 3 a hair beyond in the light "
        "of the other. Nobody can reach Ralt in the first two rounds. Orc 4 and Orc 5 stand in the dark: a light at the spot "
        "(75, 2) shows Orc 4, exactly 15.0 ft from it, and not Orc 5, a hair further. A spare torch lies at Ralt's feet: with "
        "it in his free hand he cannot make the gestures of a spell.",
        ("LIGHT", "LIGHT", "LIGHT"), (RALT, ALHO),
        (_foe("orc-1", "Orc 1", "orc", 66, 36), _foe("orc-2", "Orc 2", "orc", 120, 0),
         _foe("orc-3", "Orc 3", "orc", 117.8, 22.97), _foe("orc-4", "Orc 4", "orc", 87, -7),
         _foe("orc-5", "Orc 5", "orc", 65.9953125, -10.00625)),
        lights=(LightSeed("alho-torch", "TORCH", "Torch", LightState.LIT, None, "alho", None, None, frozenset({"expedition"})),
                _torch("near-torch", 75, 30), _torch("far-torch", 125, 10),
                _torch("spare-torch", 0, -3, "Spare torch", LightState.UNLIT))),
    SpellScene(
        LAB_PREFIX + "u03-missile", "U03 · Magic Missile",
        "Ralt has two Magic Missiles. In daylight Orc 1 stands exactly 150.0 ft away and Orc 2 a hair beyond 150 ft. The rival "
        "magic-user is 90 ft away behind his own Shield, so he makes a saving throw against each missile. Nobody can reach Ralt "
        "in the first two rounds.",
        ("MAGIC_MISSILE", "MAGIC_MISSILE"), (RALT, ALHO),
        (_foe("orc-1", "Orc 1", "orc", 150, 0), _foe("orc-2", "Orc 2", "orc", 120.00625, 90.0046875),
         _foe("rival", "Rival", "rival", 72, -54, DAGGER, hp=20, ac=9)), already_cast=(SpellOrder("rival", CAST, "SHIELD"),)),
    SpellScene(
        LAB_PREFIX + "u04-protection", "U04 · Protection from Evil",
        "Ralt has one Protection from Evil. An ordinary orc and a living statue, which only magical weapons can hurt, both "
        "stand 60 ft away, so he can cast before they reach him. The statue cannot strike him once he is protected, until he "
        "attacks anything himself.",
        ("PROTECTION_FROM_EVIL",), (RALT, ALHO),
        (_foe("orc-1", "Orc 1", "orc", 60, 0, hp=16), _foe("statue-1", "Living statue 1", "living-statue", 48, -36, FLAIL, hp=24, ac=4))),
    SpellScene(
        LAB_PREFIX + "u05-shield", "U05 · Shield",
        "Ralt has two Shields, one Protection from Evil and armour class 9. An orc stands 90 ft away and needs three rounds to "
        "reach him, so he has time for both spells. Behind the Shield he has armour class 4 against its axe, and Protection from "
        "Evil takes 1 from its roll as well.",
        ("SHIELD", "SHIELD", "PROTECTION_FROM_EVIL"), (RALT, ALHO), (_foe("orc-1", "Orc 1", "orc", 90, 0, hp=16),)),
    SpellScene(
        LAB_PREFIX + "u05-shielded", "U05 · Behind a Shield that runs out",
        "The battle begins with Ralt behind a Shield that lasts four more rounds, and he has no spell left. His own armour class "
        "is 9. An orc 20 ft away comes at him with an axe and a goblin 40 ft away shoots at him: armour class 4 against the axe "
        "and 2 against arrows, and 9 against both once the Shield has ended. Alho stands well behind him.",
        ("SHIELD",), (RALT, _person("alho", "Alho", "fighter", -36, 0, SWORD, ac=4)),
        (_foe("orc-1", "Orc 1", "orc", 20, 0, hp=30), _foe("goblin-1", "Goblin 1", "goblin", 0, -40, BOW, hp=20)),
        already_cast=(SpellOrder("ralt", CAST, "SHIELD"),), seconds_left=40),
    SpellScene(
        LAB_PREFIX + "u06-sleep", "U06 · Sleep",
        "Ralt has one Sleep. It is dark; a torch burns on the ground 45 ft away. Three goblins, an ogre (4+1 Hit Dice) and "
        "a skeleton stand in its light, and one more goblin stands behind them where nobody can see it. Alho is out of the way.",
        ("SLEEP",), (RALT, ALHO),
        (_foe("goblin-1", "Goblin 1", "goblin", 58, 6, hp=5), _foe("goblin-2", "Goblin 2", "goblin", 64, -4, hp=5),
         _foe("goblin-3", "Goblin 3", "goblin", 56, -10, hp=5), _foe("ogre-1", "Ogre 1", "ogre", 66, 14, hp=18),
         _foe("skeleton-1", "Skeleton 1", "skeleton", 50, 2, hp=6), _foe("goblin-4", "Goblin 4", "goblin", 79, -4, hp=5)),
        lights=(_torch("camp-torch", 45, 0),)),
    SpellScene(
        LAB_PREFIX + "u07-rules", "U07 · Rules of casting",
        "Ralt has one Sleep and two Magic Missiles prepared. He knows Shield and Hold Portal but has not prepared them, and "
        "Charm Person is not in his book. Orc 1 stands 30 ft away: when the foes act first and it attacks him, hit or miss, his "
        "casting is lost. Once it stands beside him he is in melee and cannot cast, and keeps his spells.",
        ("SLEEP", "MAGIC_MISSILE", "MAGIC_MISSILE"), (RALT, ALHO),
        (_foe("orc-1", "Orc 1", "orc", 30, 0, hp=16), _foe("goblin-1", "Goblin 1", "goblin", 60, 20, hp=5),
         _foe("goblin-2", "Goblin 2", "goblin", 66, 26, hp=5), _foe("goblin-3", "Goblin 3", "goblin", 60, 30, hp=5)),
        unknown=("CHARM_PERSON",)),
    SpellScene(
        LAB_PREFIX + "u07-silent-room", "U07 · A room where no sound can be made",
        "Ralt has one Shield prepared, but the module's own text says that no sound can be made in this room. Casting is "
        "refused before the round begins, and he keeps the spell.",
        ("SHIELD",), (RALT, ALHO), (_foe("orc-1", "Orc 1", "orc", 30, 0),), scene_rules=(SILENT_ROOM,)),
)


def spellbook(name: str, *without: str) -> Spellbook:
    """A synthetic book with every first-level Magic-User spell of the catalogue except these."""
    character = CharacterKey(name, "2026-12-28")
    return Spellbook(character, tuple(SpellbookEntry("2026-12-28", character, s, "Other", None, None, None, None, "Test book")
                                      for c, s in SPELLS.items() if c not in without))


def prepared(owner: str, codes) -> tuple[PreparedInstance, ...]:
    return tuple(PreparedInstance(f"{owner}.prepared.{n}", SPELLS[c].key) for n, c in enumerate(codes, 1))


def build(scene: SpellScene, reference=None) -> BattleFixture:
    """The lighting lab's builder makes the battle; this puts its people in and gives Ralt his prepared spells."""
    rows = (*scene.people, *scene.foes)
    dark = bool(scene.lights)
    fixture = build_lab_fixture(LabScenario(
        scene.fixture_id, scene.title, scene.purpose, (scene.title.split(" ")[0],),
        party=tuple((x, y, "HUMAN", *items) for _, _, _, x, y, _, _, *items in scene.people),
        foes=tuple((x, y) for _, _, _, x, y, *_ in scene.foes), sources=scene.lights,
        ambient=AMBIENT_DARKNESS if dark else AMBIENT_DAYLIGHT, mobile=True,
        party_ids=tuple(p[0] for p in scene.people), party_names=tuple(p[1] for p in scene.people),
        foe_ids=tuple(f[0] for f in scene.foes), foe_names=tuple(f[1] for f in scene.foes),
        human=tuple(range(len(scene.people))), bounds=scene.bounds, overlays=(FLAIL_RULE,),
        class_refs=tuple("human.magic-user.1" if p[2] == "magic-user" else "human.fighter.1" for p in scene.people)),
        reference or migration_seed_reference())
    by_id = {r[0]: r for r in rows}
    archers = tuple(r[0] for r in rows if BOW in r[7:])

    def dress(member):
        _, _, kind, _, _, hp, ac, *items = by_id[member.encounter_actor_id]
        score = KINDS[kind].intelligence
        return replace(member, hp_max=hp, hp_current=hp, armor_class_source=ac, equipped_items=tuple(items),
                       wielded_weapon_ref=next(i.item_ref for i in items if i is not SHIELD),
                       ability_scores=tuple(AbilityValue(a.name, score) if a.name == "INT" and score else a
                                            for a in member.ability_scores),
                       **({"save_profile_ref": "MU1"} if kind == "rival" else {}))
    d, profile = fixture.definition, fixture.profile
    if archers:
        profile = replace(profile, missile_enabled=True)
    force = d.opposing_forces[0]
    definition = replace(
        d, party=replace(d.party, side=replace(d.party.side, members=tuple(map(dress, d.party.side.members)))),
        opposing_forces=(replace(force, side=replace(force.side, members=tuple(map(dress, force.side.members)))),))
    casters = [CasterSetup("ralt", 1, spellbook("Ralt", *scene.unknown), prepared("ralt", scene.prepared),
                           languages=RALT_LANGUAGES)]
    if "rival" in by_id:
        casters.append(CasterSetup("rival", 1, spellbook("Rival"), prepared("rival", ("SHIELD",))))
    kinds = dict.fromkeys(r[2] for r in rows)
    setup = CastingSetup(tuple(SPELLS.values()), tuple(casters), tuple(KINDS[k] for k in kinds),
                         tuple((r[0], r[2]) for r in rows), tuple(RULINGS.items()), scene.enabled, scene.scene_rules,
                         scene.already_cast, scene.seconds_left)
    return replace(fixture, definition=definition, profile=profile, casting=setup, dead_occupancy=FALLEN, display_label=scene.label,
                   missile_scene=MissileScene(tuple((a, "shortbow", 20) for a in archers), ()) if archers else None)


def spell_lab_fixtures(reference=None) -> tuple[BattleFixture, ...]:
    return tuple(build(s, reference) for s in SCENES)

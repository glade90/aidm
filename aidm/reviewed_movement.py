"""DES-018.7: immutable, explicit reviewed movement handoff.

Construct only at trusted encounter bootstrap from verified database records
and approved scene/party review. No SQL reader, callback, LLM or runtime
default is retained. DES-018.7.1 owns persisted row validation/readback.
"""
from dataclasses import dataclass, replace
from math import isfinite
from aidm.catalogue import NotPlayable, MonsterSnapshot
from aidm.computed_geometry import ActorFootprint, REVIEWED_PROVENANCE
from aidm.movement import MovementAllowance, fixture_encumbrance_allowance
from aidm.rule_profiles import RuleProfileSnapshot, MOVEMENT_PROFILE, MOVEMENT_PROFILE_PINS
from aidm.combat.state import Origin

_PROFILE = MOVEMENT_PROFILE

def _require(test,message):
    if not test:
        raise NotPlayable(message)

def _ref(value):
    return isinstance(value,str) and bool(value.strip()) and len(value)<=600

def _feet(value):
    return type(value) in (int,float) and isfinite(value) and value>=0

def require_movement_profile(profile):
    identity=(profile.ruleset,profile.profile_code,profile.revision) if isinstance(profile,RuleProfileSnapshot) else None
    pins=MOVEMENT_PROFILE_PINS.get(identity)
    _require(pins is not None and frozenset(d.key for d in profile.decisions)==pins
             and len(profile.decisions)==len(pins),
             "Exact approved movement profile and thirteen decisions required")
    return ":".join(identity)

@dataclass(frozen=True,slots=True)
class ReviewedActorMovement:
    """Runtime projection of a verified occupied row and effective rate source.

    roster_source_ref binds to the actual instantiated Combatant, while the
    footprint source_ref identifies its separate approved occupancy version.
    Only character encumbrance may be mocked, with an explicit review receipt.
    """
    footprint: ActorFootprint
    roster_source_ref: str
    occupancy_approval_ref: str
    origin: Origin
    monster_round_feet: float | None = None
    mock_encumbrance_cn: int | None = None
    mock_encumbrance_ref: str | None = None
    character_level_record_date: str | None = None

    def __post_init__(self):
        _require(isinstance(self.footprint,ActorFootprint)
                 and self.footprint.height_ft is not None
                 and type(self.footprint.short_exception) is bool
                 and _ref(self.roster_source_ref)
                 and _ref(self.occupancy_approval_ref),
                 "Complete approved occupied dimensions and source identity required")
        if self.origin is Origin.CHARACTER:
            _require(self.monster_round_feet is None
                     and type(self.mock_encumbrance_cn) is int and self.mock_encumbrance_cn>=0
                     and _ref(self.mock_encumbrance_ref)
                     and _ref(self.character_level_record_date),
                     "Explicit reviewed mock character encumbrance required")
        elif self.origin is Origin.CREATURE:
            _require(_feet(self.monster_round_feet) and self.mock_encumbrance_cn is None
                     and self.mock_encumbrance_ref is None
                     and self.character_level_record_date is None,
                     "Exact approved monster movement rate required")
        else:
            raise NotPlayable("Unsupported movement actor origin")

    def grant(self,round_index,state_version,ri003,profile_ref):
        if self.origin is Origin.CHARACTER:
            grant=fixture_encumbrance_allowance(self.footprint.actor_id,round_index,
                self.mock_encumbrance_cn,ri003,profile_ref)
            grant=replace(grant,source_ref=grant.source_ref+";MOCK_CN:"+self.mock_encumbrance_ref)
        else:
            grant=MovementAllowance(self.footprint.actor_id,round_index,self.monster_round_feet,
                                     self.roster_source_ref,profile_ref)
        return replace(grant,state_version=state_version)

    @classmethod
    def from_monster(cls,actor_id,source,*,occupancy_approval_ref,short_exception,orientation_degrees):
        _require(isinstance(source,MonsterSnapshot) and source.active
                 and source.source_status=="Approved"
                 and source.ruleset_code==_PROFILE[0]
                 and all(v is not None for v in (source.d1_feet,source.d2_feet,
                    source.z_feet,source.movement_round_feet)),
                 "Exact active approved monster row required")
        ref="Rules.Monster:"+":".join(source.identity)
        return cls(ActorFootprint(actor_id,ref,float(source.d1_feet),float(source.d2_feet),
                    orientation_degrees,height_ft=float(source.z_feet),short_exception=short_exception),
                   ref,occupancy_approval_ref,Origin.CREATURE,
                   monster_round_feet=float(source.movement_round_feet))

@dataclass(frozen=True,slots=True)
class ReviewedMovementSnapshot:
    """One complete isolated encounter input, no query access."""
    profile: RuleProfileSnapshot
    scene_review_ref: str
    party_review_ref: str
    actors: tuple[ReviewedActorMovement,...]

    def __post_init__(self):
        require_movement_profile(self.profile)
        _require(_ref(self.scene_review_ref) and _ref(self.party_review_ref)
                 and type(self.actors) is tuple and bool(self.actors)
                 and all(isinstance(a,ReviewedActorMovement) for a in self.actors)
                 and len({a.footprint.actor_id for a in self.actors})==len(self.actors),
                 "Complete reviewed movement roster required")

    @property
    def profile_ref(self):
        return require_movement_profile(self.profile)

    @property
    def dead_occupancy_policy(self):
        decision=self.profile.resolve("CREATURE_GEOMETRY","OCCUPANCY")
        return decision.value.get("dead_combatants")

    def validate(self,definition,profile,rules_snapshot):
        from aidm.combat.pequod_rules import CombatRulesSnapshot
        ground=definition.battleground
        scene=ground.computed_scene
        graph=ground.spatial_snapshot
        _require(isinstance(rules_snapshot,CombatRulesSnapshot)
                 and rules_snapshot.profile==self.profile
                 and profile.profile_id==self.profile_ref
                 and definition.rules_profile_ref==self.profile_ref
                 and not profile.stationary_fixture and not profile.magic_enabled,
                 "Movement must consume the same exact authoritative combat profile")
        _require(graph is not None and graph.provenance==REVIEWED_PROVENANCE
                 and graph.graph_snapshot_version==1 and scene is not None
                 and scene.reviewed_scene_ref==self.scene_review_ref
                 and scene.profile_ref==self.profile_ref and scene.complete and scene.contact_melee
                 and not scene.nonblocking_actor_ids
                 and {a.footprint for a in self.actors}==set(scene.actors),
                 "Reviewed movement scene/occupancy mismatch")
        members={a.encounter_actor_id:a for a in definition.members}
        _require(set(members)=={a.footprint.actor_id for a in self.actors},
                 "Movement source roster mismatch")
        for row in self.actors:
            actor=members[row.footprint.actor_id]
            _require(actor.origin is row.origin and actor.source_ref==row.roster_source_ref,
                     "Foreign movement actor source")
        # Run the existing path validator on stationary no-op proposals to
        # reject overlapping or out-of-bounds initial occupancy before play.
        from aidm.movement import MoveIntent, resolve_moves
        nodes={n.entity_id:n for n in graph.nodes if n.kind=="actor"}
        moves=tuple(MoveIntent(k,(n.x_ft,n.y_ft,n.z_ft)) for k,n in nodes.items())
        resolve_moves(graph,scene,moves,self.grants(1,0),1)

    def grants(self,round_index,state_version):
        _require(type(state_version) is int and state_version>=0,
                 "Current Combat state version required")
        ri003=self.profile.require("RI-003","v1.0")
        return tuple(row.grant(round_index,state_version,ri003,self.profile_ref)
                     for row in self.actors)

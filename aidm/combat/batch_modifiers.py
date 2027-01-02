"""DES-001.7.4.5: encounter-scoped CB-06 assessments; engine still owns dice.
No species rules in Python. A batch row is a proposal with exact evidence;
its current predicates are evaluated deterministically at the attack checkpoint.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict, replace
import json
import hashlib

from aidm.prompt_registry import instructions_for
from aidm.provider_audit import provider_task, begin_attempt, domain_validation
from aidm.turn_trace import traced
from .modifiers import ModifierContext, ModifierContribution, ModifierDecision, ModifierError, ModifierProviderUnavailable, ModifierRulingRequired, validate_modifier_decision, duplicates_applied_baseline
from .live_policy import ModelResponseInvalid, ProviderResponseError
from .simple_melee import _actor, _pairs

OPS=("MELEE_TO_HIT","MELEE_DAMAGE")
SCOPES=("STANDING","ROUND")
DEPENDENCIES=("weapon","action","target_identity","target_source","target_conditions",
              "actor_conditions","group_alive","environment","relation","baseline","sources")


def target_rule_fact(source_id):
    return "TARGET_RULE."+hashlib.sha256(source_id.encode()).hexdigest()[:20]


def actor_fact(prefix,actor_id):
    return prefix+hashlib.sha256(actor_id.encode()).hexdigest()[:20]


def _obj(properties):
    return {"type":"object","additionalProperties":False,"properties":properties,"required":list(properties)}


def _array(items):
    return {"type":"array","items":items}


_STRING={"type":"string"}
_INTEGER={"type":"integer","enum":list(range(-5,6))}
_EFFECT=_obj({"operation":{"type":"string","enum":list(OPS)},
              "amount":{"type":"integer","enum":[n for n in range(-5,6) if n]},
              "source_id":_STRING,"source_excerpt":_STRING,
              "requires":_array(_obj({"fact":_STRING,"value":{"type":"boolean"}}))})
_ROW=_obj({"evaluation_id":_STRING,"status":{"type":"string","enum":["OK","NEEDS_RULING"]},
           "reason":_STRING,"effects":_array(_EFFECT),
           "reassess_on":_array({"type":"string","enum":list(DEPENDENCIES)})})


def batch_schema(n):
    def exact(items):
        return {**_array(items),"minItems":n,"maxItems":n}
    return _obj({"evaluation_ids":exact(_STRING),"hit_modifiers":exact(_INTEGER),
                 "damage_modifiers":exact(_INTEGER),"rows":exact(_ROW)})


@dataclass(frozen=True)
class Subject:
    evaluation_id: str
    actor_id: str
    actor: object
    target: object | None
    bundles: tuple
    facts: dict
    state: dict
    baseline: tuple
    standing: tuple=()
    roles: tuple=()
    defenders: tuple=()
    target_predicates: tuple=()
    group_predicates: tuple=()

    def packet(self,shared_facts=None,shared_environment=None):
        return {"evaluation_id":self.evaluation_id,"actor_id":self.actor_id,
                "target_id":self.target.encounter_actor_id if self.target else None,
                "source_ids":[b.source_id for b in self.bundles],
                "candidate_defender_ids":[a.encounter_actor_id for a in self.defenders],
                "target_predicates":dict(self.target_predicates),
                "group_member_alive_predicates":dict(self.group_predicates),
                "facts":{k:v for k,v in self.facts.items() if k not in (shared_facts or {})},
                "state":{k:v for k,v in self.state.items() if k!="environment" or shared_environment is None},
                "baseline":[{"operation":op,"amount":n,"source_id":s,"already_applied":n!=0} for op,n,s in self.baseline],
                "standing_effects":[asdict(e) for e in self.standing],
                "standing_totals":[sum(e.amount for e in self.standing if e.operation==op and e.active(self.facts)) for op in OPS]}


@dataclass(frozen=True)
class Effect:
    operation: str
    amount: int
    source_id: str
    source_excerpt: str
    requires: tuple

    def active(self,facts):
        for key,value in self.requires:
            if key not in facts or type(facts[key]) is not bool:
                raise ModifierError("Unknown modifier predicate at checkpoint")
        return all(facts[key] is value for key,value in self.requires)


@dataclass(frozen=True)
class Row:
    subject: Subject
    effects: tuple[Effect,...]
    reassess_on: tuple[str,...]

    def totals(self,facts):
        return tuple(sum(e.amount for e in self.effects if e.operation==op and e.active(facts)) for op in OPS)

    def stale(self,current):
        return any(self.subject.state[k]!=current.state[k] for k in self.reassess_on)


def _overlap(a,b):
    return (a.source_id==b.source_id and a.operation==b.operation
            and (a.source_excerpt in b.source_excerpt or b.source_excerpt in a.source_excerpt))


def _row(raw,hit,damage,subject,scope):
    if (type(raw) is not dict or set(raw)!=set(_ROW["required"])
            or raw["evaluation_id"]!=subject.evaluation_id
            or raw["status"] not in ("OK","NEEDS_RULING")
            or type(raw["reason"]) is not str or len(raw["reason"])>500
            or type(hit) is not int or type(damage) is not int
            or not -5<=hit<=5 or not -5<=damage<=5):
        raise ModifierError("Invalid evaluation row, ID or signed integer totals")
    if raw["status"]=="NEEDS_RULING":
        raise ModifierError("Source prerequisite requires a ruling")
    if type(raw["effects"]) is not list or len(raw["effects"])>8:
        raise ModifierError("Invalid evidence array")
    deps=raw["reassess_on"]
    if (type(deps) is not list or any(type(d) is not str or d not in DEPENDENCIES for d in deps)
            or len(set(deps))!=len(deps)):
        raise ModifierError("Unknown or duplicate reassessment dependency")
    if scope=="STANDING" and any(d in deps for d in ("target_identity","target_source","target_conditions","relation","action")):
        raise ModifierError("Standing assessment cannot depend on a particular declaration or defender")
    # The actor's source, weapon and independently applied baseline are always
    # invalidation boundaries, even for a zero assessment.
    deps=set(deps)|{"weapon","sources","baseline"}
    # Candidate defender sources are reviewed together. A routine retarget
    # does not itself invalidate the row; target-dependent predicates and
    # explicitly selected dependencies handle applicable differences.
    sources={b.source_id:b for b in subject.bundles}
    effects=[]
    for item in raw["effects"]:
        if type(item) is not dict or set(item)!=set(_EFFECT["required"]):
            raise ModifierError("Invalid source evidence fields")
        op,n,sid,quote,requires=(item[k] for k in _EFFECT["required"])
        if (op not in OPS or type(n) is not int or n==0 or not -5<=n<=5
                or type(sid) is not str or sid not in sources
                or type(quote) is not str or not 12<=len(quote)<=500
                or quote not in sources[sid].narrative
                or type(requires) is not list or len(requires)>16):
            raise ModifierError("Invalid signed source evidence")
        if duplicates_applied_baseline(subject.baseline,op,sid):
            raise ModifierError("Duplicate deterministic baseline source")
        predicates=[]
        for req in requires:
            if (type(req) is not dict or set(req)!={"fact","value"} or type(req["fact"]) is not str
                    or type(req["value"]) is not bool or type(subject.facts.get(req["fact"])) is not bool
                    or req["fact"] in dict(predicates)):
                raise ModifierError("Unknown or duplicate applicability predicate")
            if scope=="STANDING" and req["fact"].startswith("TARGET_"):
                raise ModifierError("Standing effect depends on a defender")
            predicates.append((req["fact"],req["value"]))
        e=Effect(op,n,sid,quote,tuple(predicates))
        if any(_overlap(e,x) for x in (*effects,*subject.standing)):
            raise ModifierError("Duplicate standing or round effect")
        if subject.actor_id not in sources[sid].actor_ids:
            if (scope=="STANDING" or not any(a.encounter_actor_id in sources[sid].actor_ids for a in subject.defenders)
                    or (target_rule_fact(sid),True) not in predicates):
                raise ModifierError("Defender-only source requires its exact target-source predicate")
        effects.append(e)
    row=Row(subject,tuple(effects),tuple(sorted(deps)))
    if scope=="ROUND" and subject.state.get("action") in ("HOLD","ATTACK_MISSILE") and (hit or damage):
        raise ModifierError("Non-melee round subject cannot receive active melee adjustment")
    if row.totals(subject.facts)!=(hit,damage):
        raise ModifierError("Totals contradict active source evidence or Boolean applicability")
    return row


def parse_batch(raw,subjects,scope):
    """Return accepted rows and precise failed IDs; malformed envelope is not alignable."""
    try:
        data=json.loads(raw,object_pairs_hook=_pairs)
    except (TypeError,ValueError):
        data=None
    keys=("evaluation_ids","hit_modifiers","damage_modifiers","rows")
    if (type(data) is not dict or set(data)!=set(keys)
            or any(type(data[k]) is not list or len(data[k])!=len(subjects) for k in keys)):
        return {},{s.evaluation_id:"Wrong array cardinality or JSON envelope" for s in subjects}
    valid,failed={},{}
    for i,s in enumerate(subjects):
        try:
            if data["evaluation_ids"][i]!=s.evaluation_id:
                raise ModifierError("Evaluation ID/order mismatch")
            valid[s.evaluation_id]=_row(data["rows"][i],data["hit_modifiers"][i],data["damage_modifiers"][i],s,scope)
        except (ModifierError,TypeError,ValueError,KeyError) as exc:
            failed[s.evaluation_id]=str(exc) if isinstance(exc,ModifierError) else "Malformed evidence row"
    return valid,failed


def packet(scope,subjects,failures,profile,round_index,assessment_reason="NORMAL"):
    sources={}
    roster={}
    for s in subjects:
        for b in s.bundles:
            value={"source_id":b.source_id,"version":b.source_version,"field":b.source_field,
                   "rules":b.narrative,"actor_ids":list(b.actor_ids),"species":b.species}
            if b.source_id in sources:
                old=sources[b.source_id]
                if any(old[k]!=value[k] for k in ("version","field","rules","species")):
                    raise ModifierError("Conflicting pinned source")
                old["actor_ids"]=list(dict.fromkeys(old["actor_ids"]+value["actor_ids"]))
            else:
                sources[b.source_id]=value
        for actor in (s.actor,s.target,*s.defenders):
            if actor is not None:
                species=next((b.species for b in s.bundles if b.source_id==actor.source_ref),None)
                roster[actor.encounter_actor_id]={**_actor(actor,dict(s.roles).get(actor.encounter_actor_id),species),
                    "side_id":actor.side_id,"group_id":actor.group_id,"controller":actor.controller.value}
    shared={k:v for k,v in subjects[0].facts.items()
            if not k.startswith(("ACTOR_","TARGET_")) and all(s.facts.get(k) is v for s in subjects)}
    environment=subjects[0].state["environment"]
    if any(s.state["environment"]!=environment for s in subjects):
        environment=None
    return {"assessment_scope":scope,"assessment_reason":assessment_reason,
            "N":len(subjects),"evaluation_ids":[s.evaluation_id for s in subjects],
            "rules_profile":profile,"round":round_index,"roster":list(roster.values()),
            "shared_facts":shared,"shared_environment":environment,
            "authoritative_rules":list(sources.values()),
            "subjects":[s.packet(shared,environment) for s in subjects],
            "repair_failures":failures}


class BatchModifierAgent:
    def __init__(self,policy,max_attempts):
        self.policy=policy
        self.max_attempts=max_attempts

    @traced("scope","subjects","profile","round_index","assessment_reason")
    def assess(self,scope,subjects,*,profile,round_index,assessment_reason="NORMAL"):
        if scope not in SCOPES or not subjects or len({s.evaluation_id for s in subjects})!=len(subjects):
            raise ModifierError("Invalid batch subjects")
        pending=tuple(subjects)
        accepted={}
        failures={}
        for attempt in range(1,self.max_attempts+1):
            request=packet(scope,pending,failures,profile,round_index,"REPAIR" if failures else assessment_reason)
            begin_attempt(attempt)
            with provider_task("EVALUATE_BATCH_MODIFIERS"):
                try:
                    raw=self.policy._invoke(instructions=instructions_for("CB-06"),
                        input_text=json.dumps(request,separators=(",",":")),
                        response_schema=batch_schema(len(pending)),response_schema_name="batch_melee_modifiers",
                        max_output_tokens=4096,max_text_chars=32000)
                except (ProviderResponseError, ModelResponseInvalid):
                    # No row was decoded. Keep the actual outstanding feedback
                    # and accepted rows. An unusable envelope consumes a bounded
                    # output attempt, but cannot create or replace a game ruling.
                    domain_validation("REJECTED", "MODIFIER")
                    if attempt == self.max_attempts:
                        raise ModifierError("Invalid provider response envelope") from None
                    continue
                except Exception:
                    # No model proposal: do not create a rule-repair packet,
                    # accepted zero, or model-supplied ruling from this error.
                    domain_validation("ERROR", "MODIFIER")
                    raise ModifierProviderUnavailable() from None
                else:
                    good,failures=parse_batch(raw,pending,scope)
                domain_validation(("NEEDS_RULING" if all(
                    reason == "Source prerequisite requires a ruling" for reason in failures.values())
                    else "REJECTED") if failures else "PASSED", "MODIFIER")
            accepted.update(good)
            if not failures:
                return tuple(accepted[s.evaluation_id] for s in subjects)
            pending=tuple(s for s in pending if s.evaluation_id in failures)
        if failures and all(reason == "Source prerequisite requires a ruling" for reason in failures.values()):
            raise ModifierRulingRequired("Source prerequisite requires a ruling")
        raise ModifierError("Batch modifier assessment unresolved")


class BatchModifierLedger:
    """One ledger per combat, no shared mutable fixture/model cache."""
    def __init__(self,engine,plan,agent):
        self.engine=engine
        self.plan=plan
        self.agent=agent
        self.standing={}
        self.round={}
        self.round_index=None
        self.round_signature=None

    def _subject(self,actor_id,scope,action=None,weapon=None,target_id=None):
        engine=self.engine
        actor=engine._actors[actor_id]
        target=engine._actors.get(target_id)
        # One of its own side only when it is the declared target: a creature under somebody's influence can name one.
        defenders=tuple(a for a in engine.definition.members if a.side_id!=actor.side_id
                        or a.encounter_actor_id==target_id) if scope=="ROUND" else ()
        defender_ids={a.encounter_actor_id for a in defenders}
        by_source={}
        for b in self.plan.bundles:
            if actor_id not in b.actor_ids and not defender_ids.intersection(b.actor_ids):
                continue
            prior=by_source.get(b.source_id)
            if prior is not None:
                if replace(prior,actor_ids=b.actor_ids)!=b:
                    raise ModifierError("Conflicting pinned modifier source")
                b=replace(b,actor_ids=tuple(dict.fromkeys(prior.actor_ids+b.actor_ids)))
            by_source[b.source_id]=b
        bundles=tuple(by_source.values())
        own=tuple(b for b in self.plan.bundles if actor_id in b.actor_ids)
        if not own:
            raise ModifierError("Actor has no pinned modifier sources")
        facts=dict(self.plan.facts)
        roles=dict(self.plan.roles)
        target_predicates={}
        for candidate in defenders:
            key=actor_fact("TARGET_ACTOR.",candidate.encounter_actor_id)
            facts[key]=target_id==candidate.encounter_actor_id
            target_predicates[key]=candidate.encounter_actor_id
        for b in bundles:
            if defender_ids.intersection(b.actor_ids):
                key=target_rule_fact(b.source_id)
                facts[key]=target_id is not None and target_id in b.actor_ids
                target_predicates[key]=b.source_id
        group_predicates={}
        if actor.group_id is not None:
            for a in engine.definition.members:
                if a.group_id==actor.group_id:
                    key=actor_fact("GROUP_ALIVE.",a.encounter_actor_id)
                    facts[key]=not engine._is_dead(a.encounter_actor_id)
                    group_predicates[key]=a.encounter_actor_id
        def conditions(ident,prefix):
            if ident is None:
                return []
            state=engine._condition_state
            if state is None:
                return list(engine._actors[ident].status_tags)
            # Effects with their own rule text are read by CB-10 and applied by the engine: never judged here as well.
            active=tuple(c for c in state.get_active(ident).active if c.criteria is None)
            codes={c.code for c in active}
            facts.update({prefix+code:code in codes for code in state._definitions})
            return [asdict(c) for c in active]
        actor_conditions=conditions(actor_id,"ACTOR_CONDITION.")
        target_conditions=conditions(target_id,"TARGET_CONDITION.")
        baseline=tuple((op,engine.provider.strength_modifier(actor,op).amount,
                        engine.provider.strength_modifier(actor,op).source_id) for op in OPS)
        relation=None
        if target_id is not None:
            try:
                r=engine.spatial_provider.get_facts(actor_id,target_id)
                relation={"distance_ft":r.distance_ft,"melee_eligible":r.melee_eligible,"line_of_sight":r.has_line_of_sight}
                facts["TARGET_MELEE_ELIGIBLE"]=r.melee_eligible
                facts["TARGET_LINE_OF_SIGHT"]=r.has_line_of_sight
            except Exception:
                # Unknown geometry remains unknown, never a fabricated false.
                pass
        # Source/weapon/condition data are immutable projections of current
        # combat state. No global state version invalidation after every hit.
        state={"weapon":weapon or engine._wielded_refs.get(actor_id,actor.selected_weapon_ref),"action":action,
               "target_identity":target_id,"target_source":(target.source_ref,roles.get(target_id),
                   tuple((b.source_id,b.source_version) for b in bundles if target_id in b.actor_ids)) if target else None,
               "actor_conditions":actor_conditions,"target_conditions":target_conditions,
               "group_alive":[i for i,a in engine._actors.items() if a.group_id==actor.group_id and actor.group_id is not None and not engine._is_dead(i)],
               "environment":{"scene":self.plan.scene,"facts":dict(self.plan.facts)},
               "relation":relation,"baseline":baseline,
               "sources":[(b.source_id,b.source_version) for b in own]}
        existing=self.standing.get(actor_id)
        standing=existing.effects if scope=="ROUND" and existing else ()
        return Subject(scope+":"+actor_id,actor_id,actor,target,bundles,facts,state,baseline,standing,self.plan.roles,
                       defenders,tuple(target_predicates.items()),tuple(group_predicates.items()))

    def _assess(self,scope,subjects,reason="NORMAL"):
        return self.agent.assess(scope,subjects,profile=self.engine.profile.profile_id,
            round_index=self.engine.round_index,assessment_reason=reason)

    @traced()
    def initialize(self):
        if self.standing:
            return
        subjects=tuple(self._subject(a.encounter_actor_id,"STANDING") for a in self.engine.definition.members)
        rows=self._assess("STANDING",subjects)
        self.standing={r.subject.actor_id:r for r in rows}

    def _refresh_standing(self,subject):
        old=self.standing.get(subject.actor_id)
        if old is None or old.stale(subject):
            row,=self._assess("STANDING",(subject,),"INVALIDATED_STANDING")
            self.standing[subject.actor_id]=row

    @traced("intents","targets")
    def prepare_round(self,intents,targets):
        self.initialize()
        actions={i.actor_id:i for i in intents}
        ids=tuple(a.encounter_actor_id for a in self.engine.definition.members
                  if not self.engine._is_dead(a.encounter_actor_id))
        for ident in ids:
            i=actions[ident]
            self._refresh_standing(self._subject(ident,"STANDING",weapon=i.weapon_ref))
        def prospective_target(ident):
            preference=targets.get(ident)
            if preference is not None or actions[ident].action=="HOLD":
                return preference
            # This is only a prospective modifier context, not a target choice
            # or a mutation of the accepted tactical declaration.
            eligible=self.engine.legal_intent_targets(actions[ident],prospective=True)
            ranked=[]
            for candidate in eligible:
                try:
                    relation=self.engine.spatial_provider.get_facts(ident,candidate)
                    ranked.append((relation.distance_ft,candidate))
                except Exception:
                    pass
            return min(ranked,key=lambda pair:pair[0])[1] if ranked else (eligible[0] if eligible else None)
        subjects=tuple(self._subject(ident,"ROUND",actions[ident].action,actions[ident].weapon_ref,
                                     prospective_target(ident)) for ident in ids)
        signature=tuple((s.actor_id,s.state,s.facts,s.standing) for s in subjects)
        if self.round_index==self.engine.round_index and self.round_signature==signature:
            return
        rows=self._assess("ROUND",subjects)
        self.round={r.subject.actor_id:r for r in rows}
        self.round_index=self.engine.round_index
        self.round_signature=signature

    @traced("command")
    def for_attack(self,command):
        engine=self.engine
        ident=command.actor_id
        if self.round_index!=engine.round_index or ident not in self.round:
            raise ModifierError("No accepted current round assessment")
        intent=engine._declared[ident]
        self._refresh_standing(self._subject(ident,"STANDING",weapon=intent.weapon_ref))
        current=self._subject(ident,"ROUND",intent.action,intent.weapon_ref,command.target_id)
        standing=self.standing[ident]
        row=self.round[ident]
        # A change affecting a row that cannot be evaluated by its explicit
        # predicates is an exceptional targeted assessment, not a routine batch.
        def newly_unassessed_conditions(old,new):
            # A known predicate may change without a call. Newly active source
            # instances with no captured predicate require a targeted decision.
            captured={k for e in (*old.effects,*new.standing) for k,_ in e.requires}
            for field,prefix in (("actor_conditions","ACTOR_CONDITION."),("target_conditions","TARGET_CONDITION.")):
                before=old.subject.state[field]
                for condition in new.state[field]:
                    if condition not in before and isinstance(condition,dict) and prefix+condition["code"] not in captured:
                        return True
            return False
        if (row.stale(current) or row.subject.standing!=current.standing
                or newly_unassessed_conditions(row,current)):
            row,=self._assess("ROUND",(current,),"MID_ROUND_REASSESSMENT")
            self.round[ident]=row
        effects=[]
        for scope,accepted in (("STANDING",standing),("ROUND",row)):
            for e in accepted.effects:
                if not e.active(current.facts):
                    continue
                if any(_overlap(e,x[0]) for x in effects):
                    raise ModifierError("Duplicate standing and round adjustment")
                effects.append((e,scope))
        if any(not -5<=sum(e.amount for e,_ in effects if e.operation==op)<=5 for op in OPS):
            raise ModifierError("Combined additional modifier out of range")
        ctx=ModifierContext(command.command_id,"MELEE_ATTACK",ident,command.target_id,
            current.actor.group_id,engine.definition.encounter_id,engine.version,engine.profile.profile_id,
            tuple(current.facts.items()),tuple(b for b in current.bundles if ident in b.actor_ids or command.target_id in b.actor_ids),
            self.plan.roles,scene_narrative=self.plan.scene,
            action_narrative="Verified standing and round assessments",round_index=engine.round_index,
            baseline_modifiers=current.baseline,attacker=current.actor,target=current.target)
        contributions=tuple(ModifierContribution(e.operation,e.amount,e.source_id,e.source_excerpt,
            tuple(k for k,v in e.requires if v),"batch-"+hashlib.sha256(
                (e.operation+e.source_id+e.source_excerpt).encode()).hexdigest()[:24])
            for e,_ in effects)
        decision=ModifierDecision(ctx,"APPLY" if contributions else "NO_MODIFIER",
            "Validated standing plus current round assessment",contributions,contract="batch-v1")
        return validate_modifier_decision(decision)


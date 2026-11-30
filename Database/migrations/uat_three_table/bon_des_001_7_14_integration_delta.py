"""BON PR39 targeted integration delta; owner read-only SELECT smoke, not a new reader permissions test."""
import sys, subprocess
from pathlib import Path
from dataclasses import replace
SHA="8a3381ea86e3f4eaebca6584a2e541c41a96bdaa"
ROOT=Path.cwd()
def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT,text=True).strip()
if not __debug__ or git("rev-parse","HEAD")!=SHA or git("status","--porcelain","--untracked-files=no"):
    raise SystemExit("BLOCKED: clean exact PR39 checkout with assertions required")
sys.path.insert(0,str(ROOT))
from aidm.saving_throws import SaveActor, SaveContext, SaveGuidance, SaveRequest, SaveCategory
from aidm.combat.fixtures import canonical_three_vs_three
from aidm.combat.engine import CombatEngine, CombatCommand, SurpriseKind, SurpriseResult, canonical_dice_kit
from aidm.combat.dice import FixedRollSource, DiceRoller
from aidm.combat.rules_reference import RuleProfile, FLAIL_RULE, PrototypeReferenceProvider
from aidm.combat.condition_bridge import VerifiedConditionEffect
from aidm.combat.condition_runtime import CombatConditionRuntime
from aidm.timekeeping.clock import GameClock, ClockEventAuthority, MENTZER_BASIC_1983
from aidm.catalogue import SqlServerReader
from aidm.hit_chart_repository import load_monster_hit_chart
import pyodbc

opens=[]
def factory():
    opens.append(1)
    return pyodbc.connect("DRIVER={ODBC Driver 17 for SQL Server};SERVER=PEQUOD;DATABASE=DnD;Trusted_Connection=yes;",timeout=5,autocommit=False)
chart=load_monster_hit_chart(SqlServerReader(factory),record_date="2026-11-29")
assert chart.approved and len(chart.rolls)==224 and len(opens)==1

# One actual monster attack plus a synthetic authorised condition on the hit.
# No real poison/spell implementation is asserted.
class Rules:
    def effect_for_hit(self,event,clock):
        assert event.actor_id=="orc-01" and event.details["target_id"]=="evro"
        eid=f"{event.encounter_id}:event:{event.seq}"
        return VerifiedConditionEffect(eid,"evro","NAUSEATED","APPLY",eid+":instance",
            "bon.delta.synthetic","bon.delta.profile",source_actor_id=event.actor_id,
            applied_at_game_seconds=clock.elapsed_game_seconds,expiry_at_game_seconds=20,rule_verified=True)
class Policy:
    def propose_condition(self,*,candidate,original_player_text,trace_id):
        return candidate
d=canonical_three_vs_three().encounter
force=d.opposing_forces[0]
mob=replace(force.side.members[0],monster_hd_ref="2*",display_name="Synthetic HD2 chart test")
force=replace(force,side=replace(force.side,members=(mob,*force.side.members[1:])))
d=replace(d,opposing_forces=(force,))
profile=RuleProfile(house_rule_overlays=(FLAIL_RULE,),fixture_loadout_confirmed=True)
authority=ClockEventAuthority()
clock=GameClock.create_clock("bon-0714-delta",MENTZER_BASIC_1983,authority)
runtime=CombatConditionRuntime(d,clock=clock,clock_authority=authority,rules=Rules(),proposal_policy=Policy())
src=FixedRollSource([1,6,16,2,12])
e=CombatEngine(d,surprise=SurpriseResult(SurpriseKind.NONE,d.encounter_id,"ENCOUNTER_AGENT","bon-scene",profile.profile_id),
    roller=DiceRoller(src),dice=canonical_dice_kit(d),profile=profile,session_id="bon-hit-delta",
    provider=PrototypeReferenceProvider(chart),condition_runtime=runtime)
dec=e.next_decision()
assert dec.actor_id=="orc-01"
res=e.submit(CombatCommand("bon-hit-delta",e.session_id,dec.actor_id,dec.version,dec.token,"ATTACK_MELEE","evro"))
j=[x.details for x in e.journal() if x.kind=="MELEE_RESOLVED"][-1]
assert j["needed_hit"]==16 and j["defender_ac"]==2 and j["hit_table_rule_ref"]==chart.lookup("2*",2)[1]
assert res["hit"] is True and src.cursor==4 and e.snapshot()["hp"]["evro"]==6
assert runtime.conditions.get_active("evro").active[0].code=="NAUSEATED"
assert not runtime.conditions.get_active("alho").active
before=e.snapshot()
ctx=SaveContext(e.session_id,"bon-save-delta","bon-save-correlation",profile.profile_id,e.version,
    "Synthetic trap exposure", (SaveActor("evro","human.fighter.1"),),
    (SaveGuidance("bon.delta.trap","Synthetic trap: save against poison."),))
q=SaveRequest(ctx,"evro","human.fighter.1",SaveCategory.DEATH_RAY_POISON,"bon.delta.trap","Synthetic test exposure")
receipt=e.saving_throws.resolve(q)
assert receipt.threshold.target==12 and receipt.raw_roll.face==12 and receipt.success is True
assert e.saving_throws.resolve(q) is receipt and src.cursor==5
assert e.snapshot()==before and len(opens)==1
print("BON PR39 DELTA PASS: approved chart read once; HD2* AC2 threshold16, hit/HP; verified synthetic condition and shared save threshold12/replay in same engine; no further SQL.")

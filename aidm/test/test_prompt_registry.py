"""DES-042.3 package and compatibility tests, no paid provider calls."""
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

import pytest

from aidm import prompt_registry
from aidm.prompt_registry import (load_registry, registry, instructions_for, fragment_for,
                                  PromptResourceError, TASK_IDS)
from aidm.telemetry import UNAVAILABLE

ROOT = Path(__file__).resolve().parents[2]
BASE = "21b88b5bd93afb25ecb0d42adfbc27edd00aa832"
# Preserve the original exact parity proof and explicitly pin the new DM text.
PRE_CONVERSATION_FIX = "05021b5ff8cf660591ad29388ac8eb2233853e74"
DM_CONVERSATION_HASH = "257dc6a414a6b52a7c40ef1646395ad4bd4d3b5b543bd303cf3e2886933a7e5f"
DM_LEGACY_SCHEMA_HASH = "e962a88037167ae41c40664aea1bc6d5fcb3f1b43f12ae2272a2989ac007cbc6"
DM_STATISTIC_SELECTION_SCHEMA_HASH = "80d1f485acf5b0be3651e32661e5151ceb24b50731289505bb2c65fbf5b754a1"
CB_INDEPENDENT_PLAN_HASH = "e069e19f190cf1c76f50fdb71e7af2beaf00bd43e6b4b85f065342807e65f649"
CB_HUMAN_PLAN_HASH = "7d84e93df849f4388ff25fdd15b56e8d454380c6ccb3d8cc502d7c6191b7aea0"
CB_MODIFIER_BATCH_HASH = "4d23cfc01949508d2ac966c0a2a6f9a6c9d1c70e2654d9934838551d931b00cf"


def test_the_approved_effect_prompt_is_exactly_the_text_the_owner_approved():
    """DES-006.3: 1.0.0 is the 0.5.0 text that BON tested live at 9b69382. 1.1.0 adds plain sense, as the owner directed on
    30 December 2026 (DES-001.4.2). Any other change needs a new approval."""
    binding = registry().require_task("CB-10")
    assert (binding.revision, binding.prompt.revision) == ("1.1.0", "1.1.0")
    assert sha256(instructions_for("CB-10").encode()).hexdigest() == (
        "a92df4beb72c7a5239d42c5009e188148707c371e8f7018e432297fd4860b965")


def test_a_proposed_prompt_is_readable_for_review_and_refused_for_live_use(pack, monkeypatch):
    def propose(manifest):
        for row in manifest["resources"]:
            if row["allowed_tasks"] == ["CB-10"]:
                row["status"] = "proposed"
    edit_manifest(pack, propose)
    with pytest.raises(PromptResourceError, match="RESOURCE_METADATA"):
        load_registry(pack)                             # an approved id may not be marked proposed
    monkeypatch.setattr(prompt_registry, "TASK_IDS", TASK_IDS - {"CB-10"})
    monkeypatch.setattr(prompt_registry, "PROPOSED_TASK_IDS", prompt_registry.PROPOSED_TASK_IDS | {"CB-10"})
    proposed = load_registry(pack)
    monkeypatch.setattr(prompt_registry, "registry", lambda: proposed)
    assert prompt_registry.proposed_instructions("CB-10") == proposed.proposed["CB-10"].rendered
    with pytest.raises(PromptResourceError, match="PROMPT_NOT_APPROVED"):
        prompt_registry.instructions_for("CB-10")
    with pytest.raises(PromptResourceError, match="UNKNOWN_TASK"):
        prompt_registry.proposed_instructions("CB-01")


SPELL_TEXTS = (("CB-11", "casting_guidance"), ("CB-01", "spell_contract"), ("CB-01", "active_effects_contract"),
               ("CB-02", "active_effects_contract"), ("DM-01", "spell_contract"),
               ("DM-01", "influence_contract"))


def test_the_spell_texts_wait_for_the_owners_approval():
    """DES-001.4.2: CB-11 and the texts that let the other prompts speak about magic are proposed, so no live path has them."""
    assert not prompt_registry.is_approved("CB-11") and prompt_registry.is_approved("CB-10")
    with pytest.raises(PromptResourceError, match="PROMPT_NOT_APPROVED"):
        instructions_for("CB-11")
    assert "Read one spell together with the approved texts" in prompt_registry.proposed_instructions("CB-11")
    for task, name in SPELL_TEXTS:
        with pytest.raises(PromptResourceError, match="PROMPT_NOT_APPROVED"):
            fragment_for(task, name)
        assert len(prompt_registry.proposed_fragment(task, name)) > 200
    with pytest.raises(PromptResourceError, match="UNKNOWN_FRAGMENT"):
        prompt_registry.proposed_fragment("CB-01", "nonsense")


def test_exact_source_prompt_hashes_and_active_resource_identity():
    oracle = json.loads(Path(__file__).with_name("prompt_parity_baseline.json").read_text(encoding="utf-8"))
    assert oracle["source_sha"] == BASE
    assert set(oracle["instruction_sha256"]) == TASK_IDS - {"CB-10"}      # younger than the baseline; pinned below
    r = registry()
    for task, expected in oracle["instruction_sha256"].items():
        b = r.require_task(task)
        text = instructions_for(task)
        if task == "DM-01":
            assert b.revision == "1.19.0" and b.prompt.revision == "1.12.0"
            assert sha256(fragment_for(task,"weapon_switch_contract").encode()).hexdigest() == "ea8edf7d58849c74a878d04c3cc4327d61589bbff23e6c1fcd945eddd30d52ac"
            assert "SELECTED-PC NPC STANDING-ORDER EXCEPTION" in fragment_for(task,"npc_order_contract")
            expected = DM_CONVERSATION_HASH
        elif task == "CB-01":
            assert b.revision == "1.19.0" and b.prompt.revision == "1.10.0"
            assert "latest original_player_text" in fragment_for(task,"movement_contract")
            assert "ordinary melee attack against a distant target" in fragment_for(task,"movement_contract")
            assert "plain attack is stationary" not in fragment_for(task,"movement_contract")
            expected = CB_HUMAN_PLAN_HASH
        if task == "CB-06":
            assert b.revision == "1.5.0" and b.prompt.revision == "1.5.0"
            expected = CB_MODIFIER_BATCH_HASH
        if task == "CB-02":
            assert b.revision == "1.21.0" and b.prompt.revision == "1.10.0"
            expected = CB_INDEPENDENT_PLAN_HASH       # DES-018.2.3: the instruction bytes are untouched; the NPC light
            assert "attack_eligible_pre_move_ids" in text    # contract travels as a lit-encounter-only context fragment
            assert set(b.fragments) == {"npc_light_contract", "active_effects_contract"} and not b.repair_skills
            assert "light_commands" not in text and "npc_light_contract" not in text
            assert fragment_for(task, "npc_light_contract").startswith("AUTONOMOUS LIGHT HANDLING")
            assert "Chaotic alignment alone" in text
            assert "primary tactical objective" in text and "observed_melee_contacts" in text
            assert "own_previous_round" in text
            assert "reposition_options" in text
            assert "attack_in_range" in text
            assert "target_only" in text
        if task == "CB-01":
            assert "approach_options" in fragment_for(task,"movement_contract")
            assert "target_only" in fragment_for(task,"movement_contract")
        assert sha256(text.encode("utf-8")).hexdigest() == expected
        assert text == b.rendered and b.resource.kind == "binding"
        assert text != b.prompt.text and "[[AIDM:" in b.prompt.text
        assert "[[AIDM:" not in text and "<!-- AIDM:" not in text
        assert b.persona.kind == "persona"
        receipt = r.telemetry(task,text,b.response_contract)
        assert receipt["task_prompt"].sha256 == sha256(b.prompt.text.encode()).hexdigest()
        assert receipt["instruction_origin"] == "RESOURCE"
        assert (receipt["persona"] is None) == (task=="CB-09")
        assert bool(receipt["skills"]) == (task!="CB-04")
        assert all(c.identity() in receipt["fragments"] for c in b.components)
        with pytest.raises(PromptResourceError,match="INSTRUCTION_MISMATCH"):
            r.telemetry(task,text+" ",b.response_contract)
        with pytest.raises(PromptResourceError,match="RESPONSE_CONTRACT_MISMATCH"):
            r.telemetry(task,text,"unknown")
    for name, expected in oracle["fragment_sha256"].items():
        task = "CB-08" if name == "repair_contract" else "CB-07"
        assert sha256(fragment_for(task,name).encode()).hexdigest() == expected
    with pytest.raises(PromptResourceError,match="UNKNOWN_TASK"):
        r.require_task("arbitrary")
    with pytest.raises(PromptResourceError,match="UNKNOWN_FRAGMENT"):
        r.fragment("CB-06","repair_contract")
    with pytest.raises(TypeError):
        r.tasks["arbitrary"] = None
    assert registry() is r
    assert r.require_task("CB-01").components[0] == r.require_task("CB-02").components[0]
    assert r.require_task("CB-03").components[0] == r.require_task("CB-05").components[0]
    assert r.require_task("CB-07").components == r.require_task("CB-08").components


@pytest.fixture
def pack(tmp_path):
    root = tmp_path/"resources"
    shutil.copytree(ROOT/"aidm/resources",root)
    return root


def edit_manifest(root, fn):
    path=root/"manifest.json"
    m=json.loads(path.read_bytes())
    fn(m)
    path.write_bytes(json.dumps(m).encode())


def change_binding(root, fn):
    path=root/"tasks/dm/combat-conversation.json"
    obj=json.loads(path.read_bytes())
    fn(obj)
    raw=json.dumps(obj).encode()
    path.write_bytes(raw)
    edit_manifest(root, lambda m: next(r for r in m["resources"]
                  if r["id"]=="BIND-DM-01").update(sha256=sha256(raw).hexdigest()))


@pytest.mark.parametrize("fault",[
    "missing-manifest","invalid-json","duplicate-json","schema","missing-file",
    "wrong-hash","duplicate-id","duplicate-path","wrong-revision","traversal",
    "absolute","deprecated","invalid-utf8","oversize","dangling","cycle",
    "wrong-role","wrong-tool","wrong-context","wrong-response","wrong-operation","wrong-composition","unknown-skill",
    "missing-task","wrong-fragment","duplicate-binding-key",
    "unknown-component","missing-component","extra-component","unauthorized-component","invalid-variant"
])
def test_invalid_resource_set_rejected_before_any_agent_call(pack,fault):
    manifest=pack/"manifest.json"
    prompt=pack/"tasks/dm/combat-conversation.md"
    if fault=="missing-manifest":
        manifest.unlink()
    elif fault=="invalid-json":
        manifest.write_bytes(b"not json")
    elif fault=="duplicate-json":
        manifest.write_bytes(b'{"schema_revision":1,"schema_revision":1}')
    elif fault=="schema":
        edit_manifest(pack,lambda m:m.update(schema_revision=2))
    elif fault=="missing-file":
        prompt.unlink()
    elif fault=="wrong-hash":
        prompt.write_bytes(prompt.read_bytes()+b" ")
    elif fault=="duplicate-id":
        edit_manifest(pack,lambda m:m["resources"].append(dict(m["resources"][0],revision="2.0.0")))
    elif fault=="duplicate-path":
        edit_manifest(pack,lambda m:m["resources"].append(dict(m["resources"][0],id="OTHER")))
    elif fault=="wrong-revision":
        edit_manifest(pack,lambda m:next(r for r in m["resources"] if r["id"]=="TASK-DM-01").update(revision="2.0.0"))
    elif fault in ("traversal","absolute"):
        edit_manifest(pack,lambda m:m["resources"][0].update(path="../other" if fault=="traversal" else "/other"))
    elif fault=="deprecated":
        edit_manifest(pack,lambda m:m["resources"][0].update(status="deprecated"))
    elif fault=="invalid-utf8":
        prompt.write_bytes(b"\xff")
    elif fault=="oversize":
        prompt.write_bytes(b"x"*(128*1024+1))
    elif fault in ("dangling","cycle"):
        edit_manifest(pack,lambda m:m["resources"][0].update(dependencies=[
            "MISSING@1.0.0" if fault=="dangling" else m["resources"][0]["id"]+"@"+m["resources"][0]["revision"]]))
    elif fault=="wrong-role":
        change_binding(pack,lambda b:b.update(persona="PER-02@1.0.0"))
    elif fault=="wrong-tool":
        change_binding(pack,lambda b:b.update(model_tools=["arbitrary"]))
    elif fault=="wrong-context":
        change_binding(pack,lambda b:b.update(context_contract="arbitrary"))
    elif fault=="wrong-response":
        change_binding(pack,lambda b:b.update(response_contract="wrong-contract"))
    elif fault=="wrong-operation":
        change_binding(pack,lambda b:b.update(host_operations=["ARBITRARY_EXECUTION"]))
    elif fault=="wrong-composition":
        change_binding(pack,lambda b:b.update(composition="activate-personas"))
    elif fault=="unknown-skill":
        change_binding(pack,lambda b:b.update(skills=["MISSING@1.0.0"]))
    elif fault=="missing-task":
        edit_manifest(pack,lambda m:m.update(resources=[r for r in m["resources"] if r["id"]!="BIND-DM-01"]))
    elif fault=="wrong-fragment":
        change_binding(pack,lambda b:b.update(compatibility_fragments={"x":"FRAG-REPAIR-CONTRACT@1.0.0"}))
    elif fault=="unknown-component":
        change_binding(pack,lambda b:b["components"].update(PERSONA="UNKNOWN"))
    elif fault=="missing-component":
        change_binding(pack,lambda b:b["components"].pop("PERSONA"))
    elif fault=="extra-component":
        change_binding(pack,lambda b:b["components"].update({"SK-02":"MELEE-BASELINE"}))
    elif fault=="unauthorized-component":
        # Even an integrity-valid reviewed resource cannot select a skill
        # outside the binding's allowlist.
        raw=prompt.read_bytes().replace(b"[[AIDM:SK-03]]",b"[[AIDM:SK-02]]")
        prompt.write_bytes(raw)
        edit_manifest(pack,lambda m:next(r for r in m["resources"]
                      if r["id"]=="TASK-DM-01").update(sha256=sha256(raw).hexdigest()))
        def swap(b):
            b["components"]["SK-02"]=b["components"].pop("SK-03")
        change_binding(pack,swap)
    elif fault=="invalid-variant":
        path=pack/"personas/dm.md"
        raw=path.read_bytes()+b"unparsed text"
        path.write_bytes(raw)
        edit_manifest(pack,lambda m:next(r for r in m["resources"]
                      if r["id"]=="PER-01").update(sha256=sha256(raw).hexdigest()))
    else:
        path=pack/"tasks/dm/combat-conversation.json"
        raw=b'{"task_id":"DM-01","task_id":"DM-01"}'
        path.write_bytes(raw)
        edit_manifest(pack,lambda m:next(r for r in m["resources"] if r["id"]=="BIND-DM-01").update(sha256=sha256(raw).hexdigest()))
    with pytest.raises(PromptResourceError):
        load_registry(pack)


def test_symlink_or_path_escape(pack,tmp_path):
    path=pack/"tasks/dm/combat-conversation.md"
    external=tmp_path/"external.md"
    external.write_bytes(path.read_bytes())
    path.unlink()
    try:
        path.symlink_to(external)
    except OSError:
        # Windows CI may disable creating symlinks; traversal and absolute
        # paths are independently rejected above. No skipped test.
        return
    with pytest.raises(PromptResourceError,match="RESOURCE_PATH_ESCAPE"):
        load_registry(pack)


def test_packaged_resource_bytes_from_zip_not_cwd(tmp_path):
    archive=tmp_path/"package.zip"
    with zipfile.ZipFile(archive,"w") as z:
        for path in (ROOT/"aidm/resources").rglob("*"):
            if path.is_file():
                z.write(path,path.relative_to(ROOT).as_posix())
    with zipfile.ZipFile(archive) as z:
        packed=load_registry(zipfile.Path(z,"aidm/resources/"))
        assert packed.resource_set == registry().resource_set
        assert all(packed.instructions(t)==instructions_for(t) for t in TASK_IDS)


def test_offline_exact_baseline_wire_parity(tmp_path):
    # Canonical CI fetches history, and the baseline is an immutable ancestor.
    # The checked-out comparison code runs in both source packages, with
    # identical fixed transport responses. No network/model calls are made.
    def package(revision, name):
        archive=tmp_path/(name+".zip")
        subprocess.run(["git","archive","--format=zip","-o",str(archive),revision],
                       cwd=ROOT,check=True,capture_output=True)
        target=tmp_path/name
        with zipfile.ZipFile(archive) as z:
            z.extractall(target)
        return target
    original=package(BASE,"original")
    candidate=package("HEAD","candidate")
    script=ROOT/"scripts/capture_prompt_parity.py"
    def capture(source):
        env={**os.environ,"PYTHONHASHSEED":"0","AIDM_MODE":"test","AIDM_LIVE_LLM":"0"}
        p=subprocess.run([sys.executable,"-B",str(script),str(source)],cwd=source,
                         env=env,check=True,capture_output=True,text=True,encoding="utf-8")
        return json.loads(p.stdout)
    historical=package(PRE_CONVERSATION_FIX,"pre-conversation-fix")
    before, prior, after=capture(original),capture(historical),capture(candidate)
    assert before == prior  # DES-042.3 historical exact wire parity unchanged.
    assert set(before)==set(after) and len(before)==19
    dm_changed = {"EV-DM-01", "EV-DM-02", "EV-DM-01-repair", "DM-01-stats"}
    cb_changed = {"EV-PLAN-01", "EV-PLAN-01-repair"}
    independent_changed = {"EV-PLAN-02", "EV-PLAN-02-repair"}
    # Owner-authorised CB-06 batch instructions; legacy mode retains exact schema/input/outcome.
    modifier_changed = {"EV-MOD-01","EV-MOD-01-repair"}
    changed = dm_changed | cb_changed | independent_changed | modifier_changed
    for name in before:
        if name == "EV-MORALE-01-retry":
            # DES-014.1.2 explicitly replaces the historical CB-08 retry
            # packet after a missing transport response with exact clean
            # CB-07 wire replay. Preserve the original request and outcome.
            old, new = before[name], after[name]
            assert old["outcome"] == new["outcome"]
            assert len(old["calls"]) == len(new["calls"]) == 2
            assert old["calls"][0] == new["calls"][0]
            assert old["calls"][0] != old["calls"][1]
            assert new["calls"][0] == new["calls"][1]
            continue
        if name not in changed:
            assert before[name] == after[name]
            continue
        old, new = before[name], after[name]
        assert old["outcome"] == new["outcome"]
        assert len(old["calls"]) == len(new["calls"])
        for a, b in zip(old["calls"], new["calls"]):
            assert a["wire_sha256"] != b["wire_sha256"]
            assert b["instructions_sha256"] == (DM_CONVERSATION_HASH if name in dm_changed
                                                else CB_HUMAN_PLAN_HASH if name in cb_changed
                                                else CB_MODIFIER_BATCH_HASH if name in modifier_changed else CB_INDEPENDENT_PLAN_HASH)
            excluded = {"wire_sha256", "instructions_sha256"}
            if name in dm_changed:
                # DES-004.3.12 deliberately separates advisory citations
                # from explicit statistic rendering requests. Pin the exact
                # new structured contract, not an unrestricted schema change.
                assert a["schema_sha256"] == DM_LEGACY_SCHEMA_HASH
                assert b["schema_sha256"] == DM_STATISTIC_SELECTION_SCHEMA_HASH
                excluded.add("schema_sha256")
            if name in cb_changed:
                # Legal target labels are an intentional human-plan context change.
                excluded.add("input_sha256")
            assert {k:v for k,v in a.items() if k not in excluded} == {
                k:v for k,v in b.items() if k not in excluded}
    assert sum(len(r["calls"]) for r in after.values())==26
    # Compare the actual source package with the current loaded set; then
    # prove a missing resource blocks the real legacy invocation before
    # transport, rather than falling back to inline instructions.
    packed=load_registry(candidate/"aidm/resources")
    assert packed.resource_set==registry().resource_set
    (candidate/"aidm/resources/tasks/dm/combat-conversation.md").unlink()
    code = """
from aidm.prompt_registry import PromptResourceError
def forbidden(*args):
    raise AssertionError("TRANSPORT_MUST_NOT_RUN")
try:
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    policy=OpenAIResponsesPolicy(api_key="offline",model="offline",transport=forbidden)
    policy.propose(player_text="hold",actor_id="alho",allowed_targets=("orc-01",))
except PromptResourceError:
    print("MISSING_RESOURCE_BLOCKED")
else:
    raise AssertionError("Missing resource accepted")
"""
    p=subprocess.run([sys.executable,"-B","-c",code],cwd=candidate,
                     env={**os.environ,"AIDM_MODE":"test","AIDM_LIVE_LLM":"0"},
                     check=True,capture_output=True,text=True,encoding="utf-8")
    assert "MISSING_RESOURCE_BLOCKED" in p.stdout


def test_actual_provider_telemetry_identity(monkeypatch):
    from aidm.combat.live_policy import OpenAIResponsesPolicy
    from aidm.combat.round_agent import CombatRoundAgent
    from aidm.telemetry import WorkflowTelemetry
    captured=[]
    original=WorkflowTelemetry.model_call
    def intercept(self,task,request,*args,**kwargs):
        captured.append((task,request))
        return original(self,task,request,*args,**kwargs)
    monkeypatch.setattr(WorkflowTelemetry,"model_call",intercept)
    def transport(*args):
        return {"output":[{"type":"message","content":[{"type":"output_text","text":'{"kind":"HOLD","target_id":null}'}]}]}
    policy=OpenAIResponsesPolicy(api_key="offline",model="offline",transport=transport)
    assert CombatRoundAgent.from_live_policy(policy).propose(player_text="hold",actor_id="alho",
         allowed_targets=("orc-01",))==("HOLD",None)
    assert len(captured)==1
    task,request=captured[0]
    row=task.fields()
    assert row["task"]=="CB-03" and row["instruction_origin"]=="RESOURCE"
    assert row["resource_set"]==registry().resource_set.fields()
    assert row["task_binding"]["id"]=="BIND-CB-03" and row["task_prompt"]["id"]=="TASK-CB-03"
    b=registry().require_task("CB-03")
    assert row["task_prompt"]["sha256"]==sha256(b.prompt.text.encode()).hexdigest()
    assert request.instructions==b.rendered
    assert row["persona"]["id"]=="PER-02"
    assert [x["id"] for x in row["skills"]]==["SK-03"]
    assert row["fragments"]==[c.identity().fields() for c in b.components]


def test_multi_task_adapters_select_bound_resources(monkeypatch):
    from aidm.combat import round_agent, party_plan, modifiers
    from aidm.combat.test.test_round_agent import QueueRuntime
    from aidm.combat.condition_runtime import ConditionIntent
    from braider import ModelTarget
    selected=[]
    def selecting(task):
        selected.append(task)
        return instructions_for(task)
    for module in (round_agent,party_plan,modifiers):
        monkeypatch.setattr(module,"instructions_for",selecting)
    target=ModelTarget("fake","model")
    runtime=QueueRuntime('{"kind":"HOLD","target_id":null}',
                         '{"actor_id":"alho","condition_code":"POISONED","operation":"APPLY","source_rule_ref":"test"}',
                         '{"narration":"Alho holds."}')
    agent=round_agent.CombatRoundAgent(runtime=runtime,model_target=target)
    assert agent.propose(player_text="hold",actor_id="alho",allowed_targets=("orc-01",))==("HOLD",None)
    candidate=ConditionIntent("alho","POISONED","APPLY","test")
    assert agent.propose_condition(candidate=candidate,original_player_text="condition",trace_id="test")==candidate
    assert agent.narrate(verified_events=("Alho holds.",))=="Alho holds."
    from aidm.combat.test.test_party_plan import plan, HOLD
    p=party_plan.PartyPlanAgent(runtime=QueueRuntime(json.dumps(plan(HOLD)),json.dumps(plan(HOLD))),model_target=target)
    for operation in ("HUMAN","INDEPENDENT"):
        p.propose_plan(operation=operation,text="hold",context={},repair_reason=None,trace_id="test")
    from aidm.evaluation.cases import _morale_context, expected_reply
    m=modifiers.LegacyModelModifierAgent(runtime=QueueRuntime("not-json",json.dumps(expected_reply("EV-MORALE-01"))),
                                         model_target=target,max_attempts=2)
    assert m.interpret(_morale_context()).status=="APPLY"
    assert selected==["CB-03","CB-04","CB-05","CB-01","CB-02","CB-07","CB-08"]


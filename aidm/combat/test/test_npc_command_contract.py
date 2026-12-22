"""DES-004.3.13 — proposal shape, scope and authority regression."""
import json
from copy import deepcopy

import pytest

from aidm.dm.combat_queries import (DecisionError, NPC_COMMAND_ROUND_SCHEMA,
    NpcOrderUpdate, validate_decision)


def packet():
    facts = {
        "active_speaker":{"actor_id":"pc-a","name":"A"},
        "available_npc_speakers":[{"actor_id":"retainer-b","name":"B"},
                                  {"actor_id":"other-c","name":"C"}],
        "npc_order_context":{
            "commandable_npcs":[{"actor_id":"retainer-b","name":"B","standing_order":None}],
            "known_actor_ids":["pc-a","retainer-b","other-c"]}}
    result = {"route":"NPC_ORDER","answer":"Understood.","evidence":[],
        "statistic_refs":[],"intent_updates":[],"reply_actor_id":"retainer-b",
        "npc_order":{"npc_actor_id":"retainer-b","operation":"SET","quote":"keep me safe",
                     "orders":"Guard A.","referenced_actor_ids":["pc-a"]}}
    return facts,result


def test_npc_order_contract_exact_actor_refs():
    facts,result=packet()
    decision=validate_decision(json.dumps(result),facts)
    assert decision.npc_order==NpcOrderUpdate("retainer-b","SET","keep me safe","Guard A.",("pc-a",))
    assert decision.intent_updates is None
    assert "npc_order" in NPC_COMMAND_ROUND_SCHEMA["required"]
    result["npc_order"].update(operation="CLEAR",orders=None,referenced_actor_ids=[])
    assert validate_decision(json.dumps(result),facts).npc_order.operation=="CLEAR"


@pytest.mark.parametrize("change",[
    {"npc_actor_id":"other-c"}, {"operation":"DELETE"},
    {"referenced_actor_ids":["hidden"]}, {"referenced_actor_ids":["pc-a","pc-a"]},
    {"quote":""}, {"orders":None}, {"operation":"CLEAR"},
    {"orders":"x"*801}, {"commander_actor_id":"pc-a"},
])
def test_malformed_proposals_fail_closed(change):
    facts,result=packet()
    result["npc_order"].update(change)
    with pytest.raises(DecisionError):
        validate_decision(json.dumps(result),facts)


def test_unauthorised_and_mixed_orders_fail_closed():
    facts,result=packet()
    for modifications in (
        {"reply_actor_id":"other-c","npc_order":{**result["npc_order"],"npc_actor_id":"other-c"}},
        {"intent_updates":[{"actor_id":"pc-a"}]},
        {"statistic_refs":["stat:pc-a:ac"]},
        {"route":"ACTION"},
    ):
        with pytest.raises(DecisionError):
            validate_decision(json.dumps({**result,**modifications}),facts)
    without_scope=deepcopy(facts)
    without_scope.pop("npc_order_context")
    with pytest.raises(DecisionError):
        validate_decision(json.dumps(result),without_scope)
    without_scope=deepcopy(facts)
    without_scope["npc_order_context"]["commandable_npcs"]=[]
    with pytest.raises(DecisionError):
        validate_decision(json.dumps(result),without_scope)

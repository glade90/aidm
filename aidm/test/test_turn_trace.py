"""HTML trace acceptance at existing local HTTP and provider boundaries.

Transport doubles here verify capture fidelity and privacy, not LLM reasoning.
"""
import json
from pathlib import Path

from aidm.turn_trace import traced,trace_turn
from aidm.combat.live_policy import OpenAIResponsesPolicy
from aidm.provider_audit import audit_turn,provider_task,domain_validation


def test_html_turn_trace_actual_provider_transport_and_deterministic_call(tmp_path):
    root=tmp_path/"private"
    original="Use <script>not markup</script>"
    calls=[]
    def transport(body,key,timeout):
        calls.append(json.loads(body))
        return {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":"observed response"}]}]}
    policy=OpenAIResponsesPolicy(api_key="private-key-test",model="fixture-model",transport=transport)
    @traced("value")
    def deterministic(value):
        return {"length":len(value),"big":"z"*1500}
    with trace_turn("turn-off",False,root=root):
        assert deterministic("off")["length"]==3
    assert not root.exists()
    with trace_turn("turn-on",True,secret="private-key-test",root=root):
        assert deterministic(original)["length"]==len(original)
        with audit_turn("turn-on","req-1"):
            with provider_task("INTERPRET"):
                result=policy._invoke(instructions="actual instruction",input_text=original)
            domain_validation("PASSED","DM_ROUTE")
        assert result=="observed response"
    assert len(calls)==1
    report=next(root.glob("*.html")).read_text(encoding="utf-8")
    assert 'href="#step-0"' in report and 'href="#step-1"' in report
    assert "deterministic" in report and "LLM DM-01" in report
    assert "actual instruction" in report and "observed response" in report
    assert "llm.debug.request" in report and "llm.debug.response" in report
    assert "Domain validation" in report and "<details>" in report
    assert "&lt;script&gt;" in report and "<script>" not in report
    assert "private-key-test" not in report

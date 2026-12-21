"""HTML trace acceptance at existing local HTTP and provider boundaries.

Transport doubles here verify capture fidelity and privacy, not LLM reasoning.
"""
import json
from pathlib import Path

from aidm.turn_trace import TraceArchive,TraceCompletion,traced,trace_turn,position_graphs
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
    archive=TraceArchive(root)
    with trace_turn("turn-on",True,secret="private-key-test",archive=archive,comment=original):
        assert deterministic(original)["length"]==len(original)
        with audit_turn("turn-on","req-1"):
            with provider_task("INTERPRET"):
                result=policy._invoke(instructions="actual instruction",input_text=original)
            domain_validation("PASSED","DM_ROUTE")
        assert result=="observed response"
    assert len(calls)==1
    with trace_turn("turn-second",True,archive=archive,comment="Second comment"):
        deterministic("second")
    directory=archive.default.path
    report=(directory/"comment-000001.html").read_text(encoding="utf-8")
    index=(directory/"index.html").read_text(encoding="utf-8")
    assert 'href="comment-000001.html"' in index and 'href="comment-000002.html"' in index
    assert "Second comment" not in report
    assert "Second comment" in (directory/"comment-000002.html").read_text(encoding="utf-8")
    assert "Command tabs" not in report
    assert "deterministic" in report and "LLM DM-01" in report
    assert "actual instruction" in report and "observed response" in report
    assert "llm.debug.request" in report and "llm.debug.response" in report
    assert "Domain validation" in report and "class=\"call llm\"" in report and "class='payload'" in report
    assert "&lt;script&gt;" in report and "<script>" not in report
    assert "private-key-test" not in report


def test_position_graph_uses_same_authoritative_frame_and_scale():
    row={"id":"p1","name":"Scout","kind":"actor","frame":("room","floor"),
         "x":2,"y":4,"z":0,"party":True,"dead":False,"d1":4,"d2":2,"angle":30}
    before={"version":1,"nodes":[row],"bounds":((0,0,0),(30,20,10)),"encounter":"battle"}
    after={**before,"version":2,"nodes":[{**row,"x":12}]}
    a,b=position_graphs(before,after)
    import re
    assert re.search(r'viewBox="([^"]+)"',a)[1]==re.search(r'viewBox="([^"]+)"',b)[1]
    assert re.search(r'cx="([^"]+)"',a)[1]!=re.search(r'cx="([^"]+)"',b)[1]
    assert "graph version 1" in a and "graph version 2" in b
    assert "Scout" in a and "Scout" in b
    assert "unavailable" in position_graphs(None,None)[0]


def test_live_trace_capability_incremental_nesting_and_redaction(tmp_path):
    key="a"*32
    archive=TraceArchive(tmp_path/"private")
    @traced("value")
    def child(value):
        return value
    @traced("value")
    def parent(value):
        child(value)
        live=archive.read_live(key,0)
        assert live["complete"] is False
        assert live["steps"][1]["parent"]==live["steps"][0]["id"]
        assert live["steps"][1]["depth"]==1
        assert "private-key-test" not in json.dumps(live)
        return live["revision"]
    with trace_turn("test",True,archive=archive,secret="private-key-test",live_key=key) as trace:
        assert archive.read_live("b"*32,0) is None
        cursor=parent("private-key-test")
        delta=archive.read_live(key,cursor)
        assert len(delta["steps"])==1 and delta["steps"][0]["label"].endswith("parent")
    assert archive.read_live(key,delta["revision"])["complete"] is True
    assert not archive.read_live(key,delta["revision"])["steps"]


def test_npc_graph_color_uses_role_not_name():
    row={"id":"any-npc","name":"Retainer","kind":"actor","frame":("room","floor"),
         "x":2,"y":4,"z":0,"party":True,"npc":True,"dead":False,"d1":4,"d2":2,"angle":0}
    snap={"version":1,"nodes":[row],"bounds":None,"encounter":"battle"}
    graph,_=position_graphs(snap,None)
    assert 'fill="#16805b"' in graph
    assert "green allied NPCs" in graph


def test_live_trace_graph_delta_retains_both_snapshots(tmp_path):
    archive=TraceArchive(tmp_path/"private")
    key="c"*32
    row={"id":"p1","name":"Scout","kind":"actor","frame":("room","floor"),
         "x":2,"y":4,"z":0,"party":True,"dead":False,"d1":4,"d2":2,"angle":0}
    before={"version":1,"nodes":[row],"bounds":((0,0,0),(30,20,10)),"encounter":"battle"}
    after={**before,"version":2,"nodes":[{**row,"x":12}]}
    with trace_turn("graph",True,archive=archive,live_key=key) as trace:
        with trace.lock:
            trace.before=before
            trace._touch()
            trace.graph_revision=trace.revision
        first=archive.read_live(key,0)
        assert "graph version 1" in first["graph_before"]
        assert "graph_after" not in first
        with trace.lock:
            trace.after=after
            trace._touch()
            trace.graph_revision=trace.revision
        delta=archive.read_live(key,first["revision"])
        assert "graph version 1" in delta["graph_before"]
        assert "graph version 2" in delta["graph_after"]
        assert delta["graph"]==delta["graph_after"]
        assert "graph" not in archive.read_live(key,delta["revision"])


def test_session_scoped_exports_are_immutable_and_payload_free(tmp_path):
    from zipfile import ZipFile
    import pytest
    archive=TraceArchive(tmp_path/"private")
    key="a"*32
    session,one=archive.reserve_for(key,"game")
    _,two=archive.reserve_for(key,"game")
    _,three=archive.reserve_for(key,"game")
    _,pending=archive.reserve_for(key,"game")
    for number in (three,one,two):
        with trace_turn(f"correlation-{number}",True,archive=archive,session=session,
                        sequence=number,comment=f"PRIVATE INPUT {number} "+("x"*1500),
                        request_id=f"request-{number}") as trace:
            trace.record_http({"status":"COMPLETED","message":f"PRIVATE OUTPUT {number}"},200,12)
    first=(session.path/"comment-000001.html").read_bytes()
    assert b"PRIVATE INPUT 1" in first and b"PRIVATE OUTPUT 1" in first
    assert b"PRIVATE INPUT 2" not in first
    rotated,n=archive.reserve_for("b"*32,"game")
    assert n==1 and rotated is not session
    with trace_turn("other",True,archive=archive,session=rotated,sequence=n,comment="OTHER SESSION"):
        pass
    assert archive.reserve_for(key,"different-game") is None
    assert archive.session("c"*32) is None
    assert archive.session(session.id) is None
    assert archive.session(key) is session
    assert (session.path/"comment-000001.html").read_bytes()==first
    name,media,data=session.export("selected",[one])
    assert (name,media,data)==("comment-000001.html","text/html",first)
    for mode,selected,expected in (("selected",[three,one],[one,three]),("entire",None,[one,two,three])):
        _,media,stream=session.export(mode,selected)
        assert media=="application/zip"
        with stream,ZipFile(stream) as z:
            names=[f"comment-{i:06d}.html" for i in expected]
            assert z.namelist()==["index.html","summary.json",*names]
            summary=z.read("summary.json")
            assert [row["comment_id"] for row in json.loads(summary)["comments"]]==expected
            assert b"PRIVATE" not in summary and key.encode() not in summary
            index=z.read("index.html")
            assert all(name.encode() in index for name in names)
            assert b"OTHER SESSION" not in b"".join(z.read(name) for name in names)
    for bad in ([],[pending],[1,1],["../summary.json"],[True],[0]):
        with pytest.raises(ValueError):
            session.export("selected",bad)
    _,_,summary=session.export("summary")
    assert len(summary)<sum(f.stat().st_size for f in session.path.glob("comment-*.html"))
    assert b"PRIVATE" not in summary and b"OTHER SESSION" not in summary
    assert json.loads(summary)["comments"][0]["request_id"]=="request-1"


def test_late_worker_and_http_result_are_recorded_once(tmp_path):
    from types import SimpleNamespace
    archive=TraceArchive(tmp_path/"private")
    session=archive.default
    for timeout_first in (True,False):
        n=session.reserve()
        completion=TraceCompletion(session,n)
        http={"status":"FAILED","error":{"code":"TIMEOUT"},"message":"Public timeout"}
        if timeout_first:
            completion.http_finished(http,504,10)
        with trace_turn("late",True,archive=archive,session=session,sequence=n,
                        completion=completion,comment="Move") as trace:
            trace.record_worker(SimpleNamespace(status=SimpleNamespace(value="COMPLETED"),error=None))
            trace.provider("Provider receipt",{"request_id":"r1","task":"CB-01","attempt":1},
                           {"provider_elapsed_ms":8,"http_status":200})
            trace.provider("Domain validation",{"request_id":"r1","task":"CB-01","attempt":1},
                           {"validation":"REJECTED"})
            trace.provider("Provider receipt",{"request_id":"r2","task":"CB-01","attempt":2},
                           {"provider_elapsed_ms":9,"http_status":200})
        if not timeout_first:
            assert not trace.complete
            completion.http_finished(http,504,10)
        completion.http_finished(http,504,10)
        row=session.summary()["comments"][-1]
        assert trace.complete and trace.archived
        assert row["outcome"]=="FAILED" and row["error_code"]=="TIMEOUT"
        assert row["worker_outcome"]=="COMPLETED"
        assert row["llm_calls"]==2 and row["llm_retries"]==1
        assert row["llm_validation_failures"]==1 and row["llm_elapsed_ms"]==17
        report=(session.path/row["file"]).read_text(encoding="utf-8")
        assert "Public timeout" in report and "Worker outcome: COMPLETED" in report
    assert len(session.summary()["comments"])==2

"""Owner-operated, read-only replay of a captured CB02 provider packet.

No engine, SQL connection, game-state mutation or player interaction.
Default is packet comparison only; --live authorizes ONE configured provider
call. Never send the old raw response, API credentials or hidden player data
as additional context. The exact captured packet is the comparison baseline.
"""
from __future__ import annotations
import argparse
from copy import deepcopy
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
from uuid import uuid4

from aidm.combat.party_plan import MOVEMENT_SCHEMA, INDEPENDENT_MOVEMENT_SCHEMA, order_dict, parse_proposal, tactical_projection
from aidm.prompt_registry import instructions_for


def read_packet(path, comment=1, step=156):
    source = path.read_text(encoding="utf-8")
    # These are static trace renderer markers, not player-language parsing.
    section = re.search(r'<section id="comment-'+str(comment)+r'"[^>]*>(.*?)</section>',
                        source, re.S)
    if section is None:
        raise ValueError("Trace comment not found")
    marker = re.search(r'<summary><b>'+str(step)+r'\. LLM CB-02 · attempt 1</b>',
                       section.group(1))
    if marker is None:
        raise ValueError("Exact CB02 step not found")
    content = section.group(1)[marker.end():].split('<details class="call ',1)[0]
    def captured(label):
        m = re.search(r'<(?:summary|h4)>(?:Expand )?'+re.escape(label)+r'(?: \([^<]*\))?</(?:summary|h4)><pre>(.*?)</pre>',
                      content, re.S)
        if m is None:
            raise ValueError("Missing captured "+label)
        return json.loads(unescape(m.group(1)))
    req = captured("llm.debug.request")
    if req.get("capture_status")!="CAPTURED" or not req.get("wire_body_available"):
        raise ValueError("Exact original request not available")
    original = json.loads(req["request_body"])
    if original["input"]!=req["input_text"] or original["instructions"]!=req["rendered_instructions"]:
        raise ValueError("Captured request fields differ")
    decoded = captured("llm.debug.extracted")
    context = json.loads(original["input"])
    if (context.get("request",{}).get("operation")!="INDEPENDENT"
            or context.get("movement_mode")!="REVIEWED_DATABASE"
            or not context.get("actors")
            or not all(a.get("selected_attack_doctrine",{}).get("rule_id")=="HR-010"
                       for a in context["actors"])
            or original.get("store") is not False
            or original.get("text",{}).get("format",{}).get("schema") not in (MOVEMENT_SCHEMA, INDEPENDENT_MOVEMENT_SCHEMA)):
        raise ValueError("Not the expected HR-010 movement packet")
    return original, context, decoded["decoded_proposal"]


def compare(path, comment=1, step=156):
    original, context, old_reply = read_packet(path, comment, step)
    # Round agent appends the request last, using compact JSON. No new facts.
    trusted = tactical_projection({k:v for k,v in context.items() if k!="request"})
    trusted["request"] = context["request"]
    body = deepcopy(original)
    body.update(instructions=instructions_for("CB-02"),
                input=json.dumps(trusted, separators=(",",":")))
    body["text"]["format"]["schema"] = INDEPENDENT_MOVEMENT_SCHEMA
    return {"original_request":original,"original_response":old_reply,
            "corrected_request":body,"corrected_response":None,
            "evidence_type":"PACKET_COMPARISON_ONLY","committed_movement":False}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trace",required=True,type=Path)
    p.add_argument("--comment",type=int,default=1)
    p.add_argument("--step",type=int,default=156)
    p.add_argument("--output",type=Path,required=True,
                   help="New private local JSON file; never overwrites")
    p.add_argument("--live",action="store_true")
    args=p.parse_args(argv)
    if args.output.exists():
        p.error("Output already exists")
    report=compare(args.trace,args.comment,args.step)
    old=report["original_request"]
    new=report["corrected_request"]
    if args.live:
        from aidm.config import load_config
        from aidm.combat.live_policy import OpenAIResponsesPolicy
        from aidm.provider_audit import audit_turn, provider_task
        settings=load_config(required_secrets=("OPENAI_API_KEY",))
        if settings.mode!="development" or not settings.live_llm or settings.llm_model!=old["model"]:
            p.error("Use development live opt-in and same configured model as capture")
        captured=[]
        def guard(wire):
            # Fail closed rather than allow an additional call or altered request.
            if captured or json.loads(wire)!=new:
                raise ValueError("Replay request differs from reviewed packet")
            captured.append(wire)
        policy=OpenAIResponsesPolicy(api_key=settings.get_secret("OPENAI_API_KEY"),
                                    model=settings.llm_model,request_guard=guard)
        ident="cb02-replay-"+uuid4().hex
        with audit_turn(ident,ident),provider_task("INDEPENDENT"):
            raw=policy._invoke(instructions=new["instructions"],input_text=new["input"],
                max_output_tokens=new["max_output_tokens"],max_text_chars=12000,
                response_schema=INDEPENDENT_MOVEMENT_SCHEMA,response_schema_name="combat_round_plan")
        proposal=parse_proposal(raw,movement_enabled=True,independent=True)
        report["corrected_response"]=json.loads(raw)
        report["corrected_wire_sha256"]=sha256(captured[0]).hexdigest()
        report["evidence_type"]="LIVE_PROPOSAL_ONLY"
        report["proposal_status"]=proposal.status
    with args.output.open("x",encoding="utf-8") as f:
        json.dump(report,f,indent=2,ensure_ascii=False)
    print(json.dumps({"evidence":report["evidence_type"],
        "original_input_chars":len(old["input"]),"corrected_input_chars":len(new["input"]),
        "original_instructions_chars":len(old["instructions"]),
        "corrected_instructions_chars":len(new["instructions"]),
        "original_orders":report["original_response"]["orders"],
        "corrected_orders":(report["corrected_response"] or {}).get("orders"),
        "committed_movement":False},indent=2,ensure_ascii=False))
    return 0


if __name__=="__main__":
    raise SystemExit(main())

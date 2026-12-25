"""Owner-only, opt-in HTML trace of existing player turns.

No extra provider calls or game state ownership. Live projection is opt-in and per-turn capability scoped.
Explicitly selected function arguments/results only; never inspect self or locals.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import fields, is_dataclass
from datetime import datetime, timezone
from enum import Enum
from functools import wraps
from html import escape
from inspect import signature
import json
import os
from pathlib import Path
import re
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED
from threading import Lock, current_thread
from time import perf_counter
from collections import defaultdict
from uuid import uuid4
from collections.abc import Mapping
from aidm.counter_assets import counter_metadata, load_counters

_CURRENT=ContextVar("html_turn_trace",default=None)
_PARENT=ContextVar("html_turn_trace_parent",default=None)
_QUIET=ContextVar("html_turn_trace_quiet",default=False)
_LIVE_KEY=re.compile(r"[a-f0-9]{32}\Z")
_SECRET=re.compile(r"(?i)\bBearer\s+[^\s\"\\]+|\bsk-[A-Za-z0-9_-]{12,}|\b(?:password|api[_ -]?key|authorization)\s*[:=]\s*\S+")
_KEY=re.compile(r"(?i)^(authorization|api[_-]?key|password|secret|credential|cookie|headers?)$")
_MAX_BYTES=2_000_000
_MAX_STEPS=400
# DES-035.8.1: deterministic leaf calls (preflight, legal-target and preview checks) can fill a busy round's page
# on their own; they stop here so that the last rows are still free for model calls, which come later in a round
# (batch assessment, narration) and are the rows the owner reads first.
_MODEL_ROWS_RESERVED=60


def current():
    return _CURRENT.get()


def _project(value, depth=0):
    if depth>12:
        return "[depth limit]"
    if isinstance(value, Enum):
        return _project(value.value,depth+1)
    if value is None or type(value) in (bool,int,float) or isinstance(value,str):
        return value
    if isinstance(value, Mapping):
        return {str(k):_project(v,depth+1) for k,v in value.items()
                if isinstance(k,(str,int)) and not _KEY.fullmatch(str(k))}
    if isinstance(value,(tuple,list,set,frozenset)):
        return [_project(v,depth+1) for v in value]
    if is_dataclass(value) and not isinstance(value,type):
        return {f.name:_project(getattr(value,f.name),depth+1) for f in fields(value)
                if not _KEY.fullmatch(f.name)}
    return "[object: "+type(value).__name__+"]"


class TurnTrace:
    def __init__(self,correlation_id,*,secret=None,root=None):
        self.correlation_id=correlation_id
        self.secret=secret
        self.root=root
        self.steps=[]
        self.providers={}
        self.lock=Lock()
        self.dropped=0
        self.bytes=0
        self.before=None
        self.after=None
        self.comment=''
        self.started=perf_counter()
        self.revision=0
        self.graph_revision=0
        self.complete=False
        self.archived=False
        self.sequence=None
        self.session_id=None
        self.request_id=None
        self.operation="MESSAGE"
        self.http=None
        self.worker=None
        self.python_errors=0
        self.python_calls=0
        self.semantic_route=None
        self.provider_stats={}
        self.duration_ms=None

    def _encode(self,value):
        value=json.dumps(_project(value),ensure_ascii=False,indent=2,allow_nan=False)
        if (self.secret and (self.secret in value or json.dumps(self.secret,ensure_ascii=False)[1:-1] in value)) or _SECRET.search(value):
            return '"[credential pattern omitted]"'
        if len(value.encode("utf-8"))>_MAX_BYTES:
            return '"[payload exceeds capture limit]"'
        return value

    def _new(self,label):
        # Model-call rows may use the whole page; every other row stops short of the reserve.
        if len(self.steps)>=(_MAX_STEPS if label.startswith("LLM ") else _MAX_STEPS-_MODEL_ROWS_RESERVED):
            self.dropped+=1
            return None
        step={"label":label,"sections":[],"started_ms":round((perf_counter()-self.started)*1000,2),
              "thread":current_thread().name,"elapsed_ms":None}
        parent=_PARENT.get()
        step["id"]=len(self.steps)+1
        step["parent"]=parent[1] if parent and parent[0] is self else None
        step["depth"]=self.steps[step["parent"]-1]["depth"]+1 if step["parent"] else 0
        self.steps.append(step)
        self._touch(step)
        return step

    def _touch(self, step=None):
        self.revision+=1
        if step is not None:
            step["revision"]=self.revision

    def _section(self,step,label,value):
        if step is None:
            return
        rendered=self._encode(value)
        n=len(rendered.encode("utf-8"))
        if self.bytes+n>12*_MAX_BYTES:
            self.dropped+=1
            return
        self.bytes+=n
        step["sections"].append((label,rendered))
        self._touch(step)

    def start(self,label,data):
        with self.lock:
            self.python_calls+=1
            step=self._new(label)
            self._section(step,"Input",data)
            if step is not None:
                _PARENT.set((self,step["id"]))
            return step

    def finish(self,step,data):
        with self.lock:
            if isinstance(data,dict) and data.get("exception_type"):
                self.python_errors+=1
            if step is not None and step["label"]=="CombatConversationAgent.interpret" and isinstance(data,dict):
                route=getattr(data.get("result"),"route",None)
                if route in ("ACTION","INFORMATION","UNKNOWN","UNSUPPORTED","CLARIFY"):
                    self.semantic_route=route
            if step is not None:
                step["elapsed_ms"]=round((perf_counter()-self.started)*1000-step["started_ms"],2)
            self._section(step,"Output",data)
            if step is not None:
                self._touch(step)
                if _PARENT.get()==(self,step["id"]):
                    _PARENT.set((self,step["parent"]) if step["parent"] else None)

    def provider(self,event,fields,payload):
        with self.lock:
            ident=fields.get("request_id")
            # Count receipts independently of the bounded HTML capture.
            stats=self.provider_stats.setdefault(ident,{"retry":False,"error":False,"validation":False,"elapsed_ms":None})
            stats["retry"] |= any(type(fields.get(k)) is int and fields[k]>1
                                  for k in ("attempt","transport_attempt"))
            if isinstance(payload,Mapping):
                stats["retry"] |= type(payload.get("transport_attempt")) is int and payload["transport_attempt"]>1
                if event=="Provider receipt" and type(payload.get("provider_elapsed_ms")) in (int,float):
                    stats["elapsed_ms"]=payload["provider_elapsed_ms"]
                if event=="Domain validation":
                    stats["validation"] |= payload.get("validation") in ("REJECTED","NEEDS_RULING","ERROR")
                stats["error"] |= ("parse_failure" in event or
                    event=="Provider receipt" and type(payload.get("http_status")) is int and payload["http_status"]>=400 or
                    event=="Domain validation" and payload.get("validation")=="ERROR")
            if ident not in self.providers:
                self.providers[ident]=self._new("LLM "+str(fields.get("task","unknown"))+
                    " · attempt "+str(fields.get("attempt",1)))
                self._section(self.providers[ident],"Call metadata",fields)
            step=self.providers[ident]
            if step is not None and event=="Provider receipt":
                step["elapsed_ms"]=payload.get("provider_elapsed_ms")
            self._section(step,event,payload)

    def position(self, engine, phase):
        """Read the existing authoritative graph, under the session lock."""
        try:
            graph=engine.spatial_provider.snapshot()
            scene=engine.definition.battleground.computed_scene
            shapes={a.actor_id:a for a in scene.actors} if scene else {}
            rows=[]
            counters=counter_metadata(engine.definition.members)
            for n in graph.nodes:
                actor=engine._actors.get(n.entity_id)
                shape=shapes.get(n.entity_id)
                rows.append({"id":n.entity_id,"name":actor.display_name if actor else n.entity_id,
                    "kind":n.kind,"frame":(n.area_id,n.frame_id),"x":n.x_ft,"y":n.y_ft,"z":n.z_ft,
                    "party":actor is not None and actor.side_id==engine.definition.party.side.side_id,
                    "npc":actor is not None and (actor.origin.value=="NPC" or actor.controller.value!="HUMAN"),
                    "dead":actor is not None and engine._is_dead(n.entity_id),
                    "d1":shape.d1_ft if shape else None,"d2":shape.d2_ft if shape else None,
                    "angle":shape.orientation_degrees if shape else 0,
                    **counters.get(n.entity_id,{})})
            snap={"version":graph.graph_snapshot_version,"nodes":rows,
                  "bounds":(scene.lower,scene.upper) if scene else None,
                  "encounter":engine.definition.encounter_id}
            # Use the same credential filter as all other trace data.
            safe=json.loads(self._encode(snap))
            if not isinstance(safe,dict):
                return
            with self.lock:
                if phase=="before":
                    self.before=safe
                else:
                    self.after=safe
                self._touch()
                self.graph_revision=self.revision
        except Exception:
            # No fabricated position graph when snapshot unavailable.
            pass

    def record_worker(self,result):
        # Only host-owned status/error and no arbitrary outcome payload.
        with self.lock:
            self.worker={"status":getattr(getattr(result,"status",None),"value",None),
                         "error":getattr(getattr(getattr(result,"error",None),"code",None),"value",None),
                         "player_speaker":json.loads(self._encode(getattr(result,"data",{}).get("player_speaker"))),
                         "response_speaker":json.loads(self._encode(getattr(result,"data",{}).get("response_speaker")))}

    def record_http(self,public,status_code,elapsed_ms):
        with self.lock:
            # Exact public DM response, redacted by the same capture filter.
            # Combat state/receipts already appear in the recorded call output.
            self.http={"status":public.get("status"),"error":(public.get("error") or {}).get("code"),
                       "http_status":status_code,"elapsed_ms":elapsed_ms,
                       "message":json.loads(self._encode(public.get("message",""))),
                       "player_speaker":json.loads(self._encode(public.get("player_speaker"))),
                       "response_speaker":json.loads(self._encode(public.get("response_speaker")))}
            self._touch()

    def summary(self,sequence):
        # Explicit allowlist: no utterances, prompts, responses, graph,
        # credentials, capabilities or free-text errors in this projection.
        return {"comment_id":sequence,"correlation_id":self.correlation_id,
                "request_id":self.request_id,"operation":self.operation,"semantic_route":self.semantic_route,
                "duration_ms":self.duration_ms,
                "http_elapsed_ms":self.http["elapsed_ms"] if self.http else None,
                "http_status":self.http["http_status"] if self.http else None,
                "outcome":self.http["status"] if self.http else None,
                "error_code":self.http["error"] if self.http else None,
                "worker_outcome":self.worker["status"] if self.worker else None,
                "worker_error_code":self.worker["error"] if self.worker else None,
                "llm_calls":len(self.provider_stats),
                "llm_elapsed_ms":round(sum(x["elapsed_ms"] or 0 for x in self.provider_stats.values()),3),
                "llm_retries":sum(x["retry"] for x in self.provider_stats.values()),
                "llm_error_calls":sum(x["error"] for x in self.provider_stats.values()),
                "llm_validation_failures":sum(x["validation"] for x in self.provider_stats.values()),
                "python_calls":self.python_calls,"python_errors":self.python_errors,"omitted":self.dropped,
                "file":comment_filename(sequence)}

    def live_view(self, after):
        """Incremental copies of already-redacted trace sections, never the archive file."""
        with self.lock:
            data={"revision":self.revision,"complete":self.complete,"comment":self.comment,
                  "archived":self.archived,"sequence":self.sequence,"trace_session":self.session_id,
                  "dropped":self.dropped,"steps":[{**s,"sections":list(s["sections"])}
                    for s in self.steps if s["revision"]>after]}
            if self.graph_revision>after:
                before,after_graph=position_graphs(self.before,self.after)
                if self.before:
                    data["graph_before"]=before
                if self.after:
                    data["graph_after"]=after_graph
                data["graph"]=after_graph if self.after else before
                data["graph_phase"]="After" if self.after else "Before"
            return data

    def panel(self, sequence):
        sections=[]
        for i,step in enumerate(self.steps):
            contents=[]
            for label,value in step["sections"]:
                body="<pre>"+escape(value)+"</pre>"
                if len(value)>900:
                    body="<details class='payload'><summary>Expand "+escape(label)+" ("+str(len(value))+" characters)</summary>"+body+"</details>"
                else:
                    body="<h4>"+escape(label)+"</h4>"+body
                contents.append(body)
            elapsed=step["elapsed_ms"]
            timing=(" · "+str(elapsed)+" ms") if isinstance(elapsed,(int,float)) else ""
            kind="LLM" if step["label"].startswith("LLM ") else "Python"
            label=f'{i+1}. {step["label"]}'
            sections.append('<details class="call '+kind.lower()+'" style="margin-left:'+str(min(step["depth"],8)*1.25)+'rem"><summary><b>'+escape(label)+
                '</b><span>'+kind+' · +'+str(step["started_ms"])+' ms'+timing+
                ' · '+escape(step["thread"])+'</span></summary>'+''.join(contents)+'</details>')
        graphs=position_graphs(self.before,self.after)
        def speaker_label(value):
            return escape(f'{value.get("name","")} ({value.get("actor_id","")})') if isinstance(value,dict) else ""
        submitted = speaker_label((self.http or {}).get("player_speaker") or (self.worker or {}).get("player_speaker"))
        responded = speaker_label((self.http or {}).get("response_speaker"))
        response=("<h3>"+("NPC response — "+responded if responded else "DM response to player")+"</h3><blockquote>"+escape(str(self.http["message"]))+
                  "</blockquote><p class='meta'>"+escape(str(self.http["status"]))+
                  " · HTTP "+str(self.http["http_status"])+" · "+str(self.http["elapsed_ms"])+" ms</p>") if self.http else ""
        worker=("<p class='meta'>Worker outcome: "+escape(str(self.worker["status"]))+
                " · "+escape(str(self.worker["error"] or "no error"))+" · "+
                str(self.duration_ms)+" ms</p>") if self.worker else ""
        # The original HTTP response can be a timeout while the worker later
        # produces a verified NPC reply. Do not relabel that HTTP error as NPC
        # dialogue; retain the late worker's identity in its own section.
        worker_speaker = speaker_label((self.worker or {}).get("response_speaker"))
        if worker_speaker and worker_speaker != responded:
            worker += ("<p class='meta'>Late worker NPC response — "+worker_speaker+
                       " · not sent in the original HTTP response</p>")
        metadata=escape(" · ".join(str(x) for x in (self.session_id,self.correlation_id,self.request_id,self.operation) if x))
        return (f'<section id="comment-{sequence}" class="comment"><h2>Comment {sequence}</h2>'+
             '<p class="meta">'+metadata+'</p><h3>Player input / operation'+(" — "+submitted if submitted else "")+'</h3><blockquote>'+escape(str(self.comment))+
            '</blockquote>'+response+worker+'<h3>Position graph — before</h3>'+graphs[0]+
            '<h3>Execution flow</h3><p class="meta">Actual call-start order; indentation shows captured caller ancestry; parallel calls can overlap. '+
            'Capture limits: 400 call rows (the last '+str(_MODEL_ROWS_RESERVED)+' kept for model calls), 2 MB per payload, 24 MB aggregate payload; credential-pattern and configured-key redaction enabled. Omitted steps/sections: '+str(self.dropped)+'</p><div class="flow">'+
            ''.join(sections)+'</div><h3>Position graph — after</h3>'+graphs[1]+'</section>')


def position_graphs(before,after):
    # One shared XY scale per authoritative frame, never invent coordinates.
    both=[s for s in (before,after) if s]
    frames=defaultdict(list)
    for snap in both:
        for n in snap["nodes"]:
            frames[(snap["encounter"],*n["frame"])].append(n)
    assets=load_counters()
    def render(snap):
        if not snap:
            return '<p class="meta">Position graph unavailable for this comment.</p>'
        parts=[]
        for frame,all_nodes in frames.items():
            if frame[0]!=snap["encounter"]:
                continue
            nodes=[n for n in snap["nodes"] if tuple(n["frame"])==frame[1:]]
            if not nodes:
                continue
            xs=[n["x"] for n in all_nodes]; ys=[n["y"] for n in all_nodes]
            padding=max(2,max((n["d1"] or 0 for n in all_nodes),default=0))
            xmin=min(xs)-padding; xmax=max(xs)+padding
            ymin=min(ys)-padding; ymax=max(ys)+padding
            for other in both:
                if other["encounter"]==frame[0] and other["bounds"]:
                    lo,hi=other["bounds"]
                    xmin=min(xmin,lo[0]); xmax=max(xmax,hi[0])
                    ymin=min(ymin,lo[1]); ymax=max(ymax,hi[1])
            scale=min(660/max(xmax-xmin,1),310/max(ymax-ymin,1))
            w=80+(xmax-xmin)*scale; h=70+(ymax-ymin)*scale
            def xy(x,y):
                return 40+(x-xmin)*scale,35+(ymax-y)*scale
            svg=[f'<svg viewBox="0 0 {w:.3f} {h:.3f}" role="img" aria-label="Authoritative XY position graph">']
            svg.append(f'<rect x="40" y="35" width="{w-80:.3f}" height="{h-70:.3f}" fill="#fafafa" stroke="#9ca3af"/>')
            # One image definition per asset per graph, no duplicate bytes
            # for repeated monsters. The archive remains self-contained.
            keys=sorted({n.get("counter") for n in nodes if n["kind"]=="actor"
                         and not n["dead"] and n.get("counter") in assets})
            ids={key:"aidm-counter-"+uuid4().hex for key in keys}
            if ids:
                svg.append("<defs>")
                for key,ident in ids.items():
                    svg.append(f'<symbol id="{ident}" viewBox="0 0 256 256"><image width="256" height="256" href="{assets[key]}"/></symbol>')
                svg.append("</defs>")
            # Corpses stay at their committed coordinates, behind living actors.
            for n in sorted(nodes,key=lambda row:not row["dead"]):
                x,y=xy(n["x"],n["y"])
                color=("#16805b" if n.get("npc") else "#2563eb") if n["party"] else "#b91c1c" if n["kind"]=="actor" else "#64748b"
                title=escape(f'{n["name"]} ({n["x"]:.3f}, {n["y"]:.3f}, {n["z"]:.3f}) ft'+(" · dead" if n["dead"] else ""))
                if n["d1"] and n["d2"]:
                    svg.append(f'<ellipse cx="{x:.3f}" cy="{y:.3f}" rx="{n["d1"]*scale/2:.3f}" ry="{n["d2"]*scale/2:.3f}" transform="rotate({-n["angle"]:.3f} {x:.3f} {y:.3f})" fill="{color}" fill-opacity="{0.23 if n["dead"] else 0.65}" stroke="{color}"><title>{title}</title></ellipse>')
                else:
                    svg.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="4" fill="{color}"><title>{title}</title></circle>')
                diameter=max(24,min(48,(min(n["d1"],n["d2"])*scale if n["d1"] and n["d2"] else 24)))
                radius=diameter/2
                key=n.get("counter")
                illustrated=n["kind"]=="actor" and (n["dead"] or key in ids)
                if illustrated:
                    # Presentation-only marker. Retain the exact footprint
                    # outline behind it; artwork does not define collision.
                    svg.append(f'<circle cx="{x:.3f}" cy="{y:.3f}" r="{radius:.3f}" fill="#20252a" stroke="{color}"><title>{title}</title></circle>')
                    if n["dead"]:
                        svg.append(f'<text x="{x:.3f}" y="{y+radius*.45:.3f}" font-size="{diameter*.7:.3f}" text-anchor="middle" fill="#f5e9d0">☠</text>')
                    else:
                        svg.append(f'<use href="#{ids[key]}" x="{x-radius:.3f}" y="{y-radius:.3f}" width="{diameter:.3f}" height="{diameter:.3f}"><title>{title}</title></use>')
                number=n.get("number")
                if n["kind"]=="actor" and type(number) is int and number>0:
                    bx=x+(radius*.75 if illustrated else 7)
                    by=y+(radius*.75 if illustrated else 7)
                    br=max(7,4*len(str(number))+3)
                    svg.append(f'<circle cx="{bx:.3f}" cy="{by:.3f}" r="{br}" fill="#f2dfb9" stroke="#55381f"/>')
                    svg.append(f'<text x="{bx:.3f}" y="{by+3.5:.3f}" text-anchor="middle" font-size="10" fill="#2d2118">{number}</text>')
                label_y=y-radius-4 if illustrated else y-9
                svg.append(f'<text x="{x:.3f}" y="{label_y:.3f}" text-anchor="middle" font-size="10">{escape(n["name"])}</text>')
            svg.append(f'<text x="40" y="{h-9:.3f}" font-size="10">X → feet · Y ↑ feet</text></svg>')
            parts.append('<div class="graph"><p class="meta">Frame '+escape(" / ".join(frame[1:]))+
                ' · graph version '+str(snap["version"])+'</p>'+''.join(svg)+'<p class="meta">blue PCs / green allied NPCs / red opponents</p></div>')
        return ''.join(parts) or '<p class="meta">No positioned entities.</p>'
    return render(before),render(after)


def comment_filename(sequence):
    return f"comment-{sequence:06d}.html"


_PAGE_HEADER = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; base-uri 'none'; form-action 'none'">
<title>AIDM execution trace</title><style>
body{font:15px system-ui;max-width:1050px;margin:2rem auto;padding:0 1rem;background:#f4f6fa;color:#172033}
nav{display:flex;flex-wrap:wrap;gap:.4rem;margin:1rem 0}
nav a{background:white;border:1px solid #b8c2d0;border-radius:.4rem;padding:.6rem;color:#18466e;text-decoration:none}
.comment{display:block;background:white;border:1px solid #d5dce6;border-radius:.6rem;padding:1rem}

blockquote{margin:0;padding:1rem;background:#eaf1fb;border-left:4px solid #2563eb;white-space:pre-wrap}
.meta{font-size:12px;color:#596579}
.graph{border:1px solid #d5dce6;padding:.6rem;border-radius:.4rem}.graph svg{width:100%;max-height:380px}
.flow{display:flex;flex-direction:column;gap:1.25rem;padding:0 1rem}
.call{position:relative;border:1px solid #aac5e8;background:#e0ecfc;border-radius:.4rem;padding:.7rem;min-width:0}
.call.llm{background:#e7d5fa;border-color:#a67bd0}
.call summary{cursor:pointer}.call summary span{display:block;margin:.25rem 0 0 1rem;font-size:12px;color:#596579}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f0f2f6;padding:.8rem;font:13px monospace}
.payload summary{background:#edf1f7;padding:.5rem;cursor:pointer}
</style></head><body><h1>AIDM — execution trace</h1><p class="meta">Private operator diagnostic · offline archive.</p>"""


def _page(content):
    return _PAGE_HEADER + "<main>"+content+"</main></body></html>"


def _summary_bytes(session_id,rows):
    return json.dumps({"schema_version":1,"trace_session":session_id,"comments":rows},
                      ensure_ascii=False,allow_nan=False,indent=2).encode("utf-8")


def _index_bytes(session_id,rows):
    links="".join(f'<li><a href="{row["file"]}">Comment {row["comment_id"]}</a> — '+
                  escape(str(row["operation"]))+" · "+escape(str(row["outcome"] or "Unknown"))+
                  "</li>" for row in rows)
    return _page("<h2>Trace session "+escape(session_id)+"</h2><p><a href='summary.json'>Diagnostic summary</a></p><ol>"+
                 links+"</ol>").encode("utf-8")


def _atomic_write(path,data):
    temporary=path.parent/("."+uuid4().hex+".tmp")
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,"wb") as stream:
            stream.write(data)
        os.replace(temporary,path)
    finally:
        temporary.unlink(missing_ok=True)


class TraceSession:
    """Private disk-backed comments. Only small metadata remains in memory."""
    def __init__(self,root):
        self.root=root
        self.id=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")+"-"+uuid4().hex[:12]
        self.path=None
        self.lock=Lock()
        self.next_sequence=0
        self.rows={}

    def reserve(self):
        with self.lock:
            self.next_sequence+=1
            return self.next_sequence

    def _directory(self):
        root=Path(self.root) if self.root is not None else (
            Path(os.environ["LOCALAPPDATA"])/"AIDM" if os.environ.get("LOCALAPPDATA")
            else Path.home()/".local"/"state"/"aidm")/"diagnostics"/"turn-traces"
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        if root.is_symlink() or (os.name!="nt" and root.stat().st_mode&0o077):
            raise ValueError("Private trace directory required")
        if self.path is None:
            path=root/self.id
            path.mkdir(mode=0o700)
            self.path=path
        if self.path.is_symlink() or (os.name!="nt" and self.path.stat().st_mode&0o077):
            raise ValueError("Private trace session directory required")
        return self.path

    def append(self,sequence,trace):
        # Rendering and writing is outside the gameplay/session lock.
        page=_page(trace.panel(sequence)).encode("utf-8")
        row=trace.summary(sequence)
        with self.lock:
            root=self._directory()
            path=root/comment_filename(sequence)
            if sequence in self.rows or path.exists() or path.is_symlink():
                raise ValueError("Trace comment already exists")
            _atomic_write(path,page)
            self.rows[sequence]=row
            rows=[self.rows[n] for n in sorted(self.rows)]
            # These small files may be regenerated; comment HTML is immutable.
            _atomic_write(root/"summary.json",_summary_bytes(self.id,rows))
            _atomic_write(root/"index.html",_index_bytes(self.id,rows))
        return path

    def summary(self):
        with self.lock:
            return {"schema_version":1,"trace_session":self.id,
                    "comments":[dict(self.rows[n]) for n in sorted(self.rows)]}

    def export(self,mode,selected=None):
        """A scoped immutable snapshot. ZIP is spooled in the private directory."""
        with self.lock:
            if mode=="summary":
                return ("summary.json","application/json",
                        _summary_bytes(self.id,[self.rows[n] for n in sorted(self.rows)]))
            if mode=="entire":
                ids=sorted(self.rows)
            elif mode=="selected" and isinstance(selected,list) and selected and all(
                type(n) is int and n>0 for n in selected) and len(set(selected))==len(selected):
                ids=sorted(selected)
                if not all(n in self.rows for n in ids):
                    raise ValueError("Unknown or incomplete trace comment")
            else:
                raise ValueError("Invalid export")
            if not ids:
                raise ValueError("No completed comments")
            root=self._directory()
            paths=[root/comment_filename(n) for n in ids]
            if any(path.is_symlink() or not path.is_file() for path in paths):
                raise ValueError("Trace file unavailable")
            rows=[dict(self.rows[n]) for n in ids]
        if mode=="selected" and len(ids)==1:
            return (paths[0].name,"text/html",paths[0].read_bytes())
        stream=tempfile.SpooledTemporaryFile(max_size=8_000_000,mode="w+b",dir=root)
        try:
            with ZipFile(stream,"w",compression=ZIP_DEFLATED,compresslevel=4) as zip_file:
                zip_file.writestr("index.html",_index_bytes(self.id,rows))
                zip_file.writestr("summary.json",_summary_bytes(self.id,rows))
                for path in paths:
                    zip_file.write(path,arcname=path.name)
            stream.seek(0)
            return (self.id+(".zip" if mode=="entire" else "-selected.zip"),"application/zip",stream)
        except BaseException:
            stream.close()
            raise


class TraceArchive:
    """Host-armed manager: separate archive sessions and four live capabilities."""
    def __init__(self,root=None):
        self.root=root
        self.lock=Lock()
        self.sessions={}
        self.local_sessions={}
        self.live={}
        self.default=TraceSession(root)

    def reserve_for(self,key=None,game_session=None):
        # A browser capability is bound to its game session, never to a
        # client-provided path or public correlation ID. Legacy direct/API
        # capture remains disk-only, isolated by validated game session.
        with self.lock:
            if key is not None:
                if not isinstance(key,str) or not _LIVE_KEY.fullmatch(key):
                    return None
                record=self.sessions.get(key)
                if record is None:
                    if len(self.sessions)>=256:
                        return None
                    record=(game_session,TraceSession(self.root))
                    self.sessions[key]=record
                if record[0]!=game_session:
                    return None
                session=record[1]
            elif game_session is None:
                session=self.default
            else:
                session=self.local_sessions.get(game_session)
                if session is None:
                    if len(self.local_sessions)>=256:
                        return None
                    session=self.local_sessions[game_session]=TraceSession(self.root)
        return session,session.reserve()

    def session(self,key):
        if not isinstance(key,str) or not _LIVE_KEY.fullmatch(key):
            return None
        with self.lock:
            record=self.sessions.get(key)
            return record[1] if record else None

    def reserve(self):
        return self.default.reserve()

    def append(self,sequence,trace):
        return self.default.append(sequence,trace)

    def register_live(self,key,trace):
        if not isinstance(key,str) or not _LIVE_KEY.fullmatch(key):
            return
        with self.lock:
            if key in self.live:
                return
            # Bound the live projection independently of the disk archive.
            if len(self.live)>=4:
                oldest=next((k for k,v in self.live.items() if v.complete),None)
                if oldest is None:
                    return
                del self.live[oldest]
            self.live[key]=trace

    def read_live(self,key,after):
        if not isinstance(key,str) or not _LIVE_KEY.fullmatch(key):
            return None
        with self.lock:
            trace=self.live.get(key)
        return trace.live_view(after) if trace is not None else None


def _finish_archive(session,sequence,trace):
    archived=False
    try:
        session.append(sequence,trace)
        archived=True
    except Exception:
        import logging
        logging.getLogger(__name__).warning("HTML trace unavailable")
    finally:
        with trace.lock:
            trace.archived=archived
            trace.complete=True
            trace._touch()


class TraceCompletion:
    """Finalize exactly once, after both worker and actual HTTP response.

    A timed-out HTTP wait may precede the authoritative worker result. Do not
    manufacture a rollback or prematurely archive the unfinished worker.
    """
    def __init__(self,session,sequence):
        self.session=session
        self.sequence=sequence
        self.lock=Lock()
        self.report=None
        self.response=None
        self.finalized=False

    def worker_finished(self,trace):
        with self.lock:
            self.report=trace
            response=self.response
            if response is not None and not self.finalized:
                self.finalized=True
            else:
                response=None
        if response is not None:
            self._finish(trace,response)

    def http_finished(self,public,status_code,elapsed_ms):
        with self.lock:
            self.response=(public,status_code,elapsed_ms)
            trace=self.report
            if trace is not None and not self.finalized:
                self.finalized=True
            else:
                trace=None
        if trace is not None:
            self._finish(trace,self.response)

    def _finish(self,trace,response):
        # Only the second of the two notifications may reach here.
        try:
            trace.record_http(*response)
        except Exception:
            pass
        _finish_archive(self.session,self.sequence,trace)


@contextmanager
def trace_turn(correlation_id, enabled=False, *, secret=None, root=None, archive=None,
               comment="", sequence=None, live_key=None, session=None, completion=None,
               request_id=None, operation="MESSAGE"):
    trace=None
    if enabled:
        try:
            archive=archive or TraceArchive(root)
            session=session or archive.default
            sequence=sequence if sequence is not None else session.reserve()
            trace=TurnTrace(correlation_id,secret=secret,root=root)
            trace.correlation_id=json.loads(trace._encode(correlation_id))
            trace.request_id=json.loads(trace._encode(request_id))
            trace.operation=operation
            trace.sequence=sequence
            trace.session_id=session.id
            trace.comment=json.loads(trace._encode(comment))
            archive.register_live(live_key,trace)
        except Exception:
            trace=None
    token=_CURRENT.set(trace)
    parent_token=_PARENT.set(None)
    try:
        yield trace
    finally:
        _PARENT.reset(parent_token)
        _CURRENT.reset(token)
        if trace is not None:
            trace.duration_ms=round((perf_counter()-trace.started)*1000,3)
            if completion is not None:
                completion.worker_finished(trace)
            else:
                _finish_archive(session,sequence,trace)


@contextmanager
def trace_positions(engine, *, after=None):
    report=current()
    if report is not None:
        report.position(engine,"before")
    try:
        yield
    finally:
        if report is not None:
            report.position(after() if after is not None else engine,"after")


@contextmanager
def quiet():
    """Calls made inside are not given rows of their own; the caller times and counts them as a whole.

    For work that runs many small deterministic calls on behalf of one model-planned step. Model-call rows and the
    rows of the stage around it are unaffected.
    """
    token=_QUIET.set(True)
    try:
        yield
    finally:
        _QUIET.reset(token)


@contextmanager
def span(label, data=None):
    """A timed, named row around a stage that has no single function to decorate.

    `with span("stage", {...}) as out:` records the input now and whatever the block puts in `out`, plus its
    elapsed time, when it ends. Calls made inside (including in threads started with a copy of the caller's
    context) nest under it. Nothing is recorded, and nothing changes, when no trace is armed or the page is full.
    """
    trace=None if _QUIET.get() else current()
    out={}
    step=None
    if trace is not None:
        try:
            step=trace.start(label,data if data is not None else {})
        except Exception:
            step=None
    started=perf_counter()
    try:
        yield out
    except Exception as exc:
        if trace is not None:
            try:
                trace.finish(step,{"exception_type":type(exc).__name__,"code":getattr(exc,"code",None),
                                   "elapsed_ms":round((perf_counter()-started)*1000,3)})
            except Exception:
                pass
        raise
    if trace is not None:
        try:
            trace.finish(step,{**out,"elapsed_ms":round((perf_counter()-started)*1000,3)})
        except Exception:
            pass


def traced(*arguments):
    """Observe explicitly named boundary arguments and actual return value."""
    def decorate(fn):
        sig=signature(fn)
        @wraps(fn)
        def call(*args,**kwargs):
            trace=current()
            if trace is None or _QUIET.get():
                return fn(*args,**kwargs)
            step=None
            try:
                bound=sig.bind(*args,**kwargs)
                bound.apply_defaults()
                step=trace.start(fn.__qualname__,{k:bound.arguments[k] for k in arguments
                                                  if k in bound.arguments})
            except Exception:
                pass
            started=perf_counter()
            try:
                result=fn(*args,**kwargs)
            except Exception as exc:
                try:
                    trace.finish(step,{"exception_type":type(exc).__name__,
                        "code":getattr(exc,"code",None),"elapsed_ms":round((perf_counter()-started)*1000,3)})
                except Exception:
                    pass
                raise
            try:
                trace.finish(step,{"result":result,"elapsed_ms":round((perf_counter()-started)*1000,3)})
            except Exception:
                pass
            return result
        return call
    return decorate

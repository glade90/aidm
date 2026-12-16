"""Owner-only, opt-in HTML trace of one existing player turn.

No extra provider calls, no game state ownership, no HTTP serving of raw traces.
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
from threading import Lock
from time import perf_counter
from uuid import uuid4
from collections.abc import Mapping

_CURRENT=ContextVar("html_turn_trace",default=None)
_SECRET=re.compile(r"(?i)\bBearer\s+[^\s\"\\]+|\bsk-[A-Za-z0-9_-]{12,}|\b(?:password|api[_ -]?key|authorization)\s*[:=]\s*\S+")
_KEY=re.compile(r"(?i)^(authorization|api[_-]?key|password|secret|credential|cookie|headers?)$")
_MAX_BYTES=2_000_000
_MAX_STEPS=400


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

    def _encode(self,value):
        value=json.dumps(_project(value),ensure_ascii=False,indent=2,allow_nan=False)
        if (self.secret and self.secret in value) or _SECRET.search(value):
            return '"[credential pattern omitted]"'
        if len(value.encode("utf-8"))>_MAX_BYTES:
            return '"[payload exceeds capture limit]"'
        return value

    def _new(self,label):
        if len(self.steps)>=_MAX_STEPS:
            self.dropped+=1
            return None
        step={"label":label,"sections":[]}
        self.steps.append(step)
        return step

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

    def start(self,label,data):
        with self.lock:
            step=self._new(label)
            self._section(step,"Input",data)
            return step

    def finish(self,step,data):
        with self.lock:
            self._section(step,"Output",data)

    def provider(self,event,fields,payload):
        with self.lock:
            ident=fields.get("request_id")
            if ident not in self.providers:
                self.providers[ident]=self._new("LLM "+str(fields.get("task","unknown"))+
                    " · attempt "+str(fields.get("attempt",1)))
                self._section(self.providers[ident],"Call metadata",fields)
            self._section(self.providers[ident],event,payload)

    def write(self):
        root=self.root or (Path(os.environ["LOCALAPPDATA"])/"AIDM" if os.environ.get("LOCALAPPDATA")
            else Path.home()/".local"/"state"/"aidm")/"diagnostics"/"turn-traces"
        root.mkdir(mode=0o700,parents=True,exist_ok=True)
        if root.is_symlink() or (os.name!="nt" and root.stat().st_mode&0o077):
            raise ValueError("Private trace directory required")
        # Exclusive local file; no browser route, no executable model content.
        stamp=datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        path=root/(stamp+"-"+uuid4().hex[:12]+".html")
        nav=[]; panels=[]
        for i,step in enumerate(self.steps):
            nav.append(f'<a href="#step-{i}">{i+1}. {escape(step["label"])}</a>')
            sections=[]
            for label,value in step["sections"]:
                body="<pre>"+escape(value)+"</pre>"
                if len(value)>900:
                    body="<details><summary>Expand "+escape(label)+" ("+str(len(value))+" characters)</summary>"+body+"</details>"
                else:
                    body="<h3>"+escape(label)+"</h3>"+body
                sections.append(body)
            panels.append(f'<section id="step-{i}"><h2>{i+1}. {escape(step["label"])}</h2>'+
                          "".join(sections)+"</section>")
        page='''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>AIDM turn trace</title><style>
body{font:15px system-ui;margin:1.5rem;background:#f7f7fa;color:#202534}
nav{display:flex;flex-wrap:wrap;gap:.35rem;margin:1rem 0}
nav a{background:white;border:1px solid #bbb;border-radius:.4rem;padding:.55rem;text-decoration:none;color:#18466e}
section{display:none;background:white;padding:1rem;border:1px solid #ddd;border-radius:.5rem}
section:target{display:block}main:not(:has(section:target)) section:first-child{display:block}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f0f2f6;padding:.8rem;font:13px monospace}
summary{cursor:pointer;padding:.6rem;background:#edf1f7;margin:.4rem 0}
</style></head><body><h1>AIDM — turn trace</h1>'''
        page+=("<p>Private diagnostic · "+escape(self.correlation_id)+
            "</p><p>Omitted steps/sections: "+str(self.dropped)+"</p>")
        page+="<nav aria-label=\"Command tabs\">"+"".join(nav)+"</nav><main>"+"".join(panels)+"</main></body></html>"
        fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,"w",encoding="utf-8") as stream:
            stream.write(page)
        return path


@contextmanager
def trace_turn(correlation_id, enabled=False, *, secret=None, root=None):
    trace=TurnTrace(correlation_id,secret=secret,root=root) if enabled else None
    token=_CURRENT.set(trace)
    try:
        yield trace
    finally:
        _CURRENT.reset(token)
        if trace is not None:
            try:
                trace.write()
            except Exception:
                # Diagnostics cannot change or retry a game operation.
                import logging
                logging.getLogger(__name__).warning("HTML trace unavailable")


def traced(*arguments):
    """Observe explicitly named boundary arguments and actual return value."""
    def decorate(fn):
        sig=signature(fn)
        @wraps(fn)
        def call(*args,**kwargs):
            trace=current()
            if trace is None:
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

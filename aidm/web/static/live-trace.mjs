
/* Private, opt-in diagnostic view. No gameplay commands or rule calculations. */
// Selection and stored snapshots belong to the same comment. New arrivals
// follow automatically only when the operator is already viewing the latest.
export class TraceHistory {
  constructor(limit=12) {
    this.limit=limit;
    this.entries=[];
    this.selected=null;
    this.phase="latest";
  }
  append(entry) {
    const follow=!this.selected || this.selected===this.entries.at(-1);
    this.entries.push(entry);
    const removed=this.entries.length>this.limit?this.entries.shift():null;
    if (follow) this.select(entry);
    else if (this.selected===removed) this.select(this.entries[0]);
    return removed;
  }
  select(entry) {
    if (!this.entries.includes(entry)) return;
    this.selected=entry;
    this.phase="latest";
  }
  move(offset) {
    const index=this.entries.indexOf(this.selected);
    const next=this.entries[index+offset];
    if (next) this.select(next);
  }
  live() { if(this.entries.length) this.select(this.entries.at(-1)); }
  get isLive() { return !!this.selected && this.selected===this.entries.at(-1); }
  get index() { return this.entries.indexOf(this.selected); }
  get graph() {
    const e=this.selected;
    if(!e) return null;
    if(this.phase==="before") return e.before?{markup:e.before,phase:"Before"}:null;
    if(this.phase==="after") return e.after?{markup:e.after,phase:"After"}:null;
    return e.after?{markup:e.after,phase:"After"}:e.before?{markup:e.before,phase:"Before"}:null;
  }
}
// Session capabilities remain in this page only; never in a URL, gameplay
// session, transcript, archive or browser persistent storage.
export class TraceExportSelection {
  constructor(keyFactory) {
    this.keyFactory=keyFactory;
    this.sessions=[];
    this.current=null;
    this.chosen=null;
    this.start();
  }
  start() {
    const session={key:this.keyFactory(),number:this.sessions.length+1,
                   rows:[],selected:new Set(),id:null};
    this.sessions.push(session);
    this.current=session;
    this.chosen=session;
    return session;
  }
  choose(number) {
    const session=this.sessions.find(s=>s.number===number);
    if(session) this.chosen=session;
  }
  update(session,summary) {
    if (!this.sessions.includes(session) || !Array.isArray(summary?.comments)) return;
    session.id=typeof summary.trace_session==="string"?summary.trace_session:null;
    session.rows=summary.comments.filter(r=>Number.isInteger(r.comment_id) && r.comment_id>0);
    const ids=new Set(session.rows.map(r=>r.comment_id));
    session.selected=new Set([...session.selected].filter(n=>ids.has(n)));
  }
  setSelected(number,checked) {
    if(!this.chosen.rows.some(r=>r.comment_id===number)) return;
    if(checked) this.chosen.selected.add(number);
    else this.chosen.selected.delete(number);
  }
  request(mode) {
    if(mode==="selected") {
      if(!this.chosen.selected.size) return null;
      return {mode,selected:[...this.chosen.selected].sort((a,b)=>a-b)};
    }
    if(mode==="entire" || mode==="summary") return {mode};
    return null;
  }
}

const traceKey=()=>Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),
  b=>b.toString(16).padStart(2,"0")).join("");

// Only internally generated WebP data URLs and same-graph symbol references.
// Never admit external URLs, arbitrary SVG data, executable or style attrs.
export function safeCounterAttribute(tag, name, value, symbols) {
  if (name==="id") return tag==="symbol" && /^aidm-counter-[a-f0-9]{32}$/.test(value);
  if (name==="href") {
    if (tag==="image") return value.length<=87420 && /^data:image\/webp;base64,UklG[A-Za-z0-9+/]+={0,2}$/.test(value);
    return tag==="use" && /^#aidm-counter-[a-f0-9]{32}$/.test(value) && symbols.has(value.slice(1));
  }
  return false;
}
export function mountLiveTrace(doc, endpoint, fetcher = (...args) => globalThis.fetch(...args)) {
  const sidebar=doc.getElementById("trace-sidebar");
  if (!sidebar || sidebar.hidden) return null;
  const toggle=doc.getElementById("trace-toggle"), body=doc.getElementById("trace-body");
  const graph=doc.getElementById("trace-graph"), graphStatus=doc.getElementById("trace-graph-status");
  const turns=doc.getElementById("trace-turns");
  toggle.addEventListener("click", () => {
    body.hidden=!body.hidden;
    sidebar.classList.toggle("is-collapsed",body.hidden);
    toggle.textContent=body.hidden?"▶ Show trace":"◀ Hide trace";
    toggle.setAttribute("aria-expanded",String(!body.hidden));
  });
  let history=new TraceHistory();
  const previousButton=doc.getElementById("trace-previous"), nextButton=doc.getElementById("trace-next");
  const liveButton=doc.getElementById("trace-live"), position=doc.getElementById("trace-comment-position");
  const commentText=doc.getElementById("trace-comment-text");
  const beforeButton=doc.getElementById("trace-before"), afterButton=doc.getElementById("trace-after");
  let count=0;
  function element(tag, cls, text) {
    const node=doc.createElement(tag);
    if (cls) node.className=cls;
    if (text !== undefined) node.textContent=text;
    return node;
  }
  let exports;
  try { exports=new TraceExportSelection(traceKey); } catch { sidebar.hidden=true; return null; }
  const sessionSelect=doc.getElementById("trace-export-session");
  const commentList=doc.getElementById("trace-export-comments");
  const exportStatus=doc.getElementById("trace-export-status");
  const entireButton=doc.getElementById("trace-export-entire");
  const summaryButton=doc.getElementById("trace-export-summary");
  const selectedButton=doc.getElementById("trace-export-selected");
  const summaryEndpoint=endpoint.replace(/\/live-trace$/,"/trace-session");
  const exportEndpoint=endpoint.replace(/\/live-trace$/,"/trace-export");
  let refreshSerial=0, downloading=false;
  function exportButtons() {
    entireButton.disabled=downloading || !exports.chosen.rows.length;
    summaryButton.disabled=downloading || !exports.chosen.id;
    selectedButton.disabled=downloading || !exports.chosen.selected.size;
  }
  function renderExport() {
    sessionSelect.replaceChildren(...exports.sessions.map(s=>{
      const item=element("option",null,"Trace "+s.number+(s===exports.current?" (current)":""));
      item.value=String(s.number);
      return item;
    }));
    sessionSelect.value=String(exports.chosen.number);
    const selected=exports.chosen;
    const rows=selected.rows.map(r=>{
      const label=element("label");
      const input=element("input");
      input.type="checkbox";
      input.checked=selected.selected.has(r.comment_id);
      input.addEventListener("change",()=>{
        exports.setSelected(r.comment_id,input.checked);
        exportButtons();
      });
      label.append(input,doc.createTextNode(`Comment ${r.comment_id} · ${r.operation} · ${r.outcome || "Unknown"}`));
      return label;
    });
    commentList.replaceChildren(...rows);
    exportButtons();
  }
  async function refreshExports() {
    const session=exports.chosen, serial=++refreshSerial;
    try {
      const response=await fetcher(summaryEndpoint,{headers:{"X-AIDM-Trace-Session-Key":session.key},cache:"no-store"});
      if(serial!==refreshSerial || session!==exports.chosen) return;
      if(!response.ok) {
        exportStatus.textContent=response.status===404?"No completed comments.":"Trace summary unavailable.";
        return;
      }
      const data=await response.json();
      if(serial!==refreshSerial || session!==exports.chosen) return;
      exports.update(session,data);
      renderExport();
      exportStatus.textContent=`${session.rows.length} completed comments · only archived comments are exportable.`;
    } catch {
      if(serial===refreshSerial) exportStatus.textContent="Trace summary unavailable.";
    }
  }
  async function download(mode) {
    const session=exports.chosen, request=exports.request(mode);
    if(!request || downloading) return;
    downloading=true; exportButtons();
    try {
      const response=await fetcher(exportEndpoint,{method:"POST",
        headers:{"Content-Type":"application/json","X-AIDM-Trace-Session-Key":session.key},
        body:JSON.stringify(request),cache:"no-store"});
      if(!response.ok) throw Error("Trace export unavailable");
      const blob=await response.blob();
      const name=/filename="([a-zA-Z0-9_.-]+)"/.exec(response.headers.get("content-disposition")||"")?.[1]
        || (mode==="summary"?"summary.json":mode==="selected"&&request.selected.length===1?"comment.html":"trace.zip");
      const url=URL.createObjectURL(blob);
      const link=element("a");
      link.href=url; link.download=name;
      doc.body.append(link); link.click(); link.remove();
      setTimeout(()=>URL.revokeObjectURL(url),1000);
      exportStatus.textContent="Export downloaded.";
    } catch {
      exportStatus.textContent="Trace export unavailable. Try refreshing completed comments.";
    } finally {downloading=false; exportButtons();}
  }
  doc.getElementById("trace-new").addEventListener("click",()=>{
    exports.start();
    // Rotate diagnostics only; no game command or reset. Old in-flight
    // workers retain their admission-time session, and all files survive.
    history=new TraceHistory(); count=0; turns.replaceChildren();
    refreshSelection(); renderExport();
    ++refreshSerial;
    exportStatus.textContent="New trace started. Prior sessions are available in the export selector.";
  });
  sessionSelect.addEventListener("change",()=>{
    exports.choose(Number(sessionSelect.value));
    renderExport(); refreshExports();
  });
  doc.getElementById("trace-export-refresh").addEventListener("click",refreshExports);
  entireButton.addEventListener("click",()=>download("entire"));
  summaryButton.addEventListener("click",()=>download("summary"));
  selectedButton.addEventListener("click",()=>download("selected"));
  renderExport();

  function showGraph(markup) {
    // The same server graph renderer as the standalone HTML archive.
    // Copy only known presentation elements and attributes, never executable markup.
    const parsed=new DOMParser().parseFromString(markup,"text/html");
    const allowed=new Set(["div","p","svg","rect","ellipse","circle","text","title","defs","symbol","image","use"]);
    const attrs=new Set(["class","viewBox","role","aria-label","x","y","width","height","fill","stroke","cx","cy","rx","ry","r","transform","fill-opacity","text-anchor","font-size"]);
    function copy(src, symbols=new Set()) {
      if (src.nodeType===3) return doc.createTextNode(src.textContent);
      if (src.nodeType!==1 || !allowed.has(src.localName)) return null;
      const svg=src.namespaceURI==="http://www.w3.org/2000/svg";
      if(src.localName==="svg") symbols=new Set(Array.from(src.querySelectorAll("defs > symbol[id]"), n=>n.id).filter(id=>/^aidm-counter-[a-f0-9]{32}$/.test(id)));
      const dest=svg?doc.createElementNS(src.namespaceURI,src.localName):doc.createElement(src.localName);
      for(const a of src.attributes) {
        if ((attrs.has(a.name) && !/url\s*\(/i.test(a.value)) || (svg && safeCounterAttribute(src.localName,a.name,a.value,symbols))) dest.setAttribute(a.name,a.value);
      }
      for(const child of src.childNodes) { const safe=copy(child,symbols); if(safe) dest.appendChild(safe); }
      return dest;
    }
    const nodes=Array.from(parsed.body.childNodes,node=>copy(node)).filter(Boolean);
    graph.replaceChildren(...nodes);
  }
  function refreshGraph() {
    const selected=history.selected;
    const snapshot=history.graph;
    if(snapshot) {
      showGraph(snapshot.markup);
      graphStatus.textContent=snapshot.phase+" · Comment "+selected.number;
    } else {
      graph.replaceChildren();
      graphStatus.textContent=selected?"Position graph unavailable for this comment.":"Waiting for encounter";
    }
    beforeButton.disabled=!selected?.before;
    afterButton.disabled=!selected?.after;
    beforeButton.setAttribute("aria-pressed",String(snapshot?.phase==="Before"));
    afterButton.setAttribute("aria-pressed",String(snapshot?.phase==="After"));
  }
  function refreshSelection() {
    const selected=history.selected;
    for(const entry of history.entries) entry.turn.hidden=entry!==selected;
    position.textContent=selected?`Comment ${selected.number} / ${count} · ${history.isLive?"Latest":"History"}`:"No comments";
    commentText.textContent=selected?.comment || "";
    previousButton.disabled=history.index<=0;
    nextButton.disabled=history.index<0 || history.isLive;
    liveButton.disabled=!selected || history.isLive;
    refreshGraph();
  }
  function navigate(offset) {
    history.move(offset);
    refreshSelection();
    body.scrollTop=0;
  }
  previousButton.addEventListener("click",()=>navigate(-1));
  nextButton.addEventListener("click",()=>navigate(1));
  liveButton.addEventListener("click",()=>{history.live();refreshSelection();body.scrollTop=0;});
  beforeButton.addEventListener("click",()=>{history.phase="before";refreshGraph();});
  afterButton.addEventListener("click",()=>{history.phase="after";refreshGraph();});
  refreshSelection();
  return (correlationId, comment) => {
    // Independent random per-turn capability, never in URL, transcript or archive.
    const key=traceKey(), traceSession=exports.current;
    const number=++count;
    const turn=element("section","trace-turn");
    const status=element("p","trace-meta","Connecting…");
    const flow=element("div","trace-flow");
    turn.append(status,flow); turns.appendChild(turn);
    // Preserve each comment's DOM/disclosure state and both position snapshots.
    const entry={number,comment:comment || "Control",turn,before:null,after:null};
    const removed=history.append(entry);
    if(removed) removed.turn.remove();
    refreshSelection();
    const nodes=new Map();
    let cursor=0, finished=false, attempts=0, done=false;
    function update(step) {
      let view=nodes.get(step.id);
      if (!view) {
        const wrapper=element("div","trace-node");
        const call=element("details",step.label.startsWith("LLM ")?"trace-call llm":"trace-call");
        const summary=element("summary");
        const label=element("b",null,`${step.id}. ${step.label}`);
        const meta=element("span","trace-meta");
        const content=element("div");
        const children=element("div","trace-children");
        summary.append(label,meta); call.append(summary,content);
        wrapper.append(call,children);
        (nodes.get(step.parent)?.children || flow).appendChild(wrapper);
        view={meta,content,children,sections:0}; nodes.set(step.id,view);
      }
      view.meta.textContent=`${step.label.startsWith("LLM ")?"LLM":"Python"} · +${step.started_ms} ms · ${step.elapsed_ms==null?"running":step.elapsed_ms+" ms"} · ${step.thread}`;
      for(const [label,value] of step.sections.slice(view.sections)) {
        const pre=element("pre",null,value);
        if (value.length>900) {
          const detail=element("details","trace-payload");
          detail.append(element("summary",null,`Expand ${label} (${value.length} characters)`),pre);
          view.content.appendChild(detail);
        } else view.content.append(element("b",null,label),pre);
        view.sections++;
      }
    }
    async function poll() {
      if(done || traceSession!==exports.current) return;
      try {
        const response=await fetcher(`${endpoint}?after=${cursor}`,{headers:{"X-AIDM-Trace-Key":key},cache:"no-store"});
        if(response.ok) {
          const data=await response.json();
          if(traceSession!==exports.current) return;
          if (!Number.isInteger(data.revision) || !Array.isArray(data.steps)) throw Error("Invalid trace");
          for(const step of data.steps) update(step);
          cursor=data.revision;
          if(Number.isInteger(data.sequence)) {entry.number=data.sequence; count=Math.max(count,data.sequence);}
          status.textContent=`${data.complete?(data.archived===false?"Complete · archive unavailable":"Complete"):"Running"} · ${nodes.size} calls · ${data.dropped} omitted`;
          if(typeof data.comment==="string") entry.comment=data.comment;
          if(typeof data.graph_before==="string") entry.before=data.graph_before;
          if(typeof data.graph_after==="string") entry.after=data.graph_after;
          // Preserve the previous API projection for compatibility with older hosts.
          if(typeof data.graph==="string" && data.graph_phase==="Before" && !entry.before) entry.before=data.graph;
          if(typeof data.graph==="string" && data.graph_phase==="After" && !entry.after) entry.after=data.graph;
          if(history.selected===entry) {
            commentText.textContent=entry.comment;
            if(typeof data.graph==="string" || typeof data.graph_before==="string" || typeof data.graph_after==="string") refreshGraph();
          }
          if(data.complete) {done=true; if(exports.chosen===traceSession) refreshExports(); return;}
          attempts=0;
        } else if (++attempts>12 && finished) {
          status.textContent="Trace unavailable"; done=true; return;
        }
      } catch {
        if (++attempts>12 && finished) {status.textContent="Trace unavailable"; done=true; return;}
      }
      if(!done) setTimeout(poll,400);
    }
    // First poll may precede worker registration; subsequent polls pick it up.
    setTimeout(poll,100);
    return {key,sessionKey:traceSession.key,finish(){finished=true;}};
  };
}


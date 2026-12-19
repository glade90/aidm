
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
  const history=new TraceHistory();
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
    const key=Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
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
      if(done) return;
      try {
        const response=await fetcher(`${endpoint}?after=${cursor}`,{headers:{"X-AIDM-Trace-Key":key},cache:"no-store"});
        if(response.ok) {
          const data=await response.json();
          if (!Number.isInteger(data.revision) || !Array.isArray(data.steps)) throw Error("Invalid trace");
          for(const step of data.steps) update(step);
          cursor=data.revision;
          status.textContent=`${data.complete?"Complete":"Running"} · ${nodes.size} calls · ${data.dropped} omitted`;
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
          if(data.complete) {done=true; return;}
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
    return {key,finish(){finished=true;}};
  };
}


/* Private, opt-in diagnostic view. No gameplay commands or rule calculations. */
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
  let latest=0;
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
    const allowed=new Set(["div","p","svg","rect","ellipse","circle","text","title"]);
    const attrs=new Set(["class","viewBox","role","aria-label","x","y","width","height","fill","stroke","cx","cy","rx","ry","r","transform","fill-opacity","text-anchor","font-size"]);
    function copy(src) {
      if (src.nodeType===3) return doc.createTextNode(src.textContent);
      if (src.nodeType!==1 || !allowed.has(src.localName)) return null;
      const svg=src.namespaceURI==="http://www.w3.org/2000/svg";
      const dest=svg?doc.createElementNS(src.namespaceURI,src.localName):doc.createElement(src.localName);
      for(const a of src.attributes) {
        if (attrs.has(a.name) && !/url\s*\(/i.test(a.value)) dest.setAttribute(a.name,a.value);
      }
      for(const child of src.childNodes) { const safe=copy(child); if(safe) dest.appendChild(safe); }
      return dest;
    }
    const nodes=Array.from(parsed.body.childNodes,copy).filter(Boolean);
    graph.replaceChildren(...nodes);
  }
  return (correlationId, comment) => {
    // Independent random per-turn capability, never in URL, transcript or archive.
    const key=Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,"0")).join("");
    const number=++count;
    latest=number;
    const turn=element("details","trace-turn");
    turn.open=true;
    // Preserve older calls and their disclosure state; collapse old comment groups.
    for(const previous of turns.children) previous.open=false;
    const title=element("summary",null,`Comment ${number} · ${comment || "Control"}`);
    const status=element("p","trace-meta","Connecting…");
    const flow=element("div","trace-flow");
    turn.append(title,status,flow); turns.appendChild(turn);
    // Keep a bounded recent browser history, independent of disk archive.
    while(turns.children.length>12) turns.firstElementChild.remove();
    const nodes=new Map();
    let cursor=0, finished=false, attempts=0, done=false, timer;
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
          if(number===latest && typeof data.graph==="string") {
            showGraph(data.graph);
            graphStatus.textContent=`${data.graph_phase} · Comment ${number}`;
          }
          if(data.complete) {done=true; return;}
          attempts=0;
        } else if (++attempts>12 && finished) {
          status.textContent="Trace unavailable"; done=true; return;
        }
      } catch {
        if (++attempts>12 && finished) {status.textContent="Trace unavailable"; done=true; return;}
      }
      if(!done) timer=setTimeout(poll,400);
    }
    // First poll may precede worker registration; subsequent polls pick it up.
    timer=setTimeout(poll,100);
    return {key,finish(){finished=true;}};
  };
}


import test from "node:test";
import assert from "node:assert/strict";
import {TraceHistory,TraceExportSelection,safeCounterAttribute} from "../static/live-trace.mjs";

test("history navigation switches the exact comment and graph; live follows only latest",()=>{
  const h=new TraceHistory();
  const first={number:1,before:"first before",after:"first after"};
  const second={number:2,before:"second before",after:null};
  h.append(first); h.append(second);
  assert.equal(h.selected,second);
  assert.deepEqual(h.graph,{markup:"second before",phase:"Before"});
  h.move(-1);
  assert.equal(h.selected,first);
  assert.deepEqual(h.graph,{markup:"first after",phase:"After"});
  h.phase="before";
  assert.deepEqual(h.graph,{markup:"first before",phase:"Before"});
  second.after="second after";
  const third={number:3,before:null,after:null};
  h.append(third);
  assert.equal(h.selected,first);
  assert.equal(h.graph.markup,"first before");
  h.move(1);
  assert.equal(h.graph.markup,"second after");
  h.live();
  assert.equal(h.selected,third);
  assert.equal(h.graph,null);
  assert.equal(h.isLive,true);
  h.move(1);
  assert.equal(h.selected,third);
  const fourth={number:4,before:"fourth before",after:null};
  h.append(fourth);
  assert.equal(h.selected,fourth);
  assert.equal(h.graph.markup,"fourth before");
});

test("bounded history evicts only oldest and never leaves dangling selection",()=>{
  const h=new TraceHistory(2);
  const a={number:1}, b={number:2}, c={number:3};
  h.append(a); h.append(b); h.move(-1);
  assert.equal(h.append(c),a);
  assert.equal(h.selected,b);
  assert.equal(h.index,0);
  h.move(-1); assert.equal(h.selected,b);
  h.move(1); assert.equal(h.selected,c);
});


test("counter markup admits only bounded WebP data and local graph symbols",()=>{
  const id="aidm-counter-"+"a".repeat(32);
  const symbols=new Set([id]);
  assert.equal(safeCounterAttribute("symbol","id",id,symbols),true);
  assert.equal(safeCounterAttribute("image","href","data:image/webp;base64,UklGAAAA",symbols),true);
  assert.equal(safeCounterAttribute("use","href","#"+id,symbols),true);
  for(const bad of ["https://example.com/x.webp","javascript:alert(1)","data:image/svg+xml;base64,UklGAAAA",
                    "data:image/webp;base64,UklG<script>","data:image/webp;base64,UklG"+"A".repeat(90000)]) {
    assert.equal(safeCounterAttribute("image","href",bad,symbols),false);
  }
  assert.equal(safeCounterAttribute("use","href","#aidm-counter-"+"b".repeat(32),symbols),false);
  assert.equal(safeCounterAttribute("image","onload","alert(1)",symbols),false);
  assert.equal(safeCounterAttribute("div","id",id,symbols),false);
});


test("export selection rotates independently and retains previous sessions",()=>{
  let calls=0;
  const selection=new TraceExportSelection(()=>String(++calls));
  const first=selection.current;
  selection.update(first,{trace_session:"a",comments:[1,2,3].map(comment_id=>({comment_id}))});
  selection.setSelected(3,true);
  selection.setSelected(1,true);
  selection.setSelected(4,true);
  assert.deepEqual(selection.request("selected"),{mode:"selected",selected:[1,3]});
  const second=selection.start();
  assert.notEqual(first.key,second.key);
  assert.equal(selection.request("selected"),null);
  selection.update(first,{trace_session:"a",comments:[1,2,3,4].map(comment_id=>({comment_id}))});
  selection.update(second,{trace_session:"b",comments:[{comment_id:1}]});
  assert.equal(selection.chosen,second);
  selection.choose(1);
  assert.deepEqual(selection.request("selected"),{mode:"selected",selected:[1,3]});
  assert.deepEqual(selection.request("entire"),{mode:"entire"});
  assert.deepEqual(selection.request("summary"),{mode:"summary"});
  assert.equal(selection.current,second);
});

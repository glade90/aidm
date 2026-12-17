
import test from "node:test";
import assert from "node:assert/strict";
import {TraceHistory} from "../static/live-trace.mjs";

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

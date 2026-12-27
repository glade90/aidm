/* Offline JavaScript browser-client tests for AIDM-DES-014.1.
 * Run from repo root: node --test aidm/web/test/chat_client.test.mjs
 * Requires only Node's built-in test runner; no npm dependencies/network.
 */
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { mountLiveTrace } from "../static/live-trace.mjs";

import { ChatApiClient } from "../static/client.mjs";
import { mountChat, formatRoll } from "../static/chat.mjs";

function ids() {
  let count = 0;
  return (prefix) => `${prefix}-${++count}`;
}

function reply({ status = "COMPLETED", message = "Simulation only: no dice or HP.",
                 session = "session-1", correlation = "turn-2",
                 simulated = true, httpStatus = 200 } = {}) {
  return {
    status: httpStatus, ok: httpStatus >= 200 && httpStatus < 300,
    async json() {
      return { status, message, session_id: session,
               correlation_id: correlation, simulated };
    },
  };
}

test("only /api/turn is called; original text, stable session, distinct correlations", async () => {
  const calls = [];
  const fetcher = async (url, options) => {
    calls.push({ url, options });
    return reply({ correlation: `turn-${calls.length + 1}` });
  };
  const client = new ChatApiClient({ fetcher, idFactory: ids() });
  const original = "I swing my sword at the orc.";
  const first = await client.send(original);
  const second = await client.send(original);
  assert.equal(first.status, "COMPLETED");
  assert.equal(second.status, "COMPLETED");
  assert.equal(first.simulated, true);
  assert.deepEqual(calls.map((c) => c.url), ["/api/turn", "/api/turn"]);
  assert.deepEqual(calls.map((c) => c.options.method), ["POST", "POST"]);
  assert.deepEqual(calls.map((c) => JSON.parse(c.options.body)), [
    { message: original, session_id: "session-1", correlation_id: "turn-2" },
    { message: original, session_id: "session-1", correlation_id: "turn-3" },
  ]);
});

test("default browser fetch retains native global receiver and sends POST", async () => {
  // Real browser Window.fetch may reject an arbitrary this receiver with
  // TypeError: Illegal invocation. Our other tests injected arrow functions,
  // which failed to detect that production-only bug.
  const original = globalThis.fetch;
  const requests = [];
  globalThis.fetch = function (url, options) {
    assert.equal(this, globalThis, "fetch must be called on the global receiver");
    const body = JSON.parse(options.body);
    requests.push({ url, options, body });
    return Promise.resolve(reply({
      session: body.session_id, correlation: body.correlation_id,
    }));
  };
  try {
    const client = new ChatApiClient({ idFactory: ids() }); // DEFAULT fetcher
    const result = await client.send("I swing my sword at the orc.");
    assert.equal(result.status, "COMPLETED");
    assert.equal(result.simulated, true);
    assert.equal(requests.length, 1);
    assert.equal(requests[0].url, "/api/turn");
    assert.equal(requests[0].options.method, "POST");
    assert.equal(requests[0].body.message, "I swing my sword at the orc.");
  } finally {
    globalThis.fetch = original;
  }
});

test("blank input gives clarification and does not call network", async () => {
  const client = new ChatApiClient({
    fetcher: () => { throw new Error("SHOULD_NOT_FETCH"); },
    idFactory: ids(),
  });
  const response = await client.send("   ");
  assert.equal(response.status, "NEEDS_PLAYER_INPUT");
  assert.match(response.message, /enter a message/i);
});

test("unsupported request returns readable blocked result without mechanics", async () => {
  const client = new ChatApiClient({
    fetcher: async () => reply({
      status: "BLOCKED", message: "This operation is not supported.", simulated: false,
    }),
    idFactory: ids(),
  });
  const result = await client.send("Look around");
  assert.equal(result.status, "BLOCKED");
  assert.equal(result.message, "This operation is not supported.");
  assert.equal(result.simulated, false);
});

test("422 validation reports clarification even when Meta generated a new ID", async () => {
  const client = new ChatApiClient({
    fetcher: async () => reply({
      status: "NEEDS_PLAYER_INPUT", httpStatus: 422,
      correlation: "server-validation-correlation", simulated: false,
    }),
    idFactory: ids(),
  });
  const result = await client.send("valid but rejected");
  assert.equal(result.status, "NEEDS_PLAYER_INPUT");
  assert.match(result.message, /check your message/i);
});

test("network outage and subsequent recovery never disclose raw exception", async () => {
  let count = 0;
  const client = new ChatApiClient({
    fetcher: async () => {
      if (++count === 1) throw new Error("SECRET backend traceback");
      return reply({ correlation: "turn-3" });
    },
    idFactory: ids(),
  });
  const failure = await client.send("I swing my sword at the orc.");
  assert.equal(failure.status, "ERROR");
  assert.doesNotMatch(failure.message, /SECRET|traceback/);
  const recovered = await client.send("I swing my sword at the orc.");
  assert.equal(recovered.status, "COMPLETED");
  assert.equal(count, 2);
});

test("mismatched session/correlation and malformed reply fail closed", async () => {
  const bad = [
    reply({ session: "other-session" }),
    reply({ correlation: "other-correlation" }),
    { status: 200, ok: true, json: async () => "<html>" },
    { status: 200, ok: true, json: async () => { throw new Error("SECRET"); } },
  ];
  for (const response of bad) {
    const client = new ChatApiClient({
      fetcher: async () => response, idFactory: ids(),
    });
    const out = await client.send("hello");
    assert.equal(out.status, "ERROR");
    assert.doesNotMatch(out.message, /SECRET|<html>/);
  }
});

test("failed HTTP request cannot be mistaken for completed combat", async () => {
  const client = new ChatApiClient({
    fetcher: async () => reply({ status: "COMPLETED", httpStatus: 503 }),
    idFactory: ids(),
  });
  assert.equal((await client.send("hello")).status, "ERROR");
});

class FakeElement {
  constructor() {
    this.listeners = {};
    this.children = [];
    this.dataset = {};
    this.value = "";
    this.disabled = false;
    this.scrollHeight = 150;
    this.scrollTop = 0;
    this.className = "";
    this.textContent = "";
    this.parentElement = null;
    this.focusCount = 0;
  }
  addEventListener(name, cb) { this.listeners[name] = cb; }
  appendChild(item) { this.children.push(item); }
  replaceChildren(...items) { this.children = items; }
  focus() { this.focusCount++; }
  requestSubmit() {
    return this.listeners.submit?.({ preventDefault() {} });
  }
  set innerHTML(_) { throw new Error("Unsafe innerHTML insertion attempted"); }
}

function fakeDocument() {
  const elements = {};
  for (const id of ["chat-form", "player-message", "send-button",
                    "transcript", "service-status"]) {
    elements[id] = new FakeElement();
  }
  elements["service-status"].parentElement = new FakeElement();
  return {
    elements,
    getElementById: (id) => elements[id],
    createElement: () => new FakeElement(),
  };
}

test("DOM blocks duplicate pending submits and displays untrusted markup as text", async () => {
  const doc = fakeDocument();
  doc.elements["player-message"].value = "I swing my sword at the orc.";
  let invocations = 0;
  let finish;
  const client = {
    send: async () => {
      invocations++;
      return new Promise((resolve) => { finish = resolve; });
    },
  };
  const view = mountChat({ documentRef: doc, client });
  const first = view.submit({ preventDefault() {} });
  const second = view.submit({ preventDefault() {} });
  await second;
  assert.equal(invocations, 1);
  assert.equal(view.isPending(), true);
  assert.equal(doc.elements["send-button"].disabled, true);
  assert.equal(doc.elements["transcript"].children.length, 1);
  finish({ status: "COMPLETED", message: "<img src=x onerror=alert(1)>",
           simulated: true });
  await first;
  assert.equal(view.isPending(), false);
  assert.equal(doc.elements["send-button"].disabled, false);
  assert.equal(doc.elements["transcript"].children.length, 2);
  const dm = doc.elements["transcript"].children[1];
  assert.equal(dm.children[1].textContent, "<img src=x onerror=alert(1)>");
  assert.match(dm.children[2].textContent, /Simulated/);
});

test("keyboard Enter sends, Shift+Enter does not; UI can recover from failure", async () => {
  const doc = fakeDocument();
  const form = doc.elements["chat-form"];
  const input = doc.elements["player-message"];
  const log = doc.elements["transcript"];
  const client = {
    count: 0,
    async send() {
      this.count++;
      return this.count === 1
        ? { status: "ERROR", message: "Service temporarily unavailable", simulated: false }
        : { status: "BLOCKED", message: "Unsupported action", simulated: false };
    },
  };
  mountChat({ documentRef: doc, client });
  input.value = "first request";
  input.listeners.keydown({ key: "Enter", shiftKey: true,
                            preventDefault() { throw new Error("should not prevent"); } });
  assert.equal(client.count, 0);
  input.listeners.keydown({ key: "Enter", shiftKey: false, isComposing: false,
                            preventDefault() {} });
  await new Promise(setImmediate);
  assert.equal(client.count, 1);
  assert.match(log.children[1].className, /message--error/);
  input.value = "second request";
  await form.requestSubmit();
  assert.equal(client.count, 2);
  assert.equal(log.children[3].children[1].textContent, "Unsupported action");
});


test("combat roll display uses signed aggregate modifier and recorded damage floor", () => {
  assert.equal(formatRoll(5, 1, 6), "5 + 1 = 6");
  assert.equal(formatRoll(10, -1, 9), "10 - 1 = 9");
  assert.equal(formatRoll(7, 3, 10), "7 + 3 = 10");
  assert.equal(formatRoll(4, 0, 4), "4 + 0 = 4");
  assert.equal(formatRoll(1, -3, 0, true), "max(0, 1 - 3) = 0");
});


test("prefixed browser endpoint sends only the same Meta POST contract", async () => {
  const calls = [];
  const client = new ChatApiClient({
    endpoint: "/aidm/api/turn", idFactory: ids(),
    fetcher: async (url, options) => {
      calls.push({url, options});
      return reply();
    },
  });
  assert.equal((await client.send("I swing my sword at the orc.")).status, "COMPLETED");
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "/aidm/api/turn");
  assert.equal(calls[0].options.method, "POST");
});


test("optional diagnostic capability is header-only and completes independently of turn outcome", async () => {
  const key="a".repeat(32);
  let finished=0;
  const client=new ChatApiClient({
    idFactory:ids(),
    traceObserver(correlation,comment) {
      assert.equal(correlation,"turn-2");
      assert.equal(comment,"Inspect");
      return {key,finish(){finished++;}};
    },
    fetcher:async (url,options)=>{
      assert.equal(url,"/api/turn");
      assert.equal(options.headers["X-AIDM-Trace-Key"],key);
      assert.ok(!options.body.includes(key));
      return reply();
    },
  });
  assert.equal((await client.send("Inspect")).status,"COMPLETED");
  assert.equal(finished,1);
});

const speakerFixture = {
  encounter_id:"enc-a",state_version:0,current_round:1,log_next_cursor:1,new_log_entries:[],
  awaiting_player:true,next_decision:{actor_id:"sho",decision_token:"tok",input_kind:"ACTOR_CLARIFICATION",input_label:"Sho:"},
  available_speakers:[{actor_id:"alho",name:"Alho"},{actor_id:"sho",name:"Sho"}],
  party_status:[{actor_id:"alho",name:"Alho"},{actor_id:"sho",name:"Sho"},{actor_id:"evro",name:"Evro"}],
};

test("stable speaker claim is separate from decision actor and original text; control requests omit it", async()=>{
  const calls=[];
  const client=new ChatApiClient({idFactory:ids(),fetcher:async(url,opts)=>{
    const req=JSON.parse(opts.body);calls.push(req);
    return {ok:true,status:200,async json(){return {status:"NEEDS_PLAYER_INPUT",message:"Ready.",
      session_id:req.session_id,correlation_id:req.correlation_id,combat:speakerFixture,
      ...(req.speaker_actor_id ? {player_speaker:{actor_id:"alho",name:"Alho"},response_speaker:{actor_id:"evro",name:"Evro"}} : {})};}};
  }});
  await client.startCombat();
  const r=await client.send("Evro, are you ready?","alho");
  assert.equal(calls[1].message,"Evro, are you ready?");
  assert.equal(calls[1].speaker_actor_id,"alho");
  assert.equal(calls[1].combat.actor_id,"sho");
  assert.deepEqual(r.responseSpeaker,{actor_id:"evro",name:"Evro"});
  assert.equal((await client.send("I attack","evro")).status,"BLOCKED");
  assert.equal(calls.length,2);
  await client.viewCombatLog();
  assert.equal(calls[2].speaker_actor_id,undefined);
});

test("selector changes during pending request preserve historical label and NPC reply attribution",async()=>{
  const doc=fakeDocument();
  for(const id of ["active-speaker","speaker-control","player-message-label","combat-start","combat-reset"])
    doc.elements[id]=new FakeElement();
  doc.elements["speaker-control"].hidden=true;
  const submitted=[];
  let finish;
  const client={combatState:null,
    async startCombat(){ this.combatState=speakerFixture;return {status:"NEEDS_PLAYER_INPUT",message:"Party declare.",combat:speakerFixture}; },
    async send(text,speaker){submitted.push({text,speaker}); return new Promise(resolve=>{finish=resolve;});},
    async resetCombat(){this.combatState={...speakerFixture,encounter_id:"enc-b"};return {status:"NEEDS_PLAYER_INPUT",message:"New battle",combat:this.combatState};}
  };
  const mount=mountChat({documentRef:doc,client,confirmReset:()=>true});
  await doc.elements["combat-start"].listeners.click();
  const select=doc.elements["active-speaker"],input=doc.elements["player-message"],label=doc.elements["player-message-label"];
  assert.deepEqual(select.children.map(o=>o.textContent),["Party","Alho","Sho"]);
  assert.equal(label.textContent,"Party:");
  select.value="alho";select.listeners.change();
  assert.equal(label.textContent,"Alho:");
  input.value="Evro, are you ready?";
  const pending=mount.submit({preventDefault(){}});
  assert.deepEqual(submitted,[{text:"Evro, are you ready?",speaker:"alho"}]);
  select.value="sho";select.listeners.change();
  assert.equal(label.textContent,"Sho:");
  const log=doc.elements["transcript"];
  assert.equal(log.children[1].children[0].textContent,"Alho");
  finish({status:"NEEDS_PLAYER_INPUT",message:"Ready.",responseSpeaker:{actor_id:"evro",name:"Evro"},combat:speakerFixture});
  await pending;
  assert.equal(log.children[2].children[0].textContent,"Evro");
  assert.equal(log.children[1].children[0].textContent,"Alho");
  assert.equal(select.value,"sho");
  assert.equal(label.textContent,"Sho:");
  await doc.elements["combat-reset"].listeners.click();
  assert.equal(select.value,"");
  assert.equal(label.textContent,"Party:");
});


test("selected speaker survives pending/late receipt, wrong returned identity fails closed",async()=>{
  const doc=fakeDocument();
  for(const id of ["active-speaker","speaker-control","player-message-label","combat-start","combat-reset","combat-log"])
    doc.elements[id]=new FakeElement();
  doc.elements["speaker-control"].hidden=true;
  const calls=[];
  let reads=0, release;
  const gate=new Promise(resolve=>{release=resolve;});
  const client=new ChatApiClient({idFactory:ids(),fetcher:async(url,opts)=>{
    const req=JSON.parse(opts.body);calls.push(req);
    const kind=req.combat.kind;
    const base={session_id:req.session_id,correlation_id:req.correlation_id,simulated:false};
    if(kind==="START") return {ok:true,status:200,json:async()=>({...base,status:"NEEDS_PLAYER_INPUT",combat:speakerFixture,message:"Declare."})};
    if(kind==="DECLARE") return {ok:false,status:504,json:async()=>({...base,status:"ERROR",combat:null,message:"Unknown outcome."})};
    assert.equal(kind,"VIEW_LOG");
    assert.equal(req.speaker_actor_id,undefined);
    assert.equal(req.combat.reconcile_correlation_id,calls[1].correlation_id);
    const receipt={correlation_id:calls[1].correlation_id,state:"RESOLVED"};
    reads++;
    // First poll's fabricated Sho identity does not imply a verified result.
    return {ok:true,status:200,json:async()=>({...base,status:"NEEDS_PLAYER_INPUT",
      recovery:receipt,combat:speakerFixture,message:"Ready.",
      player_speaker:reads===1?{actor_id:"sho",name:"Sho"}:{actor_id:"alho",name:"Alho"},
      response_speaker:{actor_id:"evro",name:"Evro"}})};
  }});
  const mounted=mountChat({documentRef:doc,client,recoveryDelay:()=>gate,maxRecoveryPolls:1});
  await doc.elements["combat-start"].listeners.click();
  const select=doc.elements["active-speaker"], input=doc.elements["player-message"],log=doc.elements["transcript"];
  select.value="alho";select.listeners.change();
  input.value="Evro, are you ready?";
  const inFlight=mounted.submit({preventDefault(){}});
  await new Promise(setImmediate);
  assert.equal(client.pendingRecovery.speakerActorId,"alho");
  assert.equal(calls[1].speaker_actor_id,"alho");
  select.value="sho";select.listeners.change();
  assert.equal(log.children[1].children[0].textContent,"Alho");
  release();await inFlight;
  assert.equal(client.actionUncertain,true);
  assert.equal(log.children.filter(item=>item.children[0]?.textContent==="Evro").length,0);
  // Explicit journal read recovers the verified original NPC response.
  await doc.elements["combat-log"].listeners.click();
  assert.equal(client.actionUncertain,false);
  assert.equal(select.value,"sho");
  assert.equal(log.children[1].children[0].textContent,"Alho");
  assert.equal(log.children.filter(item=>item.children[0]?.textContent==="Evro").length,1);
  assert.deepEqual(calls.map(x=>x.combat.kind),["START","DECLARE","VIEW_LOG","VIEW_LOG"]);
});


// DES-035.7: use the real initial template and mounted trace observer. The
// DOM/fetch/timer doubles isolate presentation from live combat/model calls.
test("armed trace starts collapsed, polls through combat, and reopens history and exports", async (t) => {
  class TraceElement extends FakeElement {
    constructor(tag, attrs = "") {
      super();
      this.tag = tag;
      this.hidden = /(?:^|\s)hidden(?:\s|$)/.test(attrs);
      this.className = /\bclass="([^"]+)"/.exec(attrs)?.[1] || "";
      this.attrs = new Map([...attrs.matchAll(/([\w-]+)="([^"]*)"/g)].map(m => [m[1], m[2]]));
      this.classList = {
        contains: name => this.className.split(/\s+/).includes(name),
        toggle: (name, force) => {
          const names = new Set(this.className.split(/\s+/).filter(Boolean));
          if (force) names.add(name); else names.delete(name);
          this.className = [...names].join(" ");
        },
      };
    }
    setAttribute(name, value) { this.attrs.set(name, value); }
    getAttribute(name) { return this.attrs.get(name); }
    append(...items) { for (const item of items) this.appendChild(item); }
    appendChild(item) { super.appendChild(item); item.parentElement = this; }
    remove() { if (this.parentElement) this.parentElement.children = this.parentElement.children.filter(c => c !== this); }
    click() {
      if (this.tag === "a") downloads.push({ href: this.href, name: this.download });
      return this.listeners.click?.();
    }
  }
  const markup = readFileSync(new URL("../static/index.html", import.meta.url), "utf8");
  const elements = Object.fromEntries([...markup.matchAll(/<([a-z][a-z0-9-]*)\b([^<>]*?\bid="([^"]+)"[^<>]*)>/g)]
    .map(([, tag, attrs, id]) => [id, new TraceElement(tag, attrs)]));
  const downloads = [];
  const doc = {
    getElementById: id => elements[id],
    createElement: tag => new TraceElement(tag),
    createTextNode: text => ({ textContent: text }),
    body: new TraceElement("body"),
  };
  const sidebar = elements["trace-sidebar"], body = elements["trace-body"], toggle = elements["trace-toggle"];
  toggle.textContent = /id="trace-toggle"[^>]*>([^<]+)/.exec(markup)[1];
  function checkVisibility(collapsed) {
    assert.equal(sidebar.hidden, false, "the authorised toggle stays available");
    assert.equal(body.hidden, collapsed);
    assert.equal(sidebar.classList.contains("is-collapsed"), collapsed);
    assert.equal(toggle.getAttribute("aria-expanded"), String(!collapsed));
    assert.equal(toggle.textContent, collapsed ? "▶ Show trace" : "◀ Hide trace");
    assert.equal(elements["chat-form"].hidden, false);
    assert.equal(elements["geo-column"].hidden, false);
  }
  assert.equal(sidebar.hidden, true, "host-off markup hides the entire sidebar");
  assert.equal(mountLiveTrace(doc, "/api/live-trace", () => assert.fail("unarmed trace")), null);
  sidebar.hidden = false; // Mirrors the host's authorised removal of the aside's hidden attribute.
  checkVisibility(true);

  const timers = [], turns = [], archived = [], exports = [];
  t.mock.method(globalThis, "setTimeout", callback => { timers.push(callback); return timers.length; });
  t.mock.method(URL, "createObjectURL", () => "blob:trace-test");
  t.mock.method(URL, "revokeObjectURL", () => {});
  const flush = () => new Promise(resolve => setImmediate(resolve));
  async function poll() {
    assert.ok(timers.length, "poll scheduled independently of visibility");
    await timers.shift()();
    await flush();
  }
  let finishRound;
  const fetcher = async (url, options) => {
    if (url === "/api/turn") {
      const request = JSON.parse(options.body);
      const key = options.headers["X-AIDM-Trace-Key"];
      const session = options.headers["X-AIDM-Trace-Session-Key"];
      assert.match(key, /^[a-f0-9]{32}$/);
      assert.match(session, /^[a-f0-9]{32}$/);
      assert.ok(!options.body.includes(key) && !options.body.includes(session));
      if (turns.length) assert.equal(session, turns[0].session);
      const turn = { key, session, complete: turns.length === 0, sequence: turns.length + 1, request };
      turns.push(turn);
      if (!turn.complete) await new Promise(resolve => { finishRound = () => { turn.complete = true; resolve(); }; });
      return { ok: true, status: 200, async json() {
        return {status: "NEEDS_PLAYER_INPUT", message: "Ready", session_id: request.session_id,
          correlation_id: request.correlation_id, combat: {
            encounter_id: "trace-test", state_version: turn.sequence, log_next_cursor: 0,
            new_log_entries: [], awaiting_player: true, next_decision: { input_kind: "PARTY_DECLARATION", decision_token: "token" },
          }};
      }};
    }
    if (url.startsWith("/api/live-trace?after=")) {
      const turn = turns.find(row => row.key === options.headers["X-AIDM-Trace-Key"]);
      assert.ok(turn, "polling uses the same capability as the game request");
      if (turn.complete && !archived.some(row => row.comment_id === turn.sequence)) {
        archived.push({comment_id: turn.sequence, operation: turn.request.combat.kind, outcome: "COMPLETED"});
      }
      return {ok: true, async json() { return {
        complete: turn.complete, archived: turn.complete, revision: turn.complete ? 2 : 1,
        steps: [{id: 1, parent: null, label: "Python operation", started_ms: 0,
          elapsed_ms: turn.complete ? 10 : null, thread: "test", sections: []}],
        sequence: turn.sequence, dropped: 0, comment: turn.request.message || "START",
      }; }};
    }
    assert.equal(options.headers["X-AIDM-Trace-Session-Key"], turns[0].session);
    if (url === "/api/trace-session") return {ok: true, async json() { return {trace_session: "archive", comments: archived}; }};
    assert.equal(url, "/api/trace-export");
    exports.push(JSON.parse(options.body));
    return {ok: true, headers: {get: () => 'attachment; filename="trace.zip"'},
      async blob() { return new Blob(["archive"]); }};
  };
  const observer = mountLiveTrace(doc, "/api/live-trace", fetcher);
  assert.equal(typeof observer, "function");
  checkVisibility(true);
  const client = new ChatApiClient({idFactory: ids(), fetcher, traceObserver: observer});
  const statusOf = index => elements["trace-turns"].children[index].children[0].textContent;

  assert.equal((await client.startCombat()).status, "NEEDS_PLAYER_INPUT");
  await poll();
  assert.equal(turns[0].request.combat.kind, "START");
  assert.match(statusOf(0), /^Complete/);
  checkVisibility(true);

  const round = client.send("Attack");
  assert.equal(turns[1].request.combat.kind, "DECLARE");
  await poll();
  assert.match(statusOf(1), /^Running/);
  checkVisibility(true);
  toggle.click();
  checkVisibility(false);
  assert.match(statusOf(1), /^Running/);
  assert.match(elements["trace-comment-position"].textContent, /Comment 2/);
  toggle.click();
  checkVisibility(true);
  finishRound();
  assert.equal((await round).status, "NEEDS_PLAYER_INPUT");
  await poll();
  assert.match(statusOf(1), /^Complete/);
  checkVisibility(true);

  toggle.click();
  checkVisibility(false);
  elements["trace-previous"].click();
  assert.match(elements["trace-comment-position"].textContent, /Comment 1/);
  assert.equal(elements["trace-turns"].children[0].hidden, false);
  assert.match(statusOf(0), /^Complete/);
  elements["trace-live"].click();
  assert.match(elements["trace-comment-position"].textContent, /Comment 2/);
  assert.equal(elements["trace-turns"].children[1].hidden, false);
  assert.equal(archived.length, 2);
  assert.equal(elements["trace-export-entire"].disabled, false);
  await elements["trace-export-entire"].click();
  assert.deepEqual(exports, [{mode: "entire"}]);
  assert.deepEqual(downloads, [{href: "blob:trace-test", name: "trace.zip"}]);
  await poll(); // Revoke the test download URL.
  toggle.click();
  checkVisibility(true);
});

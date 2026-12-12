import test from "node:test";
import assert from "node:assert/strict";
import { formatBuildIdentity, monitorBuildIdentity } from "../static/build-identity.mjs";

const sha = "a".repeat(40);
const status = (build = {}) => ({ready:true, build:{version:"0.3.1",source_sha:sha,build_type:"development",dirty:false,...build}});
test("build label uses runtime identity and classification", () => {
  assert.equal(formatBuildIdentity(status()), "v0.3.1 · aaaaaaa · development");
  assert.equal(formatBuildIdentity(status({version:"0.3.2",build_type:"internal"})), "v0.3.2 · aaaaaaa · internal");
  assert.equal(formatBuildIdentity(status({version:"0.3.3.1",build_type:"internal"})), "v0.3.3.1 · aaaaaaa · internal");
  assert.match(formatBuildIdentity(status({dirty:true})), /dirty/);
});
test("unknown or unready build cannot look like a release", () => {
  for (const value of [null, {}, { ...status(), ready:false }, status({source_sha:"UNKNOWN"}), status({version:"invalid"}), status({version:"0.3.3.0"}), status({version:"0.4.0.1"}), status({build_type:"UNKNOWN"}), status({dirty:null})]) {
    assert.equal(formatBuildIdentity(value), "Version UNKNOWN");
  }
});
test("refreshes on reconnect and clears stale version on failure", async () => {
  const handlers = new Map(), el = {textContent:""};
  const win = {addEventListener:(k,f)=>handlers.set(k,f),removeEventListener:k=>handlers.delete(k)};
  let response = status();
  const stop = monitorBuildIdentity(el, {windowRef:win,documentRef:null,intervalMs:100000,
    fetchRef:async (url, options)=>{
      assert.equal(url,"/status");
      assert.equal(options.cache,"no-store");
      if (!response) throw Error("offline");
      return {ok:true,json:async()=>response};
    }});
  try {
    await new Promise(resolve=>setImmediate(resolve));
    assert.match(el.textContent,/v0.3.1/);
    response=status({version:"0.3.2"});
    await handlers.get("online")();
    assert.match(el.textContent,/v0.3.2/);
    response=null;
    await handlers.get("online")();
    assert.equal(el.textContent,"Version UNKNOWN · unavailable");
    handlers.get("offline")();
    assert.equal(el.textContent,"Version UNKNOWN · offline");
  } finally { stop(); }
});


test("prefixed status reads the same trusted build label", async () => {
  const el = {textContent: ""};
  const stop = monitorBuildIdentity(el, {windowRef:null,documentRef:null,
    endpoint:"/aidm/status", intervalMs:100000,
    fetchRef:async (url, options) => {
      assert.equal(url, "/aidm/status");
      assert.equal(options.cache, "no-store");
      return {ok:true,json:async()=>status()};
    }});
  try {
    await new Promise(resolve=>setImmediate(resolve));
    assert.match(el.textContent,/v0.3.1/);
  } finally { stop(); }
});

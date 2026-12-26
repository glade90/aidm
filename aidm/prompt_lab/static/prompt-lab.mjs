/* AIDM-DES-035.8.1 — prompt lab page. All trace and model text is written with textContent, never as markup. */
export const seconds = (v, sign = false) => v == null ? "–" : `${sign && v >= 0.005 ? "+" : ""}${(Math.abs(v) < 0.005 ? 0 : v).toFixed(2)} s`;
export const whole = (v) => v == null ? "–" : Math.round(v).toLocaleString("en-GB");
export const cents = (v) => v == null ? "–" : `${(v * 100).toFixed(v < 0.001 ? 4 : 2)}¢`;
export const share = (n, of) => of ? `${n} of ${of}` : "–";

/** Pick recorded calls: a spread over the range of durations, the slowest, the failed, all or none. */
export function pick(cases, how, count = 8) {
  const ok = [...cases].sort((a, b) => a.seconds - b.seconds);
  if (how === "all") return cases.map((c) => c.id);
  if (how === "failed") return cases.filter((c) => c.usable === false).map((c) => c.id);
  if (how === "slow") return ok.slice(-count).map((c) => c.id);
  if (how !== "spread") return [];
  if (ok.length <= count) return ok.map((c) => c.id);
  return Array.from({ length: count }, (_, i) => ok[Math.round(i * (ok.length - 1) / (count - 1))].id);
}

/** The selected tweaks only; an untouched control is left out so it stays as recorded. */
export function readTweaks(form, recordedText) {
  const t = {};
  for (const k of ["effort", "verbosity", "model"]) if (form[k]) t[k] = form[k];
  for (const k of ["max_output_tokens", "temperature"]) if (form[k] !== "") t[k] = Number(form[k]);
  for (const k of form.flags) t[k] = true;
  const fields = form.remove_fields.split("\n").map((s) => s.trim()).filter(Boolean);
  if (fields.length) t.remove_fields = fields;
  if (form.instructions !== recordedText) t.instructions = form.instructions;
  return t;
}

/** Mean seconds per recorded call and arm, slowest base first. */
export function perCase(calls) {
  const by = new Map();
  for (const c of calls) {
    if (c.error) continue;
    const row = by.get(c.case) || { id: c.case, comment: c.comment, base: [], build: [] };
    row[c.arm].push(c.seconds);
    by.set(c.case, row);
  }
  const mean = (v) => v.reduce((a, b) => a + b, 0) / v.length;
  return [...by.values()].filter((r) => r.base.length && r.build.length)
    .map((r) => ({ id: r.id, comment: r.comment, base: mean(r.base), build: mean(r.build) })).sort((a, b) => b.base - a.base);
}

const FLAGS = {
  branch_prompt: ["Use this branch's prompt text", "Sends the prompt text of the code you started the lab from, so a test branch can be measured."],
  drop_constants: ["App fills the constant order fields", "The model stops writing six fields and clarify_actor that never varied."],
  distances: ["Supply distances", "Adds straight-line feet from each combatant to each opponent it sees."],
  factor_packet: ["Say repeated packet content once", "Same facts, fewer characters."],
  sparse_rows: ["Only non-empty modifier rows", "The app fills in the rows that say nothing."],
  dedupe_subjects: ["Remove duplicate subject fields", "Drops the second copy of each baseline and empty fields."],
  explicit_cache: ["Cache breakpoint after the prompt text", "The packet is no longer written to the provider's cache. Cost only."] };
const $ = (id) => document.getElementById(id);
const el = (tag, text, cls) => { const n = document.createElement(tag); if (text != null) n.textContent = text; if (cls) n.className = cls; return n; };
const svg = (tag, attrs) => { const n = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v); return n; };

let status, trace, prompt, preset = null, chosen = new Set(), current = null, previewTurn = 0, timer;

async function api(path, body, raw) {
  const r = await fetch(path, body === undefined ? {} : { method: "POST", headers: { "X-AIDM-Prompt-Lab": "1" }, body: raw ? body : JSON.stringify(body) });
  const value = await r.json().catch(() => ({ error: `The lab answered ${r.status}` }));
  if (!r.ok) throw new Error(value.error || `The lab answered ${r.status}`);
  return value;
}
const fail = (e) => { $("error").textContent = e instanceof TypeError ? "The lab is not answering. Is it still running?" : e.message; };
const options = (select, rows) => select.replaceChildren(...rows.map(([v, t]) => { const o = el("option", t); o.value = v; return o; }));

async function boot() {
  status = await api("/api/status");
  $("where").textContent = `${status.source.branch || "no branch"} · ${status.source.sha.slice(0, 8)}${status.source.dirty ? " with uncommitted changes" : ""}`;
  $("practice").hidden = !status.practice;
  $("nokey").hidden = status.key_present;
  $("nokey").textContent = `${status.key_name} is not set, so you can look at traces and requests but not run. Set it in the window you start the lab from, then start it again.`;
  options($("session"), status.sessions.length ? status.sessions.map((s) => [s.name, `${s.name} (${s.pages} ${s.pages === 1 ? "page" : "pages"})`]) : [["", "None found"]]);
  $("open").disabled = !status.sessions.length;
  if (!status.sessions.length) $("trace-note").textContent = `No trace pages in ${status.trace_folder}`;
  options($("preset"), [["", "No, I will choose"], ...status.presets.map((p) => [p.id, `${p.id}: ${p.issue} (${p.prompt})`])]);
  options($("effort"), [["", "As recorded"], ...status.efforts.map((x) => [x, x])]);
  options($("verbosity"), [["", "As recorded"], ...status.verbosity.map((x) => [x, x])]);
  options($("model"), [["", "As recorded"], ...status.models.map((x) => [x, x])]);
  await history();
  if (status.running) { current = status.running; watch(); }
}

function showTrace(t) {
  trace = t;
  const n = t.prompts.reduce((a, p) => a + p.cases.length, 0);
  $("trace-note").textContent = `${t.name}: ${n} recorded model calls you can replay.`;
  $("rest").disabled = false;
  options($("prompt"), t.prompts.map((p) => [p.prompt, `${p.prompt}: ${p.name || "unnamed"} (${p.cases.length})`]));
  const keep = t.prompts.some((p) => p.prompt === "CB-02 hostile") ? "CB-02 hostile" : t.prompts[0].prompt;
  if (preset) applyPreset(); else choosePrompt(keep);
}

function clearTweaks() {
  for (const k of ["effort", "verbosity", "model", "max_output_tokens", "temperature", "remove_fields"]) $(k).value = "";
}

function choosePrompt(name) {
  prompt = trace.prompts.find((p) => p.prompt === name);
  $("prompt").value = name;
  clearTweaks();
  $("prompt-note").textContent = `Recorded with ${prompt.model}, thinking effort ${prompt.effort || "not stated"}, output ceiling ${whole(prompt.ceiling)}.`;
  $("max_output_tokens").placeholder = String(prompt.ceiling ?? "as recorded");
  $("instructions").value = prompt.instructions;
  $("instructions").disabled = !prompt.one_text;
  $("flags").replaceChildren(...["branch_prompt", ...prompt.structural, "explicit_cache"].map((k) => {
    const label = el("label", null, "flag"), box = el("input"), words = el("span", FLAGS[k][0]);
    box.type = "checkbox"; box.name = k; words.append(el("small", FLAGS[k][1])); label.append(box, words); return label; }));
  chosen = new Set(pick(prompt.cases, "spread"));
  drawCases();
}

function applyPreset() {
  const p = preset;
  if (!trace.prompts.some((x) => x.prompt === p.prompt)) { $("preset-note").textContent = `This trace has no ${p.prompt} calls.`; return; }
  choosePrompt(p.prompt);
  for (const [k, v] of Object.entries(p.tweaks)) {
    if (v === true) document.querySelector(`#flags input[name=${k}]`).checked = true;
    else $(k).value = Array.isArray(v) ? v.join("\n") : v;
  }
  if (p.pick) { chosen = new Set(pick(prompt.cases, p.pick)); drawCases(); }
  $("label").value = p.id;
  $("preset-note").textContent = p.note;
  refresh();
}

function drawCases() {
  $("cases").tBodies[0].replaceChildren(...prompt.cases.map((c) => {
    const tr = el("tr"), td = el("td"), box = el("input");
    box.type = "checkbox"; box.checked = chosen.has(c.id); box.setAttribute("aria-label", `Use comment ${c.comment}`);
    box.onchange = () => { box.checked ? chosen.add(c.id) : chosen.delete(c.id); refresh(); };
    td.append(box);
    const outcome = c.status === "incomplete" ? "Ran out of output room" : c.usable === false ? `Rejected: ${c.reason}` : c.summary || c.status;
    const td2 = el("td"); td2.append(el("div", outcome, "clamp"));
    tr.append(td, el("td", c.attempt > 1 ? `${c.comment}, try ${c.attempt}` : c.comment), el("td", c.seconds.toFixed(1), "num"), el("td", whole(c.reasoning_tokens), "num"), td2);
    return tr; }));
  refresh();
}

const request = () => ({ trace: trace.trace, cases: prompt.cases.filter((c) => chosen.has(c.id)).map((c) => c.id), repeats: Number($("repeats").value),
  tweaks: readTweaks({ ...Object.fromEntries(["effort", "verbosity", "model", "max_output_tokens", "temperature", "remove_fields", "instructions"].map((k) => [k, $(k).value])),
    flags: [...document.querySelectorAll("#flags input:checked")].map((b) => b.name) }, $("instructions").disabled ? $("instructions").value : normal(prompt.instructions)) });
/* A textarea turns CRLF into LF; compare like with like so an untouched text is not sent as an edit. */
const normal = (s) => s.replace(/\r\n?/g, "\n");

function refresh() {
  $("picked").textContent = `${chosen.size} of ${prompt.cases.length} chosen`;
  $("start").disabled = true;
  clearTimeout(timer);
  timer = setTimeout(preview, 200);
}

async function preview() {
  const turn = ++previewTurn;
  $("error").textContent = "";
  if (!chosen.size) { $("estimate").textContent = "Choose at least one recorded call."; return; }
  try {
    const p = await api("/api/preview", request());
    if (turn !== previewTurn) return;
    const size = p.build_chars === p.base_chars ? "same size" : `${whole(p.base_chars)} to ${whole(p.build_chars)} characters`;
    $("estimate").textContent = `${p.solution}. Request: ${size}. ${p.calls} calls, about ${Math.max(1, Math.round(p.minutes))} min, likely ${cents(p.likely_usd)} and at most ${cents(p.most_usd)}.`;
    $("req-base").textContent = readable(p.base_request);
    $("req-build").textContent = readable(p.build_request);
    $("start").disabled = !status.key_present || !!current;
  } catch (e) { if (turn === previewTurn) { $("estimate").textContent = ""; fail(e); } }
}
function readable(body) {
  const copy = structuredClone(body);
  if (typeof copy.input === "string") try { copy.input = JSON.parse(copy.input); } catch { /* plain text input */ }
  return JSON.stringify(copy, null, 2).replaceAll("\\n", "\n");
}

async function start() {
  $("error").textContent = "";
  $("start").disabled = true;
  try {
    const issue = preset && $("label").value === preset.id ? preset.issue : "";
    current = (await api("/api/run", { ...request(), label: $("label").value.trim(), issue, notes: $("notes").value.trim(),
      max_calls: Number($("max_calls").value), spend_cap: Number($("spend_cap").value) })).id;
    watch();
  } catch (e) { fail(e); $("start").disabled = false; }
}

async function watch() {
  $("stop").hidden = false; $("start").disabled = true;
  try {
    const run = await api(`/api/runs/${current}`);
    draw(run);
    if (run.state === "RUNNING") { setTimeout(watch, 700); return; }
    current = null; $("stop").hidden = true;
    await history();
    if (trace) refresh();
  } catch (e) { fail(e); setTimeout(watch, 3000); }
}

function draw(run) {
  const r = run.result, a = r.arms.base, b = r.arms.build, busy = run.state === "RUNNING";
  $("empty").hidden = true; $("result").hidden = false;
  $("r-title").textContent = `${run.label ? run.label + ": " : ""}${run.prompt}, ${run.solution}`;
  $("r-sub").textContent = `${run.trace} · ${run.cases} recorded calls, ${run.repeats} repeats · ${run.source.branch || "no branch"}`;
  $("r-practice").hidden = !run.practice;
  $("r-bar").hidden = !busy; $("r-bar").max = run.planned; $("r-bar").value = run.calls.length;
  $("r-state").textContent = busy ? `${run.calls.length} of ${run.planned} calls, ${cents(run.spent_usd)} spent`
    : `${{ FINISHED: "Finished", STOPPED: "Stopped early", FAILED: "Failed" }[run.state]}: ${run.calls.length} of ${run.planned} calls, ${cents(run.spent_usd)} spent. ${run.message}`;
  const main = $("r-saving"); main.replaceChildren();
  if (r.pairs) {
    main.append(Math.abs(r.saving_s) < 0.005 ? "No change in time " : `${seconds(Math.abs(r.saving_s))} ${r.saving_s >= 0 ? "saved" : "slower"} per call (${Math.abs(r.saving_pct * 100).toFixed(0)}%) `);
    if (r.low_s != null) main.append(el("small", `95% range ${seconds(r.low_s, true)} to ${seconds(r.high_s, true)}`));
  }
  $("r-words").textContent = busy && r.pairs ? "Still measuring; this will move." : r.words;
  const change = (k, f) => a[k] == null || b[k] == null ? "–" : f(b[k] - a[k]);
  const signed = (f) => (v) => (v > 0 ? "+" : v < 0 ? "−" : "") + f(Math.abs(v));
  const rows = [["Mean time", "mean_s", seconds], ["Median time", "median_s", seconds], ["Slowest 5% start at", "p95_s", seconds],
    ["Thinking tokens", "reasoning_tokens", whole], ["All output tokens", "output_tokens", whole], ["Input tokens", "input_tokens", whole],
    ["Cost", "cost_usd", cents], ["Cost, first pass", "first_pass_cost_usd", cents]].map(([t, k, f]) => [t, f(a[k]), f(b[k]), change(k, signed(f))]);
  rows.push(["Usable answers", share(a.usable, a.checked), share(b.usable, b.checked), ""], ["Same decision as the trace", share(a.same, a.compared), share(b.same, b.compared), ""],
    ["Ran out of output room", share(a.ran_out, a.n), share(b.ran_out, b.n), ""], ["Past the app's own time limit", share(a.over_app_timeout, a.n), share(b.over_app_timeout, b.n), ""],
    ["Calls that failed", whole(a.failed), whole(b.failed), ""]);
  $("r-table").tBodies[0].replaceChildren(...rows.map((row) => { const tr = el("tr"), th = el("th", row[0]); th.scope = "row"; tr.append(th, ...row.slice(1).map((v) => el("td", v, "num"))); return tr; }));
  chart(perCase(run.calls));
  answers(run);
  $("calls-csv").href = `/api/csv/calls/${run.id}`;
  $("calls-csv").hidden = busy;
}

function chart(rows) {
  $("chart-box").hidden = !rows.length;
  if (!rows.length) return;
  const W = 640, left = 92, right = 20, row = 26, H = rows.length * row + 28, most = Math.max(...rows.flatMap((r) => [r.base, r.build]));
  const step = [0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 20].find((s) => most / s <= 6) || 60, top = Math.ceil(most / step) * step, x = (v) => left + v / top * (W - left - right);
  const root = svg("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": "Mean seconds for base and build, one row per recorded call. The table of every call is in the CSV." });
  for (let v = 0; v <= top + step / 2; v += step) {
    root.append(svg("line", { x1: x(v), x2: x(v), y1: 0, y2: H - 24, class: "grid-line" }));
    const t = svg("text", { x: x(v), y: H - 8, "text-anchor": "middle" }); t.textContent = `${+v.toFixed(2)}`; root.append(t);
  }
  rows.forEach((r, i) => {
    const y = i * row + row / 2, g = svg("g", { tabindex: 0 }), name = svg("text", { x: left - 14, y: y + 4, "text-anchor": "end" });
    name.textContent = `comment ${r.comment}`;
    g.append(svg("rect", { x: 0, y: y - row / 2, width: W, height: row, class: "hit" }), name, svg("line", { x1: x(r.base), x2: x(r.build), y1: y, y2: y, class: "link" }),
      svg("circle", { cx: x(r.base), cy: y, r: 6, class: "m-base" }), svg("rect", { x: x(r.build) - 5.5, y: y - 5.5, width: 11, height: 11, rx: 2, class: "m-build" }));
    g.onmouseenter = g.onfocus = () => { $("tip").textContent = `Comment ${r.comment}: base ${seconds(r.base)}, build ${seconds(r.build)}, saving ${seconds(r.base - r.build, true)}`; };
    root.append(g);
  });
  $("chart").replaceChildren(root);
}

function answers(run) {
  const ids = [...new Set(run.calls.map((c) => c.case))], select = $("r-case"), had = select.value;
  options(select, ids.map((id) => [id, `Comment ${run.calls.find((c) => c.case === id).comment} (${id})`]));
  if (ids.includes(had)) select.value = had;
  const fill = () => { for (const arm of ["base", "build"]) $(`a-${arm}`).replaceChildren(...run.calls.filter((c) => c.case === select.value && c.arm === arm).flatMap((c) => {
    const verdict = c.error || (c.check.usable === false ? `Not usable: ${c.check.reason}` : c.check.usable ? "Usable" : "Not checked");
    let text = c.answer; try { text = JSON.stringify(JSON.parse(c.answer), null, 1); } catch { /* prose */ }
    return [el("p", `${seconds(c.seconds)}, ${whole(c.reasoning_tokens)} thinking. ${verdict}. ${c.check.summary}`), el("pre", text || "(no answer)")]; })); };
  select.onchange = fill; fill();
}

async function history() {
  const { runs } = await api("/api/runs");
  $("no-history").hidden = runs.length > 0;
  $("history").tBodies[0].replaceChildren(...runs.map((r) => {
    const tr = el("tr"), td = el("td"), b = el("button", r.label || "Open", "link-button"); b.type = "button"; b.onclick = async () => { try { draw(await api(`/api/runs/${r.id}`)); $("result").scrollIntoView(); } catch (e) { fail(e); } }; td.append(b);
    tr.append(td, el("td", r.prompt), el("td", r.solution + (r.practice ? " (practice)" : "")), el("td", r.result.pairs ? seconds(r.result.saving_s, true) : "–", "num"), el("td", new Date(r.started_at).toLocaleString("en-GB", { dateStyle: "short", timeStyle: "short" })));
    return tr; }));
}

async function openTrace(work) {
  $("error").textContent = ""; $("trace-note").textContent = "Reading the trace…"; $("open").disabled = true;
  try { showTrace(await work()); } catch (e) { $("trace-note").textContent = e instanceof TypeError ? "The lab is not answering. Is it still running?" : e.message; }
  $("open").disabled = !status.sessions.length;
}

async function upload(files) {
  let into = "", skipped = 0;
  for (const [i, f] of files.entries()) {
    $("trace-note").textContent = `Reading ${f.name} (${i + 1} of ${files.length})…`;
    const got = await api(`/api/trace/upload?name=${encodeURIComponent(files.length === 1 ? f.name : "Uploaded trace")}&into=${into}`, f, true);
    into = got.trace; if (!got.added) skipped += 1;
  }
  const t = await api(`/api/trace/${into}`);
  if (!t.prompts.length) throw new Error("Those files hold no complete model requests, so there is nothing to replay. Upload the comment-*.html pages, not index.html.");
  return t;
}

if (typeof document !== "undefined" && document.getElementById("rest")) {
  $("open").onclick = () => openTrace(() => api("/api/trace/open", { name: $("session").value }));
  $("files").onchange = (e) => { const files = [...e.target.files]; if (files.length) openTrace(() => upload(files)); };
  $("preset").onchange = () => { preset = status.presets.find((p) => p.id === $("preset").value) || null; $("preset-note").textContent = ""; if (preset) applyPreset(); };
  $("prompt").onchange = () => { $("preset").value = ""; preset = null; $("preset-note").textContent = ""; $("label").value = ""; choosePrompt($("prompt").value); };
  document.querySelectorAll("[data-pick]").forEach((b) => { b.onclick = () => { chosen = new Set(pick(prompt.cases, b.dataset.pick)); drawCases(); }; });
  for (const k of ["effort", "verbosity", "model", "max_output_tokens", "temperature", "remove_fields", "instructions", "repeats"]) $(k).oninput = refresh;
  $("flags").onchange = refresh;
  $("reset-text").onclick = () => { $("instructions").value = prompt.instructions; refresh(); };
  $("start").onclick = start;
  $("stop").onclick = () => api("/api/run/stop", {}).catch(fail);
  boot().catch(fail);
}

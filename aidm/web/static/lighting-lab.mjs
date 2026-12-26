/* AIDM-DES-018.2.3 — Lighting lab panel: the referee view and whitelisted controls for functional UAT.
 *
 * Purpose: Show, beside the battlefield, the authoritative lighting state behind a lighting-lab battle (sources, who
 *          holds what, who sees whom and why, the player-surface leak audit) and offer the few reviewed controls:
 *          light commands (with a dry-run preview), ambient light, the game mode, and exploration turns. The browser
 *          decides nothing: every figure, refusal and code is the server's, rendered with textContent only.
 * Usage:   const lab = mountLightingLab({ document, endpoint, sessionId: () => client.sessionId,
 *                                         refreshView: chat.refreshCombatView });
 *          lab.onView(combatView);          // called after every combat view; refetches only when the version moved
 * Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial panel.
 *             2026-12-22 COSTA — AIDM-DES-018.2.3 integration: works for any lit battle (no scenario text needed),
 *                                game-mode control, correct button name in the stale-view notice.
 *
 * The panel exists only when the host enabled AIDM_LIGHTING_LAB (the server writes its markup into the page). It is a
 * referee tool: it shows facts players must not see, so it is never part of the player view or the GeoGraph payload.
 */

export const STATE_PATH = "state";
export const COMMAND_PATH = "command";

/** h:mm:ss for display; the exact seconds are always shown beside it. */
export function formatSeconds(value) {
  if (!Number.isFinite(value)) return "unknown";
  const s = Math.max(0, Math.trunc(value));
  const hours = Math.trunc(s / 3600);
  const minutes = Math.trunc((s % 3600) / 60);
  return `${hours}:${String(minutes).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}

function nameOf(lab, id) {
  return lab?.combatants?.find((c) => c.actor_id === id)?.name ?? id;
}

/** Rows = targets of one side, columns = the other side's observers; cells carry the engine's own reason. */
export function sightMatrix(lab, observerSide) {
  const observers = (lab?.combatants ?? []).filter((c) => c.side === observerSide);
  const targets = (lab?.combatants ?? []).filter((c) => c.side !== observerSide);
  return {
    observers: observers.map((c) => ({ id: c.actor_id, name: c.name })),
    rows: targets.map((target) => ({
      id: target.actor_id,
      name: target.name,
      seenByAny: observers.some((o) => lab.sight.some((r) => r.observer_id === o.actor_id
        && r.target_id === target.actor_id && r.visible === true)),
      cells: observers.map((o) => {
        const found = lab.sight.find((r) => r.observer_id === o.actor_id && r.target_id === target.actor_id);
        return found ? { ...found } : { observer_id: o.actor_id, target_id: target.actor_id, visible: null,
          basis: null, reason: "NOT_REPORTED", explanation: "Not reported", light_source_ids: [] };
      }),
    })),
  };
}

export function cellMark(cell) {
  if (cell.visible === true) return cell.basis === "INFRAVISION" ? "IR" : cell.basis === "DAYLIGHT" ? "Day" : "Lit";
  return cell.visible === false ? "–" : "?";
}

function el(document, tag, { className, text, attrs = {} } = {}) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = String(text);
  for (const [name, value] of Object.entries(attrs)) node.setAttribute(name, value);
  return node;
}

function table(document, caption, headings, rows, className) {
  const t = el(document, "table", { className: `lab-table ${className ?? ""}`.trim() });
  t.append(el(document, "caption", { text: caption }));
  const head = el(document, "tr");
  for (const h of headings) head.append(el(document, "th", { text: h, attrs: { scope: "col" } }));
  t.append(head);
  for (const row of rows) {
    const tr = el(document, "tr");
    for (const cell of row) {
      const td = el(document, "td", { text: typeof cell === "object" && cell !== null ? cell.text : cell });
      if (cell && typeof cell === "object") {
        if (cell.className) td.className = cell.className;
        if (cell.title) td.title = cell.title;
      }
      tr.append(td);
    }
    t.append(tr);
  }
  return t;
}

const SIDE_LABEL = { party: "Party", foes: "Opposition" };
const MODE_LABEL = { EXPLORATION: "Exploration", ENCOUNTER: "Encounter", COMBAT: "Combat" };

export function mountLightingLab({
  document, endpoint = "../api/lighting-lab/", sessionId, refreshView = async () => null,
  fetcher = (url, options) => globalThis.fetch(url, options),
}) {
  const root = document.getElementById("lighting-lab");
  const body = document.getElementById("lab-body");
  const status = document.getElementById("lab-status");
  const collapse = document.getElementById("lab-collapse");
  if (!root || !body) return null;
  const url = (path) => `${endpoint}${path}`;
  let lab = null;
  let busy = false;
  let preview = false;
  let last = null;           // the last control's answer, shown until the next one
  let requestToken = 0;
  let seenEncounter = null;  // the player's encounter this panel last looked at
  const choice = { actor: null, kind: null, source: null, to: null };   // the form keeps its selections across renders

  root.hidden = false;
  if (collapse) {
    collapse.addEventListener("click", () => {
      const open = collapse.getAttribute("aria-expanded") !== "true";
      collapse.setAttribute("aria-expanded", String(open));
      collapse.textContent = open ? "Hide" : "Show";
      body.hidden = !open;
    });
  }

  function setStatus(text, stale = false) {
    if (status) status.textContent = text;
    root.dataset.stale = String(stale);
  }

  async function post(op, dryRun) {
    const response = await fetcher(url(COMMAND_PATH), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId(), op, preview: dryRun }),
    });
    if (!response.ok) throw new Error(`lab ${response.status}`);
    return response.json();
  }

  async function control(op, dryRun = preview) {
    if (busy) return null;
    busy = true;
    render();
    try {
      const reply = await post(op, dryRun);
      last = reply.result;
      lab = reply.lab;
      if (reply.result.accepted && !dryRun) {
        // The control moved the encounter's version: re-read the player's view before anything is declared.
        try { await refreshView(); } catch { setStatus("Player view not refreshed — press View full combat log", true); }
      }
      setStatus(lab?.scenario?.title ?? "Lighting lab", false);
    } catch {
      last = { accepted: false, code: "UNAVAILABLE", message: "The lab could not be reached; nothing is known to have changed." };
      setStatus("Referee view unavailable", true);
    } finally {
      busy = false;
      render();
    }
    return last;
  }

  async function refresh() {
    const token = ++requestToken;
    try {
      const response = await fetcher(`${url(STATE_PATH)}?session_id=${encodeURIComponent(sessionId())}`,
        { headers: { Accept: "application/json" } });
      if (token !== requestToken) return null;            // an older answer never overwrites a newer one
      if (response.status === 404) {
        lab = null;
        last = null;
        setStatus("Start a battle that models lighting (a lighting lab or a reviewed battle)", false);
        render();
        return null;
      }
      if (!response.ok) throw new Error(`lab ${response.status}`);
      lab = (await response.json()).lab;
      setStatus(lab.scenario?.title ?? "Lighting lab", false);
    } catch {
      if (token === requestToken) setStatus("Referee view unavailable — controls disabled", true);
    }
    render();
    return lab;
  }

  /** Called with every combat view the page shows. Refetches only for a new encounter or a moved version. */
  function onView(view) {
    if (!view || !view.encounter_id) return null;
    const fresh = seenEncounter !== view.encounter_id;
    const moved = fresh || (lab !== null && lab.encounter.state_version !== view.state_version);
    seenEncounter = view.encounter_id;
    if (fresh) last = null;
    return moved ? refresh() : null;
  }

  // ---- rendering --------------------------------------------------------------------------------------------
  function plainButton(label, { title, disabled = false } = {}) {
    const button = el(document, "button", { text: label, className: "lab-btn", attrs: { type: "button" } });
    if (title) button.title = title;
    button.disabled = disabled || busy || root.dataset.stale === "true";
    return button;
  }

  function controlButton(label, op, { dryRun, title, disabled = false } = {}) {
    const button = plainButton(label, { title, disabled });
    button.addEventListener("click", () => control(op, dryRun));
    return button;
  }

  const labelOf = (id) => lab.sources.find((s) => s.source_id === id)?.label ?? id;

  function renderIntro() {
    const box = el(document, "div", { className: "lab-intro" });
    if (lab.scenario) {
      box.append(el(document, "p", { text: lab.scenario.purpose }));
      box.append(el(document, "p", { className: "lab-meta",
        text: `BON UAT items: ${lab.scenario.uat_items.join(", ")} · ${lab.reference.note}` }));
    } else {
      box.append(el(document, "p", { text: "Reviewed battle with lighting: this is the Bookkeeper's authoritative state " +
        "behind the battle you are playing. Nothing here is shown to the player." }));
      box.append(el(document, "p", { className: "lab-meta", text: lab.reference.note }));
    }
    return box;
  }

  function renderMode() {
    const box = el(document, "div", { className: "lab-mode" });
    box.append(el(document, "p", { className: "lab-line", text: `Game mode: ${lab.mode.current} — ${lab.mode.summary}` }));
    const row = el(document, "div", { className: "lab-row", attrs: { role: "group", "aria-label": "Game mode" } });
    for (const name of lab.mode.modes) {
      const b = controlButton(MODE_LABEL[name] ?? name, { op: "MODE", mode: name },
        { dryRun: false, title: lab.mode.note, disabled: !lab.mode.choosable });
      b.setAttribute("aria-pressed", String(name === lab.mode.current));
      row.append(b);
    }
    box.append(row);
    box.append(el(document, "p", { className: "lab-meta", text: `${lab.mode.note} The mode rules are ${lab.mode.basis}.` }));
    return box;
  }

  function renderEnvironment() {
    const box = el(document, "div", { className: "lab-env" });
    const clock = `${lab.clock.text} (${lab.clock.seconds} s)`;
    box.append(el(document, "p", { className: "lab-line",
      text: `GameClock ${clock} · round ${lab.encounter.round_index} · completed rounds ${lab.encounter.completed_rounds} · ` +
            `state v${lab.encounter.state_version}` }));
    const ambient = el(document, "div", { className: "lab-row", attrs: { role: "group", "aria-label": "Ambient light" } });
    for (const choice of lab.environment.ambients) {
      const on = lab.environment.ambient === choice;
      const b = controlButton(choice === "DAYLIGHT" ? "Daylight" : "Darkness", { op: "AMBIENT", ambient: choice },
        { dryRun: false, title: `Set the ambient light to ${choice}` });
      b.setAttribute("aria-pressed", String(on));
      ambient.append(b);
    }
    const turn = controlButton("Pass one exploration turn (10 min)", { op: "EXPLORATION_TURN" },
      { dryRun: false, title: lab.controls.exploration_turn_note, disabled: !lab.controls.exploration_turn_enabled });
    ambient.append(turn);
    box.append(ambient);
    const facts = Object.entries(lab.environment.facts).map(([k, v]) => `${k}: ${v}`).join(" · ");
    box.append(el(document, "p", { className: "lab-meta", text: `Environment facts — ${facts || "none"}. ` +
      `Lit lights never produce FULL_DAYLIGHT.` }));
    return box;
  }

  function renderSources() {
    const rows = lab.sources.map((s) => [
      s.label, `${s.emission === "MAGICAL" ? "Magical" : "Physical"} · ${s.radius_ft} ft`,
      { text: s.state, className: `lab-state lab-state--${s.state.toLowerCase()}` }, s.where,
      `${formatSeconds(s.remaining_seconds)} (${s.remaining_seconds ?? "?"} s · ${s.remaining_turns ?? "?"} turns)`,
      s.known_to_party ? "yes" : "no",
    ]);
    return table(document, "Light sources (Bookkeeper)", ["Source", "Kind · rule radius", "State", "Where",
      "Burn left", "Known to party"], rows, "lab-sources");
  }

  function renderCombatants() {
    const rows = lab.combatants.map((c) => [
      c.name, SIDE_LABEL[c.side] ?? c.side, `${c.vision_profile}${c.infravision_ft ? ` · IR ${c.infravision_ft} ft` : ""}`,
      `${c.hands.free} free of ${c.hands.available} (${c.equipment.join(" + ") || "empty"}${c.carried.length ? ` + ${c.carried.map(labelOf).join(", ")}` : ""})`,
      String(lab.fuel_flasks?.[c.actor_id] ?? 0),
      c.position_ft ? `${c.position_ft[0]}, ${c.position_ft[1]}` : "unknown",
      c.standing_in_light ? "in light" : "in the dark",
      c.infravision_ft ? (c.infravision_usable_now ? "usable" : "off (in light)") : "none",
      c.light_action_used ? "used" : "available",
    ]);
    return table(document, "Combatants (authoritative)", ["Name", "Side", "Vision", "Hands", "Oil flasks", "Position ft",
      "Light", "Infravision", "Light action"], rows, "lab-combatants");
  }

  function renderMatrix(observerSide, caption) {
    const m = sightMatrix(lab, observerSide);
    if (!m.rows.length || !m.observers.length) return null;
    const rows = m.rows.map((row) => [
      { text: `${row.name}${row.seenByAny ? "" : " (unseen)"}`, className: row.seenByAny ? "" : "lab-hidden" },
      ...row.cells.map((cell) => ({
        text: cellMark(cell), className: `lab-cell lab-cell--${cell.visible === true ? "yes" : cell.visible === false ? "no" : "unknown"}`,
        title: `${cell.reason}: ${cell.explanation}${cell.light_source_ids.length ? ` (lit by ${cell.light_source_ids.join(", ")})` : ""}`,
      })),
    ]);
    return table(document, caption, ["Target", ...m.observers.map((o) => o.name)], rows, "lab-matrix");
  }

  function renderLegal() {
    const box = el(document, "div", { className: "lab-legal" });
    box.append(el(document, "p", { className: "lab-line", text: "Legal light commands right now (the engine's own dry runs):" }));
    const party = lab.combatants.filter((c) => c.side === "party");
    let any = false;
    for (const c of party) {
      for (const move of c.legal_now ?? []) {
        any = true;
        const verb = move.command.charAt(0) + move.command.slice(1).toLowerCase().replace("_", " ");
        const to = move.to_actor_id ? ` → ${nameOf(lab, move.to_actor_id)}` : "";
        const op = { op: "LIGHT", kind: move.command, actor_id: c.actor_id, source_id: move.source_id,
          ...(move.to_actor_id ? { to_actor_id: move.to_actor_id } : {}) };
        box.append(controlButton(`${c.name}: ${verb} ${move.label}${to}${move.consumes_action ? "" : " (free)"}`, op,
          { title: move.consumes_action ? "Uses the actor's action this round" : "Free at the declaration boundary" }));
      }
    }
    if (!any) box.append(el(document, "p", { className: "lab-meta", text: "None: the encounter is not at a declaration boundary." }));
    return box;
  }

  function renderForm() {
    const form = el(document, "div", { className: "lab-form", attrs: { role: "group", "aria-label": "Try any light command" } });
    const party = lab.combatants.filter((c) => c.side === "party");
    const select = (label, options, id) => {
      const wrap = el(document, "label", { className: "lab-field" });
      wrap.append(el(document, "span", { text: label }));
      const chooser = el(document, "select", { attrs: { id: `lab-${id}` } });
      for (const [value, text] of options) chooser.append(el(document, "option", { text, attrs: { value } }));
      chooser.value = options.some(([value]) => value === choice[id]) ? choice[id] : (options[0]?.[0] ?? "");
      choice[id] = chooser.value;
      chooser.addEventListener("change", () => { choice[id] = chooser.value; });
      wrap.append(chooser);
      return [wrap, chooser];
    };
    const [actorWrap, actor] = select("Actor", party.map((c) => [c.actor_id, c.name]), "actor");
    const [kindWrap, kind] = select("Command", lab.controls.commands.map((k) => [k, k]), "kind");
    const [sourceWrap, source] = select("Source", lab.sources.map((x) => [x.source_id, x.label]), "source");
    const [toWrap, to] = select("Receiver (hand-over only)", lab.combatants.map((c) => [c.actor_id, c.name]), "to");
    const run = (dryRun) => {
      const op = { op: "LIGHT", kind: kind.value, actor_id: actor.value, source_id: source.value };
      if (kind.value === "TRANSFER") op.to_actor_id = to.value;
      return control(op, dryRun);
    };
    const check = el(document, "label", { className: "lab-field lab-field--check" });
    const box = el(document, "input", { attrs: { type: "checkbox", id: "lab-preview" } });
    box.checked = preview;
    box.addEventListener("change", () => { preview = Boolean(box.checked); });
    check.append(box, el(document, "span", { text: "Shortcut buttons only preview (no change)" }));
    const dry = plainButton("Preview", { title: "Ask the engine what this would answer; nothing changes" });
    dry.addEventListener("click", () => run(true));
    const go = plainButton("Run", { title: "Run it at the declaration boundary" });
    go.addEventListener("click", () => run(false));
    form.append(actorWrap, kindWrap, sourceWrap, toWrap, dry, go, check);
    return form;
  }

  function renderResult() {
    const text = last
      ? `${last.preview ? "Preview · " : ""}${last.accepted ? "Accepted" : "Refused"} (${last.code})${last.consumed_action ? " · uses the action" : ""}: ${last.message}`
      : "No control run yet.";
    const p = el(document, "p", { className: `lab-result${last ? (last.accepted ? " lab-result--ok" : " lab-result--no") : ""}`,
      text, attrs: { role: "status", "aria-live": "polite" } });
    return p;
  }

  function renderAudit() {
    const a = lab.audit;
    const words = a.clean
      ? `Player-surface audit: CLEAN — ${a.hidden_foes.length ? `${a.hidden_foes.map((id) => nameOf(lab, id)).join(", ")} hidden from the party and absent from ${a.surfaces.join(", ")}` : "no opposition is hidden right now"}.`
      : `Player-surface audit: LEAK — ${a.leaks.map((l) => `${nameOf(lab, l.actor_id)} in ${l.surface}`).join("; ")}`;
    return el(document, "p", { className: `lab-audit ${a.clean ? "lab-audit--clean" : "lab-audit--leak"}`, text: words,
      attrs: { role: "status" } });
  }

  function render() {
    if (!lab) {
      body.replaceChildren(el(document, "p", { className: "lab-meta",
        text: "Start a battle that models lighting (a lighting lab or a reviewed battle) and the referee view appears here." }));
      return;
    }
    const parts = [renderIntro(), renderMode(), renderEnvironment(), renderSources(), renderCombatants(),
      renderMatrix("party", "Who in the party sees whom (Lit = in a lit area · IR = infravision · Day = daylight · – = no)"),
      renderMatrix("foes", "Who in the opposition sees whom (authority view; players never get this)"),
      renderLegal(), renderForm(), renderResult(), renderAudit()];
    const deferred = el(document, "details", { className: "lab-deferred" });
    deferred.append(el(document, "summary", { text: "Deferred (documented, not built in this story)" }));
    const list = el(document, "ul");
    for (const item of lab.deferred) list.append(el(document, "li", { text: item }));
    deferred.append(list);
    body.replaceChildren(...parts.filter(Boolean), deferred);
  }

  render();
  setStatus("Start a battle that models lighting", false);
  return { onView, refresh, control, state: () => lab, last: () => last };
}

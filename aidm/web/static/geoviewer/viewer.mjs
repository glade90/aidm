/* AIDM-DES-018.2.2 — GeoViewer: DOM, camera and interaction. Presentation only.
 *
 * Purpose: Show the combat scene the server supplies (positions, relation states,
 *          authorised party details) as an interactive battlefield beside the DM
 *          conversation. The browser decides nothing about the game: it draws
 *          server facts, keeps a camera, and reports the user's selection back
 *          to the page. No network calls, no LLM, no combat adjudication, and
 *          nothing here can change combat state.
 * Usage:   const viewer = mountGeoViewer(document); viewer?.update(combatView);
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial viewer.
 *             2026-12-22 COSTA — AIDM-DES-018.2.3 built-in illumination layer, lighting key and attributes.
 *             2026-12-28 DAVOS — AIDM-DES-018.2.6 distance-label display preference.
 *             2026-12-28 DAVOS — AIDM-DES-018.2.7 camera drag modes and cursors.
 *
 * Every server string is shown with textContent. Colours and line patterns come
 * from model.mjs (state -> style). The overlay (relationship lines, distance
 * labels, hit areas, names) is projected with the same camera as the 3D picture.
 */
import * as Cam from "./camera.mjs";
import { createIlluminationLayer, LAYER_NAME as ILLUMINATION_LAYER, PALETTE as LIGHT_PALETTE } from "./illumination.mjs";
import * as Labels from "./labels.mjs";
import * as Model from "./model.mjs";

const SVG_NS = "http://www.w3.org/2000/svg";
const ROLE_GLYPH = Object.freeze({ pc: "\u25CF", ally: "\u25C6", hostile: "\u25B2" });   // shape + colour, never colour alone
const LABEL_HEIGHT = 20;
const TAG_HEIGHT = 16;
const TOUCH_SLOP_PX = 18;            // minimum hit radius, so a finger can pick a counter
const CLICK_MOVE_PX = 4;
const TAP_MOVE_PX = 10;
const CAMERA_HELP = "Arrow keys orbit and tilt the camera, plus and minus zoom, shift with arrows pans, Home resets the view, Escape clears the selection.";
const NOTICES = Object.freeze({
  empty: "Start a battle to see the battlefield.",
  loading: "Loading the 3D view…",
  unavailable: "Battlefield unavailable. Combat is not affected.",
  invalid: "Battlefield data could not be verified, so it is not shown.",
  webgl: "The 3D view is unavailable on this device. The combatant list shows the same information.",
  lost: "The 3D view paused because the graphics context was lost. Reload the page to restore it.",
  positions: "Positions are not available for this encounter.",
});

async function defaultLoadRenderer(options) {
  const scene = await import("./scene.mjs");
  return scene.createRenderer({ ...options, loadThree: () => import("../vendor/three/three.module.min.js") });
}

export function mountGeoViewer(documentRef = globalThis.document, {
  loadRenderer = defaultLoadRenderer,
  assetBase = typeof import.meta?.url === "string" ? new URL("../../assets/counters/", import.meta.url).href : "/assets/counters/",
  schedule = (cb) => globalThis.requestAnimationFrame(cb),
  cancel = (id) => globalThis.cancelAnimationFrame(id),
} = {}) {
  const root = documentRef?.getElementById?.("geoviewer");
  const body = documentRef?.getElementById?.("geo-body");
  if (!root || !body) return null;
  const statusEl = documentRef.getElementById("geo-status");
  const collapse = documentRef.getElementById("geo-collapse");

  const el = (tag, className, attrs = {}) => {
    const node = documentRef.createElement(tag);
    if (className) node.className = className;
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    return node;
  };
  const svg = (tag, attrs = {}) => {
    const node = documentRef.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    return node;
  };
  const button = (label, text, onClick, className = "") => {
    const b = el("button", `geo-btn ${className}`.trim(), { type: "button", "aria-label": label, title: label });
    b.textContent = text;
    b.addEventListener("click", onClick);
    return b;
  };

  // ── DOM skeleton ───────────────────────────────────────────────────────────
  // stage = layout container; view = the focusable 3D picture (pointer + keyboard live here).
  const stage = el("div", "geo-stage");
  const view = el("div", "geo-view", {
    tabindex: "0", role: "group", "aria-roledescription": "3D battlefield view",
    "aria-label": `Battlefield. ${CAMERA_HELP}`,
  });
  const canvas = el("canvas", "geo-canvas", { "aria-hidden": "true" });
  const overlay = svg("svg", { class: "geo-overlay", "aria-hidden": "true", width: 1, height: 1 });
  const flatLayer = svg("g", { class: "geo-flat-layer" });     // stand-in counters, only when WebGL is unavailable
  const dropLayer = svg("g", { class: "geo-drops" });
  const lineLayer = svg("g", { class: "geo-lines" });
  const layerLayer = svg("g", { class: "geo-layers" });
  const pickLayer = svg("g", { class: "geo-picks" });
  overlay.append(layerLayer, flatLayer, dropLayer, lineLayer, pickLayer);   // lighting sits under lines and hit areas
  const labelLayer = el("div", "geo-labels", { "aria-hidden": "true" });
  const tooltip = el("div", "geo-tooltip", { role: "tooltip" });
  tooltip.hidden = true;
  const notice = el("p", "geo-notice", { role: "status" });
  const toolbar = el("div", "geo-toolbar", { role: "toolbar", "aria-label": "Battlefield controls" });
  const card = el("section", "geo-card", { "aria-label": "Selected combatant" });
  card.hidden = true;
  view.append(canvas, overlay, labelLayer, tooltip, notice, card);
  const legend = el("ul", "geo-legend", { "aria-label": "Legend: line colours and counter rings" });
  const lightKey = el("ul", "geo-legend geo-light-key", { "aria-label": "Legend: lighting" });   // DES-018.2.3, only with lighting
  lightKey.hidden = true;
  const caption = el("p", "geo-caption");
  const announce = el("p", "geo-sr", { "aria-live": "polite" });
  stage.append(toolbar, view, legend, lightKey, caption, announce);
  const roster = el("details", "geo-roster");
  const rosterSummary = el("summary");
  const rosterList = el("ul", "geo-roster-list");
  roster.append(rosterSummary, rosterList);
  body.replaceChildren(stage, roster);

  // ── State ──────────────────────────────────────────────────────────────────
  const state = {
    scene: null, camera: Cam.createCamera(), bounds: Cam.sceneBounds([]), limits: { min: Cam.MIN_VIEW_FT, max: 400 },
    distanceLabels: true, dragMode: "orbit", selectedId: null, hoverId: null, noticeKey: "empty", renderer: null, rendererStatus: "idle",
    needsFit: true, viewport: { width: 0, height: 0 }, pointer: null, frames: 0, frameRequest: null,
    order: new Map(), pickOrderSig: "", lineOrderSig: "", flatOrderSig: "", cardExpanded: globalThis.matchMedia?.("(pointer: coarse)")?.matches ?? false, lastSelectionSentence: "", disposed: false,
  };
  const layers = new Map([[ILLUMINATION_LAYER, createIlluminationLayer()]]);   // lighting is built in; others may register
  const labelEls = new Map(), pickEls = new Map(), dropEls = new Map(), lineEls = new Map(), flatEls = new Map();
  const pointers = new Map();
  let gesture = null;
  let blankClicks = 0;

  const drawable = () => (state.scene?.status === "AVAILABLE" ? state.scene.combatants.filter((c) => c.position) : []);
  const cameraSummary = () => ({
    yawDeg: Math.round((state.camera.yaw / Cam.DEG) * 100) / 100,
    pitchDeg: Math.round((state.camera.pitch / Cam.DEG) * 100) / 100,
    viewHeightFt: Math.round(state.camera.viewHeightFt * 1000) / 1000,
    target: { ...state.camera.target },
  });

  function setNotice(key) {
    state.noticeKey = key;
    notice.textContent = key ? NOTICES[key] : "";
    notice.hidden = !key;
    // Renderer problems keep the flat battlefield usable beneath a slim banner; other notices fill the view.
    const banner = key === "webgl" || key === "lost";
    notice.classList.toggle("geo-notice--banner", banner);
    view.dataset.banner = String(banner);                       // lets the selection card sit below the banner
  }

  function setStatus(textValue) {
    if (statusEl) statusEl.textContent = textValue;
  }

  function publishAttributes() {
    root.dataset.state = state.noticeKey && state.noticeKey !== "loading" ? state.noticeKey : "ready";
    root.dataset.encounter = state.scene?.encounterId ?? "";
    root.dataset.stateVersion = String(state.scene?.stateVersion ?? "");
    root.dataset.selected = state.selectedId ?? "";
    root.dataset.camera = JSON.stringify(cameraSummary());
    root.dataset.renderer = state.rendererStatus;
    root.dataset.frames = String(state.frames);
    const lighting = state.scene?.status === "AVAILABLE" ? state.scene.illumination : null;
    const lit = lighting?.status === "AVAILABLE";
    root.dataset.illumination = lit ? lighting.ambient.toLowerCase() : "unavailable";
    root.dataset.lights = String(lit ? lighting.sources.length : 0);
    // Rendering cost of the lighting layer, for UAT and performance evidence (milliseconds; 0 until the first draw).
    const cost = layers.get(ILLUMINATION_LAYER)?.stats;
    root.dataset.lightDraws = String(cost?.draws ?? 0);
    root.dataset.lightMs = String(Math.round((cost?.lastMs ?? 0) * 100) / 100);
    root.dataset.lightMaxMs = String(Math.round((cost?.maxMs ?? 0) * 100) / 100);
  }

  // ── Camera commands (never touch game state) ───────────────────────────────
  function setCamera(next) {
    state.camera = next;
    invalidate();
  }
  const fit = () => {
    const aspect = state.viewport.height > 0 ? state.viewport.width / state.viewport.height : 1.6;
    state.limits = Cam.zoomLimits(state.bounds, aspect);
    return Cam.fitCamera(state.bounds, aspect);
  };
  function resetView() { setCamera(fit()); }
  const commands = {
    topDown: () => setCamera(Cam.presetTopDown(state.camera)),
    isometric: () => setCamera(Cam.presetIsometric(state.camera)),
    reset: resetView,
    orbitLeft: () => setCamera(Cam.orbit(state.camera, -Cam.STEPS.rotate, 0)),
    orbitRight: () => setCamera(Cam.orbit(state.camera, Cam.STEPS.rotate, 0)),
    raise: () => setCamera(Cam.orbit(state.camera, 0, Cam.STEPS.tilt)),
    lower: () => setCamera(Cam.orbit(state.camera, 0, -Cam.STEPS.tilt)),
    zoomIn: () => setCamera(Cam.zoom(state.camera, 1 / Cam.STEPS.zoom, state.limits)),
    zoomOut: () => setCamera(Cam.zoom(state.camera, Cam.STEPS.zoom, state.limits)),
    panLeft: () => setCamera(Cam.panBy(state.camera, -Cam.STEPS.pan, 0, state.bounds)),
    panRight: () => setCamera(Cam.panBy(state.camera, Cam.STEPS.pan, 0, state.bounds)),
    panUp: () => setCamera(Cam.panBy(state.camera, 0, Cam.STEPS.pan, state.bounds)),
    panDown: () => setCamera(Cam.panBy(state.camera, 0, -Cam.STEPS.pan, state.bounds)),
  };

  function group(label, ...buttons) {
    const g = el("div", "geo-group", { role: "group", "aria-label": label });
    g.append(...buttons);
    return g;
  }
  // Display-only toggle: the SVG relationship lines and all their facts stay intact.
  // This preference belongs to the mounted viewer, not the incoming combat scene.
  const distanceToggle = button("Distance labels", "Distances", () => {
    state.distanceLabels = !state.distanceLabels;
    distanceToggle.setAttribute("aria-pressed", String(state.distanceLabels));
    lineLayer.classList.toggle("is-distance-hidden", !state.distanceLabels);
  }, "geo-btn--text geo-distance-toggle");
  distanceToggle.setAttribute("aria-pressed", String(state.distanceLabels));
  const dragToggle = button("Camera pan mode", "Orbit drag", toggleDragMode, "geo-btn--text geo-drag-toggle");
  function syncDragCursor() {
    view.dataset.dragMode = state.dragMode;
    root.dataset.dragMode = state.dragMode;
    view.dataset.activeGesture = gesture?.mode ?? "";
  }
  function syncDragMode() {
    const pan = state.dragMode === "pan";
    dragToggle.textContent = pan ? "Pan drag" : "Orbit drag";
    dragToggle.setAttribute("aria-pressed", String(pan));
    dragToggle.title = `Drag mode: ${pan ? "pan" : "orbit"}. Activate this control or double-click blank battlefield space to switch.`;
    view.setAttribute("aria-label", `Battlefield. Drag mode: ${pan ? "pan" : "orbit"}. Double-click blank space or use Camera pan mode to switch. ${CAMERA_HELP}`);
    syncDragCursor();
  }
  function toggleDragMode() {
    if (gesture) return;                                       // never reinterpret a gesture in flight
    blankClicks = 0;
    state.dragMode = state.dragMode === "orbit" ? "pan" : "orbit";
    syncDragMode();
  }
  syncDragMode();
  toolbar.append(
    group("View presets", button("Top-down view", "Top-down", commands.topDown, "geo-btn--text"),
      button("Isometric view", "Isometric", commands.isometric, "geo-btn--text"),
      button("Reset view", "Reset", commands.reset, "geo-btn--text")),
    group("Display", distanceToggle, dragToggle),
    group("Orbit", button("Orbit camera left", "◀", commands.orbitLeft), button("Orbit camera right", "▶", commands.orbitRight)),
    group("Elevation", button("Raise camera", "▲", commands.raise), button("Lower camera", "▼", commands.lower)),
    group("Zoom", button("Zoom out", "−", commands.zoomOut), button("Zoom in", "+", commands.zoomIn)),
    group("Pan", button("Pan left", "←", commands.panLeft), button("Pan up", "↑", commands.panUp),
      button("Pan down", "↓", commands.panDown), button("Pan right", "→", commands.panRight)),
  );
  // Legend: always visible, one short phrase per colour/pattern; the full wording is for screen readers and hover.
  const lineSwatch = (item, className) => {
    const swatch = el("span", className, { "aria-hidden": "true" });
    swatch.style.borderTopColor = item.color;
    swatch.style.borderTopWidth = `${Math.max(2, Math.round(item.width))}px`;
    swatch.style.borderTopStyle = item.dash === "" ? "solid" : item.dash.startsWith("2 ") ? "dotted" : "dashed";
    return swatch;
  };
  const legendEntry = (mark, shortText, longText, className = "") => {
    const li = el("li", `geo-legend-item ${className}`.trim(), { title: longText });
    const visible = el("span", "geo-legend-text", { "aria-hidden": "true" });
    visible.textContent = shortText;
    const spoken = el("span", "geo-sr");
    spoken.textContent = longText;
    li.append(mark, visible, spoken);
    return li;
  };
  const seenLegend = new Set();
  for (const item of Model.legendItems()) {
    if (seenLegend.has(item.legend)) continue;
    seenLegend.add(item.legend);
    const li = legendEntry(lineSwatch(item, "geo-swatch"), item.short, item.legend);
    li.dataset.state = item.state;
    legend.append(li);
  }
  for (const role of ["pc", "ally", "hostile"]) {
    const glyph = el("span", "geo-glyph", { "aria-hidden": "true" });
    glyph.textContent = ROLE_GLYPH[role];
    glyph.style.color = Model.ROLE_COLORS[role];
    legend.append(legendEntry(glyph, Model.ROLE_LABEL[role].replace(" character", ""), `Ring and name border: ${Model.ROLE_LABEL[role]}`, "geo-legend-item--role"));
  }

  // ── Selection ──────────────────────────────────────────────────────────────
  function select(id) {
    const next = id && state.scene?.byId?.has(id) ? id : null;
    if (next === state.selectedId) return;
    state.selectedId = next;
    if (next && next === state.hoverId) hideTooltip();
    refreshSelection();
    invalidate();
  }

  function refreshSelection() {
    const info = Model.describeSelection(state.scene, state.selectedId);
    card.replaceChildren();
    card.hidden = !info;
    for (const item of rosterList.querySelectorAll?.("button") ?? []) {
      item.setAttribute("aria-pressed", String(item.dataset.actorId === state.selectedId));
    }
    if (!info) { announce.textContent = ""; state.lastSelectionSentence = ""; publishAttributes(); return; }
    const head = el("header", "geo-card-head");
    const title = el("strong", "geo-card-name");
    title.textContent = info.combatant.name;
    const role = el("span", `geo-chip geo-chip--${info.combatant.role}`);
    role.textContent = Model.ROLE_LABEL[info.combatant.role];
    const details = el("div", "geo-card-body", { id: "geo-card-body" });
    const applyExpanded = () => {
      card.dataset.expanded = String(state.cardExpanded);
      details.hidden = !state.cardExpanded;
      toggle.setAttribute("aria-expanded", String(state.cardExpanded));
      toggle.setAttribute("aria-label", state.cardExpanded ? "Hide details" : "Show details");
      toggle.title = state.cardExpanded ? "Hide details" : "Show details";
      toggle.textContent = state.cardExpanded ? "\u25B4" : "\u25BE";
    };
    const toggle = button("Show details", "\u25BE", () => { state.cardExpanded = !state.cardExpanded; applyExpanded(); }, "geo-card-toggle");
    toggle.setAttribute("aria-controls", "geo-card-body");
    const clear = button("Clear selection", "\u00D7", () => select(null), "geo-card-close");
    head.append(title, role, toggle, clear);
    card.append(head);
    if (info.rows) {
      const dl = el("dl", "geo-card-rows");
      for (const [k, v] of info.rows) {
        const pair = el("div");
        const dt = el("dt"); dt.textContent = k;
        const dd = el("dd"); dd.textContent = v;
        pair.append(dt, dd);
        dl.append(pair);
      }
      details.append(dl);
    } else {
      const p = el("p", "geo-card-note");
      p.textContent = info.combatant.role === "hostile"
        ? "Opponent statistics and equipment are private. Lines show distance only." : "No details available.";
      details.append(p);
    }
    const list = el("ul", "geo-card-targets", { "aria-label": "Distances to enemies" });
    for (const line of info.lines) {
      const li = el("li");
      li.dataset.target = line.id; li.dataset.state = line.state;
      const dot = el("span", "geo-swatch", { "aria-hidden": "true" });
      dot.style.borderTopColor = line.style.color;
      dot.style.borderTopStyle = line.style.dash === "" ? "solid" : line.style.dash.startsWith("2 ") ? "dotted" : "dashed";
      dot.style.borderTopWidth = "3px";
      const text = el("span");
      text.textContent = `${line.name}: ${Model.formatDistance(line.distanceFt)} \u00B7 ${line.style.words}`;
      li.append(dot, text);
      list.append(li);
    }
    if (info.lines.length) details.append(list);
    card.append(details);
    applyExpanded();
    if (info.sentence !== state.lastSelectionSentence) {
      announce.textContent = info.sentence;
      state.lastSelectionSentence = info.sentence;
    }
    publishAttributes();
  }

  function rebuildRoster() {
    rosterList.replaceChildren();
    const scene = state.scene;
    const list = scene?.status === "AVAILABLE" ? scene.combatants : [];
    rosterSummary.textContent = `Combatants (${list.length})`;
    roster.hidden = list.length === 0;
    for (const c of list) {
      const li = el("li");
      const b = el("button", "geo-roster-item", { type: "button", "aria-pressed": String(c.id === state.selectedId) });
      b.dataset.actorId = c.id;
      const d = c.details;
      const bits = [c.name, Model.ROLE_LABEL[c.role]];
      if (d) bits.push(`HP ${d.hpCurrent}/${d.hpMax}`);
      if (c.down) bits.push("down");
      if (!c.position) bits.push("position not established");
      b.textContent = bits.join(" · ");
      b.addEventListener("click", () => select(c.id));
      li.append(b);
      rosterList.append(li);
    }
  }

  // ── Accepting scenes ───────────────────────────────────────────────────────
  // Lighting key: shown only while the scene carries a lighting block, so a scene without one never implies lit or dark.
  function rebuildLightKey() {
    const lighting = state.scene?.status === "AVAILABLE" ? state.scene.illumination : null;
    lightKey.replaceChildren();
    lightKey.hidden = !(lighting && lighting.status === "AVAILABLE");
    if (lightKey.hidden) return;
    const chip = (colour) => {
      const mark = el("span", "geo-light-swatch", { "aria-hidden": "true" });
      mark.style.background = colour;
      return mark;
    };
    const add = (mark, shortText, longText) => lightKey.append(legendEntry(mark, shortText, longText, "geo-light-key-item"));
    add(chip(LIGHT_PALETTE.PHYSICAL.glow), "Physical light", "Warm amber: a torch or lantern. The bright rim is the exact radius.");
    add(chip(LIGHT_PALETTE.MAGICAL.glow), "Magical light", "Pale blue-white: magical light. The bright rim is the exact radius.");
    if (lighting.ambient === "DARKNESS") add(chip("#04070f"), "Unlit ground", "Darkened ground is not lit by any active source.");
    add(lineSwatch(Model.LINE_STYLES.NOT_SEEN, "geo-swatch"), Model.LINE_STYLES.NOT_SEEN.short, Model.LINE_STYLES.NOT_SEEN.legend);
  }

  function update(view) {
    if (state.disposed || !view || typeof view !== "object") return;
    const result = Model.acceptScene(state.scene, view.geoviewer);
    if (result.action === "ignore" || result.action === "keep") return;
    if (result.action === "invalid") {
      state.scene = null; state.selectedId = null;
      setNotice("invalid"); setStatus("Battlefield data not verified");
      rebuildLightKey(); rebuildRoster(); refreshSelection(); pushContent(); invalidate();
      return;
    }
    const fresh = result.newEncounter;
    state.scene = result.scene;
    if (fresh) { state.selectedId = null; state.hoverId = null; state.needsFit = true; }
    if (state.selectedId && !state.scene.byId?.has(state.selectedId)) state.selectedId = null;
    if (state.scene.status === "UNAVAILABLE") {
      setNotice("unavailable");
      setStatus(`Battlefield unavailable · ${state.scene.reason}`);
    } else {
      const points = drawable().map((c) => c.position);
      state.bounds = Cam.sceneBounds(points);
      state.limits = Cam.zoomLimits(state.bounds, state.viewport.height ? state.viewport.width / state.viewport.height : 1.6);
      setNotice(points.length === 0 ? "positions" : state.rendererStatus === "failed" ? "webgl"
        : state.rendererStatus === "lost" ? "lost" : state.rendererStatus === "ready" ? "" : "loading");
      setStatus(`${state.scene.round ? `Round ${state.scene.round} · ` : ""}state v${state.scene.stateVersion}`);
      ensureRenderer();
    }
    if (fresh && state.viewport.width > 0 && state.scene.status === "AVAILABLE") { state.camera = fit(); state.needsFit = false; }
    caption.replaceChildren();
    for (const line of Model.captionFor(state.scene)) {
      const span = el("span", "geo-caption-line");
      span.textContent = line;
      caption.append(span);
    }
    rebuildLightKey();
    rebuildRoster();
    refreshSelection();
    pushContent();
    invalidate();
  }

  // ── Renderer lifecycle ─────────────────────────────────────────────────────
  function pushContent() {
    state.renderer?.setContent?.({ combatants: state.scene?.status === "AVAILABLE" ? state.scene.combatants : [], bounds: state.bounds,
      illumination: state.scene?.status === "AVAILABLE" ? state.scene.illumination : null });
  }

  async function ensureRenderer() {
    if (state.rendererStatus !== "idle" || state.disposed) return;
    state.rendererStatus = "loading";
    try {
      const renderer = await loadRenderer({
        canvas, documentRef, onInvalidate: invalidate,
        assetUrl: (key) => new URL(`${key}.webp`, assetBase).href,
        onContext: (what) => {
          state.rendererStatus = what === "lost" ? "lost" : "ready";
          setNotice(what === "lost" ? "lost" : "");
          publishAttributes(); invalidate();
        },
      });
      if (state.disposed) { renderer.dispose?.(); return; }
      state.renderer = renderer;
      state.rendererStatus = "ready";
      if (state.noticeKey === "loading") setNotice("");
      pushContent();
    } catch {
      state.rendererStatus = "failed";                         // list and relation text still work
      if (state.scene?.status === "AVAILABLE") setNotice("webgl");
      roster.open = true;
    }
    publishAttributes();
    invalidate();
  }

  // ── Frame: project once, then update 3D, overlay, labels, hit areas ───────
  function invalidate() {
    if (state.frameRequest !== null || state.disposed) return;
    state.frameRequest = schedule(() => { state.frameRequest = null; draw(); });
  }

  function measure() {
    const width = Math.round(view.clientWidth || 0), height = Math.round(view.clientHeight || 0);
    const changed = width !== state.viewport.width || height !== state.viewport.height;
    state.viewport = { width, height };
    return changed;
  }

  const labelWidth = (s) => Math.ceil(s.length * 6.6) + 32;      // text + role glyph + padding + border
  const tagWidth = (s) => Math.ceil(s.length * 6.3) + 14;

  function draw() {
    if (state.disposed) return;
    measure();
    const vp = state.viewport;
    if (vp.width < 2 || vp.height < 2) return publishAttributes();
    if (state.needsFit && state.scene?.status === "AVAILABLE") { state.camera = fit(); state.needsFit = false; }
    state.frames += 1;
    const list = drawable();
    const cam = state.camera;
    const s = Cam.pixelsPerFoot(cam, vp);
    const diameterFt = Cam.counterDiameterFt(cam, vp);
    const radiusPx = (diameterFt * s) / 2;

    // Screen anchors: base (authoritative point) and the standing token centre.
    const anchors = new Map();
    for (const c of list) {
      const base = Cam.project(cam, vp, c.position);
      const centre = Cam.project(cam, vp, { ...c.position, z: c.position.z + diameterFt / 2 });
      anchors.set(c.id, { base, centre });
    }
    const sorted = [...list].sort((a, b) => anchors.get(a.id).base.depth - anchors.get(b.id).base.depth);
    state.order = new Map(sorted.map((c, i) => [c.id, i]));

    state.renderer?.render?.(cam, vp, { order: state.order, selectedId: state.selectedId, hoverId: state.hoverId });

    overlay.setAttribute("width", String(vp.width)); overlay.setAttribute("height", String(vp.height));
    overlay.setAttribute("viewBox", `0 0 ${vp.width} ${vp.height}`);
    syncFlat(sorted, anchors, radiusPx);
    syncPicks(sorted, anchors, radiusPx);
    syncDrops(list, anchors);
    const placed = syncLabels(sorted, anchors, radiusPx);
    syncLines(anchors, radiusPx, placed);
    for (const [name, layer] of layers) {
      try {
        layer.draw?.({ scene: state.scene, camera: cam, viewport: vp, project: (p) => Cam.project(cam, vp, p), svg: layerLayer,
          documentRef, anchors, counterRadiusPx: radiusPx, floorZ: state.bounds.floorZ,
          lightsFloor: state.rendererStatus === "ready" && state.renderer?.lightsFloor === true });
      }
      catch { layers.delete(name); }                           // a faulty future layer must never break the viewer
    }
    positionTooltip();
    publishAttributes();
  }

  // Flat stand-in counters (initial on a role-coloured disc). Drawn only when the 3D renderer cannot
  // run, so names, selection, tooltips and relationship lines keep working on such devices.
  function syncFlat(sorted, anchors, radiusPx) {
    const wanted = state.rendererStatus === "failed" || state.rendererStatus === "lost" ? sorted : [];
    const ids = new Set(wanted.map((c) => c.id));
    for (const [id, node] of flatEls) if (!ids.has(id)) { node.remove(); flatEls.delete(id); }
    for (const c of wanted) {
      let node = flatEls.get(c.id);
      if (!node) {
        node = svg("g", { class: `geo-flat geo-flat--${c.role}` });
        const initial = svg("text", { class: "geo-flat-initial" });
        initial.textContent = (Array.from(c.name)[0] ?? "?").toUpperCase();
        node.append(svg("circle", { class: "geo-flat-disc" }), initial);
        flatEls.set(c.id, node);
        state.flatOrderSig = "";
      }
      const a = anchors.get(c.id).centre;
      const [disc, initial] = node.children;
      disc.setAttribute("cx", a.x.toFixed(1)); disc.setAttribute("cy", a.y.toFixed(1)); disc.setAttribute("r", radiusPx.toFixed(1));
      initial.setAttribute("x", a.x.toFixed(1)); initial.setAttribute("y", (a.y + radiusPx * 0.36).toFixed(1));
      initial.setAttribute("font-size", (radiusPx * 1.1).toFixed(1));
      node.classList.toggle("is-down", c.down);
      node.classList.toggle("is-selected", c.id === state.selectedId);
      node.classList.toggle("is-hover", c.id === state.hoverId);
    }
    const sig = wanted.map((c) => c.id).join("|");
    if (sig !== state.flatOrderSig) {                           // far counters first, so near ones overlap them
      for (const c of wanted) flatLayer.append(flatEls.get(c.id));
      state.flatOrderSig = sig;
    }
  }

  function syncPicks(sorted, anchors, radiusPx) {
    const ids = new Set(sorted.map((c) => c.id));
    for (const [id, node] of pickEls) if (!ids.has(id)) { node.remove(); pickEls.delete(id); }
    for (const c of sorted) {
      let node = pickEls.get(c.id);
      if (!node) {
        node = svg("circle", { class: "geo-pick", "data-actor-id": c.id });
        pickEls.set(c.id, node);
        pickLayer.append(node);
      }
      const a = anchors.get(c.id).centre;
      node.setAttribute("cx", a.x.toFixed(1)); node.setAttribute("cy", a.y.toFixed(1));
      node.setAttribute("r", String(Math.max(radiusPx, TOUCH_SLOP_PX).toFixed(1)));
    }
    // Nearer counters must win overlapping hit areas: keep DOM order = depth order.
    const sig = sorted.map((c) => c.id).join("|");
    if (sig !== state.pickOrderSig) {
      for (const c of sorted) pickLayer.append(pickEls.get(c.id));
      state.pickOrderSig = sig;
    }
  }

  function syncDrops(list, anchors) {
    const floor = state.bounds.floorZ;
    const ids = new Set();
    for (const c of list) {
      if (c.position.z - floor <= 0.01) continue;
      ids.add(c.id);
      let node = dropEls.get(c.id);
      if (!node) { node = svg("line", { class: "geo-drop" }); dropEls.set(c.id, node); dropLayer.append(node); }
      const a = anchors.get(c.id).base;
      const f = Cam.project(state.camera, state.viewport, { ...c.position, z: floor });
      node.setAttribute("x1", a.x.toFixed(1)); node.setAttribute("y1", a.y.toFixed(1));
      node.setAttribute("x2", f.x.toFixed(1)); node.setAttribute("y2", f.y.toFixed(1));
    }
    for (const [id, node] of dropEls) if (!ids.has(id)) { node.remove(); dropEls.delete(id); }
  }

  function syncLabels(sorted, anchors, radiusPx) {
    const priority = (c) => (c.id === state.selectedId ? 0 : c.id === state.hoverId ? 1 : c.role === "hostile" ? 3 : 2);
    const byPriority = [...sorted].sort((a, b) => priority(a) - priority(b) || anchors.get(b.id).base.depth - anchors.get(a.id).base.depth);
    const ids = new Set(byPriority.map((c) => c.id));
    for (const [id, node] of labelEls) if (!ids.has(id)) { node.remove(); labelEls.delete(id); }
    const items = byPriority.map((c) => {
      const a = anchors.get(c.id);
      const name = c.down ? `${c.name} (down)` : c.name;
      return { id: c.id, name, base: a.base, centre: a.centre, w: labelWidth(name), h: LABEL_HEIGHT, forced: priority(c) <= 1 };
    });
    const placed = Labels.placeLabels(items, { radiusPx, viewport: state.viewport });
    const visible = [];
    for (const item of items) {
      const c = state.scene.byId.get(item.id);
      let node = labelEls.get(c.id);
      if (!node) {
        node = el("span", `geo-label geo-label--${c.role}`);
        node.dataset.actorId = c.id;
        labelEls.set(c.id, node);
        labelLayer.append(node);
      }
      if (node.textContent !== item.name) node.textContent = item.name;
      node.classList.toggle("is-down", c.down);
      node.classList.toggle("is-selected", c.id === state.selectedId);
      const spot = placed.get(c.id);
      node.classList.toggle("is-hidden", spot.hidden);
      const shift = spot.anchor === "middle" ? " translateX(-50%)" : spot.anchor === "end" ? " translateX(-100%)" : "";
      node.style.transform = `translate(${spot.ax.toFixed(1)}px, ${spot.ay.toFixed(1)}px)${shift}`;
      if (!spot.hidden) visible.push(spot.rect);
    }
    return visible;
  }

  function syncLines(anchors, radiusPx, placedLabels) {
    const lines = Model.linesFor(state.scene, state.selectedId).filter((l) => l.drawable);
    const ids = new Set(lines.map((l) => l.id));
    for (const [id, g] of lineEls) if (!ids.has(id)) { g.remove(); lineEls.delete(id); }
    const nearestFirst = [...lines].sort((a, b) => (a.distanceFt ?? Infinity) - (b.distanceFt ?? Infinity));
    const geometry = new Map();
    for (const line of nearestFirst) {
      const a = anchors.get(line.fromId).base, b = anchors.get(line.id).base;
      const len = Math.hypot(b.x - a.x, b.y - a.y);
      const trim = len > radiusPx * 2 + 8 ? radiusPx : 0;      // stop at the ring edge, not over the artwork
      const ux = len ? (b.x - a.x) / len : 0, uy = len ? (b.y - a.y) / len : 0;
      geometry.set(line.id, { a: { x: a.x + ux * trim, y: a.y + uy * trim }, b: { x: b.x - ux * trim, y: b.y - uy * trim } });
    }
    const tagItems = nearestFirst.map((line) => ({ id: line.id, ...geometry.get(line.id), w: tagWidth(line.label), h: TAG_HEIGHT }));
    const counterRects = [...anchors.values()].map((a) => ({
      x: a.centre.x - radiusPx, y: a.centre.y - radiusPx, w: radiusPx * 2, h: radiusPx * 2,
    }));
    const tags = Labels.placeTags(tagItems, placedLabels, counterRects);
    for (const line of nearestFirst) {
      let g = lineEls.get(line.id);
      if (!g) {
        g = svg("g", { class: "geo-line" });
        g.append(svg("line", { class: "geo-line-halo" }), svg("line", { class: "geo-line-main" }),
          svg("rect", { class: "geo-line-tag", rx: 3, height: TAG_HEIGHT }), svg("text", { class: "geo-line-text" }));
        lineLayer.append(g);
        lineEls.set(line.id, g);
      }
      g.dataset.target = line.id; g.dataset.state = line.state; g.dataset.from = line.fromId;
      g.dataset.distance = line.distanceFt === null ? "" : String(line.distanceFt);
      const { a, b } = geometry.get(line.id);
      const [x1, y1, x2, y2] = [a.x, a.y, b.x, b.y].map((n) => n.toFixed(1));
      const [halo, main, tag, label] = g.children;
      for (const l of [halo, main]) { l.setAttribute("x1", x1); l.setAttribute("y1", y1); l.setAttribute("x2", x2); l.setAttribute("y2", y2); }
      halo.setAttribute("stroke", "rgba(250,246,236,0.85)"); halo.setAttribute("stroke-width", String(line.style.width + 3));
      main.setAttribute("stroke", line.style.color); main.setAttribute("stroke-width", String(line.style.width));
      if (line.style.dash) main.setAttribute("stroke-dasharray", line.style.dash); else main.removeAttribute("stroke-dasharray");
      main.setAttribute("stroke-linecap", "round");
      label.textContent = line.label;
      const spot = tags.get(line.id);
      const w = tagWidth(line.label);
      g.classList.toggle("is-label-hidden", spot.hidden);
      tag.setAttribute("x", (spot.x - w / 2).toFixed(1)); tag.setAttribute("y", (spot.y - TAG_HEIGHT / 2).toFixed(1));
      tag.setAttribute("width", String(w)); tag.setAttribute("stroke", line.style.color);
      label.setAttribute("x", spot.x.toFixed(1)); label.setAttribute("y", (spot.y + 4).toFixed(1));
    }
    // Paint order: farthest first, so the nearest line stays visible where lines overlap.
    const sig = nearestFirst.map((l) => l.id).join("|");
    if (sig !== state.lineOrderSig) {
      for (const line of [...nearestFirst].reverse()) lineLayer.append(lineEls.get(line.id));
      state.lineOrderSig = sig;
    }
  }

  // ── Hover tooltip (PCs and allies only; opponents never get one) ──────────
  function showTooltip(id, clientX, clientY) {
    const tip = Model.tooltipFor(state.scene?.byId?.get(id));
    if (!tip) { hideTooltip(); return; }
    tooltip.replaceChildren();
    const head = el("strong"); head.textContent = tip.title;
    const role = el("span", "geo-tooltip-role"); role.textContent = tip.role;
    const dl = el("dl");
    for (const [k, v] of tip.rows) {
      const pair = el("div");
      const dt = el("dt"); dt.textContent = k;
      const dd = el("dd"); dd.textContent = v;
      pair.append(dt, dd);
      dl.append(pair);
    }
    tooltip.append(head, role, dl);
    tooltip.hidden = false;
    state.pointer = { clientX, clientY };
    positionTooltip();
  }
  function hideTooltip() { tooltip.hidden = true; tooltip.replaceChildren(); state.pointer = null; }
  function positionTooltip() {
    if (tooltip.hidden || !state.pointer) return;
    const box = view.getBoundingClientRect?.() ?? { left: 0, top: 0, width: state.viewport.width, height: state.viewport.height };
    const w = tooltip.offsetWidth || 190, h = tooltip.offsetHeight || 120;
    const x = Math.min(Math.max(4, state.pointer.clientX - box.left + 14), Math.max(4, box.width - w - 4));
    const y = Math.min(Math.max(4, state.pointer.clientY - box.top + 14), Math.max(4, box.height - h - 4));
    tooltip.style.transform = `translate(${x.toFixed(0)}px, ${y.toFixed(0)}px)`;
  }
  function setHover(id, event) {
    if (id !== state.hoverId) { state.hoverId = id; invalidate(); }
    if (id && id !== state.selectedId && event && event.pointerType !== "touch") showTooltip(id, event.clientX, event.clientY);
    else hideTooltip();
  }

  // ── Pointer, wheel and keyboard ────────────────────────────────────────────
  const idAt = (target) => target?.closest?.("[data-actor-id]")?.dataset?.actorId ?? null;
  const onChrome = (target) => Boolean(target?.closest?.(".geo-card, .geo-notice, button"));
  const local = (event) => {
    const box = view.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top };
  };

  view.addEventListener("pointerdown", (event) => {
    if (onChrome(event.target) || !state.scene || state.scene.status !== "AVAILABLE") {
      blankClicks = 0;
      return;
    }
    // Capture retargets later click/dblclick events to the view. Qualify each tap
    // using its original hit area, not the eventual dblclick event's target.
    const blankClick = pointers.size === 0 && event.pointerType !== "touch" && event.button === 0
      && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey && !idAt(event.target);
    if (!blankClick) blankClicks = 0;
    view.focus?.({ preventScroll: true });
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    try { view.setPointerCapture?.(event.pointerId); } catch { /* synthetic pointers */ }
    const panning = state.dragMode === "pan" || event.button === 1 || event.button === 2 || event.shiftKey || event.ctrlKey;
    gesture = {
      downId: idAt(event.target), blankClick, moved: 0, mode: pointers.size > 1 ? "pinch" : panning ? "pan" : "rotate",
      slop: event.pointerType === "touch" ? TAP_MOVE_PX : CLICK_MOVE_PX, type: event.pointerType, ...(gesture ?? {}),
    };
    if (pointers.size > 1) {
      gesture.mode = "pinch";
      gesture.blankClick = false;
      const [a, b] = [...pointers.values()];
      gesture.lastDistance = Math.hypot(a.x - b.x, a.y - b.y);
      gesture.lastCentre = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      gesture.moved = Infinity;                               // a two-finger gesture is never a tap
    }
    syncDragCursor();
    event.preventDefault();
  });

  view.addEventListener("pointermove", (event) => {
    const tracked = pointers.get(event.pointerId);
    if (!tracked) {
      if (event.pointerType !== "touch") setHover(idAt(event.target), event);
      return;
    }
    const dx = event.clientX - tracked.x, dy = event.clientY - tracked.y;
    tracked.x = event.clientX; tracked.y = event.clientY;
    if (!gesture) return;
    gesture.moved += Math.abs(dx) + Math.abs(dy);
    if (gesture.moved <= gesture.slop) return;
    gesture.blankClick = false;
    blankClicks = 0;
    hideTooltip();
    if (gesture.mode === "pinch" && pointers.size > 1) {
      const [a, b] = [...pointers.values()];
      const distance = Math.hypot(a.x - b.x, a.y - b.y) || 1;
      const centre = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 };
      const box = view.getBoundingClientRect();
      let next = Cam.zoomAbout(state.camera, gesture.lastDistance / distance, state.viewport, centre.x - box.left, centre.y - box.top, state.limits);
      next = Cam.pan(next, centre.x - gesture.lastCentre.x, centre.y - gesture.lastCentre.y, state.viewport, state.bounds);
      gesture.lastDistance = distance; gesture.lastCentre = centre;
      setCamera(next);
    } else if (gesture.mode === "pan") {
      setCamera(Cam.pan(state.camera, dx, dy, state.viewport, state.bounds));
    } else if (gesture.mode === "rotate") {
      setCamera(Cam.orbit(state.camera, -dx * 0.008, dy * 0.006));
    }
  });

  const endPointer = (event, cancelled) => {
    if (!pointers.has(event.pointerId)) return;
    pointers.delete(event.pointerId);
    try { view.releasePointerCapture?.(event.pointerId); } catch { /* ignore */ }
    if (pointers.size === 0 && gesture) {
      const tap = !cancelled && gesture.moved <= gesture.slop;
      if (tap) select(gesture.downId);                          // empty space clears, a counter replaces
      blankClicks = tap && gesture.blankClick ? Math.min(2, blankClicks + 1) : 0;
      gesture = null;
    } else if (pointers.size === 1 && gesture) {
      gesture.mode = "pan";                                       // continue with the remaining finger
    }
    syncDragCursor();
  };
  view.addEventListener("pointerup", (event) => endPointer(event, false));
  view.addEventListener("pointercancel", (event) => endPointer(event, true));
  view.addEventListener("lostpointercapture", (event) => endPointer(event, true));
  view.addEventListener("dblclick", (event) => {
    // Let the browser decide double-click timing/distance. Both taps must have
    // been genuine, unmodified blank-space hits, even under pointer capture.
    const qualified = blankClicks === 2 && !gesture && !onChrome(event.target) && !idAt(event.target)
      && event.button === 0 && !event.shiftKey && !event.ctrlKey && !event.altKey && !event.metaKey;
    blankClicks = 0;
    if (!qualified || state.scene?.status !== "AVAILABLE") return;
    toggleDragMode();
    event.preventDefault();
  });
  view.addEventListener("pointerleave", (event) => { if (!pointers.size && event.pointerType !== "touch") setHover(null, null); });
  view.addEventListener("contextmenu", (event) => event.preventDefault());

  view.addEventListener("wheel", (event) => {
    if (!state.scene || state.scene.status !== "AVAILABLE") return;
    event.preventDefault();
    const unit = event.deltaMode === 1 ? 16 : event.deltaMode === 2 ? 400 : 1;
    const factor = Math.min(1.6, Math.max(1 / 1.6, Math.exp((event.deltaY * unit) * 0.0016)));
    const p = local(event);
    setCamera(Cam.zoomAbout(state.camera, factor, state.viewport, p.x, p.y, state.limits));
  }, { passive: false });

  view.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const arrow = { ArrowLeft: ["panLeft", "orbitLeft"], ArrowRight: ["panRight", "orbitRight"],
      ArrowUp: ["panUp", "raise"], ArrowDown: ["panDown", "lower"] }[event.key];
    let handled = true;
    if (arrow) commands[event.shiftKey ? arrow[0] : arrow[1]]();
    else if (event.key === "+" || event.key === "=") commands.zoomIn();
    else if (event.key === "-" || event.key === "_") commands.zoomOut();
    else if (event.key === "Home") commands.reset();
    else if (event.key === "Escape") select(null);
    else handled = false;
    if (handled) event.preventDefault();
  });

  collapse?.addEventListener("click", () => {
    const collapsed = root.dataset.collapsed !== "true";
    root.dataset.collapsed = String(collapsed);
    collapse.setAttribute("aria-expanded", String(!collapsed));
    collapse.textContent = collapsed ? "Show" : "Hide";
    if (!collapsed) invalidate();
  });

  let observer = null;
  if (typeof globalThis.ResizeObserver === "function") {
    observer = new globalThis.ResizeObserver(() => { if (measure()) invalidate(); });
    observer.observe(view);
  }

  setNotice("empty");
  setStatus("No encounter started");
  rebuildRoster();
  publishAttributes();

  return {
    update, select, commands, layers: {
      register: (name, layer) => { layers.set(name, layer); invalidate(); },
      unregister: (name) => { layers.delete(name); invalidate(); },
      list: () => [...layers.keys()],
    },
    getState: () => ({
      scene: state.scene, dragMode: state.dragMode, selectedId: state.selectedId, hoverId: state.hoverId,
      camera: Cam.cloneCamera(state.camera), bounds: state.bounds, notice: state.noticeKey,
      renderer: state.rendererStatus, lines: Model.linesFor(state.scene, state.selectedId), frames: state.frames,
    }),
    redraw: draw,
    dispose() {
      state.disposed = true;
      if (state.frameRequest !== null) cancel(state.frameRequest);
      observer?.disconnect?.();
      state.renderer?.dispose?.();
    },
  };
}

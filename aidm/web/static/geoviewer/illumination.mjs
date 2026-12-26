/* AIDM-DES-018.2.3 — GeoGraph illumination layer. Draws only; decides nothing.
 *
 * Purpose: Show the server's authoritative lighting on the existing GeoViewer: unlit ground darkened, warm amber
 *          light for physical sources, pale cool light for magical ones, a flame mark on each active source,
 *          and no darkness at all in daylight. Every number drawn here (centre, radius, ambient) arrives in the
 *          accepted scene; the browser never works out what is lit, seen or attackable.
 * Usage:   const layer = createIlluminationLayer(); viewer.layers.register("illumination", layer);
 *          (mountGeoViewer registers it itself.)
 * Change Log: 2026-12-22 COSTA — AIDM-DES-018.2.3 initial layer.
 *             2026-12-25 COSTA — AIDM-DES-018.2.3 darkness and glow moved into the WebGL floor (Android UAT); darker.
 *
 * Presentation rules kept here on purpose:
 *   - The glow falls off visually (stacked rings, brightest at the source) but the lit area is a hard disc whose
 *     rim is the exact rule radius: the darkness mask has its edge there, and a crisp stroke is drawn on it.
 *   - Unknown never reads as lit or dark: with no AVAILABLE lighting block the layer clears itself.
 *   - Where the 3D renderer runs, it paints darkness and glow on the floor itself (scene.mjs, floorLight) beneath the
 *     counters, and this layer draws only the exact rim and the flames. The dark sheet, its lit holes and glow rings
 *     below are the fallback for browsers without WebGL.
 *   - Counters stay readable: the 3D counters stand above the darkness; on the fallback sheet a small soft halo lifts
 *     it around every drawn combatant. The halo is not a light, and it never changes what a combatant can see.
 *   - Daylight draws no darkness and no glow; the flame marks remain so a lit torch is still visible.
 *   - The layer owns one <g> inside the viewer's layer group, never touches the camera or the other layers, and
 *     ignores pointer events so camera gestures and selection are unaffected.
 */

export const LAYER_NAME = "illumination";
export const SVG_NS = "http://www.w3.org/2000/svg";
export const SEGMENTS = 72;
/** Visual falloff only: ring radii as fractions of the rule radius. The rim (1) is the exact boundary. */
export const FALLOFF = Object.freeze([1, 0.75, 0.5, 0.25]);
export const PALETTE = Object.freeze({
  PHYSICAL: Object.freeze({ glow: "#ffb347", rim: "#ffd27f", flame: "#ff8f1f", name: "warm amber" }),
  MAGICAL: Object.freeze({ glow: "#bfe0ff", rim: "#e8f4ff", flame: "#d6ecff", name: "pale blue-white" }),
});
export const DARKNESS = Object.freeze({ fill: "#04070f", opacity: 0.84 });
/** Strength of the warm or cool tint at the source and at the rim of the lit floor. */
export const GLOW = Object.freeze({ centre: 0.42, rim: 0.12 });
export const HALO_FACTOR = 1.7;                  // halo radius as a multiple of the counter radius
let layerCount = 0;

const fmt = (n) => Number(n.toFixed(1));
const finite = (n) => typeof n === "number" && Number.isFinite(n);

/** Projected outline of the circle of `radiusFt` in the horizontal plane through `centre`. Exact in world space. */
export function groundRing(project, centre, radiusFt, segments = SEGMENTS) {
  const points = [];
  for (let i = 0; i < segments; i += 1) {
    const a = (2 * Math.PI * i) / segments;
    const p = project({ x: centre.x + radiusFt * Math.cos(a), y: centre.y + radiusFt * Math.sin(a), z: centre.z });
    if (!finite(p?.x) || !finite(p?.y)) return null;
    points.push({ x: p.x, y: p.y });
  }
  return points;
}

/** Radius of the circle in which a light's exact (3D) rule radius meets the floor; 0 when it does not reach it. */
export const floorRadius = (z, radiusFt, floorZ) => Math.sqrt(Math.max(0, radiusFt ** 2 - (z - floorZ) ** 2));

export const pathOf = (points) => `M${points.map((p) => `${fmt(p.x)} ${fmt(p.y)}`).join("L")}Z`;

/** The words a screen reader gets for a flame mark. */
export function describeSource(source, scene) {
  const kind = source.emission === "MAGICAL" ? "magical light" : "physical light";
  const bearer = source.bearerId ? scene?.byId?.get(source.bearerId) : null;
  const where = source.grounded ? "burning on the ground" : bearer ? `carried by ${bearer.name}` : "active";
  const total = source.remainingSeconds === null || source.remainingSeconds === undefined
    ? null : Math.max(0, Math.floor(source.remainingSeconds));
  const left = total === null ? "" : ` · ${Math.floor(total / 60)} min ${total % 60} s left`;
  return `${source.label} · ${kind} · ${source.radiusFt} ft radius · ${where}${left}`;
}

/** A flame (physical) or a spark (magical), drawn about the origin in a 20-unit box. */
export const FLAME_PATH = "M0 -10C5.5 -4 6.5 1 0 6C-6.5 1 -5.5 -4 0 -10Z";
export const SPARK_PATH = "M0 -10L2.6 -2.6L10 0L2.6 2.6L0 10L-2.6 2.6L-10 0L-2.6 -2.6Z";

/**
 * Pure drawing plan from the accepted scene and camera. No DOM. Separate from the drawing so that tests can check
 * the geometry the layer commits to: where each rim is, in pixels, and that every vertex is exactly the rule radius
 * from the source in world space.
 */
export function planIllumination({ scene, project, viewport, anchors, counterRadiusPx = 12, floorZ = null }) {
  const lighting = scene?.illumination;
  if (!scene || scene.status !== "AVAILABLE" || !lighting || lighting.status !== "AVAILABLE") return { mode: "NONE", lights: [], halos: [] };
  const daylight = lighting.ambient === "DAYLIGHT";
  const lights = [];
  for (const source of lighting.sources) {
    const centre = project(source.point);
    if (!finite(centre?.x) || !finite(centre?.y)) continue;
    // The rim lies on the floor. A light held above it reaches a slightly smaller circle there, at the same exact radius.
    const onFloor = finite(floorZ) ? { point: { ...source.point, z: floorZ }, radius: floorRadius(source.point.z, source.radiusFt, floorZ) }
      : { point: source.point, radius: source.radiusFt };
    const rim = groundRing(project, onFloor.point, onFloor.radius);
    const rings = FALLOFF.map((fraction) => (fraction === 1 ? rim : groundRing(project, onFloor.point, onFloor.radius * fraction)));
    if (!rim || rings.some((r) => r === null)) continue;
    lights.push({ source, centre, rim, rings });
  }
  const halos = [];
  if (!daylight && anchors) {
    for (const [id, anchor] of anchors) {
      const c = anchor?.centre;
      if (finite(c?.x) && finite(c?.y)) halos.push({ id, x: c.x, y: c.y, r: counterRadiusPx * HALO_FACTOR });
    }
  }
  return { mode: daylight ? "DAYLIGHT" : "DARKNESS", lights, halos, width: viewport.width, height: viewport.height };
}

function keyed(parent, make) {
  const live = new Map();
  return {
    get(key) {
      let node = live.get(key);
      if (!node) { node = make(key); live.set(key, node); parent.append(node); }
      return node;
    },
    prune(keep) {
      for (const [key, node] of live) if (!keep.has(key)) { node.remove(); live.delete(key); }
    },
    size: () => live.size,
  };
}

export function createIlluminationLayer() {
  const uid = `geo-light-${(layerCount += 1)}`;
  const stats = { draws: 0, lastMs: 0, maxMs: 0 };
  let dom = null;                                     // built lazily, on the first draw with a document

  function build(host, doc) {
    const el = (tag, attrs = {}, parent) => {
      const node = doc.createElementNS(SVG_NS, tag);
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
      parent?.append(node);
      return node;
    };
    const root = el("g", { class: "geo-illumination", "data-state": "none" }, host);
    const defs = el("defs", {}, root);
    const halo = el("radialGradient", { id: `${uid}-halo` }, defs);
    el("stop", { offset: "0", "stop-color": "#000", "stop-opacity": "0.9" }, halo);
    el("stop", { offset: "1", "stop-color": "#000", "stop-opacity": "0" }, halo);
    const mask = el("mask", { id: `${uid}-mask`, maskUnits: "userSpaceOnUse", x: 0, y: 0, width: 1, height: 1 }, defs);
    const maskBase = el("rect", { x: 0, y: 0, width: 1, height: 1, fill: "#fff" }, mask);
    const maskHoles = el("g", {}, mask);
    const maskHalos = el("g", {}, mask);
    const dark = el("rect", { class: "geo-darkness", x: 0, y: 0, width: 1, height: 1, fill: DARKNESS.fill,
      "fill-opacity": DARKNESS.opacity, mask: `url(#${uid}-mask)` }, root);
    const glows = el("g", { class: "geo-light-glows" }, root);
    const rims = el("g", { class: "geo-light-rims" }, root);
    const flames = el("g", { class: "geo-light-flames" }, root);
    const part = (tag, attrs) => (key) => { const n = el(tag, attrs(key)); n.dataset.sourceId = key; return n; };
    return {
      root, dark, mask, maskBase,
      holes: keyed(maskHoles, part("path", () => ({ class: "geo-lit-hole", fill: "#000" }))),
      halos: keyed(maskHalos, (key) => { const n = el("circle", { class: "geo-counter-halo", fill: `url(#${uid}-halo)` }); n.dataset.actorId = key; return n; }),
      glows: keyed(glows, (key) => { const g = el("g", { class: "geo-light-glow" }); g.dataset.sourceId = key; return g; }),
      rims: keyed(rims, part("path", () => ({ class: "geo-light-rim", fill: "none", "stroke-width": 1.75 }))),
      flames: keyed(flames, (key) => {
        const g = el("g", { class: "geo-light-flame" }); g.dataset.sourceId = key;
        el("path", { class: "geo-flame-shape" }, g); el("title", {}, g);
        return g;
      }),
      el,
    };
  }

  function clear() {
    if (!dom) return;
    dom.root.setAttribute("data-state", "none");
    dom.root.setAttribute("data-lights", "0");
    for (const group of [dom.holes, dom.halos, dom.glows, dom.rims, dom.flames]) group.prune(new Set());
    dom.dark.setAttribute("display", "none");
    dom.dark.setAttribute("width", "0");
  }

  function draw(context) {
    const started = typeof performance !== "undefined" ? performance.now() : 0;
    const { scene, svg: host, documentRef: doc, project, viewport, anchors, counterRadiusPx, floorZ, lightsFloor = false } = context;
    if (!host || !doc) return;
    if (!dom) dom = build(host, doc);
    const plan = planIllumination({ scene, project, viewport, anchors, counterRadiusPx, floorZ });
    if (plan.mode === "NONE") { clear(); return; }

    const w = String(viewport.width); const h = String(viewport.height);
    for (const node of [dom.dark, dom.maskBase]) { node.setAttribute("width", w); node.setAttribute("height", h); }
    dom.mask.setAttribute("width", w); dom.mask.setAttribute("height", h);
    const lighting = scene.illumination;
    dom.root.setAttribute("data-state", plan.mode === "DAYLIGHT" ? "daylight" : "darkness");
    dom.root.setAttribute("data-ambient", lighting.ambient);
    dom.root.setAttribute("data-lights", String(plan.lights.length));
    dom.root.setAttribute("data-ledger-version", String(lighting.ledgerVersion));
    const darkness = plan.mode === "DARKNESS";
    // The 3D renderer lights its own floor. This sheet is only for browsers where it cannot run.
    const sheet = darkness && !lightsFloor;
    dom.root.setAttribute("data-floor", !darkness ? "none" : lightsFloor ? "webgl" : "overlay");
    if (sheet) dom.dark.removeAttribute("display"); else dom.dark.setAttribute("display", "none");

    const ids = new Set(plan.lights.map((l) => l.source.id));
    const k = Math.max(0.55, Math.min(1.4, (counterRadiusPx ?? 12) / 14));
    for (const light of plan.lights) {
      const { source, centre } = light;
      const colour = PALETTE[source.emission];
      if (darkness) {
        if (sheet) {
          dom.holes.get(source.id).setAttribute("d", pathOf(light.rim));
          const glow = dom.glows.get(source.id);
          while (glow.children.length < light.rings.length) {
            dom.el("path", { class: "geo-light-ring" }, glow);
          }
          light.rings.forEach((ring, i) => {
            const node = glow.children[i];
            node.setAttribute("d", pathOf(ring));
            node.setAttribute("fill", colour.glow);
            node.setAttribute("fill-opacity", String(0.1 + i * 0.015));
          });
        }
        const rim = dom.rims.get(source.id);
        rim.setAttribute("d", pathOf(light.rim));
        rim.setAttribute("stroke", colour.rim);
        rim.setAttribute("data-emission", source.emission);
        rim.setAttribute("data-radius-ft", String(source.radiusFt));
      }
      // The mark sits beside a carried light so it never hides the counter that carries it.
      const flame = dom.flames.get(source.id);
      const shift = source.grounded ? 0 : (counterRadiusPx ?? 12) * 0.95;
      flame.setAttribute("transform", `translate(${fmt(centre.x + shift)} ${fmt(centre.y - shift)}) scale(${fmt(k * (source.grounded ? 0.85 : 1))})`);
      flame.setAttribute("data-emission", source.emission);
      flame.setAttribute("data-grounded", source.grounded ? "true" : "false");
      flame.setAttribute("data-radius-ft", String(source.radiusFt));
      flame.setAttribute("data-center-x", String(fmt(centre.x)));
      flame.setAttribute("data-center-y", String(fmt(centre.y)));
      const shape = flame.children[0];
      shape.setAttribute("d", source.emission === "MAGICAL" ? SPARK_PATH : FLAME_PATH);
      shape.setAttribute("fill", colour.flame);
      shape.setAttribute("stroke", "#2a1606");
      shape.setAttribute("stroke-width", "1.2");
      flame.children[1].textContent = describeSource(source, scene);
    }
    dom.holes.prune(sheet ? ids : new Set());
    dom.glows.prune(sheet ? ids : new Set());
    dom.rims.prune(darkness ? ids : new Set());
    dom.flames.prune(ids);

    const haloIds = new Set();
    for (const halo of sheet ? plan.halos : []) {
      haloIds.add(halo.id);
      const node = dom.halos.get(halo.id);
      node.setAttribute("cx", String(fmt(halo.x))); node.setAttribute("cy", String(fmt(halo.y)));
      node.setAttribute("r", String(fmt(halo.r)));
    }
    dom.halos.prune(haloIds);

    stats.draws += 1;
    if (started) {
      stats.lastMs = performance.now() - started;
      stats.maxMs = Math.max(stats.maxMs, stats.lastMs);
    }
  }

  return { draw, stats, planIllumination, get element() { return dom?.root ?? null; } };
}

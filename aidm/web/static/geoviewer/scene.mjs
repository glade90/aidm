/* AIDM-DES-018.2.2 — GeoViewer Three.js renderer. Presentation only.
 *
 * Purpose: Draw the table surface, a feet-scaled grid and the existing illustrated
 *          counters at their authoritative x, y, z. It reads facts, never decides
 *          them: no distances, reach, LOS, range or legality, no LLM calls, no
 *          combat state. Relationship lines, labels and picking are drawn by the
 *          viewer from the SAME camera (camera.mjs), so they cannot disagree
 *          with this picture.
 * Usage:   const r = await createRenderer({ canvas, loadThree, assetUrl, documentRef });
 *          r.setContent(content); r.render(camera, viewport, ui);
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial renderer.
 *
 * Extension points (this is where later art replaces the v1 look):
 *   surface  — { build(three, bounds, step) -> Object3D }. Default: flat
 *              parchment slab and a grid. A detailed dungeon model can replace it
 *              without touching combatant logic.
 *   counters — { create(three, combatant, env) -> { object, update(frame), dispose() } }.
 *              Default: an upright, camera-facing token on a flat base ring.
 *              Painted 3D miniatures can implement the same shape.
 *   layers   — the viewer asks for named, optional layers (currently only
 *              "illumination", which is unavailable until DES-018.2.3 supplies a
 *              versioned provider). No layer may report lit or dark without data.
 * The Three.js module is vendored and loaded lazily (see ../vendor/three/README.md).
 */
import { counterDiameterFt, gridStep, threeView } from "./camera.mjs";
import { DARKNESS, floorRadius, GLOW, PALETTE as LIGHT_PALETTE } from "./illumination.mjs";
import { ROLE_COLORS } from "./model.mjs";

const PALETTE = Object.freeze({
  backdrop: 0x2a2723, floor: [216, 205, 178], minor: 0xb4a888, major: 0x948766,
  edge: 0x5e5342, select: 0xe0b030, hover: 0xf4efe2, shadow: 0x1c1813, stone: [92, 86, 78],
});
export const SURFACE_MARGIN_FT = 30;

const hex = (css) => parseInt(css.slice(1), 16);

// ── Surface ──────────────────────────────────────────────────────────────────
function parchmentTexture(three, doc) {
  const size = 256;
  const canvas = doc.createElement("canvas");
  canvas.width = canvas.height = size;
  const g = canvas.getContext("2d");
  const img = g.createImageData(size, size);
  let seed = 20261221;                                       // deterministic, so screenshots repeat
  const rand = () => ((seed = (seed * 1664525 + 1013904223) >>> 0) / 4294967296);
  for (let i = 0; i < size * size; i += 1) {
    const n = (rand() - 0.5) * 9;
    img.data[i * 4] = PALETTE.floor[0] + n;
    img.data[i * 4 + 1] = PALETTE.floor[1] + n;
    img.data[i * 4 + 2] = PALETTE.floor[2] + n * 1.2;
    img.data[i * 4 + 3] = 255;
  }
  g.putImageData(img, 0, 0);
  for (let i = 0; i < 26; i += 1) {                           // soft mottling, like old stone/vellum
    const x = rand() * size, y = rand() * size, r = 18 + rand() * 46;
    const grad = g.createRadialGradient(x, y, 0, x, y, r);
    const dark = rand() < 0.5;
    grad.addColorStop(0, dark ? "rgba(120,104,72,0.10)" : "rgba(255,248,226,0.12)");
    grad.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = grad;
    g.fillRect(x - r, y - r, r * 2, r * 2);
  }
  const tex = new three.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = three.RepeatWrapping;
  tex.colorSpace = three.SRGBColorSpace;
  return tex;
}

export function defaultSurface(env) {
  const { three, documentRef } = env;
  const texture = parchmentTexture(three, documentRef);
  const mat = (m) => { m.depthTest = false; m.depthWrite = false; return m; };
  return {
    build(bounds, step) {
      const m = SURFACE_MARGIN_FT + bounds.radius * 0.35;
      const x0 = Math.floor((bounds.min.x - m) / step) * step, x1 = Math.ceil((bounds.max.x + m) / step) * step;
      const y0 = Math.floor((bounds.min.y - m) / step) * step, y1 = Math.ceil((bounds.max.y + m) / step) * step;
      const y = bounds.floorZ;
      const group = new three.Group();
      // AIDM (x, y, z) -> Three (x, z, -y)
      const slab = new three.Mesh(new three.PlaneGeometry(x1 - x0, y1 - y0),
        mat(new three.MeshBasicMaterial({ map: texture })));
      slab.rotation.x = -Math.PI / 2;
      slab.position.set((x0 + x1) / 2, y - 0.01, -(y0 + y1) / 2);
      texture.repeat.set((x1 - x0) / 40, (y1 - y0) / 40);
      slab.renderOrder = 0;
      group.add(slab);
      const minor = [], major = [];
      const every = 5;                                         // every fifth line is a major line
      for (let gx = x0, i = Math.round(x0 / step); gx <= x1 + 1e-6; gx += step, i += 1) {
        (i % every === 0 ? major : minor).push(gx, y, -y0, gx, y, -y1);
      }
      for (let gy = y0, i = Math.round(y0 / step); gy <= y1 + 1e-6; gy += step, i += 1) {
        (i % every === 0 ? major : minor).push(x0, y, -gy, x1, y, -gy);
      }
      const lines = (pts, color, opacity, order) => {
        const geo = new three.BufferGeometry();
        geo.setAttribute("position", new three.Float32BufferAttribute(pts, 3));
        const obj = new three.LineSegments(geo, mat(new three.LineBasicMaterial({ color, transparent: true, opacity })));
        obj.renderOrder = order;
        return obj;
      };
      group.add(lines(minor, PALETTE.minor, 0.75, 1), lines(major, PALETTE.major, 0.9, 2));
      const frame = new three.BufferGeometry();
      frame.setAttribute("position", new three.Float32BufferAttribute(
        [x0, y, -y0, x1, y, -y0, x1, y, -y1, x0, y, -y1], 3));
      const edge = new three.LineLoop(frame, mat(new three.LineBasicMaterial({ color: PALETTE.edge })));
      edge.renderOrder = 3;
      group.add(edge);
      group.userData = { x0, x1, y0, y1, step };
      return group;
    },
    dispose() { texture.dispose(); },
  };
}

// ── Light on the floor (DES-018.2.3) ─────────────────────────────────────────
// Drawn by the same WebGL pass as the floor, above the floor and grid and below every counter. It used to be a masked
// SVG sheet over the canvas; on the owner's Android phone that sheet did not appear and unlit ground stayed bright
// (UAT, 25 Dec 2026). Here the ground cannot be painted without its light.
const MAX_LIGHTS = 32;
const LIGHT_VERTEX = `varying vec2 vFt;
void main() { vec4 w = modelMatrix * vec4(position, 1.0); vFt = vec2(w.x, -w.z); gl_Position = projectionMatrix * viewMatrix * w; }`;
const LIGHT_FRAGMENT = `varying vec2 vFt;
uniform vec4 uLights[${MAX_LIGHTS}]; uniform int uCount; uniform float uDark; uniform vec3 uNight, uWarm, uCool;
void main() {
  float edge = max(length(fwidth(vFt)) * 0.5, 1e-4), lit = 0.0, warm = 0.0, cool = 0.0;
  for (int i = 0; i < ${MAX_LIGHTS}; i++) {
    if (i >= uCount) break;
    float d = distance(vFt, uLights[i].xy), r = uLights[i].z;
    float inside = 1.0 - smoothstep(r - edge, r + edge, d);            // one pixel wide, centred on the exact radius
    float glow = inside * mix(${GLOW.centre.toFixed(2)}, ${GLOW.rim.toFixed(2)}, clamp(d / r, 0.0, 1.0));
    lit = max(lit, inside);
    if (uLights[i].w > 0.5) cool = max(cool, glow); else warm = max(warm, glow);
  }
  float night = uDark * (1.0 - lit), a = night + warm + cool;
  gl_FragColor = vec4((uNight * night + uWarm * warm + uCool * cool) / max(a, 1e-4), min(a, 1.0));
}`;

/** What the shader is given: circles where each light's exact radius meets the floor. Pure, so tests can check it. */
export function floorLights(lighting, floorZ) {
  if (lighting?.status !== "AVAILABLE" || lighting.ambient === "DAYLIGHT") return { shown: false, lights: [] };
  const lights = [];
  for (const s of lighting.sources) {
    const radius = floorRadius(s.point.z, s.radiusFt, floorZ);
    if (radius > 0) lights.push([s.point.x, s.point.y, radius, s.emission === "MAGICAL" ? 1 : 0]);
  }
  return { shown: true, lights: lights.slice(0, MAX_LIGHTS) };
}

export function floorLight(three) {
  const rgb = (css) => { const n = hex(css); return new three.Vector3((n >> 16) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255); };
  const uniforms = {
    uLights: { value: Array.from({ length: MAX_LIGHTS }, () => new three.Vector4()) }, uCount: { value: 0 },
    uDark: { value: DARKNESS.opacity }, uNight: { value: rgb(DARKNESS.fill) },
    uWarm: { value: rgb(LIGHT_PALETTE.PHYSICAL.glow) }, uCool: { value: rgb(LIGHT_PALETTE.MAGICAL.glow) } };
  const material = new three.ShaderMaterial({ uniforms, vertexShader: LIGHT_VERTEX, fragmentShader: LIGHT_FRAGMENT,
    transparent: true, depthTest: false, depthWrite: false, toneMapped: false });
  const mesh = new three.Mesh(new three.PlaneGeometry(1, 1), material);
  mesh.rotation.x = -Math.PI / 2;
  mesh.renderOrder = 3.5;                                      // over floor, grid and frame; under shadows, rings and counters
  mesh.visible = false;
  return {
    object: mesh,
    set(lighting, floorZ) {
      const { shown, lights } = floorLights(lighting, floorZ);
      mesh.visible = shown;
      uniforms.uCount.value = lights.length;
      lights.forEach((l, i) => uniforms.uLights.value[i].set(...l));
    },
    cover({ x0, x1, y0, y1 }, floorZ) {
      mesh.scale.set(x1 - x0, y1 - y0, 1);
      mesh.position.set((x0 + x1) / 2, floorZ, -(y0 + y1) / 2);
    },
    dispose() { mesh.geometry.dispose(); material.dispose(); },
  };
}

// ── Counters ─────────────────────────────────────────────────────────────────
function fallbackCanvas(doc, name, role) {
  const size = 256;
  const canvas = doc.createElement("canvas");
  canvas.width = canvas.height = size;
  const g = canvas.getContext("2d");
  const grad = g.createRadialGradient(100, 90, 20, 128, 128, 126);
  grad.addColorStop(0, `rgb(${PALETTE.stone.map((v) => v + 40).join(",")})`);
  grad.addColorStop(1, `rgb(${PALETTE.stone.join(",")})`);
  g.fillStyle = grad;
  g.beginPath(); g.arc(128, 128, 120, 0, Math.PI * 2); g.fill();
  g.lineWidth = 12; g.strokeStyle = ROLE_COLORS[role] ?? "#444";
  g.beginPath(); g.arc(128, 128, 114, 0, Math.PI * 2); g.stroke();
  const letter = (name.match(/[\p{L}\p{N}]/u) ?? ["?"])[0].toUpperCase();
  g.fillStyle = "#f1e9d6";
  g.font = "bold 132px Georgia, 'Times New Roman', serif";
  g.textAlign = "center"; g.textBaseline = "middle";
  g.fillText(letter, 128, 138);
  return canvas;
}

export function defaultCounters(env) {
  const { three, documentRef, assetUrl, invalidate } = env;
  const unitRing = (inner, outer) => new three.RingGeometry(inner, outer, 56);
  const ringGeo = unitRing(0.43, 0.5);
  const selectGeo = unitRing(0.52, 0.62);
  const hoverGeo = unitRing(0.51, 0.56);
  const shadowGeo = new three.CircleGeometry(0.5, 40);
  const flat = (geo, color, opacity = 1) => {
    const m = new three.Mesh(geo, new three.MeshBasicMaterial({
      color, transparent: true, opacity, depthTest: false, depthWrite: false, side: three.DoubleSide }));
    m.rotation.x = -Math.PI / 2;
    return m;
  };
  const textures = new Map();
  const loader = new three.TextureLoader();
  const stoneTexture = (key, make) => {
    if (!textures.has(key)) {
      const t = make();
      t.colorSpace = three.SRGBColorSpace;
      textures.set(key, t);
    }
    return textures.get(key);
  };

  return {
    create(combatant) {
      const color = hex(ROLE_COLORS[combatant.role] ?? "#444444");
      const group = new three.Group();
      const shadow = flat(shadowGeo, PALETTE.shadow, 0.22);
      const ring = flat(ringGeo, color);
      const select = flat(selectGeo, PALETTE.select);
      const hover = flat(hoverGeo, PALETTE.hover);
      const fallbackKey = `fallback:${combatant.role}:${combatant.name}`;
      const material = new three.SpriteMaterial({ transparent: true, depthTest: false, depthWrite: false, toneMapped: false });
      const useFallback = () => {
        material.map = stoneTexture(fallbackKey, () => new three.CanvasTexture(fallbackCanvas(documentRef, combatant.name, combatant.role)));
        material.needsUpdate = true; invalidate();
      };
      if (combatant.counter) {
        const key = `art:${combatant.counter}`;
        if (textures.has(key)) material.map = textures.get(key);
        else {
          loader.load(assetUrl(combatant.counter), (tex) => {
            tex.colorSpace = three.SRGBColorSpace;
            textures.set(key, tex);
            material.map = tex; material.needsUpdate = true; invalidate();
          }, undefined, useFallback);
        }
      } else useFallback();
      const sprite = new three.Sprite(material);
      group.add(shadow, ring, hover, select, sprite);
      return {
        object: group,
        update({ x, y, z, floorZ, diameterFt: d, order, down, selected, hovered }) {
          group.position.set(x, z, -y);                          // base centre = authoritative point
          for (const m of [ring, select, hover, shadow]) m.scale.set(d, d, d);
          ring.position.y = 0.02; hover.position.y = 0.03; select.position.y = 0.04;
          shadow.position.y = floorZ - z + 0.015;                // floor contact, visible when raised
          shadow.visible = z - floorZ > 0.01;
          select.visible = selected; hover.visible = hovered && !selected;
          sprite.scale.set(d, d, 1);
          sprite.position.set(0, d / 2, 0);                      // stands on its base
          material.color.setHex(down ? 0x7d7d7d : 0xffffff);
          material.opacity = down ? 0.5 : 1;
          shadow.renderOrder = 4; ring.renderOrder = 5; hover.renderOrder = 6; select.renderOrder = 7;
          sprite.renderOrder = 1000 + order;                     // nearer counters draw last
        },
        dispose() { material.dispose(); },
      };
    },
    dispose() {
      for (const t of textures.values()) t.dispose();
      for (const g of [ringGeo, selectGeo, hoverGeo, shadowGeo]) g.dispose();
    },
  };
}

// ── Renderer ─────────────────────────────────────────────────────────────────
export async function createRenderer({
  canvas, loadThree, assetUrl, documentRef = globalThis.document, onInvalidate = () => {}, onContext = () => {},
  surface: surfaceFactory = defaultSurface, counters: counterFactory = defaultCounters,
}) {
  const three = await loadThree();
  const renderer = new three.WebGLRenderer({ canvas, antialias: true, alpha: false, powerPreference: "low-power" });
  renderer.setClearColor(PALETTE.backdrop, 1);
  renderer.outputColorSpace = three.SRGBColorSpace;
  const scene = new three.Scene();
  const camera = new three.OrthographicCamera(-1, 1, 1, -1, 1, 1000);
  const env = { three, documentRef, assetUrl, invalidate: onInvalidate };
  const surface = surfaceFactory(env);
  const counters = counterFactory(env);
  const light = floorLight(three);
  scene.add(light.object);
  // A phone that cannot compile the light must not show dark ground as bright: hand the job back to the SVG layer.
  let lightsFloor = true;
  renderer.debug.onShaderError = (gl, program, vertex, fragment) => {
    lightsFloor = false; light.object.visible = false;
    console.warn("GeoGraph shader unavailable", gl.getShaderInfoLog(fragment) || gl.getShaderInfoLog(vertex) || "");
    onInvalidate();
  };
  const entries = new Map();                                   // actor id -> { counter, combatant }
  let surfaceObject = null, surfaceKey = "", lastSizeKey = "", content = { combatants: [], bounds: null };

  canvas.addEventListener("webglcontextlost", (event) => { event.preventDefault(); onContext("lost"); });
  canvas.addEventListener("webglcontextrestored", () => { onContext("restored"); onInvalidate(); });

  function setContent(next) {
    content = next;
    light.set(lightsFloor ? next.illumination : null, next.bounds?.floorZ ?? 0);
    const present = new Set(next.combatants.map((c) => c.id));
    for (const [id, entry] of entries) {
      if (!present.has(id)) { scene.remove(entry.counter.object); entry.counter.dispose(); entries.delete(id); }
    }
    for (const c of next.combatants) {
      const old = entries.get(c.id);
      // A changed role, name or art key means a different token: rebuild it.
      if (old && (old.sig !== `${c.role}|${c.name}|${c.counter}`)) {
        scene.remove(old.counter.object); old.counter.dispose(); entries.delete(c.id);
      }
      if (!entries.has(c.id)) {
        const counter = counters.create(c, env);
        entries.set(c.id, { counter, sig: `${c.role}|${c.name}|${c.counter}` });
        scene.add(counter.object);
      }
    }
  }

  function render(cam, viewport, ui) {
    if (!content.bounds) { renderer.clear(); return; }
    const dpr = Math.min(globalThis.devicePixelRatio || 1, 2);
    const sizeKey = `${dpr}|${viewport.width}|${viewport.height}`;
    if (sizeKey !== lastSizeKey) {                               // resizing reallocates the drawing buffer: only when it changed
      renderer.setPixelRatio(dpr);
      renderer.setSize(viewport.width, viewport.height, false);
      lastSizeKey = sizeKey;
    }
    const step = gridStep(cam, viewport);
    const key = [step, content.bounds.min.x, content.bounds.min.y, content.bounds.max.x, content.bounds.max.y, content.bounds.floorZ].join("|");
    if (key !== surfaceKey) {
      if (surfaceObject) { scene.remove(surfaceObject); surfaceObject.traverse((o) => { o.geometry?.dispose(); o.material?.dispose(); }); }
      surfaceObject = surface.build(content.bounds, step);
      scene.add(surfaceObject);
      surfaceKey = key;
      const { min, max, floorZ } = content.bounds;
      light.cover({ x0: min.x - 500, x1: max.x + 500, y0: min.y - 500, y1: max.y + 500 }, floorZ);
    }
    const view = threeView(cam, viewport, content.bounds.radius * 2 + 200);
    Object.assign(camera, { left: view.left, right: view.right, top: view.top, bottom: view.bottom, near: view.near, far: view.far });
    camera.position.set(view.position.x, view.position.y, view.position.z);
    camera.up.set(view.up.x, view.up.y, view.up.z);
    camera.lookAt(view.target.x, view.target.y, view.target.z);
    camera.updateProjectionMatrix();
    camera.updateMatrixWorld(true);
    const diameterFt = counterDiameterFt(cam, viewport);
    for (const c of content.combatants) {
      const entry = entries.get(c.id);
      if (!entry || !c.position) { if (entry) entry.counter.object.visible = false; continue; }
      entry.counter.object.visible = true;
      entry.counter.update({
        x: c.position.x, y: c.position.y, z: c.position.z, floorZ: content.bounds.floorZ,
        diameterFt, order: ui.order.get(c.id) ?? 0, down: c.down,
        selected: ui.selectedId === c.id, hovered: ui.hoverId === c.id,
      });
    }
    renderer.render(scene, camera);
  }

  function dispose() {
    for (const entry of entries.values()) entry.counter.dispose();
    entries.clear();
    counters.dispose?.(); surface.dispose?.(); light.dispose();
    renderer.dispose();
  }

  return { setContent, render, dispose, get lightsFloor() { return lightsFloor; }, info: () => ({ revision: three.REVISION, context: renderer.getContext().getParameter(renderer.getContext().VERSION) }) };
}

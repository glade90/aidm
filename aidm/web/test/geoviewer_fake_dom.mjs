/* AIDM-DES-018.2.2 — Minimal fake DOM, scheduler and renderer for GeoViewer Node tests.
 *
 * Purpose: Let the real viewer module run offline in Node: build its elements, receive pointer / wheel /
 *          keyboard events, and draw frames on demand. No browser, no Three.js, no network.
 * Usage:   const rig = makeRig(); const viewer = mountGeoViewer(rig.doc, rig.options);
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial helper.
 *
 * Only what the viewer uses is implemented. Real-browser behaviour (layout, WebGL, CSS) is covered by the
 * Playwright test aidm/web/test/test_geoviewer_browser.py.
 */

const camel = (name) => name.replace(/-([a-z])/g, (_, c) => c.toUpperCase());

function simpleMatch(node, selector) {
  // tag, .class, [attr] and combinations such as button.geo-btn (no combinators)
  const parts = selector.trim().match(/^([a-z0-9]*)((?:\.[\w-]+|\[[\w-]+\])*)$/i);
  if (!parts) return false;
  const [, tag, rest] = parts;
  if (tag && node.localName !== tag.toLowerCase()) return false;
  for (const piece of rest.match(/\.[\w-]+|\[[\w-]+\]/g) ?? []) {
    if (piece.startsWith(".")) {
      if (!node.classList.contains(piece.slice(1))) return false;
    } else {
      const attr = piece.slice(1, -1);
      const hasData = attr.startsWith("data-") && Object.hasOwn(node.dataset, camel(attr.slice(5)));
      if (!hasData && !node.attributes.has(attr)) return false;
    }
  }
  return true;
}

export class FakeNode {
  constructor(tag, ownerDocument, namespace = null) {
    this.localName = String(tag).toLowerCase();
    this.tagName = String(tag).toUpperCase();
    this.namespaceURI = namespace;
    this.ownerDocument = ownerDocument;
    this.children = [];
    this.parent = null;
    this.attributes = new Map();
    this.dataset = {};
    this.style = {};
    this.listeners = new Map();
    this.hidden = false;
    this.open = false;
    this.title = "";
    this.id = "";
    this._classes = new Set();
    this._text = "";
    this.classList = {
      add: (...names) => names.forEach((n) => this._classes.add(n)),
      remove: (...names) => names.forEach((n) => this._classes.delete(n)),
      contains: (name) => this._classes.has(name),
      toggle: (name, force) => {
        const want = force === undefined ? !this._classes.has(name) : Boolean(force);
        if (want) this._classes.add(name); else this._classes.delete(name);
        return want;
      },
    };
  }

  get className() { return [...this._classes].join(" "); }
  set className(value) { this._classes = new Set(String(value).split(/\s+/).filter(Boolean)); }

  get textContent() { return this.children.length ? this.children.map((c) => c.textContent).join("") + this._text : this._text; }
  set textContent(value) { this.children.forEach((c) => { c.parent = null; }); this.children = []; this._text = String(value); }

  get firstChild() { return this.children[0] ?? null; }
  get lastChild() { return this.children.at(-1) ?? null; }
  get clientWidth() { return this._size()?.width ?? 0; }
  get clientHeight() { return this._size()?.height ?? 0; }
  get offsetWidth() { return 0; }
  get offsetHeight() { return 0; }
  _size() { return this._classes.has("geo-view") ? this.ownerDocument.viewSize : null; }

  getBoundingClientRect() {
    const size = this._size() ?? { width: 0, height: 0 };
    return { left: 0, top: 0, x: 0, y: 0, width: size.width, height: size.height, right: size.width, bottom: size.height };
  }

  setAttribute(name, value) {
    const text = String(value);
    this.attributes.set(name, text);
    if (name === "class") this.className = text;
    else if (name === "id") this.id = text;
    else if (name.startsWith("data-")) this.dataset[camel(name.slice(5))] = text;
  }
  getAttribute(name) { return this.attributes.has(name) ? this.attributes.get(name) : null; }
  removeAttribute(name) { this.attributes.delete(name); }

  _detach() { if (this.parent) { this.parent.children = this.parent.children.filter((c) => c !== this); this.parent = null; } }
  append(...nodes) {
    for (const node of nodes) { node._detach(); node.parent = this; this.children.push(node); }
  }
  appendChild(node) { this.append(node); return node; }
  replaceChildren(...nodes) {
    this.children.forEach((c) => { c.parent = null; });
    this.children = [];
    this._text = "";
    this.append(...nodes);
  }
  remove() { this._detach(); }

  matches(selector) { return selector.split(",").some((part) => simpleMatch(this, part)); }
  closest(selector) {
    for (let node = this; node; node = node.parent) if (node.matches(selector)) return node;
    return null;
  }
  querySelectorAll(selector) {
    // comma lists and descendant chains ("a b") are supported; other combinators are not needed
    const chains = selector.split(",").map((part) => part.trim().split(/\s+/));
    const chainMatches = (node, chain) => {
      if (!simpleMatch(node, chain.at(-1))) return false;
      let index = chain.length - 2;
      for (let ancestor = node.parent; ancestor && index >= 0; ancestor = ancestor.parent) {
        if (simpleMatch(ancestor, chain[index])) index -= 1;
      }
      return index < 0;
    };
    const found = [];
    const walk = (node) => {
      for (const child of node.children) {
        if (chains.some((chain) => chainMatches(child, chain))) found.push(child);
        walk(child);
      }
    };
    walk(this);
    return found;
  }
  querySelector(selector) { return this.querySelectorAll(selector)[0] ?? null; }

  addEventListener(type, handler) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(handler);
  }
  /** Deliver an event like the browser would. Returns the event so tests can read defaultPrevented. */
  dispatch(type, init = {}) {
    const event = { type, target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, ...init };
    for (const handler of this.listeners.get(type) ?? []) handler(event);
    return event;
  }
  focus() { this.ownerDocument.activeElement = this; }
  setPointerCapture(id) { this.ownerDocument.captured.add(id); }
  releasePointerCapture(id) { this.ownerDocument.captured.delete(id); }
}

export class FakeDocument {
  constructor({ width = 800, height = 500 } = {}) {
    this.viewSize = { width, height };
    this.activeElement = null;
    this.captured = new Set();
    this.byId = new Map();
  }
  createElement(tag) { return new FakeNode(tag, this); }
  createElementNS(ns, tag) { return new FakeNode(tag, this, ns); }
  getElementById(id) { return this.byId.get(id) ?? null; }
  register(id, tag = "div") {
    const node = this.createElement(tag);
    node.id = id;
    this.byId.set(id, node);
    return node;
  }
}

/** Deterministic frame scheduler: nothing draws until the test flushes. */
export function makeScheduler() {
  const queue = [];
  let next = 1;
  return {
    schedule: (callback) => { const id = next++; queue.push([id, callback]); return id; },
    cancel: (id) => { const at = queue.findIndex(([queued]) => queued === id); if (at >= 0) queue.splice(at, 1); },
    flush() { let guard = 0; while (queue.length && guard++ < 100) queue.shift()[1](); },
    pending: () => queue.length,
  };
}

/** A renderer that records what the viewer hands to it. */
export function makeRenderer() {
  const calls = { content: [], render: [], disposed: 0 };
  return {
    calls,
    setContent: (content) => calls.content.push(content),
    render: (camera, viewport, ui) => calls.render.push({ camera, viewport, ui }),
    dispose: () => { calls.disposed += 1; },
  };
}

/** Everything a viewer test needs: page skeleton, scheduler, fake renderer loader. */
export function makeRig({ width = 800, height = 500, rendererFails = false, hasStatus = true, hasCollapse = true, renderer: extra = {} } = {}) {
  const doc = new FakeDocument({ width, height });
  const root = doc.register("geoviewer", "section");
  const body = doc.register("geo-body");
  const status = hasStatus ? doc.register("geo-status", "p") : null;
  const collapse = hasCollapse ? doc.register("geo-collapse", "button") : null;
  root.append(...[status, collapse, body].filter(Boolean));           // same nesting as index.html
  const scheduler = makeScheduler();
  const renderer = { ...makeRenderer(), ...extra };
  const loads = [];
  const options = {
    assetBase: "http://example.test/assets/counters/",
    schedule: scheduler.schedule,
    cancel: scheduler.cancel,
    loadRenderer: async (rendererOptions) => {
      loads.push(rendererOptions);
      if (rendererFails) throw new Error("WebGL unavailable");
      return renderer;
    },
  };
  const rig = {
    doc, root, body, status, collapse, scheduler, renderer, loads, options,
    /** Let the async renderer load settle, then draw the pending frame. */
    async settle() { await new Promise((resolve) => setImmediate(resolve)); scheduler.flush(); },
    find: (selector) => root.querySelector(selector),
    findAll: (selector) => root.querySelectorAll(selector),
    pick: (id) => root.querySelectorAll(".geo-pick").find((n) => n.dataset.actorId === id) ?? null,
    labels: () => root.querySelectorAll(".geo-label"),
    lines: () => root.querySelectorAll(".geo-line"),
    button: (label) => root.querySelectorAll("button").find((b) => b.getAttribute("aria-label") === label) ?? null,
    view: () => root.querySelector(".geo-view"),
    tooltip: () => root.querySelector(".geo-tooltip"),
    card: () => root.querySelector(".geo-card"),
    notice: () => root.querySelector(".geo-notice"),
    /** A mouse click on a counter (or on empty space when id is null). */
    click(id, init = {}) {
      const view = rig.view();
      const target = id ? rig.pick(id) : view;
      const base = { target, pointerId: 1, pointerType: "mouse", button: 0, clientX: 100, clientY: 100, ...init };
      view.dispatch("pointerdown", base);
      view.dispatch("pointerup", base);
      scheduler.flush();
    },
    hover(id, init = {}) {
      rig.view().dispatch("pointermove", { target: id ? rig.pick(id) : rig.view(), pointerId: 9, pointerType: "mouse", clientX: 120, clientY: 90, ...init });
      scheduler.flush();
    },
    key(key, init = {}) { return rig.view().dispatch("keydown", { key, ...init }); },
    press(label) { rig.button(label).dispatch("click", {}); scheduler.flush(); },
  };
  return rig;
}

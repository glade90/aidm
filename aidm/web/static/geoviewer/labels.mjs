/* AIDM-DES-018.2.2 — GeoViewer name-label placement. Pure: no DOM, no Three.js.
 *
 * Purpose: Choose where each combatant's name sits on screen so names stay
 *          readable when counters are close together. Names never overlap each
 *          other; a name may sit below, beside or above its counter, preferring
 *          the spot that covers the fewest other counters. Selected and hovered
 *          names are always shown. Presentation only.
 * Usage:   const placed = placeLabels(items, { radiusPx, viewport });
 *          items: [{ id, base:{x,y}, centre:{x,y}, w, h, forced }] in priority order.
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial placement.
 */

const GAP = 3;
const SIDE_GAP = 4;

export const overlapArea = (a, b) => {
  const w = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x);
  const h = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y);
  return w > 0 && h > 0 ? w * h : 0;
};

function candidatesFor(item, radiusPx) {
  const { base, centre, w, h } = item;
  const belowY = Math.max(base.y, centre.y + radiusPx) + GAP;
  const aboveY = centre.y - radiusPx - h - GAP;
  const sideY = centre.y - h / 2;
  return [
    { anchor: "middle", ax: base.x, ay: belowY, rect: { x: base.x - w / 2, y: belowY, w, h } },
    { anchor: "start", ax: centre.x + radiusPx + SIDE_GAP, ay: sideY, rect: { x: centre.x + radiusPx + SIDE_GAP, y: sideY, w, h } },
    { anchor: "end", ax: centre.x - radiusPx - SIDE_GAP, ay: sideY, rect: { x: centre.x - radiusPx - SIDE_GAP - w, y: sideY, w, h } },
    { anchor: "middle", ax: centre.x, ay: aboveY, rect: { x: centre.x - w / 2, y: aboveY, w, h } },
    { anchor: "middle", ax: base.x, ay: belowY + h + 2, rect: { x: base.x - w / 2, y: belowY + h + 2, w, h } },
    { anchor: "middle", ax: centre.x, ay: aboveY - h - 2, rect: { x: centre.x - w / 2, y: aboveY - h - 2, w, h } },
  ];
}

/**
 * Place labels greedily in the order given (most important first).
 * Returns Map(id -> { anchor, ax, ay, rect, hidden }).
 */
export function placeLabels(items, { radiusPx, viewport }) {
  const view = { x: 0, y: 0, w: viewport.width, h: viewport.height };
  const counters = items.map((item) => ({
    id: item.id, rect: { x: item.centre.x - radiusPx, y: item.centre.y - radiusPx, w: radiusPx * 2, h: radiusPx * 2 },
  }));
  const placed = [];
  const out = new Map();
  for (const item of items) {
    const options = candidatesFor(item, radiusPx);
    let best = null;
    for (const [index, option] of options.entries()) {
      if (placed.some((p) => overlapArea(p, option.rect) > 0)) continue;
      const covered = counters.reduce((sum, c) => (c.id === item.id ? sum : sum + overlapArea(option.rect, c.rect)), 0);
      const outside = option.rect.w * option.rect.h - overlapArea(option.rect, view);
      const score = covered + outside * 2 + index * 0.01;
      if (best === null || score < best.score) best = { ...option, score };
    }
    if (best === null && item.forced) best = { ...options[0], score: Infinity };   // selected / hovered always show
    if (best === null) {
      out.set(item.id, { anchor: "middle", ax: options[0].ax, ay: options[0].ay, rect: options[0].rect, hidden: true });
      continue;
    }
    placed.push(best.rect);
    out.set(item.id, { anchor: best.anchor, ax: best.ax, ay: best.ay, rect: best.rect, hidden: false });
  }
  return out;
}

const TAG_POSITIONS = Object.freeze([0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74, 0.18, 0.82, 0.1, 0.9]);
const ALWAYS_SHOWN = 8;
const OFF_LINE_COST = 20;
// Sitting on a long line is natural; on a short line it would hide the line, so sit beside it.
const placementCost = (onLine, shortLine) => (shortLine ? (onLine ? OFF_LINE_COST * 20 : 0) : (onLine ? 0 : OFF_LINE_COST));

/**
 * Place distance tags along their relationship lines. A tag avoids other tags,
 * name labels and (more gently) counters, sliding along its own line and, when
 * the line is crowded or short, sitting just beside it. So lines that overlap
 * (for example, collinear targets) still each show their own distance. The
 * nearest ALWAYS_SHOWN tags are never dropped; beyond that a tag with no free
 * spot is hidden (its distance stays in the selection card's text list).
 * items: [{ id, a:{x,y}, b:{x,y}, w, h }] in priority order (nearest first).
 * labels / counters: rects of the visible name labels and the counters.
 * Returns Map(id -> { x, y, hidden }) where x,y is the tag centre.
 */
export function placeTags(items, labels, counters = []) {
  const placed = [];
  const out = new Map();
  const sum = (list, rect) => list.reduce((total, other) => total + overlapArea(other, rect), 0);
  for (const [index, item] of items.entries()) {
    const dx = item.b.x - item.a.x, dy = item.b.y - item.a.y;
    const len = Math.hypot(dx, dy) || 1;
    const nx = -dy / len, ny = dx / len;                         // unit normal to the line
    const side = item.h / 2 + 9;
    // A short line would be hidden by a tag sitting on it, so prefer beside it.
    const shortLine = len < item.w * 1.5;
    let best = null;
    for (const [rank, t] of TAG_POSITIONS.entries()) {
      for (const offset of [0, side, -side]) {
        const x = item.a.x + dx * t + nx * offset;
        const y = item.a.y + dy * t + ny * offset;
        const rect = { x: x - item.w / 2, y: y - item.h / 2, w: item.w, h: item.h };
        const hitsTags = sum(placed, rect);
        const score = hitsTags * 5 + sum(labels, rect) * 3 + sum(counters, rect) * 1.2
          + rank * 0.5 + placementCost(offset === 0, shortLine);
        if (best === null || score < best.score) best = { x, y, rect, score, hitsTags };
      }
    }
    const hidden = best.hitsTags > 0 && index >= ALWAYS_SHOWN;
    if (!hidden) placed.push(best.rect);
    out.set(item.id, { x: best.x, y: best.y, hidden });
  }
  return out;
}

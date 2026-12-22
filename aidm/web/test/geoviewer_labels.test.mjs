/* AIDM-DES-018.2.2 — GeoViewer label and distance-tag placement tests (pure geometry, offline).
 *
 * Purpose: Prove names stay readable (no label overlaps another, selected/hovered always shown), and that every
 *          relationship line keeps its own distance tag even when lines overlap.
 * Usage:   node --test aidm/web/test/geoviewer_labels.test.mjs
 * Change Log: 2026-12-21 COSTA — AIDM-DES-018.2.2 initial tests.
 */
import assert from "node:assert/strict";
import test from "node:test";

import { overlapArea, placeLabels, placeTags } from "../static/geoviewer/labels.mjs";

const VIEW = { width: 600, height: 400 };
const RADIUS = 18;
const item = (id, x, y, extra = {}) => ({
  id, base: { x, y: y + RADIUS }, centre: { x, y }, w: 70, h: 20, forced: false, ...extra,
});
const visibleRects = (placed) => [...placed.values()].filter((p) => !p.hidden).map((p) => p.rect);
const anyOverlap = (rects) => rects.some((a, i) => rects.slice(i + 1).some((b) => overlapArea(a, b) > 0));

test("overlapArea is the intersection area, and zero when rectangles only touch", () => {
  assert.equal(overlapArea({ x: 0, y: 0, w: 10, h: 10 }, { x: 5, y: 5, w: 10, h: 10 }), 25);
  assert.equal(overlapArea({ x: 0, y: 0, w: 10, h: 10 }, { x: 10, y: 0, w: 10, h: 10 }), 0);
  assert.equal(overlapArea({ x: 0, y: 0, w: 10, h: 10 }, { x: 50, y: 50, w: 5, h: 5 }), 0);
});

test("a lone name sits just below its counter, fully inside the view", () => {
  const placed = placeLabels([item("a", 300, 200)], { radiusPx: RADIUS, viewport: VIEW });
  const spot = placed.get("a");
  assert.equal(spot.hidden, false);
  assert.equal(spot.anchor, "middle");
  assert.ok(spot.rect.y >= 200 + RADIUS, "below the counter");
  assert.ok(spot.rect.x >= 0 && spot.rect.x + spot.rect.w <= VIEW.width);
});

test("names never overlap each other, whatever the crowding", () => {
  const items = [];
  for (let i = 0; i < 14; i += 1) items.push(item(`c${i}`, 150 + (i % 5) * 22, 140 + Math.floor(i / 5) * 20));
  const placed = placeLabels(items, { radiusPx: RADIUS, viewport: VIEW });
  assert.equal(placed.size, items.length, "every combatant gets an entry");
  assert.equal(anyOverlap(visibleRects(placed)), false);
});

test("a name moves aside rather than covering a neighbouring counter", () => {
  const a = item("a", 300, 150);
  const b = item("b", 300, 150 + RADIUS * 2 + 4);          // directly under A: the default spot would cover B
  const placed = placeLabels([a, b], { radiusPx: RADIUS, viewport: VIEW });
  const spotA = placed.get("a");
  const counterB = { x: 300 - RADIUS, y: b.centre.y - RADIUS, w: RADIUS * 2, h: RADIUS * 2 };
  assert.equal(overlapArea(spotA.rect, counterB), 0, "A's name keeps off B's counter");
  const directlyBelow = spotA.anchor === "middle" && spotA.rect.y > a.centre.y;
  assert.equal(directlyBelow, false, "so it is not in the default spot directly below A");
});

test("a name near the bottom edge moves above its counter so it stays inside the view", () => {
  const nearBottom = item("a", 300, VIEW.height - 8);
  const rect = placeLabels([nearBottom], { radiusPx: RADIUS, viewport: VIEW }).get("a").rect;
  assert.ok(rect.y >= 0 && rect.y + rect.h <= VIEW.height, `inside the view: ${JSON.stringify(rect)}`);
  assert.ok(rect.y + rect.h <= nearBottom.centre.y - RADIUS, "above the counter, because below would fall off the edge");
});

test("a name near the right edge shifts to the counter's left side rather than leaving the view", () => {
  const edge = item("a", VIEW.width - 20, 200);
  const rect = placeLabels([edge], { radiusPx: RADIUS, viewport: VIEW }).get("a").rect;
  assert.ok(rect.x >= 0 && rect.x + rect.w <= VIEW.width, `inside the view: ${JSON.stringify(rect)}`);
});

test("selected and hovered names are always shown, even with no free space", () => {
  const items = [];
  for (let i = 0; i < 40; i += 1) items.push(item(`c${i}`, 300, 200));           // 40 counters stacked on one spot
  items[39] = { ...items[39], forced: true };                                    // last in line: every free spot is taken
  const placed = placeLabels(items, { radiusPx: RADIUS, viewport: VIEW });
  assert.equal(placed.get("c39").hidden, false, "the forced name is always visible");
  assert.ok([...placed.values()].some((p) => p.hidden), "unforced names that cannot fit are hidden");
  assert.equal(placed.size, 40);
});

test("placement is deterministic and does not mutate its input", () => {
  const items = [item("a", 100, 100), item("b", 130, 110), item("c", 160, 100)];
  const snapshot = JSON.stringify(items);
  const one = placeLabels(items, { radiusPx: RADIUS, viewport: VIEW });
  const two = placeLabels(items, { radiusPx: RADIUS, viewport: VIEW });
  assert.deepEqual([...one], [...two]);
  assert.equal(JSON.stringify(items), snapshot);
});

// ── Distance tags ────────────────────────────────────────────────────────────

const line = (id, ax, ay, bx, by, w = 44) => ({ id, a: { x: ax, y: ay }, b: { x: bx, y: by }, w, h: 16 });
const tagRect = (spot, w = 44, h = 16) => ({ x: spot.x - w / 2, y: spot.y - h / 2, w, h });

test("a tag on a long clear line sits at its midpoint", () => {
  const spot = placeTags([line("t", 100, 100, 400, 100)], [], []).get("t");
  assert.equal(spot.hidden, false);
  assert.ok(Math.abs(spot.x - 250) < 0.001 && Math.abs(spot.y - 100) < 0.001, `${spot.x},${spot.y}`);
});

test("a tag on a short line sits beside it, so the line stays visible", () => {
  const spot = placeTags([line("t", 100, 100, 130, 100)], [], []).get("t");
  assert.ok(Math.abs(spot.y - 100) >= 8, "off the line, not on top of it");
});

test("a tag slides along its line to avoid a name label", () => {
  const label = { x: 225, y: 90, w: 50, h: 20 };                 // covers the midpoint
  const spot = placeTags([line("t", 100, 100, 400, 100)], [label], []).get("t");
  assert.equal(overlapArea(tagRect(spot), label), 0);
});

test("overlapping lines each keep their own tag, none on top of another", () => {
  const items = [line("near", 100, 100, 300, 100), line("far", 100, 100, 500, 100), line("farther", 100, 100, 450, 100)];
  const placed = placeTags(items, [], []);
  const rects = items.map((i) => tagRect(placed.get(i.id)));
  assert.ok(items.every((i) => placed.get(i.id).hidden === false));
  assert.equal(anyOverlap(rects), false);
});

test("the nearest eight tags are never dropped; later ones are hidden only when no free spot exists", () => {
  const crowded = Array.from({ length: 12 }, (_, i) => line(`t${i}`, 0, 0, 10, 0, 200));
  const placed = placeTags(crowded, [], []);
  const hidden = crowded.map((i) => placed.get(i.id).hidden);
  assert.deepEqual(hidden.slice(0, 8), Array(8).fill(false));
  assert.ok(hidden.slice(8).some(Boolean), "with no room left, later tags are hidden (their distance remains in the card)");
  assert.equal(placed.size, 12);
});

test("tags avoid counters when there is a free alternative", () => {
  const counter = { x: 235, y: 85, w: 30, h: 30 };               // sits on the midpoint
  const spot = placeTags([line("t", 100, 100, 400, 100)], [], [counter]).get("t");
  assert.equal(overlapArea(tagRect(spot), counter), 0);
});

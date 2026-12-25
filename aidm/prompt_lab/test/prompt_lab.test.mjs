// AIDM-DES-035.8.1 — the prompt lab page's own logic. Run by test_prompt_lab.py, or: node --test aidm/prompt_lab/test/prompt_lab.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { cents, perCase, pick, readTweaks, seconds } from "../static/prompt-lab.mjs";

const cases = Array.from({ length: 20 }, (_, i) => ({ id: `c${i}`, seconds: (i * 7) % 20, usable: i !== 3 }));
const blank = { effort: "", verbosity: "", model: "", max_output_tokens: "", temperature: "", remove_fields: "", instructions: "text", flags: [] };

test("a spread covers fastest to slowest without repeats", () => {
  const got = pick(cases, "spread").map((id) => cases.find((c) => c.id === id).seconds);
  assert.equal(new Set(got).size, 8); assert.equal(Math.min(...got), 0); assert.equal(Math.max(...got), 19);
  assert.deepEqual(pick(cases, "failed"), ["c3"]); assert.equal(pick(cases, "all").length, 20); assert.deepEqual(pick(cases, "none"), []);
  assert.deepEqual(pick(cases, "slow", 1).map((id) => cases.find((c) => c.id === id).seconds), [19]);
});

test("untouched controls are not sent; zero temperature is", () => {
  assert.deepEqual(readTweaks(blank, "text"), {});
  assert.deepEqual(readTweaks({ ...blank, temperature: "0", effort: "low", flags: ["distances"], remove_fields: " a.b \n\n", instructions: "new" }, "text"),
    { temperature: 0, effort: "low", distances: true, remove_fields: ["a.b"], instructions: "new" });
});

test("chart rows need both sides and ignore failed calls", () => {
  const c = (id, arm, s, error = null) => ({ case: id, comment: 1, arm, seconds: s, error });
  assert.deepEqual(perCase([c("a", "base", 4), c("a", "base", 6), c("a", "build", 2), c("b", "base", 9), c("c", "base", 1, "x"), c("c", "build", 1)]),
    [{ id: "a", comment: 1, base: 5, build: 2 }]);
});

test("numbers read as people write them", () => {
  assert.equal(seconds(-0.001, true), "0.00 s"); assert.equal(seconds(1.234, true), "+1.23 s"); assert.equal(cents(0.0123), "1.23¢"); assert.equal(cents(null), "–");
});

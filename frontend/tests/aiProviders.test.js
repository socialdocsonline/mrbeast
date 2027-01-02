import { test } from "node:test";
import assert from "node:assert/strict";
import { AI_PROVIDERS, getAiProvider } from "../src/aiProviders.js";

test("provider choices match the requested order and exact IDs", () => {
  assert.deepEqual(AI_PROVIDERS.map(p => p.id), [
    "openai", "anthropic", "deepseek", "oathbreaker", "openuncensored", "sudoroute", "venice",
    "featherless", "abliteration", "uncensoredcom", "cleus", "nanogpt", "nomask",
    "chutes", "arliai", "gab", "openrouter", "naga", "horde",
  ]);
  assert.equal(new Set(AI_PROVIDERS.map(p => p.id)).size, 19);
});

test("the free provider needs no key", () => {
  const free = AI_PROVIDERS.filter(p => p.free);
  assert.deepEqual(free.map(p => p.id), ["horde"]);
});

test("every provider has an editable model default, credentials hint and HTTPS website", () => {
  for (const p of AI_PROVIDERS) {
    assert.equal(getAiProvider(p.id), p);
    assert.ok(p.model.length > 0 && p.model.length <= 80);
    assert.ok(p.keyHint.length > 0);
    assert.equal(new URL(p.website).protocol, "https:");
  }
  assert.equal(getAiProvider(undefined).id, "anthropic");
});

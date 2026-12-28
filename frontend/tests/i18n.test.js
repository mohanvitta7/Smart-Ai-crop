import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const load = (lang) => JSON.parse(readFileSync(new URL(`../src/i18n/locales/${lang}/translation.json`, import.meta.url), "utf8"));

function flatten(obj, prefix = "") {
  const out = {};
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === "object") Object.assign(out, flatten(v, key));
    else out[key] = v;
  }
  return out;
}

test("en, te, and hi translation files have complete key parity and non-empty values", () => {
  const en = flatten(load("en"));
  const te = flatten(load("te"));
  const hi = flatten(load("hi"));

  for (const key of Object.keys(en)) {
    assert.ok(typeof te[key] === "string" && te[key].trim().length > 0, `Missing/empty Telugu key: ${key}`);
    assert.ok(typeof hi[key] === "string" && hi[key].trim().length > 0, `Missing/empty Hindi key: ${key}`);
  }
  assert.match(te["rec.title"], /[\u0C00-\u0C7F]/);
  assert.match(hi["rec.title"], /[\u0900-\u097F]/);
});

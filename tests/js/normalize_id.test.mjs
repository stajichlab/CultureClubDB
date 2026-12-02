import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
const { normalize, fromSlug, toSlug } = createRequire(import.meta.url)("../../site/normalize_id.js");

for (const ln of readFileSync(new URL("../vectors/nrrl_ids.tsv", import.meta.url), "utf8").split("\n")) {
  if (ln === "" ) continue;
  const [raw, expected] = ln.split("\t");
  test(`vector ${JSON.stringify(raw)}`, () => {
    if (expected === "ERROR") assert.throws(() => normalize(raw));
    else assert.equal(normalize(raw), expected);
  });
}
test("empty-string vector is an error", () => assert.throws(() => normalize("")));
test("slug round trip", () => {
  assert.equal(toSlug("NRRL:Y-1234"), "NRRL-Y-1234");
  assert.equal(fromSlug("NRRL-Y-1234"), "NRRL:Y-1234");
  assert.equal(fromSlug("y1234"), "NRRL:Y-1234");
  assert.equal(fromSlug("nonsense"), null);
});

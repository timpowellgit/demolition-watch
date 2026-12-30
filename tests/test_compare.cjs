const assert = require("node:assert/strict");
const { pairFor, splitEvidence, calculate } = require("../demolition_watch/web/static/compare.js");

const [a, b, c] = ["111RH", "222RH", "333RH"].map(id => ({ id }));
const files = [a,b,c];
assert.deepEqual(pairFor(files), [a,b]);
assert.deepEqual(pairFor(files, "222rh"), [b,a]);
assert.deepEqual(pairFor(files, null, a.id), [b,a]);
assert.deepEqual(pairFor(files, c.id, b.id), [c,b]);
assert.deepEqual(pairFor(files, a.id, a.id), [a,null]);
assert.deepEqual(pairFor(files, "obsolete", b.id), [null,b]);
assert.deepEqual(pairFor(files, a.id, "obsolete"), [a,null]);
assert.deepEqual(pairFor([]), [null,null]);

const approved = { stage: "Council", terms: { assistance: "Eligible tenants" } };
const amended = { stage: "Amendment", terms: { timing: "Revised timing" } };
const staff = { stage: "Staff", terms: { assistance: "Earlier proposal" } };
const proposal = { stage: "Staff recommendation", value: "Moving costs" };
assert.deepEqual(splitEvidence({ terms: [approved,staff,amended],
  assistance: [proposal, {stage: "Project presentation"}, {stage: "City of Toronto Lobbyist Registry"}] }),
  { council: [approved,amended], staff: [staff,proposal] });
assert.deepEqual(splitEvidence({ terms: [approved] }), { council: [approved], staff: [] });

// All results in cents. Cheaper temporary rent cannot erase real moving costs.
assert.deepEqual(calculate("1750","2100","18","1500","2000"),
  { monthly: 35000, stay: 630000, gross: 780000, total: 580000 });
assert.deepEqual(calculate("1450.10","1450.11","36"),
  { monthly: 1, stay: 36, gross: 36, total: 36 });
assert.equal(calculate("1600","1500","4","350").total, 35000);
assert.equal(calculate("0","0","1","","100").total, 0);
for (const args of [["","3","1"], ["2","","1"], ["1","2","0"], ["1","2","1.5"],
  ["0","2","601"], ["1","2","1","-30"], ["1","2","1","","-1"],
  ["-1","2","5"], ["1","1e3","1"], ["1","1.555","1"], ["1","Infinity","1"],
  ["1","999999999999999","1"]]) assert.equal(calculate(...args), null);
console.log("Decision selection, source separation and moving cost checks passed.");

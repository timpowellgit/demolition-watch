const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const context = { window: {}, document: { getElementById: () => null } };
vm.runInNewContext(fs.readFileSync('demolition_watch/web/static/public-data.js', 'utf8'), context);
const { search, mapFeatures } = context.window.DW_PUBLIC;
const rows = [{ display_address: '1 TEST ST', level: 2, applications: [
  { number: '123OZ', level: 2, year: 2025, status: 'Closed' },
  { number: '456SA', level: 1, year: 2026, status: 'Under Review' }
] }];
assert.equal(search(rows, ' test ').length, 1);
assert.equal(search(rows, '123oz').length, 1);
assert.equal(search(rows, 'absent').length, 0);
const collection = { type: 'FeatureCollection', features: [{ properties: { applications: rows[0].applications } }] };
// Year and status must match the same application, not two different ones.
assert.equal(mapFeatures(collection, 1, 2025, 'Under Review').features.length, 0);
assert.equal(mapFeatures(collection, 2, 2026, '').features.length, 0);
assert.equal(mapFeatures(collection, 2, 2025, 'Closed').features.length, 1);
console.log('Static search and map filtering checks passed');

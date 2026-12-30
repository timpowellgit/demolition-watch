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

const decision = { rental_address: '221, 225 and 227 Sterling Road', addresses: ['221 STERLING RD', '225 STERLING RD', '227 STERLING RD'],
  rh_file_number: '21 151447 STE 09 RH', project_addresses: ['1 TEST AVE'], anchor: 'decision-1' };
assert.equal(search([], '225 Sterling Rd.', [decision])[0].url, '/data#decision-1');
assert.equal(search([], '21151447STE09RH', [decision]).length, 1);
assert.equal(search([], '1 Test Avenue', [decision])[0].projectOnly, true);
assert.equal(search([], '25 Sterling', [decision]).length, 0);
assert.equal(search([{...rows[0], display_address:'250 DUNDAS ST W'}], '250 Dundas Street East').length, 0);
assert.equal(mapFeatures(collection, 2, '', 'exclude-ended').features.length, 0);
collection.features[0].properties.approved = true;
assert.equal(mapFeatures(collection, 3, '', 'exclude-ended').features.length, 1);
assert.equal(mapFeatures(collection, 3, '2026', 'exclude-ended').features.length, 0);
assert.equal(search([{...rows[0], display_address:'7-11 ROCHEFORT DR',
  aliases:['7 ROCHEFORT DR', '11 ROCHEFORT DR']}], '11 Rochefort Drive').length, 1);

const { hearingMatch, localMinute } = context.window.DW_PUBLIC;
const places = ['1601 Bathurst Street', '1603 Bathurst Street'];
assert.equal(hearingMatch("1603 Bathurst St", places, ""), true);
assert.equal(hearingMatch("1602 Bathurst", places, ""), false);
assert.equal(hearingMatch("601 Bathurst", places, ""), false);
assert.equal(hearingMatch("22148358STE12RH", [], "22 148358 STE 12 RH"), true);
assert.equal(hearingMatch(" ", places, ""), false);
assert.equal(localMinute(new Date('2026-12-31T17:00:00Z')), "2026-12-31T12:00");
assert.equal(localMinute(new Date('2026-07-01T04:05:00Z')), "2026-07-01T00:05");

const block = ["100-110 West Street", "100 West Street", "104 West Street", "110 West Street"];
assert.equal(hearingMatch("100 – 110 West St", block, ""), true);
assert.equal(hearingMatch("104 West St", block, ""), true);
assert.equal(hearingMatch("106 West St", block, ""), false);

const scoped = {rh_file_number: "22001002STE11RH", rental_address: "100, 102 and 104 West Street",
  addresses: ["104 WEST ST"], project_addresses: ["100 WEST ST", "102 WEST ST"], check: {allowed: ["104 WEST ST"]}};
assert.equal(search([], "100 West St", [scoped])[0].projectOnly, true);
assert.equal(search([], "104 West St", [scoped])[0].projectOnly, false);

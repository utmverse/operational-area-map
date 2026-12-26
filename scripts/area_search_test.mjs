// Behavioural tests for the map's Operator ID / Site ID search.
//
// The search helpers are extracted verbatim from the built map page and
// evaluated on their own, so these tests exercise the code that actually ships
// rather than a copy of it.
//
// Usage: node scripts/area_search_test.mjs <index.html>

import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const START = '// --- area-search start';
const END = '// --- area-search end';

const pagePath = process.argv[2];
if (!pagePath) throw new Error('Usage: node scripts/area_search_test.mjs <index.html>');

const page = readFileSync(pagePath, 'utf8');
const start = page.indexOf(START);
const end = page.indexOf(END, start);
if (start < 0 || end < 0) throw new Error(`Could not find the area-search block in ${pagePath}`);
const source = page.slice(start, end);

const EXPORTS = ['normalizeSearchText', 'searchTerms', 'areaSearchRank', 'areaSearchMatches', 'areaSearchSummary', 'areaSearchEmptyText', 'AREA_SEARCH_PARAM'];
const search = new Function(`${source}\n return { ${EXPORTS.join(', ')} };`)();

const rank = (properties, query) => search.areaSearchRank(properties, search.searchTerms(query));
const shown = (areas, query) => search.areaSearchMatches(areas, search.searchTerms(query));
const CMP = { operator_id: 'Operator -001', site_id: 'CMP-001', metro_locality: 'SFO Bay area' };
const SOUTH_BAY = { operator_id: 'Operator-002', site_id: 'South Bay -01', metro_locality: 'SFO Bay area' };
const OTHER_001 = { operator_id: 'Operator-002', site_id: 'SJC-001' };

const tests = [];
const test = (name, fn) => tests.push([name, fn]);

test('normalizes case, spaces, punctuation and accents', () => {
  assert.equal(search.normalizeSearchText('Operator -001'), 'operator001');
  assert.equal(search.normalizeSearchText('SJC-NORTH-01'), 'sjcnorth01');
  assert.equal(search.normalizeSearchText('Zürich_Ops.2'), 'zurichops2');
  assert.equal(search.normalizeSearchText(null), '');
  assert.equal(search.normalizeSearchText(undefined), '');
});

test('keeps letters and digits from any script', () => {
  const area = { operator_id: '東京ドローン', site_id: 'Ørsted-1' };
  assert.notDeepEqual(search.searchTerms('東京'), [], 'a query in another script must not be dropped');
  assert.equal(rank(area, '東京'), 2);
  assert.equal(rank(area, 'ドローン'), 2);
  assert.equal(rank(area, 'Ørsted'), 2);
  assert.equal(rank(area, 'ørsted 1'), 2);
  assert.equal(rank(area, 'rsted'), 2, 'a plain substring still matches');
  assert.equal(rank({ operator_id: 'Operator-001', site_id: 'CMP-001' }, 'Ørsted'), 0, 'Ø must not be silently dropped');
  assert.equal(search.normalizeSearchText('Москва-01'), 'москва01');
});

test('splits a query into terms on spaces and the ID separators', () => {
  assert.deepEqual(search.searchTerms('  Operator-001   CMP-001 '), ['operator001', 'cmp001']);
  assert.deepEqual(search.searchTerms('Operator-001 · CMP-001'), ['operator001', 'cmp001']);
  assert.deepEqual(search.searchTerms('Operator-001/CMP-001'), ['operator001', 'cmp001']);
  assert.deepEqual(search.searchTerms('Operator-001, CMP-001'), ['operator001', 'cmp001']);
  assert.deepEqual(search.searchTerms('Operator-001 | CMP-001'), ['operator001', 'cmp001']);
});

test('treats an empty or punctuation-only query as no search', () => {
  for (const query of ['', '   ', '-', ' · / ', null, undefined]) {
    assert.deepEqual(search.searchTerms(query), [], `query ${JSON.stringify(query)} should have no terms`);
    assert.deepEqual(shown([CMP, SOUTH_BAY], query), [true, true], `query ${JSON.stringify(query)} should show every area`);
  }
});

test('finds an Operator ID however it is spelled, spaces included', () => {
  for (const query of ['Operator -001', 'operator-001', 'OPERATOR 001', 'operator001', 'op', '001']) {
    assert.equal(rank(CMP, query), 2, `"${query}" should find Operator -001 directly`);
  }
  assert.equal(rank(CMP, 'Operator-002'), 0);
});

test('finds a Site ID however it is spelled, spaces included', () => {
  for (const query of ['CMP-001', 'cmp 001', 'cmp', 'Cmp001']) {
    assert.equal(rank(CMP, query), 2, `"${query}" should find CMP-001 directly`);
  }
  assert.equal(rank(SOUTH_BAY, 'south bay 01'), 2);
  assert.equal(rank(SOUTH_BAY, 'South-Bay-01'), 2);
  assert.equal(rank(SOUTH_BAY, 'north bay'), 0);
});

test('accepts an Operator ID and a Site ID together, in either order', () => {
  for (const query of ['Operator-001 CMP', 'CMP Operator-001', 'Operator-001 · CMP-001', 'Operator-001/CMP-001', 'operator 001 cmp 001']) {
    assert.equal(rank(CMP, query), 1, `"${query}" should pair the two IDs`);
  }
  assert.equal(rank(CMP, 'Operator-001 DAL3'), 0, 'the Site ID part must match this area');
  assert.equal(rank(CMP, 'Operator-002 CMP-001'), 0, 'the Operator ID part must match this area');
});

test('prefers areas that contain the whole query', () => {
  // "operator 001" is Operator-001, not every operator with a site ending in 001.
  assert.deepEqual(shown([CMP, OTHER_001], 'operator 001'), [true, false]);
  // With no whole-query match, the Operator ID + Site ID pairing is used.
  assert.deepEqual(shown([CMP, OTHER_001], 'Operator-002 001'), [false, true]);
  assert.deepEqual(shown([CMP, OTHER_001, SOUTH_BAY], 'zzz'), [false, false, false]);
});

test('never matches one term across the boundary between the two IDs', () => {
  // "Operator -001" + "CMP-001" must not be searched as "operator001cmp001".
  assert.equal(rank(CMP, '001cmp'), 0);
  assert.equal(rank(CMP, 'operator001cmp001'), 0);
});

test('searches only the Operator ID and the Site ID', () => {
  assert.equal(rank(CMP, 'SFO'), 0, 'the locality is not part of the search');
  assert.equal(rank({ ...CMP, coordination_contact: 'Jane Roe | jane@example.com' }, 'jane'), 0);
});

test('copes with areas that are missing IDs', () => {
  assert.equal(search.areaSearchRank(undefined, ['cmp']), 0);
  assert.equal(search.areaSearchRank({}, ['cmp']), 0);
  assert.equal(search.areaSearchRank({ operator_id: 'Operator-001' }, ['operator001']), 2);
  assert.equal(search.areaSearchRank({ operator_id: 'Operator-001' }, ['operator001', 'cmp']), 0);
  assert.equal(search.areaSearchRank(undefined, []), 2);
});

test('summarizes results with correct grammar', () => {
  assert.equal(search.areaSearchSummary(3, 10), '3 of 10 areas');
  assert.equal(search.areaSearchSummary(0, 10), '0 of 10 areas');
  assert.equal(search.areaSearchSummary(1, 1), '1 of 1 area');
});

test('explains an empty result using the query as typed', () => {
  assert.equal(
    search.areaSearchEmptyText('  Operator-009 '),
    'No published areas match “Operator-009”. Check the Operator ID or Site ID, or clear the search.'
  );
});

test('shares searches through the "search" URL parameter', () => {
  assert.equal(search.AREA_SEARCH_PARAM, 'search');
});

const failures = [];
for (const [name, fn] of tests) {
  try {
    await fn();
    console.log(`  ok   ${name}`);
  } catch (error) {
    failures.push(name);
    console.log(`  FAIL ${name}\n       ${error.message.split('\n').join('\n       ')}`);
  }
}

if (failures.length) {
  console.error(`\n${failures.length} of ${tests.length} area-search tests failed.`);
  process.exit(1);
}
console.log(`\nAll ${tests.length} area-search tests passed.`);

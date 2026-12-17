// Run with node tests/ui/batch_qa.js [path/to/app.js]
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const local = path.join(__dirname, '../app.js');
const src = fs.readFileSync(process.argv[2] || (fs.existsSync(local) ? local : path.join(__dirname, '../../web/app.js')), 'utf8');
function section(start, end) {
  const i = src.indexOf(start), j = src.indexOf(end, i);
  assert(i >= 0 && j > i);
  return src.slice(i, j);
}
const area = { value: 'a\\nb', setAttribute() {} };
let opened = false;
const api = Function('$', 'el', 'openBatch', 'activeRun', 'setMode',
  section('const MAX_CLAIMS =', 'function batchTitle') +
  section('function summaryText(', 'function batchCardEl') +
  'return {inspectClaims, retryButton, summaryText}')(
  () => area, () => ({}), () => { opened = true; }, () => false, () => {});
const line = '😀'.repeat(500);
assert.equal(api.inspectClaims('- ' + line).problem, '');
const bad = api.inspectClaims('ok\n\n1. ' + line + '12');
assert.match(bad.problem, /Строка 3: 502/);
assert.equal(bad.claims[1], line + '12');
assert.ok(api.inspectClaims('a\n'.repeat(501)).problem);
const items = [{ claim: 'a', verdict: 'yes' }, { claim: 'b', verdict: 'error' }];
assert.equal(api.retryButton(items.slice(0, 1)), null);
assert.equal(api.summaryText([items[1], items[1]]), 'Обработано 2 из 2 · Успешно 0 · Ошибок 2');
area.value = 'a\nb';
api.retryButton(items).onclick();
assert.equal(area.value, 'b');
assert.ok(opened);

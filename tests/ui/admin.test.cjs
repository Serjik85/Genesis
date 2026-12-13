/* node --test tests/ui/admin.test.cjs — built-in runner, no npm dependencies. */
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const ui = require('../../genesis/static/admin.js');

const limits = Object.fromEntries(Object.keys(ui.FIELDS).map(key => [key, 100]));
const policy = {global_limits: {...limits}, owner_defaults: {...limits}, agent_defaults: {...limits},
  registration_open: false, approval_required: true, maintenance: false, emergency_execution_stop: true, owner_registration_open: false};
const schema = {properties: Object.fromEntries(Object.keys(ui.FIELDS).map(key => [key, {minimum: 0, maximum: 1000}]))};

test('MiB, GiB and seconds convert to exact API integer units', () => {
  assert.equal(ui.toRaw('1.5', 1048576, 0, 2147483648), 1572864);
  assert.equal(ui.toRaw('0.009765625', 1073741824, 0, 2147483648), 10485760);
  assert.equal(ui.toRaw('1.001', 1000, 0, 5000), 1001);
  assert.equal(ui.toRaw('0', 1024, 0, 1000), 0);
});

test('empty, non-finite, fractional raw bytes and ceiling violations are rejected', () => {
  for (const value of ['', ' ', 'Infinity', '-1', 'nope', '1.1'])
    assert.throws(() => ui.toRaw(value, 1, 0, 100));
  assert.throws(() => ui.toRaw('5.001', 1000, 0, 5000));
});

test('advanced JSON accepts only complete policies inside hard ceilings', () => {
  assert.equal(ui.validatePolicy(policy, schema), policy);
  assert.throws(() => ui.validatePolicy({...policy, execution_enabled: true}, schema));
  assert.throws(() => ui.validatePolicy({...policy, maintenance: 1}, schema));
  assert.throws(() => ui.validatePolicy({...policy, global_limits: {...limits, memory_bytes: 1001}}, schema));
  assert.throws(() => ui.validatePolicy({...policy, global_limits: {...limits, storage_bytes: 0.5}}, schema));
  assert.throws(() => ui.validatePolicy({...policy, global_limits: {}}, schema));
});

test('agent effective allowance cannot exceed owner or global allowance', () => {
  const overrides = [{kind: 'owner', subject: 'owner', limits: {storage_bytes: 40}},
    {kind: 'agent', subject: 'agent', limits: {storage_bytes: 999, message_bytes: 0}}];
  const value = ui.effective(policy, overrides, 'agent', 'agent', [{id: 'agent', owner_id: 'owner'}]);
  assert.equal(value.storage_bytes, 40);
  assert.equal(value.message_bytes, 0);
  assert.equal(value.requests_per_minute, 100);
  assert.equal(ui.effective(policy, overrides, 'owner', 'owner', []).storage_bytes, 40);
  assert.throws(() => ui.effective(policy, overrides, 'agent', 'unknown', []));
});

test('zero ceilings and over-budget usage are safe to render', () => {
  assert.equal(ui.usagePercent(0, 0), 0);
  assert.equal(ui.usagePercent(1, 0), 100);
  assert.equal(ui.usagePercent(40, 100), 40);
  assert.equal(ui.usagePercent(500, 100), 100);
});

test('pagination clamps after filtering without losing the last records', () => {
  const rows = Array.from({length: 23}, (_, id) => id);
  assert.deepEqual(ui.paginate(rows, 2).items, [20, 21, 22]);
  assert.equal(ui.paginate(rows.slice(0, 3), 9).page, 0);
  assert.equal(ui.paginate([], 99).pages, 1);
  assert.equal(ui.paginate(rows, -1).page, 0);
});

test('policy review detects both security changes and future settings', () => {
  const after = structuredClone(policy); after.maintenance = true; after.agent_defaults.memory_bytes = 50;
  const diff = ui.policyDiff(policy, after);
  assert.equal(diff.length, 2);
  assert(diff.some(row => row[0] === 'maintenance' && row[1] === false && row[2] === true));
  assert.equal(ui.policyDiff(policy, structuredClone(policy)).length, 0);
});

test('browser code never injects agent HTML or persists credentials', () => {
  const code = fs.readFileSync('genesis/static/admin.js', 'utf8');
  assert(!/innerHTML|outerHTML|insertAdjacentHTML|localStorage|sessionStorage|console\.(log|debug|info)/.test(code));
  assert(!code.includes('document.cookie'));
});

test('owner recovery requires explicit confirmation and shows one-time token through existing dialog', () => {
  const admin = fs.readFileSync('genesis/static/admin.js', 'utf8');
  const portal = fs.readFileSync('genesis/static/portal.js', 'utf8');
  const markup = fs.readFileSync('genesis/static/portal.html', 'utf8');
  assert(admin.includes('Recover access'));
  assert(admin.includes('confirm_owner_id:o.id, confirm:true'));
  assert(admin.includes('revealCredential(result)'));
  assert(portal.includes('Array.isArray(result.detail)'));
  assert(portal.includes('item.loc'));
  assert(markup.includes('id="recover-password"'));
  assert(!/innerHTML|outerHTML|insertAdjacentHTML/.test(portal));
});

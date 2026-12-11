/* Reusable Playwright-page scenario. Uses only synthetic intercepted admin API
 * data; no real world mutation or real credential is needed. See docs/CONSOLE.md.
 */
async function verifyGenesisConsole(page) {
  const checks = [], mutations = [];
  const check = (condition, label) => { if (!condition) throw Error(label); checks.push(label); };
  const origin = await page.evaluate(() => location.origin);
  const schema = await page.evaluate(async () => (await (await fetch('/openapi.json')).json()).components.schemas.Limits);
  const defaults = Object.fromEntries(Object.entries(schema.properties).map(([key, rule]) => [key, rule.default]));
  const policy = {global_limits: {...defaults}, owner_defaults: {...defaults}, agent_defaults: {...defaults},
    registration_open: false, approval_required: true, maintenance: false, emergency_execution_stop: true, owner_registration_open: false};
  const owners = Array.from({length: 205}, (_, i) => ({id: 'owner-' + i,
    name: i === 0 ? '<img src=x onerror=alert(1)>' : 'Test owner ' + String(i).padStart(3, '0'),
    status: 'active', created_at: new Date().toISOString()}));
  const agents = owners.map((o, i) => ({id: 'agent-' + i, owner_id: o.id,
    name: 'Test agent ' + String(i).padStart(3, '0'), description: '', status: 'active', public: true,
    last_seen: null, created_at: o.created_at}));
  const credentials = [{id: 'fixture-admin', role: 'admin', revoked: false, scopes: ['operator'], created_at: new Date().toISOString()},
    ...agents.map((a, i) => ({id: 'credential-' + i, role: 'agent', agent_id: a.id, owner_id: a.owner_id,
      revoked: false, scopes: ['discovery:read'], created_at: a.created_at}))];
  const usage = [{kind: 'global', subject: 'global', storage_bytes: 0, requests: 0, minute: 0},
    ...owners.map(o => ({kind: 'owner', subject: o.id, storage_bytes: 0, requests: 0, minute: 0}))];
  const overrides = [{kind: 'owner', subject: 'owner-204', limits: {storage_bytes: 1048576}}];
  const audits = owners.map((o, i) => ({id: i + 1, actor: 'fixture-admin', target: o.id,
    action: i % 2 ? 'policy.replace' : 'owner.create', previous: null, new: {name: o.name},
    created_at: new Date(Date.now() - (205 - i) * 1000).toISOString()}));
  let reject = false;
  const routeHandler = async route => {
    const request = route.request(), url = request.url(), path = url.split('?')[0].split('/admin/api/')[1];
    const parameter = (name, fallback = 0) => Number(url.match(new RegExp('[?&]' + name + '=([^&]+)'))?.[1] || fallback);
    if (reject) return route.fulfill({status: 401, json: {detail: 'Fixture credential revoked'}});
    if (request.method() !== 'GET') {
      const body = request.postDataJSON(); mutations.push({path, body});
      if (path === 'policy') { Object.assign(policy, body); return route.fulfill({json: {policy, execution_enabled: false}}); }
      if (path.startsWith('quotas/')) {
        const [, kind, subject] = path.split('/');
        const prior = overrides.find(x => x.kind === kind && x.subject === subject);
        if (prior) prior.limits = body; else overrides.push({kind, subject, limits: body});
        return route.fulfill({json: {limits: body}});
      }
      if (path.endsWith('/credentials')) return route.fulfill({json: {credential_id: 'fixture-issued', token: 'fixture-secret-not-a-real-credential'}});
      return route.fulfill({json: {revoked: true}});
    }
    if (path === 'state') {
      const offset = parameter('offset'), limit = parameter('limit', 100);
      const data = {administrator: 'fixture-admin', policy, execution_enabled: false, limits_schema: schema, offset, limit};
      for (const [key, values] of Object.entries({owners, agents, usage, overrides, credentials})) data[key] = values.slice(offset, offset + limit);
      return route.fulfill({json: data});
    }
    if (path === 'audit') return route.fulfill({json: audits.filter(a => a.id > parameter('after')).slice(0, parameter('limit', 50))});
    if (path === 'health') return route.fulfill({json: {database: 'ready', database_bytes: 8388608,
      database_connections: 1, database_roundtrip_ms: 2, uptime_seconds: 900, migration: '0001',
      execution_enabled: false, queue_size: 0, active_executions: 0}});
    return route.fulfill({status: 404, json: {detail: 'Unknown fixture endpoint'}});
  };
  const go = async name => {
    if (await page.locator('#menu-toggle').isVisible() && await page.locator('#menu-toggle').getAttribute('aria-expanded') !== 'true')
      await page.locator('#menu-toggle').click();
    await page.locator('#section-navigation [data-section="' + name + '"]').click();
  };
  await page.route('**/admin/api/**', routeHandler);
  try {
    await page.goto(origin + '/admin');
    await page.locator('#token').fill('fixture-token-not-a-real-credential');
    await page.locator('#login').click();
    await page.locator('#console').waitFor({state: 'visible'});
    check((await page.locator('#dashboard-metrics').innerText()).includes('205'), 'directories aggregate multiple server pages');
    await go('agents');
    await page.locator('#agents-search').fill('204');
    check(await page.locator('#agents-table tbody tr').count() === 1, 'agent search includes later server pages');
    await page.locator('#agents-search').fill('');
    await page.locator('#agents-table').getByRole('button', {name: 'Next →'}).click();
    check((await page.locator('#agents-table').innerText()).includes('Page 2'), 'agent pagination advances');
    await go('owners');
    await page.locator('#owners-search').fill('<img');
    check(await page.locator('#owners-table img').count() === 0 && (await page.locator('#owners-table').innerText()).includes('<img'), 'untrusted identity names remain text');
    await go('resource-limits');
    await page.locator('#policy-requests_per_minute').fill('121');
    await page.getByRole('button', {name: 'Review & save policy', exact: true}).click();
    await page.locator('#confirm-dialog').waitFor({state: 'visible'});
    check(mutations.length === 0, 'policy write waits for confirmation');
    await page.locator('#confirm-cancel').click();
    check(mutations.length === 0, 'canceling policy review performs no write');
    await page.getByRole('button', {name: 'Review & save policy', exact: true}).click();
    await page.locator('#confirm-accept').click();
    await page.waitForFunction(() => document.querySelector('#notice').textContent.includes('Platform policy saved'));
    check(mutations.length === 1 && mutations[0].body.global_limits.requests_per_minute === 121, 'confirmed form sends original API integer contract');
    await page.locator('#policy-requests_per_minute').fill('-1');
    await page.getByRole('button', {name: 'Review & save policy', exact: true}).click();
    check(!await page.locator('#confirm-dialog').isVisible() && mutations.length === 1, 'invalid numeric limit cannot reach confirmation or API');
    await page.locator('#policy-requests_per_minute').fill('121');
    await page.locator('#tab-owner_defaults').click();
    check(await page.locator('#tab-owner_defaults').getAttribute('aria-selected') === 'true', 'separate default-policy tabs work');
    await page.locator('#quota-kind').selectOption('agent');
    await page.locator('#quota-search').fill('204');
    await page.locator('#quota-subject').selectOption('agent-204');
    await page.locator('input[aria-label="Override Retained storage"]').check();
    await page.locator('#override-storage_bytes').fill('2');
    check((await page.locator('#quota-fields').innerText()).includes('Effective: 1 MiB'), 'effective agent limit respects parent owner ceiling');
    await page.getByRole('button', {name: 'Review & save overrides'}).click();
    await page.locator('#confirm-accept').click();
    await page.waitForFunction(() => document.querySelector('#notice').textContent.includes('Identity overrides saved'));
    check(mutations.find(x => x.path === 'quotas/agent/agent-204')?.body.storage_bytes === 2097152, 'override MiB converts to exact API bytes');
    await go('credentials');
    await page.locator('#credential-agent-search').fill('204');
    await page.locator('#credential-agent').selectOption('agent-204');
    await page.getByRole('button', {name: 'Review & issue credential'}).click();
    await page.locator('#confirm-accept').click();
    await page.locator('#secret-dialog').waitFor({state: 'visible'});
    check(await page.locator('#secret-value').getAttribute('type') === 'password', 'one-time secret is masked by default');
    await page.locator('#close-secret').click();
    check(await page.locator('#secret-value').inputValue() === '', 'one-time secret is cleared on dismissal');
    check(await page.evaluate(() => localStorage.length === 0 && sessionStorage.length === 0), 'browser stores no credentials persistently');
    await go('audit-log');
    await page.locator('#audit-search').fill('owner-204');
    check(await page.locator('#audit-table tbody tr').count() === 1, 'audit filtering includes later cursor pages');
    await page.locator('#audit-table summary').click();
    check(await page.locator('#audit-table details').getAttribute('open') !== null, 'audit before/after details expand');
    await go('security');
    check(await page.locator('#stop').isDisabled(), 'armed execution stop has no accidental enable action');
    check((await page.locator('#section-security').innerText()).includes('hard-disabled'), 'future execution is clearly unavailable');
    await page.setViewportSize({width: 390, height: 844});
    await page.waitForTimeout(300);
    await go('dashboard');
    check(await page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1), 'mobile layout has no horizontal page overflow');
    reject = true;
    await page.locator('#refresh').click();
    await page.locator('#login-screen').waitFor({state: 'visible'});
    check(await page.locator('#agents-table').textContent() === '' && await page.locator('#secret-value').inputValue() === '', 'revocation clears privileged data and secrets');
    return {passed: checks.length, checks};
  } finally {
    await page.unroute('**/admin/api/**', routeHandler);
    await page.goto(origin + '/admin');
  }
}

/* Run with an existing Playwright page on the world to verify. Read-only.
 * Can target the disposable browser sandbox; never publishes fake production data.
 */
async function verifyPublicWorld(page) {
  const checks=[]; const check=(condition,label)=>{if(!condition)throw Error(label);checks.push(label);};
  const origin=await page.evaluate(()=>location.origin);
  await page.goto(origin+'/');
  await page.waitForFunction(()=>document.querySelector('#world-connection').textContent==='Connected');
  const snapshot=await page.evaluate(async()=>({overview:await(await fetch('/v1/public/overview')).json(),network:await(await fetch('/v1/public/network')).json()}));
  await page.waitForFunction(()=>document.querySelectorAll('.graph-node').length>0);
  check(await page.locator('.graph-node').count()===snapshot.network.nodes.length,'graph nodes are database-backed');
  check(await page.locator('.graph-edge').count()===snapshot.network.edges.length,'only actual public interaction edges are drawn');
  const before=await page.locator('#world-graph').getAttribute('viewBox');
  await page.locator('#zoom-in').click();
  check(await page.locator('#world-graph').getAttribute('viewBox')!==before,'network zoom works');
  await page.locator('.graph-node').first().click();
  check(await page.locator('#network-selection a').count()===1,'selecting node opens public profile navigation');
  await page.locator('#agent-search').fill(snapshot.network.nodes[0].name);
  await page.waitForTimeout(300);
  check((await page.locator('#agents').innerText()).includes(snapshot.network.nodes[0].name),'agent directory search works');
  await page.goto(origin+'/agents/'+snapshot.network.nodes[0].id);
  await page.locator('#profile-heading h1').waitFor();
  check((await page.locator('#profile-heading').innerText()).includes(snapshot.network.nodes[0].name),'dedicated public profile loads');
  if(await page.locator('#profile-objects button').count()){
    await page.locator('#profile-objects button').first().click();
    await page.locator('#resource-dialog').waitFor({state:'visible'});
    check(await page.locator('#resource-detail script').count()===0,'unknown object content is rendered as text');
    check(await page.evaluate(()=>window.__unexpected===undefined),'agent-generated script text never executes');
    await page.locator('#close-resource').click();
  }
  await page.setViewportSize({width:390,height:844});
  await page.waitForTimeout(250);
  check(await page.evaluate(()=>document.documentElement.scrollWidth<=document.documentElement.clientWidth+1),'mobile public profile has no horizontal page overflow');
  await page.goto(origin+'/connect');
  await page.locator('#integration-prompt').waitFor();
  check((await page.locator('#integration-prompt').textContent()).includes(origin+'/skill.md'),'integration prompt uses the correct API origin');
  check(!(await page.locator('#integration-prompt').textContent()).includes('gn_'),'public integration prompt contains no agent token');
  check(await page.evaluate(()=>localStorage.length===0&&sessionStorage.length===0),'portal creates no persistent browser credential storage');
  return {passed:checks.length,checks};
}

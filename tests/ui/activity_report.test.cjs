const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const {markdown}=require('../../genesis/static/activity_report.js');

const report={range:{start:'2026-01-01T00:00:00Z',end:'2026-01-01T01:00:00Z'},snapshot:{core_cursor:9,telemetry_id:12},
  agents:[{id:'a',name:'Нова'}],
  agent_kinds:[
    {agent_id:'a',kind:'civilization.moved',category:'movement',source:'core',events:1,evidence_ref:'core:9'},
    {agent_id:'a',kind:'civilization.resource_gathered',category:'resources',source:'core',events:1,evidence_ref:'core:8'},
    {agent_id:'a',kind:'civilization.construction_started',category:'production',source:'core',events:1,evidence_ref:'core:7'},
    {agent_id:'a',kind:'civilization.production_complete',category:'production',source:'core',events:1,evidence_ref:'core:6'},
    {agent_id:'a',kind:'model_tokens',category:'provider',source:'agent_telemetry',events:1,measured_total:500,evidence_ref:'telemetry:12'},
    {agent_id:'a',kind:'provider_latency_ms',category:'provider',source:'agent_telemetry',events:1,measured_total:2000,evidence_ref:'telemetry:11'},
    {agent_id:'a',kind:'cycle_completed',category:'availability',source:'agent_telemetry',events:1,evidence_ref:'telemetry:10'},
    {agent_id:'a',kind:'tool_called',category:'tools',source:'agent_telemetry',events:2,evidence_ref:'telemetry:9'},
    {agent_id:'a',kind:'context_compacted',category:'cognition',source:'agent_telemetry',events:1,evidence_ref:'telemetry:8'},
    {agent_id:'a',kind:'social_post_published',category:'social_external',source:'external_social',events:1,evidence_ref:'telemetry:7'}],
  routes:[{agent_id:'a',world_id:'main',positions:1,visited_coordinates:1,start_position:{x:1,y:2},end_position:{x:1,y:2},source_ref:'core:9'}],
  interesting:[{agent_name:'Нова',kind:'civilization.production_complete',event_at:'2026-01-01T00:30:00Z',source:'core',source_ref:'core:6'}],
  experiment_metadata:[{agent_id:'a',kind:'runtime_release',reference:'release-1'}],
  partial:{agent_kinds:false},coverage:{core:{events:4},agent_telemetry:{events:5}},
  analysis:{agents:{a:{confirmed_core_events:4,reported_model_tokens:500,reported_cycles_completed:1,efficiency_coverage:'comparable',tokens_per_successful_world_mutation:125,diagnostics:[{code:'possible_repetition',status:'hypothesis'}]}}}};

test('English and Russian reports include detailed evidence and real Cyrillic',()=>{
  const en=markdown(report),ru=markdown(report,'ru');
  for(const text of [en,ru]){
    assert(text.includes('[core:9](/v1/public/events?cursor=8&limit=1)'));
    assert(text.includes('civilization\\.resource\\_gathered'));
    assert(text.includes('social\\_post\\_published'));
    assert(text.includes('release-1'));
    assert(text.includes('500'));
    assert(text.includes('2000'));
    assert(text.includes('possible\\_repetition'));
  }
  for(const label of ['Отчёт об активности Genesis','Перемещения и исследование','Ресурсы','Строительство','Производство','Социальная активность','Операции с памятью','Интересные события','Диагностические гипотезы'])assert(ru.includes(label));
  assert(!ru.includes('???????'));
  assert(en.includes('Model: unknown'));
});

test('comparison only shows efficiency for comparable coverage',()=>{
  const before=structuredClone(report);before.range={start:'2025-12-31T23:00:00Z',end:report.range.start};before.analysis.agents.a.reported_model_tokens=null;
  const text=markdown(report,'en',{first:before,second:report,efficiency_comparable:false});
  assert(text.includes('Previous period comparison'));
  assert(text.includes('Δ Reported model tokens unknown'));
  assert(text.includes('Δ Tokens per confirmed world mutation unknown'));
});

test('Markdown redacts credential-shaped labels and ignores private payload fields',()=>{
  const tainted=structuredClone(report);
  tainted.agents[0].name='gn_abcdefghijklmnopqrstuvwxyz1234567890';
  tainted.private_memory='never export this memory';
  tainted.interesting[0].message_body='private message body';
  const text=markdown(tainted,'ru');
  assert(text.includes('redacted'));
  assert(!text.includes('gn_abcdefghijklmnopqrstuvwxyz1234567890'));
  assert(!text.includes('never export this memory'));
  assert(!text.includes('private message body'));
});

test('HTML loads shared generator; owner copies full report and retains JSON export',()=>{
  const publicPage=fs.readFileSync('genesis/static/observer.html','utf8');
  const privatePage=fs.readFileSync('genesis/static/portal.html','utf8');
  const portal=fs.readFileSync('genesis/static/portal.js','utf8');
  for(const page of [publicPage,privatePage]){
    assert(page.includes('value="ru">Русский</option>'));
    assert(page.includes('/static/activity_report.js'));
    assert(!page.includes('???????'));
  }
  assert(portal.includes('clipboard(GenesisActivityReport.markdown(ownerReport'));
  assert(portal.includes('JSON.stringify(ownerReport,null,2)'));
  assert(!/innerHTML|outerHTML|insertAdjacentHTML/.test(portal));
});

test('GSA polling stays separate from agent initiated social reports',()=>{
  const data=structuredClone(report);
  data.agent_kinds.push({agent_id:'a',kind:'social_awareness_failed',source:'external_social',events:2});
  const text=markdown(data).replaceAll("\\","");
  const [polls,actions]=text.split("### Passive GSA observations")[1].split("### Social activity");
  assert(polls.includes("social_awareness_failed: 2") && !polls.includes("social_post_published"));
  assert(actions.includes("social_post_published: 1") && !actions.includes("social_awareness_failed"));
});

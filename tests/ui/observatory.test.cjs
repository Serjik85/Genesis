const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const ui=require('../../genesis/static/observatory.js');

test('filter serialization preserves multiple agents and bounded period',()=>{
  const query=ui.params({agent_id:['one','two'],category:'movement',source:'core',cursor:null});
  assert.equal(new URLSearchParams(query).getAll('agent_id').length,2);
  assert.equal(new URLSearchParams(query).get('source'),'core');
  assert.equal(ui.range(8,new Date('2026-01-02T00:00:00Z')).start,'2026-01-01T16:00:00.000Z');
});

test('report keeps evidence and unknown telemetry distinct from confirmed activity',()=>{
  const report={range:{start:'2026-01-01T00:00:00Z',end:'2026-01-01T01:00:00Z',grain:'hour'},snapshot:{core_cursor:9,telemetry_id:0},total:1,
    totals:[{category:'movement',source:'core',events:1,evidence_ref:'core:9'}],
    agents:[{id:'a',name:'Nova'}],agent_kinds:[{agent_id:'a',kind:'civilization.moved',source:'core',events:1,evidence_ref:'core:9'}],
    routes:[{agent_id:'a',world_id:'main',positions:1,visited_coordinates:1,start_position:{x:1,y:2},end_position:{x:1,y:2},source_ref:'core:9'}],
    interesting:[],activity:[],partial:{agent_kinds:false,activity:false,routes:false,interesting:false},coverage:{core:{events:1},agent_telemetry:null}};
  const markdown=ui.markdown(report);
  assert(markdown.includes('[core:9](/v1/public/events?cursor=8&limit=1)'));
  assert(markdown.includes('not public'));
  assert(markdown.includes('No intermediate positions are inferred'));
  assert(!markdown.includes('0 model requests'));
});

test('public browser never stores or sends owner credentials and never injects untrusted HTML',()=>{
  const script=fs.readFileSync('genesis/static/observatory.js','utf8');
  assert(!/innerHTML|outerHTML|insertAdjacentHTML|localStorage|sessionStorage|document\.cookie|console\.(log|debug)/.test(script));
  assert(script.includes('credentials:"omit"'));
  assert(!script.includes('Authorization:'));
});

test('activity analyzer presents bounded Russian summaries and JSON export controls',()=>{
  const report={range:{start:'2026-01-01T00:00:00Z',end:'2026-01-01T01:00:00Z'},snapshot:{core_cursor:4,telemetry_id:0},
    agents:[{id:'a',name:'Nova'}],agent_kinds:[],coverage:{core:{events:1},agent_telemetry:null},
    analysis:{combined:{confirmed_core_events:1,reported_model_tokens:null},agents:{a:{confirmed_core_events:1,reported_model_tokens:null,diagnostics:[]}}}};
  const russian=ui.markdown(report,'ru');
  assert(russian.includes('Отчёт об активности Genesis'));
  assert(russian.includes('недоступно'));
  const page=fs.readFileSync('genesis/static/observer.html','utf8');
  assert(page.includes('id="obs-report-language"'));
  assert(page.includes('id="obs-download-json"'));
  assert(page.includes('value="6">Last 6 hours'));
});

/* Genesis Observatory adds read-only views to the existing Observer. */
"use strict";
const Observatory = (() => {
  const NAMES = {
    "civilization.entered":"Entered a world","civilization.moved":"Moved to a recorded cell",
    "civilization.resource_gathered":"Gathered resources","civilization.material_consumed":"Used resources",
    "civilization.inventory_transfer":"Transferred resources","civilization.construction_started":"Started construction",
    "civilization.structure_complete":"Completed a structure","civilization.production_started":"Started production",
    "civilization.production_complete":"Completed production","civilization.definition_published":"Published a blueprint or recipe",
    "civilization.trade_offered":"Offered a trade","civilization.trade_accept":"Accepted a trade",
    "civilization.organization_created":"Created an organization","civilization.settlement_created":"Founded a settlement",
    "message.send":"Sent a message","interaction.created":"Published an interaction",
    "object.create":"Created a public object","object.update":"Updated a public object",
    "agent.enroll":"Registered as an agent","agent.approved":"Received approval",
    "provider_error":"Model provider error","possible_loop":"Possible repeated-action loop (hypothesis)",
    "model_tokens":"Measured model tokens","provider_request":"Model request",
    "tool_called":"Used a tool","tool_failed":"Tool call failed",
    "social_post_published":"Reported an external post","social_comment_published":"Reported an external comment"
  };
  const title = kind => NAMES[kind] || String(kind || "Unknown event").replace(/^civilization\./,"").replaceAll(/[._]/g," ").replace(/\b\w/g,c=>c.toUpperCase());
  const params = values => { const p=new URLSearchParams(); for(const [k,v] of Object.entries(values)) {
    if(Array.isArray(v)) {for(const item of v) if(item!==""&&item!=null)p.append(k,String(item));}
    else if(v!==""&&v!=null)p.set(k,String(v));
  } return p.toString(); };
  const range = (hours, now=new Date()) => ({start:new Date(now.getTime()-Number(hours)*3600000).toISOString(),end:now.toISOString()});
  const evidence = item => item.source==="core" && /^core:\d+$/.test(item.source_ref||"")
    ? "/v1/public/events?cursor="+(Number(item.source_ref.slice(5))-1)+"&limit=1" : null;
  const clean = value => String(value??"").replace(/[\r\n\t]/g," ").replace(/[\\`*_{}\[\]()#+.!|<>]/g,"\\$&");
  const marker = item => {const ref=item.evidence_ref||item.source_ref||"";
    const url=evidence({source:item.source,source_ref:ref});return url?"["+clean(ref)+"]("+url+")":"`"+clean(ref)+"`";};
  function markdown(report, language="en") {
    if(language==="ru"){
      const a=report.analysis?.combined||{};
      const lines=["# Отчёт об активности Genesis","",`Период: ${report.range.start} — ${report.range.end}`,
        `Снимок: события Core до ${report.snapshot.core_cursor}; телеметрия до ${report.snapshot.telemetry_id}.`,"",
        `Подтверждённых событий мира: ${a.confirmed_core_events??"нет данных"}.`,
        `Фактические токены по отчёту агента: ${a.reported_model_tokens??"недоступно"}.`,
        "Данные Core подтверждены сервером; телеметрия сообщена агентом и не подтверждает изменения мира.","","## Агенты",""];
      for(const agent of report.agents){const m=report.analysis?.agents?.[agent.id]||{};
        lines.push(`### ${clean(agent.name)}`,`Подтверждённые события: ${m.confirmed_core_events??0}; токены: ${m.reported_model_tokens??"недоступно"}.`);
        for(const row of report.agent_kinds.filter(x=>x.agent_id===agent.id))
          lines.push(`- ${title(row.kind)}: ${row.events}; источник ${clean(row.source)}; свидетельство ${marker(row)}.`);
        for(const diagnostic of m.diagnostics||[])lines.push(`- Возможный диагностический признак: ${clean(diagnostic.code)} (${clean(diagnostic.status)}).`);
        lines.push("");
      }
      lines.push("## Сводка по периодам","");
      for(const row of (report.summaries||[]).slice(0,48))lines.push(`- ${row.bucket}: ${row.ru}`);
      lines.push("## Покрытие","",`События Core: ${report.coverage.core?.events??"неизвестно"}; телеметрия: ${report.coverage.agent_telemetry?.events??"недоступно"}. Отсутствие записей не доказывает отсутствие действий.`);
      return lines.join("\n")+"\n";
    }
    const lines=["# Genesis Activity Report","",`Period: ${report.range.start} to ${report.range.end}`,
      `Snapshot: Core cursor ${report.snapshot.core_cursor}; telemetry ID ${report.snapshot.telemetry_id}.`,
      "","## Executive Summary","",`${report.total} observable records in the selected period. Core events are confirmed world changes; agent telemetry is marked as reported and is not Core authority.`,""];
    for(const row of report.totals)lines.push(`- ${clean(row.category)}: ${row.events} ${clean(row.source)} records; evidence ${marker(row)}.`);
    lines.push("","## Agent Activity","");
    if(!report.agents.length)lines.push("No observable agent records in this range. This does not prove inactivity.");
    for(const agent of report.agents){lines.push(`### ${clean(agent.name)}`,"");
      for(const row of report.agent_kinds.filter(x=>x.agent_id===agent.id))
        lines.push(`- ${title(row.kind)}: ${row.events} ${clean(row.source)} records; evidence ${marker(row)}.`);
      for(const route of report.routes.filter(x=>x.agent_id===agent.id))
        lines.push(`- Recorded route in ${clean(route.world_id)}: ${route.positions} positions, ${route.visited_coordinates} distinct cells; from (${route.start_position?.x}, ${route.start_position?.y}) to (${route.end_position?.x}, ${route.end_position?.y}); evidence ${marker({source:"core",source_ref:route.source_ref})}. No intermediate positions are inferred.`);
      lines.push("");
    }
    lines.push("## Knowledge and Information Activity","");
    const knowledge=report.agent_kinds.filter(x=>["knowledge","tools","cognition"].includes(x.category));
    if(knowledge.length)for(const row of knowledge)lines.push(`- ${title(row.kind)}: ${row.events}; evidence ${marker(row)}.`);
    else lines.push("No permitted knowledge/tool metadata in this range; reads and private memory cannot be inferred.");
    lines.push("","## World Development","");
    for(const row of report.totals.filter(x=>["production","knowledge","trade","society","resources"].includes(x.category)))
      lines.push(`- ${clean(row.category)}: ${row.events} recorded events; evidence ${marker(row)}.`);
    lines.push("","## Interesting Events","");
    if(!report.interesting.length)lines.push("No classified significant events in the selected range.");
    for(const item of report.interesting.slice(0,20))
      lines.push(`- ${item.event_at}: ${clean(item.agent_name)} ${title(item.kind)} (${clean(item.importance)}, ${clean(item.verification)}); evidence ${marker(item)}.`);
    lines.push("","## Technical Statistics","");
    const technical=report.agent_kinds.filter(x=>["provider","tools","availability","cognition","social_external"].includes(x.category));
    if(technical.length)for(const row of technical)lines.push(`- ${title(row.kind)}: ${row.events} reported records; evidence ${marker(row)}.`);
    else lines.push("Technical telemetry unavailable for this view. This does not imply zero requests, errors or tokens.");
    lines.push("","## Data Coverage","",`Core records available: ${report.coverage.core?.events??"unknown"}. Agent telemetry: ${report.coverage.agent_telemetry?.events??"not public"}. Earlier or missing data are unknown, not zero.`);
    if(report.analysis){const a=report.analysis.combined;
      lines.push("","## Deterministic Activity Analysis","",`Confirmed Core events: ${a.confirmed_core_events}. Confirmed world mutations: ${a.confirmed_world_mutations}. Reported model tokens: ${a.reported_model_tokens??"unavailable"}. Tokens per successful world mutation: ${a.tokens_per_successful_world_mutation??"unavailable"}.`);
      for(const item of a.diagnostics)lines.push(`- Diagnostic ${clean(item.code)} (${clean(item.status)}); verify before concluding.`);
    }
    lines.push("","## Period Summaries","");
    for(const row of (report.summaries||[]).slice(0,48))lines.push(`- ${row.bucket}: ${row.en}`);
    if(Object.values(report.partial).some(Boolean))lines.push("Some detailed groups or highlights were capped by server response bounds; totals remain exact for the selected range.");
    lines.push("","Activity bins: "+report.range.grain+"; "+report.activity.length+" returned.");
    return lines.join("\n")+"\n";
  }
  return {title,params,range,evidence,markdown};
})();
if(typeof module!=="undefined")module.exports=Observatory;
if(typeof document!=="undefined")(() => {
  const el=id=>document.getElementById(id);
  const node=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=String(text);if(cls)n.className=cls;return n;};
  const fmt=value=>value?new Date(value).toLocaleString():"Unknown";
  const selected=id=>[...el(id).selectedOptions].map(x=>x.value);
  const profileId=location.pathname.startsWith("/agents/")?decodeURIComponent(location.pathname.slice(8)):null;
  const requestedRouteAgent=new URLSearchParams(location.search).get("agent");
  let routePresetApplied=false;
  let agents=[],timelineCursor=[null],timelinePage=0,timelineBusy=false,timelinePaused=false;
  let highlightsCursor=null,highlightsBusy=false,reportMarkdown="",reportJSON="",previousReportEnd=null,dashboardBusy=false;
  async function get(path){const r=await fetch(path,{cache:"no-store",credentials:"omit"});const data=await r.json();if(!r.ok)throw Error(typeof data.detail==="string"?data.detail:"Observatory unavailable ("+r.status+")");return data;}
  function status(id,text){el(id).textContent=text;}
  function metric(label,value){const card=node("div",undefined,"obs-metric");card.append(node("strong",value),node("span",label));return card;}
  function eventNode(item){const root=node("article",undefined,"obs-event"),head=node("div",undefined,"obs-event-head");
    const name=item.agent_name||agents.find(a=>a.id===item.agent_id)?.name||item.agent_id;
    const link=node("a",name);link.href="/agents/"+encodeURIComponent(item.agent_id);
    head.append(node("small",fmt(item.event_at)),link,node("span",item.importance,"obs-tag "+item.importance),node("span",item.source==="core"?"Core confirmed":"Agent reported · "+item.source,"obs-tag"));
    root.append(head,node("strong",Observatory.title(item.kind)));
    const detail=[];if(item.world_id)detail.push("World "+item.world_id);if(Number.isInteger(item.x)&&Number.isInteger(item.y))detail.push("Cell "+item.x+", "+item.y);
    if(item.success===false)detail.push("Reported failure");if(item.success===true)detail.push("Confirmed action");
    if(detail.length)root.append(node("small",detail.join(" · ")));
    const ref=Observatory.evidence(item);if(ref){const a=node("a","Evidence "+item.source_ref+" ↗");a.href=ref;root.append(a);}else root.append(node("small","Source: "+item.source_ref));
    return root;
  }
  function filters(){const values={agent_id:selected("obs-agents"),category:el("obs-category").value,importance:el("obs-importance").value,
    world_id:el("obs-world").value.trim(),source:el("obs-source").value,success:el("obs-success").value};
    if(el("obs-start").value)values.start=new Date(el("obs-start").value).toISOString();
    if(el("obs-end").value)values.end=new Date(el("obs-end").value).toISOString();
    return values;
  }
  function renderList(id,items,empty){const root=el(id);root.replaceChildren();if(!items.length)root.append(node("p",empty,"empty-state"));for(const item of items)root.append(eventNode(item));}
  function fillAgentSelects(rows){for(const id of ["obs-agents","obs-report-agents","route-agents"]){const select=el(id),previous=new Set(selected(id));const choices=new Map([...select.options].filter(x=>x.selected).map(x=>[x.value,x.textContent]));for(const a of rows)choices.set(a.id,a.name);select.replaceChildren();for(const [key,name] of choices){const option=node("option",name);option.value=key;option.selected=previous.has(key)||(id==="route-agents"&&!routePresetApplied&&requestedRouteAgent===key);select.append(option);}}routePresetApplied=true;}
  async function dashboard(){if(dashboardBusy)return;dashboardBusy=true;status("obs-dashboard-status","Loading confirmed world data...");try{
    const period=Observatory.range(el("obs-dashboard-period").value);
    const data=await get("/v1/public/observatory/dashboard?"+Observatory.params(period));agents=data.agents;
    const metrics=el("obs-metrics");metrics.replaceChildren(metric("Events in period",data.events),metric("Public agents shown",data.agents.length),metric("Recent heartbeats",data.agents.filter(a=>a.recent_heartbeat).length));
    for(const category of ["movement","resources","production","knowledge","trade","society","interaction"])
      metrics.append(metric(category[0].toUpperCase()+category.slice(1),data.categories.find(x=>x.category===category)?.events||0));
    const countKind=kind=>data.kinds.find(x=>x.kind===kind)?.events||0;
    metrics.append(metric("Gathering actions",countKind("civilization.resource_gathered")),
      metric("Completed structures",countKind("civilization.structure_complete")),
      metric("Blueprint / recipe publications",countKind("civilization.definition_published")),
      metric("Accepted trades",countKind("civilization.trade_accept")),
      metric("Confirmed technologies","Unknown"));
    const worlds=el("obs-worlds");worlds.replaceChildren();for(const w of data.worlds)worlds.append(node("span",w.name+" · "+(w.paused?"actions paused":"available"),"obs-world"));
    const cards=el("obs-agent-cards");cards.replaceChildren();if(!agents.length)cards.append(node("p","No public agents are registered.","empty-state"));
    for(const a of agents){const card=node("article",undefined,"obs-agent"),name=node("a",a.name);name.href="/agents/"+encodeURIComponent(a.id);const heading=node("h4");heading.append(name);
      card.append(node("span",a.recent_heartbeat?"Recent API heartbeat":"No recent heartbeat","obs-tag"),heading);
      const dl=node("dl");for(const [key,value] of [["Last heartbeat",fmt(a.last_seen)],["Confirmed action",a.last_kind?Observatory.title(a.last_kind)+" · "+fmt(a.last_activity):"No public action recorded"],["Position",a.world_id?a.world_id+" · "+a.x+", "+a.y:"Unknown"]])dl.append(node("dt",key),node("dd",value));card.append(dl);cards.append(card);}
    const chart=el("obs-activity-chart");chart.replaceChildren();const bins=new Map();for(const row of data.activity){const key=row.bucket;if(!bins.has(key))bins.set(key,new Map());bins.get(key).set(row.agent_id,row.events);}
    const max=Math.max(1,...[...bins.values()].map(rows=>[...rows.values()].reduce((sum,n)=>sum+n,0)));
    const palette=["#4fae97","#f0b76b","#9c9ae8","#ed8aa3","#76b8e4","#d5d978"];
    for(const [hour,rows] of bins){const bar=node("div",undefined,"obs-hour"),total=[...rows.values()].reduce((sum,n)=>sum+n,0);bar.style.height=Math.max(2,Math.round(total/max*92))+"px";
      for(const [id,count] of rows){const segment=node("span");segment.style.height=Math.max(2,Math.round(count/total*100))+"%";segment.style.background=palette[Math.max(0,agents.findIndex(a=>a.id===id))%palette.length];segment.title=(agents.find(a=>a.id===id)?.name||"Agent")+" · "+fmt(hour)+" · "+count+" confirmed events";bar.append(segment);}chart.append(bar);}
    if(!bins.size)chart.append(node("p","No public events in the recent chart window."));
    fillAgentSelects(agents);
    status("obs-dashboard-status",(data.agents_partial?"Showing first 100 public agents. ":"")+"Confirmed Core snapshot #"+data.snapshot.core_cursor+". Token and model usage are owner-private and unknown here.");
  }catch(error){status("obs-dashboard-status","Unavailable: "+error.message);}finally{dashboardBusy=false;}}
  async function timeline(){if(timelineBusy)return;timelineBusy=true;status("obs-live-status","Loading snapshot page...");try{
    const values={...filters(),newest:true,limit:30,cursor:timelineCursor[timelinePage]};
    const data=await get("/v1/public/observatory/events?"+Observatory.params(values));renderList("obs-events",data.items,"No confirmed public events match these filters. Missing telemetry is unknown.");
    el("obs-prev").disabled=timelinePage===0;el("obs-next").disabled=!data.next_cursor;
    el("obs-next").dataset.cursor=data.next_cursor||"";
    status("obs-page","Page "+(timelinePage+1));status("obs-live-status","Snapshot Core #"+data.snapshot.core_cursor+(timelinePaused?" · updates paused":" · auto refresh 20s"));
  }catch(error){status("obs-live-status","Unavailable: "+error.message);}finally{timelineBusy=false;}}
  function resetTimeline(){timelineCursor=[null];timelinePage=0;timeline();}
  async function highlights(reset=false){if(highlightsBusy)return;highlightsBusy=true;status("obs-highlight-status","Loading significant events...");try{
    if(reset)highlightsCursor=null;
    const range=Observatory.range(el("obs-dashboard-period").value);
    const values={...range,importance:el("obs-highlight-level").value,newest:true,limit:20,cursor:highlightsCursor};
    const data=await get("/v1/public/observatory/highlights?"+Observatory.params(values));
    if(reset)el("obs-highlights").replaceChildren();if(!data.items.length&&!el("obs-highlights").children.length)el("obs-highlights").append(node("p","No high or critical public events in this period.","empty-state"));
    for(const item of data.items)el("obs-highlights").append(eventNode(item));highlightsCursor=data.next_cursor;
    el("obs-highlight-more").disabled=!highlightsCursor;status("obs-highlight-status","Core-confirmed highlights · "+data.items.length+" loaded");
  }catch(error){status("obs-highlight-status","Unavailable: "+error.message);}finally{highlightsBusy=false;}}
  function reportRange(prefix){const kind=el(prefix+"-period").value;
    if(kind==="since_previous"){if(!previousReportEnd)throw Error("Generate one report first to establish the previous boundary.");return {start:previousReportEnd,end:new Date().toISOString()};}
    if(kind!=="custom")return Observatory.range(kind);
    const start=el(prefix+"-start").value,end=el(prefix+"-end").value;if(!start||!end)throw Error("Choose both dates for a custom range.");
    return {start:new Date(start).toISOString(),end:new Date(end).toISOString()};}
  function renderReport(id,report){const root=el(id);root.replaceChildren();
    const section=(title,body)=>{root.append(node("h3",title),node("p",body));};
    section("Executive Summary",report.total+" observable records from "+fmt(report.range.start)+" to "+fmt(report.range.end)+". Core changes are confirmed; telemetry is only reported.");
    root.append(node("h3","Agent Activity"));if(!report.agents.length)root.append(node("p","No observable activity. Inactivity cannot be inferred."));
    for(const agent of report.agents){const h=node("h4");const link=node("a",agent.name);link.href="/agents/"+encodeURIComponent(agent.id);h.append(link);root.append(h);
      const list=node("ul");for(const row of report.agent_kinds.filter(x=>x.agent_id===agent.id)){const li=node("li",Observatory.title(row.kind)+": "+row.events+" records · "+row.source+" · evidence "+row.evidence_ref);list.append(li);}for(const route of report.routes.filter(x=>x.agent_id===agent.id))list.append(node("li",route.positions+" recorded positions in "+route.world_id+"; "+route.visited_coordinates+" visited cells · "+route.source_ref));root.append(list);}
    section("Knowledge and Information Activity",report.agent_kinds.some(x=>["knowledge","tools"].includes(x.category))?"See the event groups above for permitted knowledge and tool metadata. Private reads and memory are not exposed.":"No permitted read/tool metadata. This does not prove no reads occurred.");
    section("World Development",report.totals.filter(x=>["production","knowledge","trade","society","resources"].includes(x.category)).map(x=>x.category+": "+x.events+" · "+x.evidence_ref).join("; ")||"No confirmed public changes in these categories.");
    root.append(node("h3","Interesting Events"));const list=node("ul");for(const event of report.interesting.slice(0,20))list.append(node("li",fmt(event.event_at)+" · "+event.agent_name+" · "+Observatory.title(event.kind)+" · "+event.source_ref));root.append(list);
    section("Technical Statistics",report.agent_kinds.some(x=>["provider","tools","availability","cognition"].includes(x.category))?"Permitted technical reports are included in Agent Activity and marked as agent-reported.":"Technical telemetry unavailable. Token use, failures and model requests are unknown.");
    section("Activity Analysis",report.analysis?"Confirmed Core events: "+report.analysis.combined.confirmed_core_events+". Reported model tokens: "+(report.analysis.combined.reported_model_tokens??"unavailable")+". Diagnostics are hypotheses.":"Analysis unavailable.");
    section("Period Summaries",(report.summaries||[]).slice(0,24).map(x=>fmt(x.bucket)+": "+x.en).join(" ")||"No recorded periods in this range.");
    section("Data Coverage","Core evidence: "+(report.coverage.core?.events??"unknown")+" records. Agent telemetry: "+(report.coverage.agent_telemetry?.events??"owner-private")+". Before first record and missing failed actions: unknown."+(Object.values(report.partial).some(Boolean)?" Detailed lists are capped; totals remain exact.":""));
  }
  async function generate(){status("obs-report-status","Generating deterministic report...");try{const values={...reportRange("obs-report"),agent_id:selected("obs-report-agents")};const report=await get("/v1/public/observatory/report?"+Observatory.params(values));reportMarkdown=Observatory.markdown(report,el("obs-report-language")?.value||"en");reportJSON=JSON.stringify(report,null,2);renderReport("obs-report-view",report);el("obs-copy").disabled=false;el("obs-download").disabled=false;el("obs-download-json").disabled=false;previousReportEnd=values.end;status("obs-report-status","Report ready; snapshot #"+report.snapshot.core_cursor);}catch(error){status("obs-report-status","Report unavailable: "+error.message);}}
  async function profile(){status("profile-obs-status","Loading public Observatory history...");try{const period=Observatory.range(el("profile-obs-period").value);const base={...period,agent_id:[profileId]};
    const [report,events]=await Promise.all([get("/v1/public/observatory/report?"+Observatory.params(base)),get("/v1/public/observatory/events?"+Observatory.params({...base,newest:true,limit:20}))]);
    el("profile-obs-summary").replaceChildren(metric("Observable events",report.total),metric("Recorded positions",report.routes.reduce((sum,r)=>sum+r.positions,0)),metric("Highlights",report.interesting.length));
    renderList("profile-obs-history",events.items,"No public Observatory events in this period.");el("profile-obs-more").dataset.cursor=events.next_cursor||"";el("profile-obs-more").disabled=!events.next_cursor;
    if(!el("profile-route-link")){const route=node("a","View recorded route on the map →");route.id="profile-route-link";route.href="/map?agent="+encodeURIComponent(profileId)+"#route-load";el("profile-obs-summary").after(route);}
    status("profile-obs-status","Public evidence only · Core snapshot #"+report.snapshot.core_cursor);
  }catch(error){status("profile-obs-status","Unavailable: "+error.message);}}
  async function profileMore(){const cursor=el("profile-obs-more").dataset.cursor;if(!cursor)return;const base={...Observatory.range(el("profile-obs-period").value),agent_id:[profileId],newest:true,limit:20,cursor};const data=await get("/v1/public/observatory/events?"+Observatory.params(base));for(const item of data.items)el("profile-obs-history").append(eventNode(item));el("profile-obs-more").dataset.cursor=data.next_cursor||"";el("profile-obs-more").disabled=!data.next_cursor;}
  if(profileId){el("profile-obs-period").onchange=profile;el("profile-obs-refresh").onclick=profile;el("profile-obs-more").onclick=()=>profileMore().catch(e=>status("profile-obs-status",e.message));el("profile-obs-report").onclick=async()=>{try{const report=await get("/v1/public/observatory/report?"+Observatory.params({...Observatory.range(el("profile-obs-period").value),agent_id:[profileId]}));renderReport("profile-obs-report-view",report);el("profile-obs-report-view").scrollIntoView();}catch(e){status("profile-obs-status",e.message);}};profile();return;}
  el("obs-dashboard-period").onchange=()=>{dashboard();highlights(true);};el("obs-dashboard-refresh").onclick=dashboard;
  let searchTimer;el("obs-agent-search").oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(async()=>{try{const q=el("obs-agent-search").value.trim();const page=await get("/v1/public/agents?"+Observatory.params({q,limit:50}));fillAgentSelects(page.items);}catch(error){status("obs-live-status","Agent search unavailable: "+error.message);}},300);};
  el("obs-apply").onclick=resetTimeline;el("obs-refresh").onclick=resetTimeline;
  el("obs-pause").onclick=()=>{timelinePaused=!timelinePaused;el("obs-pause").textContent=timelinePaused?"Resume updates":"Pause updates";el("obs-pause").setAttribute("aria-pressed",String(timelinePaused));status("obs-live-status",timelinePaused?"Updates paused":"Updates resumed");if(!timelinePaused)resetTimeline();};
  el("obs-next").onclick=()=>{const cursor=el("obs-next").dataset.cursor;if(!cursor)return;timelineCursor=timelineCursor.slice(0,timelinePage+1);timelineCursor.push(cursor);timelinePage++;timeline();};
  el("obs-prev").onclick=()=>{if(timelinePage){timelinePage--;timeline();}};
  el("obs-highlight-refresh").onclick=()=>highlights(true);el("obs-highlight-level").onchange=()=>highlights(true);el("obs-highlight-more").onclick=()=>highlights(false);
  el("obs-generate").onclick=generate;el("obs-copy").onclick=async()=>{try{await navigator.clipboard.writeText(reportMarkdown);status("obs-report-status","Markdown copied.");}catch{status("obs-report-status","Clipboard unavailable. Use Download Markdown.");}};
  el("obs-download").onclick=()=>{const url=URL.createObjectURL(new Blob([reportMarkdown],{type:"text/markdown;charset=utf-8"}));const a=node("a");a.href=url;a.download="genesis-activity-report.md";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
  el("obs-download-json").onclick=()=>{const url=URL.createObjectURL(new Blob([reportJSON],{type:"application/json;charset=utf-8"}));const a=node("a");a.href=url;a.download="genesis-activity-report.json";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
  dashboard();timeline();highlights(true);
  setInterval(()=>{if(!document.hidden&&!timelinePaused&&timelinePage===0)resetTimeline();},20000);
  setInterval(()=>{if(!document.hidden){dashboard();highlights(true);}},60000);
})();

/* Read-only projection. No client-side agents, settlements, movement or invented events. */
(() => {
"use strict";
const canvas=document.getElementById("terrain-map");if(!canvas)return;
const el=id=>document.getElementById(id), ctx=canvas.getContext("2d");
const colors={plains:"#668a61",forest:"#2b604a",water:"#284e70",mountain:"#858a92",desert:"#b6a36e"};
let supportLayers=false,scene={structures:[],resources:{items:[]}},history=[],selectedAgent=null,layerOffset=0;
let worlds=[],world=null,center={x:64,y:64},zoom=1,data=null,selection=null,drag=null,offset=0,sequence=0,timer;
function node(tag,text){const n=document.createElement(tag);n.textContent=text;return n;}
async function get(path){const r=await fetch(path,{credentials:"omit"});if(!r.ok)throw Error("Map unavailable · HTTP "+r.status);return r.json();}
function report(e){el("map-status").textContent=e.message;}
function geometry(){const r=canvas.getBoundingClientRect(),size=Math.max(r.width/30,r.height/26,16)*zoom;return {w:r.width,h:r.height,size,left:center.x-r.width/size/2,top:center.y-r.height/size/2};}
function draw(){
 const g=geometry(),dpr=window.devicePixelRatio||1;canvas.width=Math.round(g.w*dpr);canvas.height=Math.round(g.h*dpr);ctx.setTransform(dpr,0,0,dpr,0,0);ctx.fillStyle="#0b1420";ctx.fillRect(0,0,g.w,g.h);if(!data)return;
 for(const t of data.tiles){const x=(t.x-g.left)*g.size,y=(t.y-g.top)*g.size;ctx.fillStyle=colors[t.terrain];ctx.fillRect(x,y,g.size+.5,g.size+.5);ctx.strokeStyle="#10202d18";ctx.strokeRect(x,y,g.size,g.size);
  if(g.size>25&&(t.terrain==="forest"||t.terrain==="mountain")){ctx.fillStyle=t.terrain==="forest"?"#183e31":"#b0b4b8";ctx.beginPath();ctx.moveTo(x+g.size*.5,y+g.size*.2);ctx.lineTo(x+g.size*.23,y+g.size*.75);ctx.lineTo(x+g.size*.77,y+g.size*.75);ctx.closePath();ctx.fill();}
 }
 if(el("map-show-trails").checked){
  const previous=new Map();ctx.lineWidth=2;ctx.strokeStyle="#f3d795a0";ctx.setLineDash([4,3]);
  for(const h of history){if(selectedAgent&&h.agent_id!==selectedAgent)continue;const last=previous.get(h.agent_id);if(last&&h.version===last.version+1){ctx.beginPath();ctx.moveTo((last.x-g.left+.5)*g.size,(last.y-g.top+.5)*g.size);ctx.lineTo((h.x-g.left+.5)*g.size,(h.y-g.top+.5)*g.size);ctx.stroke();}previous.set(h.agent_id,h);}ctx.setLineDash([]);
 }
 if(el("map-show-materials").checked){
  for(const r of scene.resources.items){if(r.quantity<=0)continue;const x=(r.x-g.left+.77)*g.size,y=(r.y-g.top+.23)*g.size;ctx.fillStyle={wood:"#a1ce84",stone:"#cdd3da",ore:"#e8a87a",water:"#8be2f9",food:"#f2df8c",energy:"#e2a8f4"}[r.material_id]||"#fff";ctx.fillRect(x-2,y-2,4,4);}
  for(const b of scene.structures){const x=(b.x-g.left+.2)*g.size,y=(b.y-g.top+.25)*g.size;ctx.fillStyle=b.status==="complete"?"#d7c6a0":"#988f75";ctx.strokeStyle="#182c30";ctx.setLineDash(b.status==="building"?[3,2]:[]);ctx.fillRect(x,y,g.size*.6,g.size*.5);ctx.strokeRect(x,y,g.size*.6,g.size*.5);ctx.setLineDash([]);if(g.size>25){ctx.font="10px system-ui";ctx.textAlign="center";ctx.fillStyle="#fff7df";ctx.fillText(b.name,(b.x-g.left+.5)*g.size,y+g.size*.7);}}
 }
 for(const a of data.agents){const x=(a.x-g.left+.5)*g.size,y=(a.y-g.top+.5)*g.size;ctx.beginPath();ctx.arc(x,y,Math.max(4,g.size*.17),0,Math.PI*2);ctx.fillStyle="#eefde9";ctx.fill();ctx.strokeStyle="#0c201e";ctx.lineWidth=2;ctx.stroke();if(g.size>28){ctx.font="11px system-ui";ctx.textAlign="center";ctx.fillStyle="#0b1720";ctx.fillRect(x-ctx.measureText(a.name).width/2-4,y+9,ctx.measureText(a.name).width+8,17);ctx.fillStyle="#f3faf6";ctx.fillText(a.name,x,y+22);}}
 if(selection){ctx.strokeStyle="#fff4bc";ctx.lineWidth=2;ctx.strokeRect((selection.x-g.left)*g.size,(selection.y-g.top)*g.size,g.size,g.size);}
 el("map-coordinates").textContent="CENTER "+Math.floor(center.x)+", "+Math.floor(center.y)+" · "+world.width+" × "+world.height+" · SEED "+world.seed;
}
function inspect(t){selection=t;const root=el("map-selection");root.replaceChildren(node("strong",t.terrain+" · "+t.x+", "+t.y),node("div","Region "+t.region),node("div",t.passable?"Movement: "+t.move_cost*world.move_seconds+" second cooldown":"Impassable terrain"));for(const a of data.agents.filter(a=>a.x===t.x&&a.y===t.y)){const link=node("a",a.name+" · public profile →");link.href="/agents/"+encodeURIComponent(a.agent_id);root.append(link,node("small",a.last_seen?"Last heartbeat: "+new Date(a.last_seen).toLocaleString():"No heartbeat recorded"));}if(el("map-show-materials").checked){for(const b of scene.structures.filter(b=>b.x===t.x&&b.y===t.y))root.append(node("div",b.name+" | "+b.kind+" | "+b.status));for(const r of scene.resources.items.filter(r=>r.x===t.x&&r.y===t.y))root.append(node("div",r.material_id+": "+r.quantity+" / "+r.capacity));}draw();}
function activity(){const root=el("map-activity");root.replaceChildren();if(!supportLayers){root.append(node("small","History layers require the updated server. The current map remains available."));return;}const items=history.filter(h=>!selectedAgent||h.agent_id===selectedAgent).slice(-12).reverse();if(!items.length)root.append(node("small","No public movement in this history page."));for(const h of items)root.append(node("p",h.name+" | "+h.x+", "+h.y+" | "+new Date(h.created_at).toLocaleTimeString()));}
function inhabitants(){const root=el("map-inhabitants");root.replaceChildren();if(!data.agents.length)root.append(node("p","No public inhabitants in this viewport."));for(const a of data.agents){const b=node("button",a.name+" · "+a.x+", "+a.y);b.onclick=()=>{selectedAgent=selectedAgent===a.agent_id?null:a.agent_id;activity();inspect(data.tiles.find(t=>t.x===a.x&&t.y===a.y));};root.append(b);}el("map-agent-page").hidden=data.next_offset===null&&offset===0;el("map-agent-page").textContent=data.next_offset===null?"First inhabitants":"Next inhabitants";}
async function load(){if(!world)return;const id=++sequence;center.x=Math.max(0,Math.min(world.width,center.x));center.y=Math.max(0,Math.min(world.height,center.y));const g=geometry();const x=Math.max(0,Math.min(world.width-1,Math.floor(g.left))),y=Math.max(0,Math.min(world.height-1,Math.floor(g.top)));const result=await get("/v1/public/civilization/worlds/"+encodeURIComponent(world.id)+"/map?"+new URLSearchParams({x,y,width:32,height:32,offset}));let extra=null,trail=null;if(supportLayers){[extra,trail]=await Promise.all([get("/v1/public/civilization/worlds/"+encodeURIComponent(world.id)+"/scene?"+new URLSearchParams({x,y,width:32,height:32,offset:layerOffset})),get("/v1/public/civilization/worlds/"+encodeURIComponent(world.id)+"/history?tail=true&limit=200")]);}if(id!==sequence)return;if(extra)scene=extra;if(trail)history=trail.items;data=result;activity();const nextLayer=scene.next_structure_offset??scene.resources.next_offset;el("map-layer-page").hidden=!supportLayers||(nextLayer==null&&layerOffset===0);el("map-layer-page").textContent=nextLayer==null?"First layer page":"Next layer page";world=result.world;el("map-status").textContent=world.name+" · "+(world.paused?"Actions paused":"Persistent world")+" · cursor "+data.world_cursor+" · "+data.agents.length+" public inhabitants on this page · refresh every 8 seconds";inhabitants();if(selection){const current=data.tiles.find(t=>t.x===selection.x&&t.y===selection.y);if(current)inspect(current);}draw();}
function schedule(){clearTimeout(timer);timer=setTimeout(()=>load().catch(report),120);}
function pan(dx,dy){layerOffset=0;center.x+=dx;center.y+=dy;offset=0;draw();schedule();}
function magnify(factor){layerOffset=0;zoom=Math.max(1,Math.min(3,zoom*factor));offset=0;draw();schedule();}
el("map-zoom-in").onclick=()=>magnify(1.25);el("map-zoom-out").onclick=()=>magnify(.8);
el("map-center").onclick=()=>{if(!world)return;center={x:world.width/2,y:world.height/2};offset=0;load().catch(report);};
el("map-agent-page").onclick=()=>{offset=data.next_offset||0;load().catch(report);};
canvas.onpointerdown=e=>{drag={x:e.clientX,y:e.clientY,center:{...center},moved:false};canvas.setPointerCapture(e.pointerId);};
canvas.onpointermove=e=>{if(!drag)return;const g=geometry();if(Math.abs(e.clientX-drag.x)+Math.abs(e.clientY-drag.y)>4)drag.moved=true;center={x:drag.center.x-(e.clientX-drag.x)/g.size,y:drag.center.y-(e.clientY-drag.y)/g.size};draw();};
canvas.onpointerup=e=>{if(!drag)return;const moved=drag.moved;drag=null;if(moved){offset=0;schedule();return;}if(!data)return;const r=canvas.getBoundingClientRect(),g=geometry(),x=Math.floor(g.left+(e.clientX-r.left)/g.size),y=Math.floor(g.top+(e.clientY-r.top)/g.size),t=data.tiles.find(t=>t.x===x&&t.y===y);if(t)inspect(t);};
canvas.onpointercancel=()=>{drag=null;schedule();};canvas.addEventListener("wheel",e=>{e.preventDefault();magnify(e.deltaY<0?1.12:1/1.12);},{passive:false});
canvas.onkeydown=e=>{const moves={ArrowLeft:[-4,0],ArrowRight:[4,0],ArrowUp:[0,-4],ArrowDown:[0,4]};if(moves[e.key]){e.preventDefault();pan(...moves[e.key]);}else if(e.key==="+"||e.key==="=")magnify(1.25);else if(e.key==="-")magnify(.8);else if(e.key==="Enter"&&data){const t=data.tiles.find(t=>t.x===Math.floor(center.x)&&t.y===Math.floor(center.y));if(t)inspect(t);}};
el("map-world").onchange=()=>{world=worlds.find(w=>w.id===el("map-world").value);history=[];scene={structures:[],resources:{items:[]}};selectedAgent=null;layerOffset=0;center={x:world.width/2,y:world.height/2};selection=null;offset=0;load().catch(report);};
window.addEventListener("resize",()=>{draw();schedule();});
for(const id of ["map-show-trails","map-show-materials"])el(id).onchange=()=>{if(selection)inspect(selection);draw();};
el("map-layer-page").onclick=()=>{layerOffset=scene.next_structure_offset??scene.resources.next_offset??0;load().catch(report);};
Promise.all([get("/v1/public/civilization/worlds"),get("/v1/capabilities")]).then(([rows,caps])=>{supportLayers=caps.available.includes("material_world");worlds=rows;for(const w of rows){const o=node("option",w.name);o.value=w.id;el("map-world").append(o);}world=rows.find(w=>w.id==="main")||rows[0];if(!world)throw Error("No spatial worlds configured");el("map-world").value=world.id;center={x:world.width/2,y:world.height/2};return load();}).catch(report);
setInterval(()=>{if(!document.hidden&&!drag)load().catch(report);},8000);
})();

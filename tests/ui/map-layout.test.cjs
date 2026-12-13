/* Shared map boot on both served layouts, without a browser dependency. */
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');

const script=fs.readFileSync('genesis/static/map.js','utf8');
const world={id:'main',name:'Test world',width:128,height:128,seed:'local',paused:false,move_seconds:1};
const required=['route-load','route-more','route-play','route-pause','route-speed','route-agents','route-start','route-end','route-status','route-legend','route-positions'];

function node(tag='div'){
  return {tagName:tag.toUpperCase(),children:[],style:{},value:'',checked:true,hidden:false,textContent:'',
    append(...items){this.children.push(...items);},
    prepend(...items){this.children.unshift(...items);},
    replaceChildren(...items){this.children=items;},
    addEventListener(){},setPointerCapture(){},
    getBoundingClientRect(){return {width:320,height:260,left:0,top:0};},
    querySelector(){return null;},
    get selectedOptions(){return this.children.filter(item=>item.selected);}};
}

async function boot(page){
  const html=fs.readFileSync('genesis/static/'+page,'utf8');
  assert(html.includes('/static/observatory.css'));
  const ids=new Set([...html.matchAll(/\bid="([^"]+)"/g)].map(match=>match[1]));
  for(const id of required)assert(ids.has(id),`${page} lacks ${id}`);
  assert(ids.has('terrain-map'));
  const elements=new Map([...ids].map(id=>[id,node()]));
  const ctx=new Proxy({}, {get:(_,key)=>key==='measureText'?()=>({width:10}):()=>{}});
  elements.get('terrain-map').getContext=()=>ctx;
  const requests=[];
  const fetch=async path=>{requests.push(String(path));const url=String(path);
    let data;
    if(url==='/v1/public/civilization/worlds')data=[world];
    else if(url==='/v1/capabilities')data={available:[]};
    else if(url.startsWith('/v1/public/agents?'))data={items:[{id:'a'.repeat(32),name:'Test agent'}]};
    else if(url.startsWith('/v1/public/observatory/routes?'))data={items:[],next_cursor:null};
    else if(url.startsWith('/v1/public/observatory/highlights?'))data={items:[],next_cursor:null};
    else if(url.startsWith('/v1/public/civilization/worlds/main/map?'))data={world,tiles:[{x:64,y:64,terrain:'plains',passable:true,move_cost:1,region:'local'}],agents:[],world_cursor:1,next_offset:null};
    else throw Error('Unexpected request: '+url);
    return {ok:true,json:async()=>data};
  };
  const document={getElementById:id=>elements.get(id)||null,createElement:tag=>node(tag),hidden:false};
  const window={devicePixelRatio:1,addEventListener(){}};
  vm.runInNewContext(script,{document,window,fetch,URLSearchParams,location:{search:'?agent='+ 'a'.repeat(32)},
    setInterval(){},clearInterval(){},setTimeout(){},clearTimeout(){},Date,Number,Math,Map,Set}, {filename:'map.js'});
  for(let i=0;i<8&&!elements.get('map-status').textContent.includes('Test world');i++)await new Promise(setImmediate);
  assert.match(elements.get('map-status').textContent,/Test world.*cursor 1/);
  assert.equal(typeof elements.get('route-load').onclick,'function');
  assert.equal(typeof elements.get('route-play').onclick,'function');
  return {elements,requests};
}

test('standalone /map boots, exposes route controls and loads public agent choices',async()=>{
  const result=await boot('map.html');
  assert(result.requests.some(path=>path.startsWith('/v1/public/agents?')));
  assert.equal(result.elements.get('route-agents').selectedOptions[0].value,'a'.repeat(32));
  await result.elements.get('route-load').onclick();
  assert.match(result.elements.get('route-status').textContent,/0 recorded positions/);
  assert(result.requests.some(path=>path.startsWith('/v1/public/observatory/routes?')));
});

test('embedded homepage map boots with the same route controls',async()=>{
  const result=await boot('observer.html');
  assert(!result.requests.some(path=>path.startsWith('/v1/public/agents?')));
  await result.elements.get('route-load').onclick();
  assert.match(result.elements.get('route-status').textContent,/0 recorded positions/);
});

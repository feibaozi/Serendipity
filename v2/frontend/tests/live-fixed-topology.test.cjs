const assert=require('node:assert/strict');
const path=require('node:path');
const Module=require('node:module');
const {test,before}=require('node:test');
const {build}=require('rolldown');
let projection;
before(async()=>{
  const filename=path.resolve(__dirname,'../src/components/workbench/liveProjection.ts');
  const result=await build({input:filename,write:false,output:{format:'cjs',codeSplitting:false}});
  const mod=new Module(filename,module);mod._compile(result.output[0].code,filename);projection=mod.exports;
});
function catalog(){return {contract:'news_live_topology_v1',nodes:[],edges:['source','navigation','recall','screening'].map(stage=>({stage})),recall_channels:['name','business','vector_raw','vector_event'].map(id=>({id,independent_timing:false})),collection:{sources:null},resources:{p:{kind:'account_pool',provider:'fixture',capacity:2,capacity_status:'known',registration_status:'current_execution',stages:['source','navigation'],accounts:[{account_alias:'A',capacity:2}]}}};}
function article(activities){return [{news_id:'n',title:'fixture',state:'running',activities}];}

test('idle configured slots persist and exact runtime aliases place dots without growing catalog',()=>{
  const t=catalog();t.resources.p.registration_status='configured';t.runtime_pool_aliases={runtime:'p'};
  assert.equal(projection.lanesFor(t,'source').length,3);
  const a={s:{stage:'source',state:'running'},h:{stage:'http',state:'running',parent_activity_id:'s',pool_id:'runtime',account_alias:'A',request_slot:2}};
  assert.equal(projection.projectPoints(t,article(a),{})[0].lane,JSON.stringify(['p','A',2]));
  a.h.pool_id='stale';assert.equal(projection.projectPoints(t,article(a),{})[0].unbound,true);
  assert.equal(projection.lanesFor(t,'source').length,3);
});
test('fixed lanes are catalog-only; shared pool projections do not change resource definitions',()=>{
  const t=catalog(),before=JSON.stringify(t);
  assert.equal(projection.lanesFor(t,'source').length,3);
  assert.equal(projection.lanesFor(t,'navigation').length,3);
  assert.equal(Object.keys(t.resources).length,1);
  projection.projectPoints(t,article({s:{stage:'source',state:'running'}}),{});
  assert.equal(JSON.stringify(t),before);
});
test('unknown, previous-generation and disabled capacities do not create physical slots',()=>{
  for(const edit of [r=>r.registration_status='previous_observation',r=>r.configured_enabled=false,r=>r.capacity_status='unknown',r=>r.accounts[0].capacity=null]){
    const t=catalog();edit(t.resources.p);assert.equal(projection.lanesFor(t,'source').length,1);
  }
  assert.equal(projection.lanesFor(catalog(),'screening').length,1);
});
test('four recall channels remain logical and do not receive invented dots',()=>{
  const t=catalog();assert.equal(projection.lanesFor(t,'recall').filter(l=>l.kind==='logical').length,4);
  const points=projection.projectPoints(t,article({r:{stage:'recall',state:'running'}}),{});
  assert.equal(points[0].lane,'summary');
});
test('leased capacity without HTTP stays waiting; explicit HTTP binds exact slot',()=>{
  const t=catalog(),a={s:{stage:'source',state:'running'},l:{stage:'account',state:'running',parent_activity_id:'s',pool_id:'p',account_alias:'A',request_slot:2}};
  let points=projection.projectPoints(t,article(a),{});
  assert.equal(points.length,1);assert.equal(points[0].state,'waiting');
  a.h={stage:'http',state:'running',parent_activity_id:'s',lease_id:'l',pool_id:'p',account_alias:'A',request_slot:2};
  points=projection.projectPoints(t,article(a),{});
  assert.equal(points.length,1);assert.equal(points[0].state,'running');
  assert.equal(points[0].lane,JSON.stringify(['p','A',2]));
});
test('slot numbers outside known capacity stay in unbound summary; no guessed lanes',()=>{
  const t=catalog(),a={s:{stage:'source',state:'running'},l:{stage:'account',state:'waiting',parent_activity_id:'s',pool_id:'p',account_alias:'A',request_slot:99}};
  const [point]=projection.projectPoints(t,article(a),{});
  assert.equal(point.lane,'summary');assert.equal(point.unbound,true);
  assert.equal(projection.lanesFor(t,'source').length,3);
});
test('packet ancestry suppresses only its actual screening parent, preserving distinct work',()=>{
  const a={s:{stage:'screening',state:'running'},s2:{stage:'screening',state:'running'},w:{stage:'worker',state:'running',parent_activity_id:'s'},p:{stage:'screening_packet',state:'running',parent_activity_id:'w',operations:['horizontal','vertical']},l:{stage:'account',state:'waiting',parent_activity_id:'p'}};
  const points=projection.projectPoints(catalog(),article(a),{});
  assert.equal(points.length,2);assert.ok(points.some(p=>p.detail.includes('横向')));
});
test('same account alias and slot in two different pools cannot collide',()=>{
  const t=catalog();t.resources.q={...t.resources.p};
  const slots=projection.lanesFor(t,'source').filter(l=>l.kind==='slot');
  assert.equal(new Set(slots.map(l=>l.id)).size,4);
});
test('32 configured slots remain present with no activities; activity slot maxima cannot resize catalog',()=>{
  const t=catalog();t.resources.p.capacity=32;t.resources.p.accounts[0].capacity=32;
  const fixed=projection.lanesFor(t,'source');
  assert.equal(fixed.filter(l=>l.kind==='slot').length,32);
  projection.projectPoints(t,article({s:{stage:'source',state:'running'},a:{stage:'account',state:'waiting',parent_activity_id:'s',pool_id:'p',account_alias:'A',request_slot:64}}),{});
  assert.deepEqual(projection.lanesFor(t,'source'),fixed);
});

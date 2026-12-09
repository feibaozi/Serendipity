const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test, before } = require('node:test');
const { build } = require('rolldown');
const source=fs.readFileSync(path.resolve(__dirname,'../src/main.tsx'),'utf8');
let code;
before(async()=>{
  const text=['refreshHistoryQuality','invalidateHistoryQuality'].map(name=>source.match(new RegExp(`^  function ${name}\\([\\s\\S]*?^  }`,'m'))[0]).join('\n');
  const result=await build({input:'handlers.ts',write:false,plugins:[{name:'test',resolveId:id=>id,load:()=>`${text}\nglobalThis.run=refreshHistoryQuality;globalThis.invalidate=invalidateHistoryQuality;`}],output:{format:'iife'}});
  code=result.output[0].code;
});
function harness(){
  const s={historyQualityRequest:{current:{running:false,revision:0}},calls:[]};
  for(const name of ['fetchHistoryQualityOverview','fetchMarketContextQuality','fetchCoverageGapJobs']) s[name]=()=>new Promise((resolve,reject)=>s.calls.push({name,resolve,reject}));
  for(const name of ['HistoryQualityLoading','HistoryQualityError','HistoryQuality','HistoryCoverage','MarketContextQuality','CoverageGapJobs']) s['set'+name]=v=>s[name]=v;
  vm.runInNewContext(code,s); return s;
}
const settle=()=>new Promise(r=>setImmediate(r));
function resolve(s){s.calls[0].resolve({ok:true,data:{coverage_matrix:{tables:['one']}}});s.calls[1].resolve({ok:true,data:{}});s.calls[2].resolve({ok:true,data:{jobs:[]}});}
test('one explicit audit reuses its matrix and duplicate clicks do not rescan',async()=>{
  const s=harness();s.run();s.run();assert.equal(s.calls.length,3);resolve(s);await settle();
  assert.equal(s.HistoryCoverage,s.HistoryQuality.coverage_matrix);assert.equal(s.HistoryQualityLoading,false);
});
test('task completion invalidates audit without fetching and rejects an older audit response',async()=>{
  const s=harness();s.run();s.invalidate();assert.equal(s.calls.length,3);resolve(s);await settle();
  assert.equal(s.HistoryQuality,null);assert.equal(s.HistoryCoverage,null);assert.equal(s.HistoryQualityLoading,false);
});
test('failed manual audit reports error and releases request guard',async()=>{
  const s=harness();s.run();s.calls[0].reject(new Error('failed'));await settle();
  assert.equal(s.HistoryQualityError,'failed');assert.equal(s.historyQualityRequest.current.running,false);
});
test('no automatic call sites or retired double-coverage helper remain',()=>{
  assert.equal((source.match(/refreshHistoryQuality\(\)/g)||[]).length,1);
  const client=fs.readFileSync(path.resolve(__dirname,'../src/api/client.ts'),'utf8');
  assert.ok(!client.includes('fetchOfficialHistoryQualityCoverage'));
});

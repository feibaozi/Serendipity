const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test, before } = require('node:test');
const { build } = require('rolldown');
const { parseSync } = require('rolldown/utils');
const source = fs.readFileSync(path.resolve(__dirname, '../src/main.tsx'), 'utf8');
const effects = [];
function visit(node) {
  if (!node || typeof node !== 'object') return;
  if (node.type === 'CallExpression' && node.callee.name === 'useEffect') {
    effects.push(source.slice(node.arguments[0].start, node.arguments[0].end));
  }
  Object.values(node).forEach(v => Array.isArray(v) ? v.forEach(visit) : visit(v));
}
visit(parseSync('main.tsx', source).program);
const boot = effects.find(x => x.includes('fetchHealth()'));
const admin = effects.find(x => x.includes('fetchLatestAudit()') && x.includes('fetchSchedulerStatus()'));
let code;
before(async () => {
  const out = await build({ input: 'startup.ts', write: false, treeshake: false,
    plugins: [{name:'test',resolveId:id=>id, load:()=>`globalThis.boot=${boot};globalThis.admin=${admin};`}],
    output:{format:'iife'} });
  code = out.output[0].code;
});
function harness(view = 'workspace') {
  const state = { view, researchFilters: {domainId:'ai_server'}, loading:{boot:true}, calls:[] };
  for (const name of ['fetchHealth','fetchDomains','fetchLatestAudit','fetchLatestAuditJob','fetchSchedulerStatus','fetchCoverageGapJobs']) {
    state[name] = () => new Promise((resolve,reject) => { state.calls.push({name,resolve,reject}); });
  }
  state.refreshHistoryQuality = () => state.calls.push({name:'quality'});
  for (const name of ['Health','Domains','SelectedDomain','Loading','Error','HistoryQualityError','Audit','Job','PipelineRun','SchedulerRuntime']) {
    const key = name[0].toLowerCase()+name.slice(1);
    state['set'+name] = v => { state[key] = typeof v==='function' ? v(state[key]) : v; };
  }
  vm.runInNewContext(code,state);
  return state;
}
const settle = () => new Promise(resolve=>setImmediate(resolve));
test('domain startup completes even while health is pending; no audit requests', async () => {
  const s=harness(); s.boot();
  s.calls.find(x=>x.name==='fetchDomains').resolve({ok:true,data:[{domain_id:'ai_server'}]});
  await settle();
  assert.equal(s.loading.boot,false);
  assert.equal(s.selectedDomain,'ai_server');
  assert.deepEqual(s.calls.map(x=>x.name),['fetchHealth','fetchDomains']);
});
test('health displays independently and unmounted startup cannot commit', async () => {
  const s=harness(); const cleanup=s.boot();
  s.calls[0].resolve({ok:true}); await settle(); assert.equal(s.health.ok,true);
  cleanup(); s.calls[1].resolve({ok:true,data:[{domain_id:'late'}]}); await settle();
  assert.equal(s.domains,undefined);
});
test('domain failure ends startup and shows a real error',async()=>{
  const s=harness(); s.boot(); s.calls[1].reject(new Error('domains unavailable')); await settle();
  assert.equal(s.loading.boot,false); assert.equal(s.error,'domains unavailable');
});
test('entering admin loads saved task state but never starts a full quality audit',()=>{
  const s=harness(); s.admin(); assert.equal(s.calls.length,0);
  s.view='admin'; s.admin(); assert.ok(s.calls.some(x=>x.name==='fetchSchedulerStatus'));
  assert.ok(!s.calls.some(x=>x.name==='quality'));
});

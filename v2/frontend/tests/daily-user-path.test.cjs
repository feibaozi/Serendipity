const {test,before}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {build}=require('rolldown');
const source=fs.readFileSync(path.join(__dirname,'../src/main.tsx'),'utf8');
const start=source.indexOf('  async function retryPipelineRun()');
const end=source.indexOf('  function startPipelineRun(',start);
let code;
before(async()=>{
  const result=await build({input:'test.ts',write:false,plugins:[{name:'inline',resolveId:id=>id,load:()=>source.slice(start,end)+'\nglobalThis.retry=retryPipelineRun;'}],output:{format:'iife'}});
  code=result.output[0].code;
});
function fixture(accept=true){
  const s={pipelineRun:{run_id:'old',status:'partial',run_type:'daily',config:{profile:'daily_closeout',start_date:'2026-11-03',end_date:'2026-11-03'},task_names:['collect','screen'],summary:{}},pipelineLoading:false,pipelineRetryLock:{current:false},calls:[],messages:[]};
  s.window={confirm:text=>{s.messages.push(text);return accept;}};
  s.setPipelineLoading=value=>s.busy=value;
  s.setError=value=>s.error=value;
  s.setPipelineRun=value=>s.pipelineRun=value;
  s.retrySchedulerRun=id=>new Promise((resolve,reject)=>s.calls.push({id,resolve,reject}));
  s.Error=Error;vm.runInNewContext(code,s);return s;
}
test('cancel shows explicit original scope and sends nothing',async()=>{
 const s=fixture(false);await s.retry();assert.equal(s.calls.length,0);
 for(const part of ['old','2026-11-03','collect','screen','新批次','费用','非仅恢复'])assert.ok(s.messages[0].includes(part));
});
test('synchronous lock blocks duplicate submits and success tracks returned run',async()=>{
 const s=fixture();const first=s.retry();await s.retry();assert.equal(s.calls.length,1);assert.equal(s.busy,true);
 s.calls[0].resolve({ok:true,data:{run_id:'new',status:'queued'}});await first;
 assert.equal(s.pipelineRun.run_id,'new');assert.equal(s.pipelineRun.status,'queued');assert.equal(s.busy,false);assert.equal(s.pipelineRetryLock.current,false);
});
test('failure preserves original run and releases lock for explicit retry',async()=>{
 const s=fixture();const first=s.retry();s.calls[0].reject(new Error('network'));await first;
 assert.equal(s.pipelineRun.run_id,'old');assert.equal(s.error,'network');assert.equal(s.busy,false);
 const next=s.retry();assert.equal(s.calls.length,2);s.calls[1].resolve({ok:false,error:'blocked'});await next;assert.equal(s.pipelineRun.run_id,'old');
});
test('active/succeeded/loading runs are not retried',async()=>{
 for(const status of ['running','queued','succeeded']){const s=fixture();s.pipelineRun.status=status;await s.retry();assert.equal(s.calls.length,0);}
 const s=fixture();s.pipelineLoading=true;await s.retry();assert.equal(s.calls.length,0);
});
test('response without run identity is not adopted',async()=>{
 const s=fixture();const p=s.retry();s.calls[0].resolve({ok:true,data:{}});await p;assert.equal(s.pipelineRun.run_id,'old');assert.ok(s.error);
});
test('retry callback reaches panel and old reload path is removed',()=>{
 const admin=fs.readFileSync(path.join(__dirname,'../src/features/admin/DataSourcesPanel.tsx'),'utf8');
 const panel=fs.readFileSync(path.join(__dirname,'../src/features/admin/HistoryQualityPanel.tsx'),'utf8');
 assert.ok(source.includes('onRetryPipelineRun={retryPipelineRun}'));
 assert.ok(admin.includes('onRetryPipelineRun={onRetryPipelineRun}'));
 assert.ok(panel.includes('retryBusy={pipelineLoading}'));assert.ok(panel.includes('disabled={retryBusy}'));
 assert.ok(!panel.includes('retrySchedulerRun('));
 assert.ok(source.includes('fetchSchedulerRun(pipelineRun.run_id)'));
});

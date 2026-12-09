const assert=require('node:assert/strict');
const path=require('node:path');
const Module=require('node:module');
const {test,before}=require('node:test');
const {build}=require('rolldown');
let receive,merge;
before(async()=>{
  const filename=path.resolve(__dirname,'../src/components/workbench/liveTransitions.ts');
  const result=await build({input:filename,write:false,output:{format:'cjs',codeSplitting:false}});
  const mod=new Module(filename,module);mod._compile(result.output[0].code,filename);receive=mod.exports.receiveTransitions;merge=mod.exports.mergeMotions;
});
const stream=(first,last)=>({contract:'news_transitions_v1',first_sequence:first,last_sequence:last,
  events:Array.from({length:last-first+1},(_,i)=>({sequence:first+i,event_id:'e'+(first+i)})),issues:[]});
test('first observation and reconnect establish baseline without replay',()=>{
  assert.equal(receive(null,'b',stream(1,5),true).events.length,0);
  assert.equal(receive({batch:'b',sequence:1},'b',stream(1,5),false).events.length,0);
});
test('only strictly new contiguous events animate, same snapshot is idempotent',()=>{
  const next=receive({batch:'b',sequence:2},'b',stream(1,4),true);
  assert.deepEqual(next.events.map(e=>e.sequence),[3,4]);
  assert.deepEqual(receive(next.cursor,'b',stream(1,4),true).events,[]);
});
test('gap, rollback and duplicate sequences never invent transitions',()=>{
  for(const s of [stream(4,5),stream(1,1),{...stream(1,4),events:[{sequence:3},{sequence:3}]}]){
    const next=receive({batch:'b',sequence:2},'b',s,true);
    assert.equal(next.gap,true);assert.equal(next.events.length,0);
  }
});
test('new batch or unavailable contract cannot inherit animation history',()=>{
  assert.equal(receive({batch:'a',sequence:1},'b',stream(1,5),true).events.length,0);
  assert.equal(receive({batch:'a',sequence:1},'a',null,true).cursor,null);
  assert.equal(receive(null,'a',{...stream(1,5),contract:'unknown'},true).events.length,0);
});
test('new task state supersedes its stale animation without cancelling another branch',()=>{
  const a={news_id:'n',stage:'shared',work_key:'a',scope:'branch',kind:'hold'};
  const b={...a,work_key:'b'};
  assert.deepEqual(merge([a,b],[{...a,kind:'resolved'}]),[b]);
  assert.deepEqual(merge([a,b],[{...a,kind:'resume'}]),[b,{...a,kind:'resume'}]);
  assert.deepEqual(merge([],[a,{...a,kind:'resume'},{...a,kind:'resolved'}]),[]);
});

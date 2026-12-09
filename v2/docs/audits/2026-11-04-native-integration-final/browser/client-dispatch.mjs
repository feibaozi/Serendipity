import assert from 'node:assert/strict';
import {writeFileSync} from 'node:fs';
import {previewEvidenceKnowledgePatch,acceptEvidenceKnowledgePatch,rejectEvidenceKnowledgePatch} from '../../v2/frontend/src/api/client.ts';
const calls=[];
globalThis.fetch=async(url,init)=>{
  calls.push({url,body:JSON.parse(init.body)});
  return new Response(JSON.stringify({status:'previewed',relation_id:'navresearch_'+'a'.repeat(64),operations:[],conflicts:[],policy:[],preview_only:true,write_performed:false}),{status:200});
};
const relationId='navresearch_'+'a'.repeat(64),vaultPath='D:/test-vault',changeSetId='kb_navigation_'+'a'.repeat(24);
for(const fn of [previewEvidenceKnowledgePatch,acceptEvidenceKnowledgePatch,rejectEvidenceKnowledgePatch]) {
  const result=await fn({relationId,vaultPath,changeSetId});
  assert.equal(result.ok,true);assert.equal(result.error,null);
}
assert.deepEqual(calls.map(call=>call.url),['preview','accept','reject'].map(action=>'/api/v2/text-research/knowledge/'+action));
assert(calls.every(call=>call.body.research_id===relationId&&!('relation_id' in call.body)));
assert.equal(calls[1].body.confirm,true);assert.equal(calls[2].body.confirm,true);
writeFileSync(new URL('./client-dispatch-verification.json',import.meta.url),JSON.stringify({native_queue_actions:3,no_legacy_route:true,no_fallback:true},null,2));
console.log('Native queue preview/accept/reject dispatch passed; no network.');

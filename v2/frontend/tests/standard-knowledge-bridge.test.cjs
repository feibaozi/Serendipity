const assert = require('node:assert/strict');
const path = require('node:path');
const Module = require('node:module');
const fs = require('node:fs');
const { test, before } = require('node:test');
const { build } = require('rolldown');
let api;
before(async () => {
  const filename = path.resolve(__dirname, '../src/api/client.ts');
  const result = await build({ input: filename, write: false, output: { format: 'cjs' } });
  const mod = new Module(filename, module);
  mod.filename = filename;
  mod.paths = Module._nodeModulePaths(path.dirname(filename));
  mod._compile(result.output[0].code, filename);
  api = mod.exports;
});
test('standard relation goes only to the standard preview/decision endpoints', async () => {
  const original = global.fetch;
  const calls = [];
  global.fetch = async (url, init) => {
    calls.push({ url, body: JSON.parse(init.body) });
    return new Response(JSON.stringify({ ok: true, data: {} }), { status: 200 });
  };
  try {
    const params = { relationId: 'stdrel_' + 'a'.repeat(24), vaultPath: 'D:/vault', asOf: '2026-10-27', changeSetId: 'change' };
    await api.previewEvidenceKnowledgePatch(params);
    await api.acceptEvidenceKnowledgePatch(params);
    await api.rejectEvidenceKnowledgePatch(params);
    assert.deepEqual(calls.map(c => c.url), ['preview', 'accept', 'reject'].map(op => `/api/v2/evidence/standard-text-knowledge-patch-${op}`));
    assert.equal(calls[1].body.confirm_write, true);
  } finally { global.fetch = original; }
});

test('shared knowledge uses its real impact ID and never falls back to object relation routes', async () => {
  const original = global.fetch;
  const calls = [];
  global.fetch = async (url,init) => {
    calls.push({url,body:JSON.parse(init.body)});
    return new Response(JSON.stringify({ok:false,error:'fixture'}),{status:200});
  };
  try {
    const params={relationId:'driver_reading_'+'b'.repeat(24)+':0',vaultPath:'D:/vault',
      asOf:'2026-10-28T01:00:00Z',changeSetId:'change'};
    await api.previewEvidenceKnowledgePatch(params);
    await api.acceptEvidenceKnowledgePatch(params);
    await api.rejectEvidenceKnowledgePatch(params);
    assert.deepEqual(calls.map(c=>c.url),['preview','accept','reject'].map(op=>`/api/v2/evidence/market-driver-knowledge-patch-${op}`));
    for(const {body} of calls){assert.equal(body.impact_id,params.relationId);assert.ok(!('relation_id' in body));}
  } finally {global.fetch=original;}
});

test('research synthesis forwards node domain and pinned observation for all decisions', async () => {
  const original = global.fetch;
  const calls = [];
  global.fetch = async (url, init) => {
    calls.push({url,body:JSON.parse(init.body)});
    return new Response(JSON.stringify({ok:true,data:{}}),{status:200});
  };
  try {
    const params = {targetType:'chain_node',targetId:'memory',domainId:'alpha',question:'What changed?',
      asOf:'2026-10-28T01:00:00Z',vaultPath:'D:/vault',changeSetId:'change'};
    await api.previewEvidenceResearchSynthesisPatch(params);
    await api.acceptEvidenceResearchSynthesisPatch(params);
    await api.rejectEvidenceResearchSynthesisPatch(params);
    assert.deepEqual(calls.map(c=>c.url),['preview','accept','reject'].map(op=>`/api/v2/evidence/research-synthesis-patch-${op}`));
    for (const {body} of calls) {assert.equal(body.domain_id,'alpha'); assert.equal(body.as_of,params.asOf);}
    const panel = fs.readFileSync(path.resolve(__dirname,'../src/components/admin/EvidenceResearchSynthesisPanel.tsx'),'utf8');
    const decide = panel.slice(panel.indexOf('const decide ='),panel.indexOf('const rollback ='));
    assert.ok(decide.includes('...previewRequest'));
    assert.ok(!decide.includes('asOf,'));
  } finally {global.fetch=original;}
});
test('protected historical knowledge routes remain explicit, never a failure fallback', async () => {
  const original = global.fetch;
  const calls = [];
  global.fetch = async url => {
    calls.push(url);
    return new Response(JSON.stringify({ ok: false, error: 'fixture' }), { status: 200 });
  };
  try {
    await api.previewEvidenceKnowledgePatch({ relationId: 'rel_existing', vaultPath: 'D:/vault' });
    await api.previewEvidenceKnowledgePatch({ relationId: 'stdrel_' + 'b'.repeat(24), vaultPath: 'D:/vault' });
    assert.deepEqual(calls, ['/api/v2/evidence/knowledge-patch-preview', '/api/v2/evidence/standard-text-knowledge-patch-preview']);
  } finally { global.fetch = original; }
});
test('decisions use preview identity and observation rather than edited filters', () => {
  const panel = fs.readFileSync(path.resolve(__dirname, '../src/components/admin/EvidenceKnowledgePatchPanel.tsx'), 'utf8');
  const decide = panel.slice(panel.indexOf('const decide ='), panel.indexOf('const rollback ='));
  assert.ok(decide.includes('relationId: data.relation_id'));
  assert.ok(decide.includes('asOf: data.as_of || undefined'));
});

test('current-day consumers carry a real request cutoff, while history keeps its day-end', async () => {
  const originalFetch = global.fetch;
  const originalNow = Date.now;
  const now = Date.parse('2026-10-28T04:00:00Z');
  Date.now = () => now;
  const calls = [];
  global.fetch = async url => {
    calls.push(new URL(url,'http://localhost'));
    return new Response(JSON.stringify({status:'bound',object_id:'object'}),{status:200});
  };
  try {
    const node = await api.fetchStandardNodeImpacts('domain','node','2026-10-28');
    await api.fetchStandardTargetImpacts('domain','domain','2026-10-28');
    await api.fetchStandardTargetImpacts('domain','domain','2026-10-27');
    assert.equal(calls[0].searchParams.get('as_of'),'2026-10-28T04:00:00.000Z');
    assert.equal(node.as_of,calls[0].searchParams.get('as_of'));
    assert.equal(calls[1].searchParams.get('as_of'),node.as_of);
    assert.equal(calls[2].searchParams.get('as_of'),'2026-10-27T23:59:59.999+08:00');
  } finally {global.fetch=originalFetch;Date.now=originalNow;}
});

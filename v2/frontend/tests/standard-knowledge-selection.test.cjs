const assert = require('node:assert/strict');
const path = require('node:path');
const Module = require('node:module');
const {test, before} = require('node:test');
const React = require('react');
const {renderToStaticMarkup} = require('react-dom/server');
const {build} = require('rolldown');

let ImpactList, SharedList, PatchPanel, DailyBriefText;
let previewForRender = null;
let hookIndex = 0;
async function load(relative) {
  const filename = path.resolve(__dirname, relative);
  const result = await build({input:filename, write:false, external:['react','react/jsx-runtime'],
    transform:{jsx:{runtime:'automatic'}}, output:{format:'cjs',codeSplitting:false}});
  const mod = new Module(filename, module);
  mod.filename = filename; mod.paths = Module._nodeModulePaths(path.dirname(filename));
  if (relative.includes('EvidenceKnowledgePatchPanel')) {
    const originalRequire = mod.require.bind(mod);
    mod.require = name => name === 'react' ? {...React,
      useState: initial => React.useState(hookIndex++ === 4 ? previewForRender : initial),
    } : originalRequire(name);
  }
  mod._compile(result.output[0].code, filename);
  return mod.exports;
}
before(async () => {
  ImpactList = (await load('../src/components/StandardImpactList.tsx')).StandardImpactList;
  SharedList = (await load('../src/components/StandardImpactList.tsx')).SharedImpactList;
  PatchPanel = (await load('../src/components/admin/EvidenceKnowledgePatchPanel.tsx')).EvidenceKnowledgePatchPanel;
  DailyBriefText = (await load('../src/components/DailyBriefTextEvidence.tsx')).DailyBriefTextEvidence;
});
const id = 'stdrel_' + 'a'.repeat(24);
const relation = {relation_id:id,news_id:'news',relation_level:'ordinary',published_at:'2026-10-27',
  evaluation:{basis:'transmission_only',budget:1,half_life_days:3,decay_factor:1,contribution_per_impact:1},
  answer:{confidence:'moderate',a:{reason:'A'},b:{reason:'B'},evaluations:[],limitations:[]},
  citations:{},profile_claims:{}};
const object = {object_id:'object',object_name:'Server memory',relations:[relation],
  evaluation:{positive:0,negative:0,uncertain:0,neutral:0}};
const render = (component, props) => renderToStaticMarkup(React.createElement(component, props));

test('a real shared impact offers a controlled proposal without a standard relation or score', () => {
  const impact = {impact_id:'driver_reading_'+'b'.repeat(24)+':0',news_id:'news',driver_object_id:'driver',
    driver_name:'央行',driver_key:'pboc',direction:'positive',outcome:'有条件改善融资预期',
    mechanism:'预期传导',conditions:['若落实'],horizon:'短期',published_at:'2026-10-27',
    limitations:['没有实际资金流数据'],citations:{summary:'原文摘要'}};
  const html = render(SharedList,{data:{market:'CN_A',as_of:'2026-10-27T18:00:00Z',impacts:[impact]}});
  assert.ok(html.includes('生成知识变更提案'));
  assert.ok(html.includes('若落实') && html.includes('没有实际资金流数据'));
  assert.ok(!html.includes('stdrel_') && !html.includes('信息权重'));
});

test('daily brief labels the independent text observation in Shanghai time', () => {
  const brief = {domain:{text_impact:{as_of:'2026-10-27T18:43:00+00:00',unresolved:[],
    object_count:0,objects:[],shared:{as_of:'2026-10-27T18:43:00+00:00',impacts:[]}}}};
  const html = render(DailyBriefText,{brief});
  assert.ok(html.includes('截至 2026-10-28'));
  assert.ok(!html.includes('截至 2026-10-27'));
});

test('admitted ordinary and strong relations expose selection without fetching or opening a drawer', () => {
  const original = global.fetch;
  global.fetch = () => { throw Error('Rendering must not request a preview'); };
  try {
    for (const level of ['ordinary','strong']) {
      const html = render(ImpactList,{objects:[{...object,relations:[{...relation,relation_level:level}]}],asOf:'2026-10-28'});
      assert.ok(html.includes('生成知识变更提案'));
      assert.ok(html.includes('aria-haspopup="dialog"'));
      assert.ok(!html.includes('role="dialog"'));
    }
  } finally {global.fetch = original;}
});

test('audit judgments, missing observation, invalid identities and unrelated outcomes never offer export', () => {
  for (const props of [
    {objects:[object]}, {objects:[object],mode:'judgments',asOf:'2026-10-28'},
    ...['obj_temporary','stdrel_bad'].map(relation_id => ({objects:[{...object,relations:[{...relation,relation_id}]}],asOf:'2026-10-28'})),
    {objects:[{...object,relations:[{...relation,relation_level:'unrelated'}]}],asOf:'2026-10-28'},
  ]) assert.ok(!render(ImpactList,props).includes('生成知识变更提案'));
});

test('selected panel binds the exact relation and observation, hiding unrelated workflows and queue', () => {
  hookIndex = 0;
  const html = render(PatchPanel,{selection:{relationId:id,objectName:'Server memory',asOf:'2026-10-27T16:05:00Z'}});
  assert.ok(html.includes(`value="${id}"`));
  assert.ok(html.includes('Server memory'));
  assert.ok(html.includes('2026-10-27T16:05:00Z'));
  assert.ok(html.includes('value="2026-10-28"'), 'Date control must show the Shanghai day, not UTC day');
  assert.equal((html.match(/readOnly=""/g) || []).length,2);
  assert.ok(!html.includes('研究综合') && !html.includes('待处理变更集'));
  assert.ok(html.includes('生成变更预览') && !html.includes('采纳并写入 Vault'));
});

test('operation preview leads with safe body text while retaining metadata separately', () => {
  previewForRender = {status:'previewed',relation_id:id,operations:[{
    operation_id:'source',operation_type:'source_page_sync',action:'create',path:'01_Sources/news.md',
    content:'---\ndoc_id: "news"\n---\n\n# Original material\n<script>untrusted</script>',
  }],conflicts:[],policy:[]};
  hookIndex = 0;
  try {
    const html = render(PatchPanel,{selection:{relationId:id,objectName:'Server memory',asOf:'2026-10-27'}});
    const first = html.match(/<pre>(.*?)<\/pre>/s)[1];
    assert.ok(first.includes('Original material') && !first.includes('doc_id'));
    assert.ok(first.includes('&lt;script&gt;') && !html.includes('<script>'));
    assert.ok(html.includes('文档元数据') && html.includes('doc_id'));
  } finally {previewForRender = null;hookIndex = 0;}
});

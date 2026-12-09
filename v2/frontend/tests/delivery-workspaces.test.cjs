const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const { test, before } = require('node:test');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { build } = require('rolldown');
let impact, workspace;
async function load(relative) {
  const filename=path.resolve(__dirname,relative);
  const result=await build({input:filename,write:false,external:['react','react/jsx-runtime'],
    transform:{jsx:{runtime:'automatic'}},output:{format:'cjs',codeSplitting:false}});
  const mod=new Module(filename,module);
  mod.filename=filename; mod.paths=Module._nodeModulePaths(path.dirname(filename));
  mod._compile(result.output[0].code,filename);
  return mod.exports;
}
before(async()=>{
  impact=await load('../src/components/StandardImpactList.tsx');
  workspace=await load('../src/features/workspace/WorkspacePage.tsx');
});
const relation={relation_id:'r1',news_id:'n1',relation_level:'ordinary',published_at:'2026-10-23',
  evaluation:{basis:'transmission_only',budget:1,half_life_days:3,decay_factor:0.5,contribution_per_impact:0.25},
  citations:{s1:{text:'original evidence'}},profile_claims:{},answer:{confidence:'high',a:{reason:'A'},b:{reason:'B'},
    evaluations:[{direction:'positive',outcome:'demand',explanation:'growth'},{direction:'negative',outcome:'cost',explanation:'pressure'}],limitations:['not an order']}};
test('collapsed object and relation summaries preserve both impact directions',()=>{
  const html=renderToStaticMarkup(React.createElement(impact.StandardImpactList,{objects:[
    {object_id:'o1',object_name:'Example',evaluation:{positive:0.5,negative:0.5,neutral:0,uncertain:0},relations:[relation,{...relation,relation_id:'r2'}]},
    {object_id:'o2',object_name:'Second',evaluation:{positive:0,negative:0,neutral:0,uncertain:0},relations:[]},
  ]}));
  const summaries=[...html.matchAll(/<summary[^>]*>(.*?)<\/summary>/gs)].map(m=>m[1]);
  assert.ok(summaries[0].includes('正向') && summaries[0].includes('负向'));
  assert.ok(summaries[1].includes('demand') && summaries[1].includes('cost'));
  assert.ok(html.includes('original evidence') && html.includes('not an order'));
});
test('independent weights display both sides and explain publication decay without a net score',()=>{
  const html=renderToStaticMarkup(React.createElement(impact.StandardImpactList,{objects:[
    {object_id:'o1',evaluation:{positive:0.25,negative:0.25,neutral:0,uncertain:0},relations:[relation]},
  ]}));
  for (const text of ['信息权重','0.25','半衰期','3天','50%','仅传导依据']) assert.ok(html.includes(text),`Missing ${text}`);
  assert.ok(!html.includes('净分') && !html.includes('投资得分'));
});
test('processing audit judgments do not fabricate accepted numeric evaluations',()=>{
  const {evaluation,...judgment}=relation;
  const html=renderToStaticMarkup(React.createElement(impact.StandardImpactList,{mode:'judgments',objects:[
    {object_id:'o1',relations:[judgment]},
  ]}));
  assert.ok(html.includes('demand') && html.includes('original evidence'));
  assert.ok(!html.includes('信息权重') && !html.includes('半衰期'));
});
test('workspace domain view is a summary, not a duplicate chain research page',()=>{
  const marker=name=>()=>React.createElement('div',null,name);
  const html=renderToStaticMarkup(React.createElement(workspace.WorkspacePage,{
    components:{DailyResearchBriefPanel:marker('brief'),ChainOpportunityPanel:marker('full-chain'),
      DomainOverviewPanel:marker('full-overview'),ThemeList:marker('full-themes'),
      StandardTargetImpacts:marker('full-impact-list'),NewsPolicyPanel:marker('raw-news')},
    context:{section:'domain',domains:[],selectedDomain:'ai_server',setView(){},setSection(){},syncResearchUrl(){}},
  }));
  assert.ok(html.includes('brief'));
  assert.ok(html.includes('进入领域研究'));
  for(const value of ['full-chain','full-overview','full-themes','full-impact-list','raw-news']) assert.ok(!html.includes(value));
});
test('evidence workspaces separate daily consumption from preserved knowledge tools',()=>{
  const src=fs.readFileSync(path.resolve(__dirname,'../src/components/admin/EvidenceWorkspace.tsx'),'utf8');
  assert.ok(src.includes('知识维护') && src.includes('AdminSubWorkspaceNav'));
  assert.ok(!src.includes("mode === 'impacts' ? <StandardEvidencePanel /> : mode"));
  for(const name of ['EvidenceKnowledgePatchPanel','EvidenceVaultLintPanel','ObsidianSourcePreviewPanel']) assert.ok(src.includes(name));
});
test('retired rollout UI is not a daily operations entry',()=>{
  const nav=fs.readFileSync(path.resolve(__dirname,'../src/hooks/useAdminNavigation.ts'),'utf8');
  const panel=fs.readFileSync(path.resolve(__dirname,'../src/features/admin/DataSourcesPanel.tsx'),'utf8');
  assert.ok(!nav.includes("'rollout'"));
  assert.ok(!panel.includes('CoreDailyAcceptancePanel'));
  assert.ok(!panel.includes('DailyCloseoutStabilityPanel'));
});

test('workbench no longer fetches the removed raw-news panel automatically',()=>{
  const src=fs.readFileSync(path.resolve(__dirname,'../src/main.tsx'),'utf8');
  assert.ok(!src.includes('loadNewsPolicy(selectedDomain);'));
  assert.ok(src.includes('if (!showQuantDetail || !domainId'));
});

test('workbench snapshot and evidence details do not mount before opening',()=>{
  const marker=name=>()=>React.createElement('div',null,name);
  const html=renderToStaticMarkup(React.createElement(workspace.WorkspacePage,{
    components:{MarketEnvironmentPanel:marker('environment'),SharedMarketImpacts:marker('shared'),
      MarketSnapshotPanel:marker('full-market-detail'),FactEvidencePanel:marker('full-fact-detail'),DailyResearchBriefPanel:marker('brief')},
    context:{section:'overview',domains:[],selectedDomain:'ai_server'},
  }));
  assert.ok(html.includes('environment') && html.includes('brief'));
  assert.ok(!html.includes('full-market-detail') && !html.includes('full-fact-detail'));
});

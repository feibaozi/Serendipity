const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test, before } = require('node:test');
const { createRequire } = require('node:module');
const frontendRequire = createRequire(path.resolve(__dirname, '../package.json'));
const { build } = frontendRequire('rolldown');
const { parseSync } = frontendRequire('rolldown/utils');

const root = path.resolve(__dirname, '..');
const source = fs.readFileSync(path.join(root, 'src/main.tsx'), 'utf8');
const names = ['loadNewsPolicy', 'loadDailyBrief', 'generateDailyBriefComment',
  'previewResearchFromDailyBrief', 'loadStock', 'changeStockInput', 'saveNewsEvidence', 'saveStockEvidence', 'setSelectedDomain', 'pushThemeToResearch'];
const functions = names.map(name => {
  const match = source.match(new RegExp(`^  function ${name}\\([\\s\\S]*?^  }`, 'm'));
  assert.ok(match, `Missing handler ${name}`);
  return match[0];
});
const ast = parseSync('main.tsx', source);
assert.equal(ast.errors.length, 0);
const overviewEffects = [];
function findOverviewEffect(node) {
  if (!node || typeof node !== 'object') return;
  if (node.type === 'CallExpression' && node.callee.name === 'useEffect') {
    const effect = node.arguments[0];
    const text = source.slice(effect.start, effect.end);
    if (text.includes('fetchDomainOverview(selectedDomain)')) overviewEffects.push(text);
  }
  Object.values(node).forEach(value => {
    if (Array.isArray(value)) value.forEach(findOverviewEffect);
    else if (value && typeof value === 'object') findOverviewEffect(value);
  });
}
findOverviewEffect(ast.program);
assert.equal(overviewEffects.length, 1, 'Exactly one domain overview effect must be tested');
names.push('domainOverviewEffect');
functions.push(`const domainOverviewEffect = ${overviewEffects[0]};`);
let code;
before(async () => {
  const result = await build({ input: 'handlers.ts', write: false, treeshake: false,
    plugins: [{ name: 'local-test-handlers', resolveId: id => id === 'handlers.ts' ? id : null,
      load: id => id === 'handlers.ts' ? `${functions.join('\n')}\nObject.assign(globalThis, { ${names.join(', ')} });` : null }],
    output: { format: 'iife' } });
  code = result.output[0].code;
});

function harness() {
  const state = { selectedDomain: 'A', dailyBriefDate: '2026-10-23', universeScopeId: 'u1',
    stockChainNodeId: '', stockFactScore: { score: { evaluation_context: { stock_code: 'AAA' } } }, stockObservationDate: '2026-10-23', stockResearchContext: null, dailyBriefCommentLoading: false,
    dailyBriefResearchPreviewLoading: false, loading: {}, stockSymbol: 'AAA',
    researchFilters: { domainId: 'A', themeId: '', chainNodeId: '' } };
  const calls = {};
  for (const name of ['news', 'dailyBrief', 'dailyBriefComment', 'dailyBriefPreview', 'stock', 'stockSearch', 'domainOverview', 'themeDetail']) {
    state[`${name}RequestSeq`] = { current: 0 };
  }
  for (const match of code.matchAll(/\b(set[A-Z]\w*)\(/g)) {
    const setter = match[1];
    const key = setter[3].toLowerCase() + setter.slice(4);
    state[setter] = value => { state[key] = typeof value === 'function' ? value(state[key]) : value; };
  }
  for (const match of code.matchAll(/\b((?:fetch|persist)\w+|generateDailyBriefCommentApi|createThemeResearchEvent)\(/g)) {
    const name = match[1];
    state[name] = (...args) => new Promise((resolve, reject) => {
      (calls[name] ||= []).push({ args, resolve, reject });
    });
  }
  state.researchEventTimeFromDate = value => value;
  state.updateSelectedDomain = value => { state.selectedDomain = value; };
  const context = vm.createContext(state);
  vm.runInContext(code, context);
  return { state, calls, context };
}
const tick = () => new Promise(resolve => setImmediate(resolve));
const ok = data => ({ ok: true, data });

test('failed research creation stays on its source instead of navigating as success', async () => {
  const { state, calls, context: c } = harness();
  state.selectedTheme='theme-a'; state.researchEventDate='2026-10-27';
  let navigated=false;
  state.openResearch=() => { navigated=true; };
  c.pushThemeToResearch();
  calls.createThemeResearchEvent[0].resolve({ok:false,data:null,error:'research_event_universe_date_mismatch'});
  await tick();
  assert.equal(state.error,'research_event_universe_date_mismatch');
  assert.equal(navigated,false);
  assert.equal(calls.fetchResearchEvents?.length || 0,0);
  assert.equal(state.researchSaving,false);
});

test('domain identity and dependent selections switch atomically before effects', () => {
  const { state, context }=harness();
  state.selectedTheme='old-theme'; state.selectedChainNode='old-node';
  state.themes=[{theme_id:'old-theme'}]; state.chainOpportunities=[{node_id:'old-node'}];
  context.setSelectedDomain('B');
  assert.equal(state.selectedDomain,'B');
  assert.equal(state.selectedTheme,''); assert.equal(state.selectedChainNode,'');
  assert.equal(state.themes.length,0); assert.equal(state.chainOpportunities.length,0);
  assert.equal(state.themeDetail,null);
  assert.equal(state.domainOverviewRequestSeq.current,1);
  assert.equal(state.themeDetailRequestSeq.current,1);
});

function resolveOverview(calls, index, domain) {
  calls.fetchDomainOverview[index].resolve(ok({ domain_id: domain }));
  calls.fetchDomainThemes[index].resolve(ok({ themes: [{ theme_id: `${domain}-theme` }] }));
  calls.fetchChainOpportunities[index].resolve(ok({ opportunities: [{ node_id: `${domain}-node` }] }));
}

test('domain overview A cannot overwrite B overview, themes, opportunities or selection', async () => {
  const { state, calls, context: c } = harness();
  const cleanupA = c.domainOverviewEffect();
  cleanupA();
  state.selectedDomain = 'B';
  state.researchFilters = { domainId: 'B', themeId: 'invalid-theme', chainNodeId: 'invalid-node' };
  const cleanupB = c.domainOverviewEffect();
  assert.equal(state.overview, null);
  assert.equal(state.themes.length, 0);
  assert.equal(state.selectedTheme, '');
  assert.equal(state.chainOpportunities.length, 0);
  assert.equal(state.selectedChainNode, '');
  resolveOverview(calls, 1, 'B');
  await tick();
  assert.equal(state.researchFilters.themeId, '');
  state.researchFilters = { domainId: 'B', themeId: 'B-theme', chainNodeId: 'B-node' };
  resolveOverview(calls, 0, 'A');
  await tick();
  assert.equal(state.overview.domain_id, 'B');
  assert.equal(state.themes[0].theme_id, 'B-theme');
  assert.equal(state.selectedTheme, 'B-theme');
  assert.equal(state.chainOpportunities[0].node_id, 'B-node');
  assert.equal(state.selectedChainNode, 'B-node');
  assert.equal(state.researchFilters.themeId, 'B-theme');
  assert.equal(state.researchFilters.chainNodeId, 'B-node');
  assert.equal(state.loading.domain, false);
  assert.equal(state.chainOpportunityLoading, false);
  cleanupB();
});

test('stale domain overview rejection and finally cannot change B errors or spinners', async () => {
  const { state, calls, context: c } = harness();
  const cleanupA = c.domainOverviewEffect();
  cleanupA();
  state.selectedDomain = 'B';
  const cleanupB = c.domainOverviewEffect();
  calls.fetchDomainOverview[0].reject(new Error('old-domain-error'));
  await tick();
  assert.equal(state.domainError, null);
  assert.equal(state.chainOpportunityError, null);
  assert.equal(state.error, undefined);
  assert.equal(state.loading.domain, true);
  assert.equal(state.chainOpportunityLoading, true);
  calls.fetchDomainOverview[1].reject(new Error('current-domain-error'));
  await tick();
  assert.equal(state.domainError, 'current-domain-error');
  assert.equal(state.chainOpportunityError, 'current-domain-error');
  assert.equal(state.error, 'current-domain-error');
  assert.equal(state.loading.domain, false);
  assert.equal(state.chainOpportunityLoading, false);
  cleanupB();
});

test('clearing the domain invalidates pending overview and clears data and loading', async () => {
  const { state, calls, context: c } = harness();
  c.domainOverviewEffect();
  resolveOverview(calls, 0, 'A');
  await tick();
  const cleanup = c.domainOverviewEffect();
  cleanup();
  state.selectedDomain = '';
  c.domainOverviewEffect();
  resolveOverview(calls, 1, 'A');
  await tick();
  assert.equal(calls.fetchDomainOverview.length, 2);
  assert.equal(state.overview, null);
  assert.equal(state.themes.length, 0);
  assert.equal(state.selectedTheme, '');
  assert.equal(state.chainOpportunities.length, 0);
  assert.equal(state.selectedChainNode, '');
  assert.equal(state.loading.domain, false);
  assert.equal(state.chainOpportunityLoading, false);
});

test('unmounted domain overview cannot commit success, failure or finally', async () => {
  for (const reject of [false, true]) {
    const { state, calls, context: c } = harness();
    const cleanup = c.domainOverviewEffect();
    cleanup();
    if (reject) calls.fetchDomainOverview[0].reject(new Error('unmounted-error'));
    else resolveOverview(calls, 0, 'A');
    await tick();
    assert.equal(state.overview, null);
    assert.equal(state.selectedTheme, '');
    assert.equal(state.domainError, null);
    assert.equal(state.error, undefined);
    assert.equal(state.loading.domain, true);
    assert.equal(state.chainOpportunityLoading, true);
  }
});

test('news/catalysts clear scope and ignore stale success, failure and finally', async () => {
  const { state, calls, context: c } = harness();
  c.loadNewsPolicy('A');
  calls.fetchNewsPolicyFeed[0].resolve(ok('old-feed'));
  calls.fetchLatestNewsPolicyEvidence[0].resolve(ok('old-evidence'));
  calls.fetchCatalystEvents[0].resolve(ok('old-catalyst'));
  await tick();
  assert.equal(state.newsFeed, 'old-feed');
  c.loadNewsPolicy('B');
  assert.equal(state.newsFeed, null);
  assert.equal(state.catalystEvents, null);
  assert.equal(state.newsEvidenceDetail, null);
  c.loadNewsPolicy('C');
  calls.fetchNewsPolicyFeed[1].reject(new Error('stale-error'));
  calls.fetchCatalystEvents[1].resolve(ok('stale-catalyst'));
  await tick();
  assert.equal(state.newsLoading, true);
  assert.equal(state.error, null);
  assert.equal(state.catalystEvents, null);
  calls.fetchNewsPolicyFeed[2].resolve(ok('current-feed'));
  calls.fetchLatestNewsPolicyEvidence[2].resolve(ok('current-evidence'));
  calls.fetchCatalystEvents[2].resolve(ok('current-catalyst'));
  await tick();
  assert.equal(state.newsFeed, 'current-feed');
  assert.equal(state.newsLoading, false);
  c.loadNewsPolicy('');
  assert.equal(state.newsFeed, null);
  assert.equal(state.newsLoading, false);
});

test('daily brief date/domain races cannot replace latest brief or its date', async () => {
  const { state, calls, context: c } = harness();
  c.loadDailyBrief('2026-10-22');
  state.selectedDomain = 'B';
  c.loadDailyBrief('2026-10-24');
  calls.fetchDailyResearchBrief[1].resolve(ok({ trade_date: '2026-10-24', domain_id: 'B' }));
  await tick();
  calls.fetchDailyResearchBrief[0].resolve(ok({ trade_date: '2026-10-22', domain_id: 'A' }));
  await tick();
  assert.equal(state.dailyBrief.domain_id, 'B');
  assert.equal(state.dailyBriefDate, '2026-10-24');
  assert.equal(calls.fetchDailyBriefComment.length, 1);
  assert.equal(calls.fetchDailyBriefComment[0].args[0].domainId, 'B');
  c.loadDailyBrief('2026-10-25');
  assert.equal(state.dailyBrief, null);
  calls.fetchDailyBriefComment[0].reject(new Error('old-comment-error'));
  await tick();
  assert.equal(state.dailyBriefCommentError, null);
  assert.equal(state.dailyBriefLoading, true);
});

test('saved comment read cannot overwrite newer generated comment', async () => {
  const { state, calls, context: c } = harness();
  c.loadDailyBrief();
  calls.fetchDailyResearchBrief[0].resolve(ok({ trade_date: '2026-10-24', domain_id: 'A' }));
  await tick();
  c.generateDailyBriefComment();
  calls.generateDailyBriefCommentApi[0].resolve(ok('generated'));
  await tick();
  calls.fetchDailyBriefComment[0].resolve(ok('old-saved'));
  await tick();
  assert.equal(state.dailyBriefComment, 'generated');
  assert.equal(state.dailyBriefCommentLoading, false);
});

test('scope change invalidates generated comments and basket previews', async () => {
  const { state, calls, context: c } = harness();
  state.dailyBrief = { trade_date: '2026-10-24', domain_id: 'A', domain: {
    top_themes: [{ domain_id: 'A', theme_id: 't1' }], signal_count: 0 } };
  c.generateDailyBriefComment();
  c.previewResearchFromDailyBrief();
  c.loadDailyBrief('2026-10-25');
  calls.generateDailyBriefCommentApi[0].resolve(ok('old-generated'));
  calls.fetchThemeResearchPreview[0].reject(new Error('old-preview-error'));
  await tick();
  assert.equal(state.dailyBriefComment, null);
  assert.equal(state.dailyBriefResearchPreview, null);
  assert.equal(state.dailyBriefResearchPreviewError, null);
  assert.equal(state.dailyBriefCommentLoading, false);
  assert.equal(state.dailyBriefResearchPreviewLoading, false);
});

function evaluation(profile) {
  return ok({ profile, context: { node_options: [], universe_snapshot_id: 'u1', trade_date: '2026-10-23' },
    fact_score: { total_score: 70 }, fact_evidence: {}, research_fit: null, signal: null,
    quality: { status: 'partial', missing_inputs: [] } });
}

test('stock symbol/domain/date changes accept only the latest unified evaluation', async () => {
  const { state, calls, context: c } = harness();
  c.loadStock('AAA', 'A', '2026-10-22');
  calls.fetchStockEvaluation[0].resolve(evaluation('old-stock'));
  await tick();
  c.loadStock('BBB', 'B', '2026-10-24');
  for (const key of ['stockProfile', 'stockScore', 'stockFactScore', 'stockAlphaScore', 'stockTradeSignal', 'stockTradeReview', 'stockEvidenceDetail']) {
    assert.equal(state[key], null);
  }
  c.loadStock('CCC', 'C', '2026-10-25');
  calls.fetchStockEvaluation[2].resolve(evaluation('current-stock'));
  await tick();
  calls.fetchStockEvaluation[1].resolve(evaluation('stale-stock'));
  await tick();
  assert.equal(state.stockProfile, 'current-stock');
  assert.equal(state.stockFactScore.profile, 'current-stock');
  assert.equal(calls.fetchStockEvaluation[2].args[3], 'C');
  assert.equal(state.loading.stock, false);
  assert.equal(calls.fetchStockProfile, undefined);
});

test('editing symbol invalidates pending stock requests, errors and spinners', async () => {
  const { state, calls, context: c } = harness();
  c.loadStock('AAA');
  c.changeStockInput('B');
  calls.fetchStockEvaluation[0].reject(new Error('old-stock-error'));
  await tick();
  assert.equal(state.stockProfile, null);
  assert.equal(state.stockError, null);
  assert.equal(state.loading.stock, false);
  assert.equal(state.stockSelectedCode, '');
});

test('stale stock finally does not clear the current loading indicator', async () => {
  const { state, calls, context: c } = harness();
  c.loadStock('AAA');
  c.loadStock('BBB');
  calls.fetchStockEvaluation[0].reject(new Error('old-error'));
  await tick();
  assert.equal(state.loading.stock, true);
  assert.equal(state.stockError, null);
});

test('news and stock evidence saves cannot restore previous scope data', async () => {
  const { state, calls, context: c } = harness();
  c.saveNewsEvidence();
  c.saveStockEvidence();
  c.loadNewsPolicy('B');
  c.loadStock('BBB');
  calls.persistNewsPolicyEvidence[0].resolve(ok({ feed: 'old-feed' }));
  calls.persistStockScoreEvidence[0].resolve(ok({ profile: 'old-profile' }));
  await tick();
  assert.equal(state.newsFeed, null);
  assert.equal(state.stockProfile, null);
  assert.equal(calls.fetchLatestNewsPolicyEvidence.length, 1);
  assert.equal(calls.fetchStockScoreEvidence?.length || 0, 0);
});

test('retired text-score and legacy interpretation helpers are absent', () => {
  const api = fs.readFileSync(path.join(root, 'src/api/client.ts'), 'utf8');
  assert.ok(!api.includes('function fetchEvidenceTextScores('));
  assert.ok(!api.includes('function materializeEvidenceTextScores('));
  assert.ok(!api.includes('/api/v2/evidence/text-scores/history?'));
  assert.ok(!api.includes('function generateEvidenceInterpretation('));
  assert.ok(api.includes('/api/v2/evidence/knowledge-change-sets?'));
});

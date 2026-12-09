const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const { test, before } = require('node:test');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { build } = require('rolldown');

const filename = path.resolve(__dirname, '../src/components/DailyBriefTextEvidence.tsx');
let DailyBriefTextEvidence;
const ready = build({
  input: filename, write: false, external: ['react', 'react/jsx-runtime'],
  transform: { jsx: { runtime: 'automatic' } }, output: { format: 'cjs', codeSplitting: false },
}).then((result) => {
  const componentModule = new Module(filename, module);
  componentModule.filename = filename;
  componentModule.paths = Module._nodeModulePaths(path.dirname(filename));
  componentModule._compile(result.output[0].code, filename);
  DailyBriefTextEvidence = componentModule.exports.DailyBriefTextEvidence;
});
before(() => ready);

function makeBrief(overrides = {}) {
  const item = {
    object_id: 'obj-demo', object_name: 'Demo object',
    evaluation: {positive:0.5,negative:0.5,neutral:0,uncertain:0},
    relations: [{
      relation_id: 'r1', news_id: 'news-1', relation_level: 'strong', published_at: '2026-09-10',
      evaluation: {basis:'specific_event',budget:2,half_life_days:14,decay_factor:0.5,contribution_per_impact:0.5},
      answer: {
        confidence: 'high', a: { reason: 'Orders transmit to revenue' }, b: { reason: 'Company supplies this product' },
        evaluations: [
          { direction: 'positive', outcome: 'Demand improves', explanation: 'Orders increase' },
          { direction: 'negative', outcome: 'Costs increase', explanation: 'Margins tighten' },
        ],
        limitations: ['Pending margin confirmation'],
      },
      citations: { e1: { text: 'Original demand quote' }, e2: { text: 'Original cost quote' } },
      profile_claims: { p1: { value: 'Product supplier', scope: 'Domestic orders', conditions: ['Orders fulfilled'] } },
    }],
  };
  return {
    trade_date: '2026-09-15', domain_id: 'demo',
    domain: { domain_id: 'demo', text_impact: {
      as_of: '2026-09-15', status: 'ready', object_count: 1, objects: [item], unresolved: [],
      shared: { as_of: '2026-09-15', impacts: [] }, ...overrides,
    } },
  };
}

function render(brief) {
  return renderToStaticMarkup(React.createElement(DailyBriefTextEvidence, { brief }));
}

test('renders saved dual-direction impacts, provenance and limitations without network or scoring', () => {
  const previousFetch = global.fetch;
  global.fetch = () => { throw new Error('Snapshot display must not fetch or recalculate'); };
  try {
    const html = render(makeBrief());
    for (const text of ['2026-09-15', '2026-09-10', 'obj-demo', 'news-1',
      '正向', '负向', 'Demand improves', 'Costs increase', 'Orders increase', 'Margins tighten',
      'Original demand quote', 'Original cost quote', 'Pending margin confirmation',
      'Orders transmit to revenue', 'Company supplies this product', 'Product supplier',
      'Domestic orders', 'Orders fulfilled', '强关联', '置信度高', '不计入当前量化评分']) {
      assert.ok(html.includes(text), `Missing saved value: ${text}`);
    }
    assert.ok(html.includes('<details>'));
    assert.ok(!html.includes('undefined'));
    assert.ok(!html.includes('文本分数'));
    assert.ok(!html.includes('领域文本分'));
  } finally { global.fetch = previousFetch; }
});

test('an empty observation date displays no stale evidence or computed score', () => {
  const html = render(makeBrief({ status: 'empty', object_count: 0, objects: [] }));
  assert.ok(html.includes('对象影响 · 0 个标准对象'));
  assert.ok(html.includes('暂无适用本市场的共享解释'));
  for (const old of ['obj-demo', 'news-1', 'Demand improves', '领域文本分']) assert.ok(!html.includes(old));
});

test('standard object provenance is not relabeled as a domain score', () => {
  const brief = makeBrief();
  brief.domain.text_impact.objects[0].object_id = 'obj-node-a';
  brief.domain.text_impact.objects[0].object_name = 'Node A';
  const html = render(brief);
  assert.ok(html.includes('标准对象：Node A'));
  assert.ok(html.includes('对象 ID：obj-node-a'));
  assert.ok(!html.includes('obj-demo'));
  assert.ok(!html.includes('领域文本分'));
});

test('switching domain/date renders only the newly supplied snapshot', () => {
  const first = makeBrief();
  const next = makeBrief({ as_of: '2026-09-16', status: 'empty', objects: [], object_count: 0,
    shared: { as_of: '2026-09-16', impacts: [] } });
  next.domain_id = next.domain.domain_id = 'other';
  assert.ok(render(first).includes('obj-demo'));
  const html = render(next);
  assert.ok(html.includes('2026-09-16'));
  assert.ok(!html.includes('obj-demo'));
  assert.ok(!html.includes('news-1'));
  assert.ok(!html.includes('2026-09-15'));
});

test('unresolved bindings and evidence limitations remain visible without scoring', () => {
  const brief = makeBrief({ status: 'partial', unresolved: [{ domain_id: 'demo', node_id: 'node-b', status: 'profile_missing' }] });
  const html = render(brief);
  for (const text of ['部分绑定未就绪 · 1', 'demo / node-b · profile_missing', 'Pending margin confirmation', '不计入当前量化评分']) {
    assert.ok(html.includes(text), `Missing partial-state detail: ${text}`);
  }
  assert.equal((html.match(/Original demand quote/g) || []).length, 1);
  assert.equal((html.match(/Original cost quote/g) || []).length, 1);
});

test('daily brief wires the snapshot component without an extra impact-summary request', () => {
  const source = fs.readFileSync(path.resolve(__dirname, '../src/components/DailyResearchBriefPanel.tsx'), 'utf8');
  assert.ok(source.includes('<DailyBriefTextEvidence brief={brief} />'));
  assert.ok(!source.includes('fetchEvidenceImpactSummary'));
  assert.ok(!source.includes('setTextImpactSummary'));
});

module.exports = { makeBrief, render, ready };

const assert = require('node:assert/strict');
const path = require('node:path');
const Module = require('node:module');
const { test, before } = require('node:test');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { build } = require('rolldown');
let date, page;
async function load(relative) {
  const filename = path.resolve(__dirname, relative);
  const result = await build({ input: filename, write: false,
    external: ['react', 'react/jsx-runtime'],
    transform: { jsx: { runtime: 'automatic' } }, output: { format: 'cjs', codeSplitting: false } });
  const mod = new Module(filename, module);
  mod.filename = filename;
  mod.paths = Module._nodeModulePaths(path.dirname(filename));
  mod._compile(result.output[0].code, filename);
  return mod.exports;
}
before(async () => {
  date = await load('../src/components/TextObservationDate.tsx');
  page = await load('../src/features/domain/DomainPage.tsx');
});
test('independent date defaults to Shanghai today and preserves explicit history', () => {
  function Probe({ asOf }) {
    const result = date.useTextObservationDate(asOf);
    return React.createElement('span', null, result.date);
  }
  assert.equal(renderToStaticMarkup(React.createElement(Probe)), `<span>${date.shanghaiToday()}</span>`);
  assert.equal(renderToStaticMarkup(React.createElement(Probe, { asOf: '2026-09-10' })), '<span>2026-09-10</span>');
  assert.equal(renderToStaticMarkup(React.createElement(Probe, { asOf: '' })), '<span></span>');
});
test('date filter has an accessible label and caps selectable dates at today', () => {
  const html = renderToStaticMarkup(React.createElement(date.TextObservationDate,
    { value: '2026-09-10', onChange() {} }));
  assert.ok(html.includes('文本观察日期'));
  assert.ok(html.includes(`max="${date.shanghaiToday()}"`));
  assert.ok(html.includes('value="2026-09-10"'));
});
test('domain quantitative failure does not hide independent text or chain consumers', () => {
  const marker = name => () => React.createElement('span', null, name);
  const html = renderToStaticMarkup(React.createElement(page.DomainPage, {
    components: {
      FactEvidencePanel: marker('facts'), SharedMarketImpacts: marker('shared-text'),
      StandardTargetImpacts: marker('object-text'), ChainOpportunityPanel: marker('chain'),
      DomainOverviewPanel: marker('quant'),
      DataState: ({ error, children }) => error ? React.createElement('p', null, 'quant-error') : children,
    },
    context: { section: 'monitor', selectedDomain: 'ai_server', loading: {}, domainError: 'missing' },
  }));
  for (const value of ['领域对象影响', '文本观察日期', 'chain', 'quant-error']) assert.ok(html.includes(value));
  assert.ok(!html.includes('>quant<'));
});

test('selected theme text remains available when quantitative detail is missing', () => {
  const html = renderToStaticMarkup(React.createElement(page.DomainPage, {
    components: {
      FactEvidencePanel: () => null,
      ThemeList: () => React.createElement('span', null, 'theme-list'),
      StandardTargetImpacts: ({ targetId }) => React.createElement('span', null, `text:${targetId}`),
      ThemeDetailPanel: () => React.createElement('span', null, 'quant-detail'),
      DataState: ({ error, children }) => error ? React.createElement('p', null, error) : children,
    },
    context: { section: 'themes', selectedDomain: 'ai_server', selectedTheme: 'memory',
      loading: {}, domainError: 'domain-quant-missing', themeError: 'theme-quant-missing', themeDetail: null },
  }));
  assert.ok(html.includes('text:memory'));
  assert.ok(html.includes('theme-quant-missing'));
  assert.ok(!html.includes('quant-detail'));
});

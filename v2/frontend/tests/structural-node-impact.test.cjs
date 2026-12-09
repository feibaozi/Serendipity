const assert = require('node:assert/strict');
const path = require('node:path');
const Module = require('node:module');
const { test, before } = require('node:test');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { build } = require('rolldown');

const filename = path.resolve(__dirname, '../src/components/StandardObjectImpacts.tsx');
let Component;
let snapshot;
const ready = build({
  input: filename, write: false, external: ['react', 'react/jsx-runtime'],
  transform: { jsx: { runtime: 'automatic' } }, output: { format: 'cjs', codeSplitting: false },
}).then((result) => {
  const componentModule = new Module(filename, module);
  componentModule.filename = filename;
  componentModule.paths = Module._nodeModulePaths(path.dirname(filename));
  const originalRequire = componentModule.require.bind(componentModule);
  componentModule.require = (name) => name === 'react'
    ? { ...React, useEffect: () => {}, useState: (initial) => [initial === null ? snapshot : initial, () => {}] }
    : originalRequire(name);
  componentModule._compile(result.output[0].code, filename);
  Component = componentModule.exports.StandardObjectImpacts;
});
before(() => ready);

test('a structural research group is not displayed as a missing object binding', () => {
  snapshot = { status: 'structural_null' };
  const html = renderToStaticMarkup(React.createElement(Component, {
    domainId: 'demo', nodeId: 'group', asOf: '2026-10-26',
  }));
  assert.ok(html.includes('研究分组，无独立标准对象。'));
  assert.ok(!html.includes('尚未绑定'));
  assert.ok(!html.includes('undefined'));
});

test('a genuinely missing or stale object still displays its actual problem', () => {
  for (const [status, message] of [['unbound', '当前节点尚未绑定标准对象。'],
    ['stale', '领域配置已变更，需更新对象绑定。']]) {
    snapshot = { status };
    const html = renderToStaticMarkup(React.createElement(Component, {
      domainId: 'demo', nodeId: 'object', asOf: '2026-10-26',
    }));
    assert.ok(html.includes(message));
    assert.ok(!html.includes('研究分组，无独立标准对象。'));
  }
});

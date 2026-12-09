const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test, before } = require('node:test');
const React = require('react');
const { renderToStaticMarkup } = require('react-dom/server');
const { build } = require('rolldown');

const filename = path.resolve(__dirname, '../src/components/DomainConfigPanel.tsx');
const source = fs.readFileSync(filename, 'utf8');
const stateNames = [...source.matchAll(/const \[(\w+), set\w+\] = useState/g)].map(match => match[1]);
const stages = ['domain_object_identity_initialize', 'domain_object_profile_build', 'domain_object_graph_complete'];
let code;
before(async () => {
  const result = await build({
    input: filename, write: false,
    external: ['react', 'react/jsx-runtime', 'lucide-react', '../api/client'],
    transform: { jsx: { runtime: 'automatic' } }, output: { format: 'cjs' },
  });
  code = result.output[0].code;
});

function harness(domain = 'A') {
  const slots = [];
  const states = [];
  const effects = [];
  const timers = new Map();
  const calls = {};
  let cursor = 0;
  let stateCursor = 0;
  let dirty = true;
  let tree;
  let timerId = 0;
  let props = { selectedDomain: domain, onSaved() {} };
  const hooks = {
    ...React,
    useState(initial) {
      const index = cursor++;
      states[stateCursor++] = index;
      if (!(index in slots)) slots[index] = typeof initial === 'function' ? initial() : initial;
      return [slots[index], value => {
        slots[index] = typeof value === 'function' ? value(slots[index]) : value;
        dirty = true;
      }];
    },
    useRef(initial) {
      const index = cursor++;
      return slots[index] ||= { current: initial };
    },
    useMemo(fn) { cursor++; return fn(); },
    useEffect(fn, deps) {
      const index = cursor++;
      const previous = slots[index];
      if (!previous || deps.some((value, i) => !Object.is(value, previous.deps[i]))) {
        slots[index] = { deps, cleanup: previous?.cleanup };
        effects.push(() => {
          slots[index].cleanup?.();
          slots[index].cleanup = fn();
        });
      }
    },
  };
  const api = new Proxy({}, { get: (_, name) => (...args) => new Promise((resolve, reject) => {
    (calls[name] ||= []).push({ args, resolve, reject });
  }) });
  const context = vm.createContext({
    exports: {}, Error,
    require: name => name === 'react' ? hooks : name === '../api/client' ? api : require(name),
    window: {
      setTimeout(fn) { const id = ++timerId; timers.set(id, fn); return id; },
      clearTimeout(id) { timers.delete(id); },
      setInterval() { throw new Error('Unexpected interval in initialization polling'); },
    },
  });
  vm.runInContext(code, context, { filename });
  function render() {
    while (dirty) {
      dirty = false;
      cursor = stateCursor = 0;
      tree = context.exports.DomainConfigPanel(props);
      effects.splice(0).forEach(effect => effect());
    }
    return tree;
  }
  render();
  return {
    calls, timers,
    html() { return renderToStaticMarkup(render()); },
    set(name, value) { slots[states[stateNames.indexOf(name)]] = value; dirty = true; render(); },
    domain(value) { props = { ...props, selectedDomain: value }; dirty = true; render(); },
    async flush() { await new Promise(resolve => setImmediate(resolve)); render(); },
    poll() {
      assert.equal(timers.size, 1);
      const [id, fn] = timers.entries().next().value;
      timers.delete(id);
      fn();
    },
    unmount() { slots.forEach(slot => slot?.cleanup?.()); },
  };
}

const ok = data => ({ ok: true, data });
const status = (domain_id = 'A', ready = false) => ({
  domain_id, status: ready ? 'ready' : 'in_progress', progress_pct: ready ? 100 : 50,
  completed_count: ready ? 2 : 1, total_count: 2, stock_codes: [], metrics: {},
  object_identity: { status: 'ready', bound_nodes: 1, expected_nodes: 1, pending_nodes: 0 },
  matching_network: ready ? { status: 'ready', network_id: `network-${domain_id}` }
    : { status: 'blocked', error_code: 'matching_network_not_published' },
  steps: [{ key: 'matching_network', label: '新闻匹配网络', status: ready ? 'completed' : 'pending',
    completed: ready, required: true, detail: ready ? 'published' : 'matching_network_not_published' }],
  pending_steps: ready ? [] : ['新闻匹配网络'], blocking_reasons: [], readiness: {},
});
const run = (completed, current, state = 'running') => ({
  run_id: 'creation-run', status: state, config: { profile: 'domain_creation' }, task_names: stages,
  summary: { pipeline_progress: { total_tasks: 3, completed_count: completed, current_task: current } },
});
function saved(h) {
  h.set('result', { domain_id: 'A', saved: true, passed: true, issues: [], metrics: {},
    matching_network_initialization: { status: 'queued', run_id: 'creation-run' } });
}

test('saved domain_creation polls identity, profile and graph; identity alone is not readiness', async () => {
  const h = harness();
  h.calls.fetchDomainInitializationStatus[0].resolve(ok(status()));
  saved(h);
  assert.equal(h.calls.fetchSchedulerRun[0].args[0], 'creation-run');
  h.calls.fetchSchedulerRun[0].resolve(ok(run(0, stages[0])));
  await h.flush();
  assert.match(h.html(), /标准对象身份初始化/);
  h.poll();
  h.calls.fetchSchedulerRun[1].resolve(ok(run(1, stages[1])));
  await h.flush();
  assert.match(h.html(), /33%.*1 \/ 3 个阶段/);
  assert.match(h.html(), /标准对象画像构建/);
  assert.doesNotMatch(h.html(), /已就绪/);
  h.poll();
  h.calls.fetchSchedulerRun[2].resolve(ok(run(2, stages[2])));
  await h.flush();
  assert.match(h.html(), /67%.*2 \/ 3 个阶段/);
  assert.match(h.html(), /新闻匹配网络发布与索引/);
  assert.match(h.html(), /matching_network_not_published/);
  h.poll();
  h.calls.fetchSchedulerRun[3].resolve(ok(run(3, null, 'succeeded')));
  await h.flush();
  assert.equal(h.timers.size, 0);
  assert.equal(h.calls.fetchDomainInitializationStatus.length, 2);
  // Task completion is distinct from acceptance of the published/current network.
  assert.doesNotMatch(h.html(), /已就绪/);
  h.calls.fetchDomainInitializationStatus[1].resolve(ok(status('A', true)));
  await h.flush();
  assert.match(h.html(), /已就绪/);
  assert.match(h.html(), /network-A/);
  h.unmount();
});

test('a terminal creation run refresh supersedes an older in-flight status read', async () => {
  const h = harness();
  saved(h);
  h.calls.fetchSchedulerRun[0].resolve(ok(run(3, null, 'succeeded')));
  await h.flush();
  h.calls.fetchDomainInitializationStatus[1].resolve(ok(status('A', true)));
  await h.flush();
  h.calls.fetchDomainInitializationStatus[0].resolve(ok(status()));
  await h.flush();
  assert.match(h.html(), /network-A/);
  assert.doesNotMatch(h.html(), /matching_network_not_published/);
  h.unmount();
});

test('domain changes reject stale status success, failure and finally', async () => {
  const h = harness();
  h.domain('B');
  h.calls.fetchDomainInitializationStatus[1].resolve(ok(status('B', true)));
  await h.flush();
  h.calls.fetchDomainInitializationStatus[0].resolve(ok(status('A', true)));
  await h.flush();
  assert.match(h.html(), /network-B/);
  assert.doesNotMatch(h.html(), /network-A/);
  h.domain('C');
  h.domain('D');
  h.calls.fetchDomainInitializationStatus[2].reject(new Error('stale-status-error'));
  await h.flush();
  assert.match(h.html(), /读取中/);
  assert.doesNotMatch(h.html(), /stale-status-error|network-B/);
  h.unmount();
});

test('domain changes and unmount discard pending creation-run polling', async () => {
  for (const reject of [false, true]) {
    const h = harness();
    saved(h);
    h.calls.fetchSchedulerRun[0].resolve(ok(run(1, stages[1])));
    await h.flush();
    h.poll();
    h.domain('B');
    if (reject) h.calls.fetchSchedulerRun[1].reject(new Error('stale-poll-error'));
    else h.calls.fetchSchedulerRun[1].resolve(ok(run(3, null, 'succeeded')));
    await h.flush();
    assert.equal(h.timers.size, 0);
    assert.equal(h.calls.fetchDomainInitializationStatus.length, 2);
    assert.doesNotMatch(h.html(), /creation|stale-poll-error|3 \/ 3 个阶段/);
    h.unmount();
  }
  const h = harness();
  saved(h);
  h.unmount();
  h.calls.fetchSchedulerRun[0].resolve(ok(run(1, stages[1])));
  await h.flush();
  assert.equal(h.timers.size, 0);
  const polling = harness();
  saved(polling);
  polling.calls.fetchSchedulerRun[0].resolve(ok(run(1, stages[1])));
  await polling.flush();
  polling.poll();
  polling.unmount();
  polling.calls.fetchSchedulerRun[1].resolve(ok(run(3, null, 'succeeded')));
  await polling.flush();
  assert.equal(polling.timers.size, 0);
  assert.equal(polling.calls.fetchDomainInitializationStatus.length, 1);
});

test('poll requests do not overlap and recover from transport and API errors', async () => {
  const h = harness();
  saved(h);
  h.calls.fetchSchedulerRun[0].resolve(ok(run(1, stages[1])));
  await h.flush();
  h.poll();
  assert.equal(h.timers.size, 0);
  h.calls.fetchSchedulerRun[1].reject(new Error('temporary-transport-error'));
  await h.flush();
  assert.match(h.html(), /temporary-transport-error/);
  h.poll();
  h.calls.fetchSchedulerRun[2].resolve({ ok: false, error: 'temporary-api-error' });
  await h.flush();
  assert.match(h.html(), /temporary-api-error/);
  h.poll();
  h.calls.fetchSchedulerRun[3].resolve(ok(run(3, null, 'succeeded')));
  await h.flush();
  h.calls.fetchDomainInitializationStatus[1].resolve(ok(status('A', true)));
  await h.flush();
  assert.match(h.html(), /network-A/);
  assert.doesNotMatch(h.html(), /temporary-/);
  assert.equal(h.timers.size, 0);
  h.unmount();
});

test('failed graph publication remains blocked and failed enqueue does not poll', async () => {
  const h = harness();
  saved(h);
  h.calls.fetchSchedulerRun[0].resolve(ok({ ...run(2, stages[2], 'failed'), error_message: 'publication_failed' }));
  await h.flush();
  h.calls.fetchDomainInitializationStatus[1].resolve(ok(status()));
  await h.flush();
  assert.match(h.html(), /publication_failed/);
  assert.match(h.html(), /matching_network_not_published/);
  assert.doesNotMatch(h.html(), /已就绪/);
  assert.equal(h.timers.size, 0);
  h.unmount();
  const failed = harness();
  failed.set('result', { saved: true, passed: true, issues: [], metrics: {},
    matching_network_initialization: { status: 'failed', error: 'matching_network_task_enqueue_failed' } });
  assert.match(failed.html(), /配置已保存，但新闻匹配网络初始化任务未能创建/);
  assert.equal(failed.calls.fetchSchedulerRun, undefined);
  failed.unmount();
});

test('admin task labels include all three creation stages and no retired save field remains', () => {
  const admin = fs.readFileSync(path.resolve(__dirname, '../src/features/admin/HistoryQualityPanel.tsx'), 'utf8');
  for (const stage of stages) assert.ok(admin.includes(`${stage}:`));
  const client = fs.readFileSync(path.resolve(__dirname, '../src/api/client.ts'), 'utf8');
  assert.ok(client.includes('matching_network_initialization?:'));
  assert.ok(!client.includes('object_identity_initialization'));
  assert.ok(!source.includes('object_identity_initialization'));
});

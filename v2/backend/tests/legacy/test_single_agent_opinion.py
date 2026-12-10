import json
import shutil
from langchain_core.messages import SystemMessage
from app.research_lab import single_agent as agent, single_agent_state as state
from app.research_lab.single_agent_context import CurrentWork


def test_july_copy_distinguishes_opinion_from_facts_without_execution(tmp_path, monkeypatch):
    source = agent.ROOT / 'cmb-turnover-july-03'
    paths = [source / 'plan.json', source / 'note.json',
             *source.glob('execution-*.json'), *source.glob('review-*.json')]
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}
    for path in paths:
        shutil.copy2(path, tmp_path / path.name)
    proof = json.loads(next(tmp_path.glob('review-*.json')).read_text(encoding='utf-8'))
    monkeypatch.setattr(state, 'current_review', lambda directory: proof)
    work = CurrentWork(tmp_path)
    work.receive('用户已批准计划并启动，暂不结项。')
    messages = work.select([SystemMessage(content=agent.PROMPT)])
    facts = json.loads(messages[1].content)
    assert 'unit' not in facts['current_artifacts']['plan']
    assert facts['current_artifacts']['recorded_evidence'] == dict(
        source_version_recorded=True, execution_input_fingerprints_recorded=True)
    assert facts['research_opinion']['independently_verified'] is False
    assert '当前只需补充研究解释' in facts['current_action']
    assert not any('0.4579' in message.content for message in messages)
    submit = next(tool for tool in agent.research_tools(tmp_path) if tool.name == 'submit_plan')
    assert 'unit' not in submit.args
    assert before == {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}


def test_candidate_lookup_uses_explicit_selection_without_search_conflict(tmp_path, monkeypatch):
    root = tmp_path / 'source'
    (root / '.qdc').mkdir(parents=True)
    (root / '.qdc/marker.json').write_text('{}')
    (root / '数据字典.json').write_text('{}')
    monkeypatch.setattr(agent.library_metadata, '_source_root', lambda: root)
    calls = []
    def discover(candidate, **kwargs):
        calls.append((candidate, kwargs['query'], kwargs['offset']))
        return dict(items=[], page={}, facets={}, catalogue_version='test')
    monkeypatch.setattr(agent.library_metadata, 'discover', discover)
    tools = agent.research_tools(tmp_path)
    catalogue = next(tool for tool in tools if tool.name == 'catalogue')
    catalogue.invoke(dict(candidate_id='chosen', query='field', offset=10))
    assert calls == [('chosen', None, 0)]

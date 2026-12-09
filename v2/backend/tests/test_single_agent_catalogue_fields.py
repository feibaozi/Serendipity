import json
import sqlite3
import pytest
from app.research_lab import single_agent as agent


def test_field_search_and_pages_preserve_all_metadata():
    item = dict(candidate_id='chosen', fields=[
        dict(name='field_' + str(i), description='说明', aliases=['日期'] if i == 22 else [])
        for i in range(23)])
    pages = [agent.catalogue_detail(item, offset=offset) for offset in (0, 10, 20)]
    assert [field for page in pages for field in page['fields']] == item['fields']
    assert [page['page']['has_more'] for page in pages] == [True, True, False]
    assert all(page['page']['total'] == 23 for page in pages)
    found = agent.catalogue_detail(item, 'FIELD_22 日期')
    assert [field['name'] for field in found['fields']] == ['field_22']
    empty = agent.catalogue_detail(item, 'missing')
    assert empty['fields'] == [] and empty['page']['total'] == 0
    assert empty['page']['field_count'] == 23
    assert agent.catalogue_detail(item, offset=100)['fields'] == []
    with pytest.raises(ValueError):
        agent.catalogue_detail(item, offset=-1)


def test_september_metadata_search_pagination_and_recall(tmp_path, monkeypatch):
    original = agent.ROOT / 'cmb-turnover-september-pro-05'
    plan_path = original / 'plan.json'
    before = plan_path.read_bytes(), plan_path.stat().st_mtime_ns
    plan = json.loads(plan_path.read_text(encoding='utf-8'))
    index = original / 'index/qdc_catalogue.sqlite'
    with sqlite3.connect(index.resolve().as_uri() + '?mode=ro', uri=True) as db:
        item = json.loads(db.execute('SELECT item_json FROM catalogue_items WHERE candidate_id=?',
            (plan['selection']['candidate_id'],)).fetchone()[0])
    source = tmp_path / 'metadata'
    (source / '.qdc').mkdir(parents=True)
    (source / '.qdc/marker.json').write_text('{}')
    (source / '数据字典.json').write_text('{}')
    monkeypatch.setattr(agent.library_metadata, '_source_root', lambda: source)
    calls = []
    def discover(candidate, **kwargs):
        calls.append(candidate)
        assert kwargs['query'] is None and kwargs['offset'] == 0
        return dict(item=item)
    monkeypatch.setattr(agent.library_metadata, 'discover', discover)
    tools = {tool.name: tool for tool in agent.research_tools(tmp_path / 'session')}
    first = tools['catalogue'].invoke(dict(candidate_id=item['candidate_id']))
    assert len(first['fields']) == 10 and first['page']['field_count'] == len(item['fields'])
    second = tools['catalogue'].invoke(dict(candidate_id=item['candidate_id'], offset=10))
    assert first['fields'] != second['fields']
    found = tools['catalogue'].invoke(dict(candidate_id=item['candidate_id'], query='turnover_rate'))
    assert {field['name'] for field in found['fields']} == {'turnover_rate', 'turnover_rate_f'}
    assert len(calls) == 1
    recalled = tools['recall'].invoke(dict(reference=second['reference']))
    assert recalled['fields'] == second['fields'] and recalled['page'] == second['page']
    assert 'partitions' not in recalled
    assert len(json.dumps(first, ensure_ascii=False)) < len(json.dumps(item['fields'], ensure_ascii=False)) / 2
    assert before == (plan_path.read_bytes(), plan_path.stat().st_mtime_ns)

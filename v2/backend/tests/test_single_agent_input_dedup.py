import json
import shutil
from pathlib import Path
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage, convert_to_openai_messages
from app.research_lab import single_agent as agent
from app.research_lab.single_agent_context import CurrentWork


def test_saved_real_catalogue_run_keeps_facts_and_reasoning_without_repeated_bodies(tmp_path):
    original = agent.ROOT / 'qdc-field-discovery-pro-01'
    paths = sorted((original / 'requests').glob('*.json'), key=lambda path: path.stat().st_mtime_ns)
    before = {path: path.read_bytes() for path in paths}
    rows = [json.loads(path.read_text(encoding='utf-8')) for path in paths]
    shutil.copytree(original / 'tools', tmp_path / 'tools')
    work = CurrentWork(tmp_path)
    work.receive(rows[0]['packet']['messages'][2]['content'])
    expected_fields, expected_tables, expected_queries, seen = {}, {}, {}, set()
    old_chars = new_chars = 0
    for row in rows:
        raw = row['packet']['messages']
        history = [SystemMessage(content=raw[0]['content']), HumanMessage(content=raw[2]['content'])]
        pending = {}
        for message in raw[3:]:
            if message['role'] == 'assistant':
                calls = [dict(id=call['id'], name=call['function']['name'],
                              args=json.loads(call['function']['arguments']))
                         for call in message.get('tool_calls', [])]
                pending.update({call['id']: call for call in calls})
                history.append(AIMessage(content=message.get('content') or '', tool_calls=calls,
                    additional_kwargs=dict(reasoning_content=message['reasoning_content'])))
            elif message['role'] == 'tool':
                history.append(ToolMessage(content=message['content'], tool_call_id=message['tool_call_id']))
                if message['tool_call_id'] in seen:
                    continue
                seen.add(message['tool_call_id'])
                result = json.loads(message['content'])
                for item in result.get('items', []):
                    expected_tables.setdefault(item['candidate_id'], {}).update(item)
                if 'candidate_id' in result:
                    expected_tables.setdefault(result['candidate_id'], {}).update({
                        key: value for key, value in result.items() if key not in {
                            'fields', 'page', 'reference', 'metadata_reused', 'reused', 'next_action'}})
                for field in result.get('fields', []):
                    expected_fields[(result['candidate_id'], field['name'])] = field
                args = pending[message['tool_call_id']]['args']
                key = (args.get('candidate_id', ''), args.get('query', ''), args.get('offset', 0))
                expected_queries[key] = dict(page=result['page'], reference=result.get('reference'),
                    matches=([item['candidate_id'] for item in result['items']] if 'items' in result
                             else [field['name'] for field in result['fields']]))
        selected = work.select(history)
        facts = json.loads(selected[1].content)['current_results'].get('catalogue', {})
        local = work.value['facts'].get('catalogue', {})
        disk = json.loads((tmp_path/'context'/facts['path'].removeprefix('/context/')).read_text(encoding='utf-8')) if facts else {}
        visible_fields = {(candidate, name): field
                          for candidate, table in disk.get('tables', {}).items()
                          for name, field in table.get('fields', {}).items()}
        latest = []
        for message in reversed(selected):
            if message.type != 'tool':
                break
            result = json.loads(message.content)
            latest.append(result)
            visible_fields.update({(result['candidate_id'], field['name']): field
                                   for field in result.get('fields', [])})
        for (candidate, name), field in expected_fields.items():
            assert visible_fields[(candidate, name)] == field
        for candidate, metadata in expected_tables.items():
            for key, value in metadata.items():
                assert local['tables'][candidate][key] == value
        queries = {(query['arguments']['candidate_id'], query['arguments']['query'],
                    query['arguments']['offset']): {key: query[key] for key in ('page', 'reference', 'matches')}
                   for query in local.get('queries', {}).values()}
        assert queries == expected_queries
        assert 'queries' not in facts
        if latest:
            assert [json.loads(m.content) for m in history[-len(latest):]] == list(reversed(latest))
        original_ai = [m for m in history if m.type == 'ai']
        selected_ai = [m for m in selected if m.type == 'ai']
        assert selected_ai == original_ai
        assert [m.tool_call_id for m in selected if m.type == 'tool'] == [
            m.tool_call_id for m in history if m.type == 'tool']
        old_chars += len(json.dumps(raw, ensure_ascii=False))
        new_chars += len(json.dumps(convert_to_openai_messages(selected), ensure_ascii=False))
    assert len(expected_fields) == 69 and len(expected_queries) == 32
    assert new_chars < old_chars
    assert before == {path: path.read_bytes() for path in paths}
    print(json.dumps(dict(original_chars=old_chars, deduplicated_chars=new_chars,
                          fields=len(expected_fields), queries=len(expected_queries))))


def test_metadata_change_replaces_old_facts(tmp_path):
    (tmp_path / 'tools').mkdir()
    work = CurrentWork(tmp_path)
    for version in ('old', 'new'):
        reference = version + '-reference'
        (tmp_path / 'tools' / (reference + '.json')).write_text(
            json.dumps(dict(metadata_stamp=version)), encoding='utf-8')
        work.record_catalogue(dict(args=dict(candidate_id='table', query=version)), dict(
            candidate_id='table', fields=[dict(name=version, declared_type='DATE')],
            page=dict(total=1, offset=0), reference=reference))
    assert list(work.value['facts']['catalogue']['tables']['table']['fields']) == ['new']
    assert len(work.value['facts']['catalogue']['queries']) == 1


def test_recalled_metadata_and_facets_are_retained_once(tmp_path):
    (tmp_path / 'tools').mkdir()
    reference = 'a' * 32
    (tmp_path / 'tools' / (reference + '.json')).write_text(json.dumps(dict(
        metadata_stamp='v', request=dict(query='stock', offset=0))), encoding='utf-8')
    work = CurrentWork(tmp_path)
    work.receive('Inspect metadata')
    result = dict(items=[dict(candidate_id='table', table_label='Stocks')],
                  page=dict(total=1, offset=0), facets=dict(group=['A股']))
    source = [SystemMessage(content='rules'),
        AIMessage(content='', tool_calls=[dict(id='recall', name='recall',
            args=dict(reference=reference))]),
        ToolMessage(content=json.dumps(result), tool_call_id='recall')]
    output = work.select(source)
    catalogue = json.loads(output[1].content)['current_results']['catalogue']
    assert 'queries' not in catalogue
    assert catalogue['known_table_count'] == 1
    assert 'path' in catalogue
    assert json.loads(output[-1].content) == result
    local = list(work.value['facts']['catalogue']['queries'].values())
    assert local[0]['arguments']['query'] == 'stock'
    assert local[0]['facets'] == result['facets']


def test_old_searches_become_index_but_opened_fields_and_empty_scope_remain(tmp_path):
    work = CurrentWork(tmp_path)
    work.receive('Inspect metadata')
    work.record_catalogue(dict(args=dict(query='daily')), dict(
        items=[dict(candidate_id='unopened', table_label='Daily', description='long description'),
               dict(candidate_id='opened', table_label='Factors')], page=dict(total=2),
        reference='search'))
    work.record_catalogue(dict(args=dict(candidate_id='opened', query='rate')), dict(
        candidate_id='opened', table_label='Factors', fields=[dict(name='rate', description='percent')],
        page=dict(total=1, field_count=183, offset=0, has_more=False), reference='detail'))
    work.record_catalogue(dict(args=dict(candidate_id='opened', query='suspend')), dict(
        candidate_id='opened', table_label='Factors', fields=[],
        page=dict(total=0, field_count=183, offset=0, has_more=False), reference='empty'))
    view = work.catalogue_view()
    assert view['known_table_count'] == 2
    saved=json.loads((tmp_path/'context'/view['path'].removeprefix('/context/')).read_text(encoding='utf-8'))
    assert saved['tables']['opened']['fields']['rate']['description']=='percent'
    assert any(q['arguments']['query']=='suspend' and q['page']['total']==0 for q in saved['queries'].values())
    assert 'tables' not in view and 'queries' not in view
    assert work.value['facts']['catalogue']['tables']['unopened']['description'] == 'long description'


def test_resume_keeps_current_tool_turn_without_older_user_turn(tmp_path):
    work = CurrentWork(tmp_path)
    work.receive('Current task')
    first = AIMessage(content='', additional_kwargs=dict(reasoning_content='original first'),
        tool_calls=[dict(id='one', name='catalogue', args={})])
    second = AIMessage(content='', additional_kwargs=dict(reasoning_content='original second'),
        tool_calls=[dict(id='two', name='catalogue', args={})])
    result = json.dumps(dict(items=[], page=dict(total=0)))
    history = [SystemMessage(content='rules'), HumanMessage(content='Old task'),
        AIMessage(content='Old answer'), HumanMessage(content='Current task'),
        first, ToolMessage(content=result, tool_call_id='one'),
        second, ToolMessage(content=result, tool_call_id='two')]
    output = work.select(history)
    assert [message for message in output if message.type == 'ai'] == [first, second]

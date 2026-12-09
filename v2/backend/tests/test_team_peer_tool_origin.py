"""A peer helper must receive the approved tool evidence behind its real parent's ask."""
from contextlib import closing
import getpass
import json
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import (intraday_catalogue, intraday_selection, team_consultation, team_dispatch,
                              team_dispatch_summary, team_workspace)
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import canonical, seal
from test_research_lab_dialogue_u2 import env, ROUTE


@pytest.mark.parametrize('case', ['completed', 'unpaid_origin', 'changed_source', 'altered_source', 'other_task',
                                  'primary_stale', 'transport_unknown', 'direct_final', 'helper_tools'])
def test_peer_helper_inherits_only_actual_current_approved_tool_origin(env, tmp_path, monkeypatch, case):
    root = env.ws.root
    project = env.f.create('银行与科技盘中联动：核查银行行业身份及覆盖边界。', env.d['dataset_id'])
    monkeypatch.setattr(intraday_catalogue, 'SOURCE_ROOT', tmp_path)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    directory = tmp_path / 'cn_sw_index/index_info/full'
    directory.mkdir(parents=True)
    name = '银行工具回执边界核查'
    private = 'PRIVATE_COLUMN_VALUE_STAYS_LOCAL'
    pq.write_table(pa.table(dict(index_code=['801780.SI'], index_name=[name], index_type=['L1'],
                                 private_column=[private])), directory / 'all.parquet')
    intraday_selection.select(root, project, [('industry_directory', 'all')])
    chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
        ttl_seconds=600, mode='live', team_authorization='f' * 64)
    question, materials, version, path = rounds.context(root, project)
    assignments = [dict(task_ref='identity', role='data', goal='核对银行行业身份', completion_criteria='保留核查依据',
                        refs=['intraday_catalogue'], depends_on=[])]
    if case == 'other_task':
        assignments.append(dict(assignments[0], task_ref='separate', goal='独立复核目录身份'))
    first = compile_jobs(question, dict(initial_answer='先核行业目录，再请同事审查边界', minimum_delivery='目录依据与未知',
        assignments=assignments), review_version=version, allowed_refs=materials)
    with closing(sqlite3.connect(path)) as db, db:
        team_dispatch.start(db, version, question=question, materials=materials, first_reply=first)
        parent = team_dispatch.dispatch(db, version, first['assignments'][0]['task_id'])
    provider = transport.team_provider(root, project, confirm_external=True, review_version=version)
    calls, helper_inputs, observed_receipts, receipt_refs = [], [], [], []

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        calls.append(slot)
        text = json.dumps(messages, ensure_ascii=False)
        assert private not in text and str(tmp_path) not in text
        assistance = '本任务是同事的具体协助请求' in messages[0]['content']
        if slot == 'data':
            if assistance:
                raw = dict(tool_request=dict(op='lookup_industry_index', query='801780.SI'))
            elif calls.count('data') > len(assignments):
                raw = dict(observed='目录确认行业身份，协助回信指出报价覆盖仍未知。',
                           refs=[receipt_refs[-1], 'peer:' + request['request_id']], limits=[])
            else:
                raw = dict(tool_request=dict(op='lookup_industry_index', query='801780.SI'))
        elif slot == 'tool_data':
            if case == 'transport_unknown':
                raise OSError('Controlled transport interruption')
            envelope = json.loads(messages[-1]['content'])
            receipt = envelope['local_tool_receipt']
            assert envelope['source_ref'] in messages[0]['content']
            assert messages[0]['content'].count('严格按 JSON Schema') == 1
            assert receipt['status'] == 'matched' and receipt['matches'][0]['name'] == name
            observed_receipts.append(receipt)
            receipt_refs.append(envelope['source_ref'])
            if assistance:
                raw = dict(status='supported', finding='协助核查确认目录身份，报价覆盖仍未知。',
                           refs=[envelope['source_ref']])
            elif case == 'direct_final':
                raw = dict(observed='行业目录核查确认银行行业身份，尚不证明报价覆盖。',
                           refs=[envelope['source_ref']], limits=[])
            else:
                raw = dict(ask_role=dict(role='data' if case == 'helper_tools' else 'observer',
                    question='刚取得的行业身份核查能否证明报价覆盖？',
                    decision_use='据回信决定还需哪些受控核查', refs=[envelope['source_ref']], continuation=None))
        else:
            assert slot == 'observer'
            helper_inputs.append(json.loads(messages[1]['content']))
            raw = dict(status='supported', finding='该核查确认目录身份，尚不证明报价覆盖。', refs=[receipt_refs[0]])
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    initial = provider.role('data', parent)
    result = tools.accept(root, project, version, parent['task_id'], parent['binding'], chain, 1, initial, turn=0)
    assert provider.known_tool_reply('data', parent, 0, result) is None
    assert calls == ['data']
    if case == 'transport_unknown':
        with pytest.raises(rounds.RoleReceiptPending):
            provider.tool_turn('data', parent, 0, result)
        assert provider.known_tool_reply('data', parent, 0, result) is None
        before = list(calls)
        with pytest.raises(rounds.RoleReceiptPending, match='original tool receipt pending'):
            provider.tool_turn('data', parent, 0, result)
        assert calls == before == ['data', 'tool_data']
        with closing(sqlite3.connect(path)) as db:
            assert team_dispatch.status(db, version)['tasks'][parent['task_id']]['state'] == 'dispatched'
        return
    if case == 'unpaid_origin':
        with closing(sqlite3.connect(path)) as db:
            ref, = tools.consumed_sources(db, version, parent['task_id'], parent['binding'])
        action = dict(ask_role=dict(role='observer', question='核对目录核查边界', decision_use='决定后续核查',
                                   refs=[ref], continuation=None))
    else:
        action = provider.tool_turn('data', parent, 0, result)
        before = list(calls)
        assert provider.known_tool_reply('data', parent, 0, result) == action
        assert calls == before
    if case == 'direct_final':
        producer = transport.confirm_tool_completion(root, project, version, provider.chain, parent, 0, action)
        with closing(sqlite3.connect(path)) as db, db:
            team_dispatch.collect(db, version, parent['task_id'], binding=parent['binding'], reply=action,
                                  producer=producer)
            state = team_dispatch.status(db, version)
            work = team_workspace.view(db, state['notebook'])['work'][state['tasks'][parent['task_id']]['work_id']]
            assert work['packet']['binding'] == team_dispatch._sent(team_dispatch._history(db, version),
                                                                   parent['task_id'])['task']['binding']
            assert work['raw']['producer']['slot'] == 'tool_data'
            assert work['raw']['producer'] == producer
            assert work['source_scope'] == producer['source_scope']
            assert work['raw']['request_binding'] == parent['binding']
            assert work['raw']['wire_hash'] == producer['wire_hash'] != seal(parent['messages'])
            summary = team_dispatch_summary.preview(db, version)
            item, = summary['items']
            assert item['producer'] == producer
            assert item['material_scope']['materials'][receipt_refs[0]] == canonical(result)
        before = list(calls)
        rounds.verify_summary_tools(root, project, version, provider.chain, summary)
        assert calls == before
        return
    if case == 'other_task':
        with closing(sqlite3.connect(path)) as db, db:
            second = team_dispatch.dispatch(db, version, first['assignments'][1]['task_id'])
        second_raw = provider.role('data', second)
        second_result = tools.accept(root, project, version, second['task_id'], second['binding'], chain, 1,
                                     second_raw, turn=0)
        provider.tool_turn('data', second, 0, second_result)
    with closing(sqlite3.connect(path)) as db, db:
        request = team_consultation.submit_task(db, version, parent['binding'], action['ask_role'])
        assistant = team_dispatch.dispatch(db, version, request['task_id'])
    if case == 'helper_tools':
        helper_raw = provider.role('data', assistant)
        helper_result = tools.accept(root, project, version, assistant['task_id'], assistant['binding'],
                                     chain, 1, helper_raw, turn=0)
        helper_reply = provider.tool_turn('data', assistant, 0, helper_result)
        helper_producer = transport.confirm_tool_completion(root, project, version, provider.chain,
                                                            assistant, 0, helper_reply)
        with closing(sqlite3.connect(path)) as db, db:
            team_dispatch.collect(db, version, assistant['task_id'], binding=assistant['binding'],
                                  reply=helper_reply, producer=helper_producer)
            peer_record = team_consultation.view(db, version, request['request_id'])
            assert peer_record['answer']['source_scope'] == helper_producer['source_scope']
            resumed = team_dispatch.dispatch(db, version, parent['task_id'])
            sent = team_dispatch._sent(team_dispatch._history(db, version), parent['task_id'])
            assert receipt_refs[-1] in sent['task']['materials']
        parent_reply = provider.role('data', resumed)
        with closing(sqlite3.connect(path)) as db, db:
            team_dispatch.collect(db, version, parent['task_id'], binding=resumed['binding'], reply=parent_reply)
            summary = team_dispatch_summary.preview(db, version)
            peer_item, = summary['peer_assistance']
            assert peer_item['producer'] == helper_producer
            assert peer_item['material_scope']['materials'][receipt_refs[-1]] == canonical(helper_result)
        before = list(calls)
        rounds.verify_summary_tools(root, project, version, provider.chain, summary)
        assert calls == before == ['data', 'tool_data', 'data', 'tool_data', 'data']
        return
    if case == 'changed_source':
        original_preview = intraday_catalogue.preview
        monkeypatch.setattr(intraday_catalogue, 'preview', lambda *a, **kw:
                            dict(original_preview(*a, **kw), source_version='a' * 64))
    if case == 'altered_source':
        with closing(sqlite3.connect(path)) as db, db:
            notebook = team_workspace.view(db, team_dispatch.status(db, version)['notebook'])
            team_workspace.correct_source(db, notebook['project'], parent=notebook['head'],
                ref=receipt_refs[0], value='Altered safe evidence', reason='Isolated guard fixture')
    if case in ('unpaid_origin', 'changed_source', 'altered_source'):
        reason = {'unpaid_origin': 'actual bound model reply', 'changed_source': 'directory changed',
                  'altered_source': 'differs from its bound result'}[case]
        with pytest.raises(ValueError, match=reason):
            provider.role('observer', assistant)
        assert 'observer' not in calls
        return
    response = provider.role('observer', assistant)
    assert response['status'] == 'supported'
    assert calls == (['data', 'tool_data'] * (2 if case == 'other_task' else 1) + ['observer'])
    # Reaching the real observer transport proves verify_peer_origin accepted the
    # exact paid tool_data reply. This assertion checks evidence delivery separately.
    helper, = helper_inputs
    receipt = observed_receipts[0]
    assert canonical(receipt) in helper['materials'].values(), \
        'helper accepted a real tool-origin ask but received only the original catalogue'
    assert receipt_refs[0] in helper['materials']
    if case == 'other_task':
        assert receipt_refs[1] not in helper['materials']
    with closing(sqlite3.connect(path)) as db, db:
        event = tools.validate_source(db, version, receipt_refs[0])
        assert event['task_id'] == parent['task_id'] and event['request_binding'] == parent['binding']
        assert event['turn'] == 0 and event['result_binding'] == receipt_refs[0].removeprefix('tool:')
        team_dispatch.collect(db, version, assistant['task_id'], binding=assistant['binding'], reply=response)
        record = team_consultation.view(db, version, request['request_id'])
        assert record['answer']['reply']['refs'] == [receipt_refs[0]]
    if case in ('completed', 'primary_stale'):
        with closing(sqlite3.connect(path)) as db, db:
            resumed = team_dispatch.dispatch(db, version, parent['task_id'])
            resumed_task = team_dispatch._sent(team_dispatch._history(db, version), parent['task_id'])['task']
            assert resumed_task['materials'][receipt_refs[0]] == canonical(receipt)
        if case == 'primary_stale':
            original_preview = intraday_catalogue.preview
            monkeypatch.setattr(intraday_catalogue, 'preview', lambda *a, **kw:
                                dict(original_preview(*a, **kw), source_version='a' * 64))
            before = list(calls)
            with pytest.raises(ValueError, match='directory changed'):
                provider.role('data', resumed)
            assert calls == before
            return
        completed = provider.role('data', resumed)
        with closing(sqlite3.connect(path)) as db, db:
            team_dispatch.collect(db, version, parent['task_id'], binding=resumed['binding'], reply=completed)
            summary = team_dispatch_summary.preview(db, version)
            main_item, = summary['items']
            assert main_item['material_scope']['materials'][receipt_refs[0]] == canonical(receipt)
            assert main_item['reply']['refs'] == [receipt_refs[0], 'peer:' + request['request_id']]

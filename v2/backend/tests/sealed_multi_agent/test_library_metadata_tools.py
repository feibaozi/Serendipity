"""Library metadata uses normal tool receipts while old paid menus stay frozen."""
from contextlib import closing
from copy import deepcopy
import hashlib
import json
import sqlite3

import pytest
from jsonschema import validate

from app.api import research_team_tools as tools, research_role_transport as transport
from app.api.research_internal_check import operation_schema
from app.research_lab import specialist_pilot as pilot, specialist_rounds, team_dispatch as dispatch
from test_library_metadata import metadata
from test_assistance_tool_format_repair import lead_start, env
from test_team_role_receipt_boundaries import prepare_data
from test_team_dispatch import sample_reply


@pytest.fixture
def initial_owner(lead_start, monkeypatch):
    """Use a currently aligned project before testing the normal role tool receipt path."""
    from contextlib import closing
    from app.api import research_role_transport as transport
    from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
    s=lead_start
    s.update(outputs=[],wires=[],unknown=False)
    def send(route,messages,output,*,before_send,build_messages,native_request=False):
        before_send()
        slot=build_messages.__self__.purpose.split(':')[1]
        s['calls'].append(slot)
        projected=messages['messages'] if native_request else messages
        s['wires'].append((slot,deepcopy(json.loads(projected[1]['content']))))
        if s['unknown']:
            raise OSError('Fixed initial owner transport unknown')
        raw=s['outputs'].pop(0)
        if native_request:
            calls=[dict(id=item['id'],type='function',function=dict(name=item['name'],arguments=json.dumps(item['args'])))
                for item in raw.get('tool_calls',[])]
            provider_message=dict(role='assistant',content=raw['content'],tool_calls=calls or None)
            return dict(content=provider_message['content'],tool_calls=provider_message['tool_calls'],
                provider_message=provider_message,finish_reason='tool_calls' if calls else 'stop',usage=None)
        return dict(content=json.dumps(raw),finish_reason='stop',usage=None)
    monkeypatch.setattr(transport.model_channel,'send_once',send)
    s['provider']=transport.team_provider(s['root'],s['project'],confirm_external=True,review_version=s['version'])
    context=transport.lead_start_context(s['root'],s['project'],s['version'],s['chain'])
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.bootstrap(db,s['version'],project=s['project'],question=context['question'],materials=context['materials'],
            lead_request_binding=context['lead_request_binding'],authorization_binding=context['authorization_binding'])
        prepared=dispatch._history(db,s['version'])[0]
        s['wid']=owner.ensure(db,s['version'],s['project'],dict(stage='lead',request_binding=context['lead_request_binding']),
            dict(stage='lead',prepare_binding=prepared['binding']))
        s['packet']=owner.prepare(db,s['version'],s['wid'])
    return s


def test_metadata_tool_schema_and_normal_receipt_are_nonobservational(initial_owner, metadata):
    s = initial_owner
    schema = operation_schema('library_metadata')
    validate(dict(op='library_metadata'), schema)
    with pytest.raises(Exception):
        validate(dict(op='library_metadata', path='C:/private'), schema)
    task, packet = prepare_data(s)
    assert 'ISO YYYY-MM-DD strings or date-typed values' in packet['tool_instructions']
    assert 'candidates without local registration' in packet['tool_instructions']
    assert 'checks current source permissions before reading' in packet['tool_instructions']
    raw = dict(tool_request=dict(op='library_metadata'))
    s['outputs'].append(raw)
    assert s['provider'].role('data', packet) == raw
    result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
        s['chain'], 1, raw, turn=0)
    assert result['status'] == 'available' and result['metadata_only']
    with specialist_rounds.read_snapshot(s['path']) as db:
        receipt = tools.consumed_history(db, s['version'], task['task_id'], packet['binding'], 0)[0]
        source = tools.validate_source(db, s['version'], receipt['ref'])
        assert source['evidence_kind'] == 'material_reference'
        from app.research_lab import team_consultation, team_dispatch
        ref = receipt['ref']
        assert team_consultation.evidence_roots(db, s['version'], ref) == {ref: 'material_reference'}
        assert team_consultation.has_material_basis(db, s['version'], ref) is False
        with pytest.raises(team_dispatch.ObservationBasisRejected) as rejected:
            team_dispatch.require_observation_basis(db, s['version'], task['task_id'],
                dict(observed='Target coverage is present.', refs=[ref]))
        assert rejected.value.refs == {ref}
        team_dispatch.require_observation_basis(db, s['version'], task['task_id'],
            dict(observed=None, refs=[], limits=['Only the catalogue fields were checked.']))
    assert tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
        s['chain'], 1, raw, turn=0) == result
    assert all('OLD_CASE_ANSWER' not in item['logical_key'] for item in result['items'])
    assert tools.require_current_result(s['root'], {}, result) is None
    with s['workspace'].connection(readonly=True) as db:
        for table in ('flow_v2_plans', 'flow_v2_approvals', 'flow_v2_starts'):
            assert db.execute('SELECT count(*) FROM ' + table).fetchone()[0] == 0


@pytest.mark.parametrize('repaired', [False, True])
def test_peer_ask_accepts_new_tool_evidence_and_rejects_unowned_ref(initial_owner, metadata, repaired, monkeypatch):
    from app.research_lab import team_consultation as peer, team_action_repair as action, team_rejection as rejection
    from app.research_lab.planning import seal
    s = initial_owner
    task, packet = prepare_data(s)
    raw = dict(tool_request=dict(op='library_metadata'))
    s['outputs'].append(raw)
    assert s['provider'].role('data', packet) == raw
    tool_result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
                               s['chain'], 1, raw, turn=0)
    with closing(sqlite3.connect(s['path'])) as db, db:
        receipt = tools.consumed_history(db, s['version'], task['task_id'], packet['binding'], 0)[0]
        ask = dict(role='custodian', question='请核目录证据支持的范围。',
                   decision_use='决定下一步查证范围。', refs=[receipt['ref']], continuation=None)
        sent = next(row['event'] for row in dispatch._history(db, s['version'])
                    if row['event']['op'] == 'dispatch' and row['event']['task_id'] == task['task_id'])
        with pytest.raises(ValueError):
            peer.require_issued_reply(tools._issued_schema(sent), dict(ask_role=ask))
        with pytest.raises(ValueError):
            peer.submit_task(db, s['version'], packet['binding'], dict(ask, refs=['tool:unowned']))
        if repaired:
            bad = dict(ask_role=dict(ask, refs=['tool:unowned']))
            s['outputs'].append(bad)
            assert s['provider'].tool_turn('data', packet, 0, tool_result) == bad
            original_producer = transport.confirm_tool_completion(s['root'], s['project'], s['version'],
                                                                  s['chain'], packet, 0, bad)
            dispatch.collect(db, s['version'], task['task_id'], binding=packet['binding'],
                             error='Invalid assistance reference', rejected_reply=bad, producer=original_producer)
            base = action.base(db, s['version'], task['task_id'], project=s['project'])
            rejection.record(db, s['version'], 'task_action', base['origin_ticket'], raw=bad, origin=base,
                errors=rejection.safe_action_errors(base, bad, ValueError('Invalid reference')),
                producer={key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')})
            claim = rejection.prepare(db, s['version'], 'task_action', base['origin_ticket'],
                                      base_request=base, project=s['project'])
            messages = transport._Provider._messages(claim)
            assert '当前修订动作是 ask_role' in messages[0]['content']
            assert set(json.loads(messages[1]['content'])) == {'current', 'problems'}
            db.commit()
            from app.research_lab import team_dispatch_summary as summary
            project_repair = transport._role_repair_projection
            def checked_projection(db, *args, **kwargs):
                scope = summary._summary_proof_call.get()
                assert scope is not None and scope['db'] is db
                return project_repair(db, *args, **kwargs)
            monkeypatch.setattr(transport, '_role_repair_projection', checked_projection)
            ticket = rejection.ticket(s['project'], claim)
            assert s['provider'].known_role_repair('data', claim, ticket) is None
            assert s['provider'].role_repair_unreserved('data', claim, ticket)
            monkeypatch.setattr(transport, '_role_repair_projection', project_repair)
            producer = dict(slot='repair_data', ticket=rejection.ticket(s['project'], claim), wire_hash=seal(claim))
            action.receive(db, s['version'], task['task_id'], packet=claim, raw=dict(ask_role=ask), producer=producer)
            family = rejection.replay(db, s['version'], 'task_action', base['origin_ticket'])
            assert family['status'] == 'accepted', family
            request = peer.view(db, s['version'], family['application']['application']['request_id'])
            assert request['request']['refs'] == [receipt['ref']]
            return
        result = peer.submit_task(db, s['version'], packet['binding'], ask)
        request = peer.view(db, s['version'], result['request_id'])
        assert request['request']['refs'] == [receipt['ref']]
        assert peer.submit_task(db, s['version'], packet['binding'], ask) == result


def test_expired_local_query_reports_authorization_before_read(initial_owner, metadata, monkeypatch):
    s = initial_owner
    task, packet = prepare_data(s)
    raw = dict(tool_request=dict(op='library_metadata'))
    s['outputs'].append(raw)
    assert s['provider'].role('data', packet) == raw
    monkeypatch.setattr(tools.intraday_reads.chain_budget, '_gate', lambda *args: 'expired')
    monkeypatch.setattr(tools, '_perform', lambda *a, **kw: pytest.fail('unauthorized query'))
    result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'],
                          s['chain'], 1, raw, turn=0)
    assert result['code'] == 'research_chain_expired'
    assert result['status'] == 'rejected' and not result['formal_execution_authorized']


def test_project_read_grant_only_routes_qdc_inspections_and_adoptions():
    dataset = 'library_dataset_' + 'd' * 64
    qdc = dict(binding='q', event=dict(result=dict(operation='catalogue_inspect', status='available', dataset_id=dataset)))
    other = dict(binding='o', event=dict(result=dict(operation='catalogue_inspect', status='available', dataset_id='other')))
    rows = [qdc, other]
    assert tools._qdc_read_operation(dict(op='catalogue_inspect', dataset_id=dataset), rows)
    assert tools._qdc_read_operation(dict(op='catalogue_adopt', inspect_refs=['tool:q']), rows)
    for intent in (dict(op='catalogue_inspect', dataset_id='other'),
                   dict(op='catalogue_adopt', inspect_refs=['tool:q', 'tool:o']),
                   dict(op='catalogue_adopt', inspect_refs=[]), dict(op='catalogue_profile'),
                   dict(op='prototype_run'), dict(op='minute_window')):
        assert not tools._qdc_read_operation(intent, rows)


def test_recheck_wakes_paid_tool_before_first_local_write(initial_owner, metadata, monkeypatch):
    from app.api import research_team_worker as worker
    from app.research_lab.planning import seal
    s = initial_owner
    task, packet = prepare_data(s)
    row = dict(job_id=seal([s['project'], s['version'], s['chain'], 1]), project_id=s['project'],
               review_version=s['version'], chain_id=s['chain'], round_number=1, stage='begin')
    monkeypatch.setattr(worker, '_execution_diagnostics', lambda *args: [dict(source='execution:'+task['task_id'])])
    raw = dict(tool_request=dict(op='library_metadata'))
    s['outputs'].append(raw)
    assert s['provider'].role('data', packet) == raw
    calls = list(s['calls'])
    first = list(worker._execution_recheck_tickets(s['root'], row))
    assert len(first) == 1 and list(worker._execution_recheck_tickets(s['root'], row)) == first
    result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'], s['chain'], 1, raw, turn=0)
    continuation = list(worker._execution_recheck_tickets(s['root'], row))
    assert len(continuation) == 1 and continuation != first
    assert s['calls'] == calls
    s['unknown'] = True
    with pytest.raises(Exception):
        s['provider'].tool_turn('data', packet, 0, result)
    assert not list(worker._execution_recheck_tickets(s['root'], row))


def test_interrupted_metadata_query_finishes_original_turn_once(initial_owner, metadata, monkeypatch):
    s = initial_owner
    task, packet = prepare_data(s)
    raw = dict(tool_request=dict(op='library_metadata', query='收盘价'))
    s['outputs'].append(raw)
    assert s['provider'].role('data', packet) == raw
    args = (s['root'], s['project'], s['version'], task['task_id'], packet['binding'], s['chain'], 1, raw)
    perform = tools._perform
    def interrupted(*args, **kwargs):
        raise RuntimeError('interrupted before result')
    with monkeypatch.context() as patch:
        patch.setattr(tools, '_perform', interrupted)
        with pytest.raises(RuntimeError, match='interrupted'):
            tools.accept(*args, turn=0)
    # A second consumer finishes while the first consumer is outside the write transaction.
    def another_consumer(*inner, **kwargs):
        with monkeypatch.context() as patch:
            patch.setattr(tools, '_perform', perform)
            saved = tools.accept(*args, turn=0)
        return saved
    monkeypatch.setattr(tools, '_perform', another_consumer)
    result = tools.accept(*args, turn=0)
    assert result['page']['total'] == 1
    assert tools.accept(*args, turn=0) == result
    with specialist_rounds.read_snapshot(s['path']) as db:
        subject = ['role_local_tools', s['version'], 'data', packet['binding']]
        assert [r['event']['op'] for r in specialist_rounds.history(db, subject)] == ['request', 'result']


def test_native_tool_contract_contains_metadata_schema_without_source_authority(metadata):
    contract = pilot.sdk_method_tool_contract()
    assert operation_schema('library_metadata') in contract['schema']['oneOf']
    result = tools._perform(None, {}, 'data', dict(intent=dict(op='library_metadata'), purpose='Discover candidates'), (), {})
    assert result['formal_execution_authorized'] is False
    detail = tools._perform(None, {}, 'data', dict(intent=dict(op='library_metadata', candidate_id=result['items'][0]['candidate_id']),
                                                purpose='Read one metadata entry'), (), {})
    assert detail['item']['registered'] is False


def test_catalogue_old_discovery_survives_only_new_sources_not_changed_seen_source(env):
    from app.research_lab.planning import DatasetCapability
    old = tools._catalogue_result(env.ws.root)
    source = env.f._source(env.d['dataset_id']).model_dump()
    env.f.register_dataset(DatasetCapability.model_validate(dict(source, dataset_id='extra_source')))
    env.f.register_data_facts(dict(env.d, dataset_id='extra_source'))
    tools.require_current_result(env.ws.root, {}, old)
    assert len(old['items']) == 1 and len(tools._catalogue_result(env.ws.root)['items']) == 2
    env.f.register_dataset(DatasetCapability.model_validate(dict(source, available_time='source_verified',
        availability_basis='A real changed source declaration.')))
    with pytest.raises(ValueError, match='permission changed|source binding mismatch'):
        tools.require_current_result(env.ws.root, {}, old)
    env.f.register_dataset(DatasetCapability.model_validate(dict(source, research_allowed=False)))
    with pytest.raises(ValueError, match='permission changed|source binding mismatch'):
        tools.require_current_result(env.ws.root, {}, old)


def test_old_paid_tool_continuation_uses_its_original_catalogue_menu(initial_owner, monkeypatch):
    s = initial_owner
    old = tuple(op for op in pilot.CATALOGUE_OPERATIONS if op != 'library_metadata')
    with monkeypatch.context() as scoped:
        scoped.setattr(pilot, 'CATALOGUE_OPERATIONS', old)
        scoped.setattr(tools, 'CATALOGUE_OPS', set(old))
        task, packet = prepare_data(s)
        intent = dict(tool_request=dict(op='catalogue_discover'))
        s['outputs'].append(intent)
        assert s['provider'].role('data', packet) == intent
        result = tools.accept(s['root'], s['project'], s['version'], task['task_id'], packet['binding'], s['chain'], 1, intent, turn=0)
        raw = dict(tool_request=dict(op='library_metadata'))
        s['outputs'].append(raw)
        assert s['provider'].tool_turn('data', packet, 0, result) == raw
    calls = list(s['calls'])
    def forbidden(*args, **kwargs):
        raise AssertionError('Historical paid reply cannot be resent')
    monkeypatch.setattr(transport.model_channel, 'send_once', forbidden)
    assert s['provider'].tool_turn('data', packet, 0, result) == raw
    assert s['calls'] == calls
    from app.research_lab import library_metadata
    monkeypatch.setattr(library_metadata, 'discover', forbidden)
    rejected = tools.accept(s['root'], s['project'], s['version'], task['task_id'],
        packet['binding'], s['chain'], 1, raw, turn=1)
    assert rejected['status'] == 'rejected'
    assert rejected['code'] == 'operation_outside_issued_contract'
    assert s['calls'] == calls


def test_library_selection_qualification_registration_and_adoption_normal_tools(initial_owner, metadata, tmp_path):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from app.research_lab import library_qualification as q
    s=initial_owner
    folder=metadata/'alpha'/'full'
    folder.mkdir(parents=True,exist_ok=True)
    data_path=folder/'part.parquet'
    pq.write_table(pa.Table.from_pylist([
        dict(symbol='X',d='2026-02-01',value=17.,private='NEVER_SEND'),
        dict(symbol='Y',d='2026-02-01',value=99.,private='NEVER_SEND')]),data_path)
    sku_path=metadata/'alpha'/'.sku.json'
    sku=json.loads(sku_path.read_text(encoding='utf-8'))
    sku['parts']['full/part.parquet'].update(sha256=hashlib.sha256(data_path.read_bytes()).hexdigest(),
        bytes=data_path.stat().st_size,date_min='2026-02-01',date_max='2026-02-01')
    sku_path.write_text(json.dumps(sku),encoding='utf-8')
    q.admit(s['root'],metadata,authority_ref='current-goal:library-research-purpose')
    task,packet=prepare_data(s)
    previous=None
    def perform(intent,turn):
        nonlocal previous
        raw=dict(tool_request=intent)
        s['outputs'].append(raw)
        if turn==0:
            assert s['provider'].role('data',packet)==raw
        else:
            assert s['provider'].tool_turn('data',packet,turn-1,previous)==raw
        result=tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],
            s['chain'],1,raw,turn=turn)
        assert result['status']=='available',result
        with specialist_rounds.read_snapshot(s['path']) as db:
            receipt=tools.consumed_history(db,s['version'],task['task_id'],packet['binding'],turn)[-1]
            tools.validate_source(db,s['version'],receipt['ref'])
        previous=result
        return result,receipt['ref']
    index,_=perform(dict(op='library_metadata'),0)
    candidate=next(i['candidate_id'] for i in index['items'] if i['logical_key']=='alpha')
    qualified,qref=perform(dict(op='library_qualify',candidate_id=candidate,symbol_field='symbol',date_field='d',
        fields=['value'],symbols=['X'],start='2026-02-01',end='2026-02-01'),1)
    assert qualified['matching_rows']==1 and qualified['trading_calendar_coverage_verified'] is False
    registered,_=perform(dict(op='library_register',qualification_ref=qref,reason='Use the selected qualified local snapshot.'),2)
    inspection,iref=perform(dict(op='catalogue_inspect',dataset_id=registered['dataset_id']),3)
    adopted,_=perform(dict(op='catalogue_adopt',inspect_refs=[iref],reason='Selected inspected source for later method design.'),4)
    assert adopted['adopted'][0]['inspection']==inspection
    assert 'NEVER_SEND' not in json.dumps([index,qualified,registered,inspection,adopted])
    assert registered['external_allowed'] is False
    calls=list(s['calls'])
    duplicate=tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,
        dict(tool_request=dict(op='library_register',qualification_ref=qref,reason='Use the selected qualified local snapshot.')),turn=2)
    assert duplicate==registered and s['calls']==calls
    with s['workspace'].connection(readonly=True) as db:
        for name in ('flow_v2_plans','flow_v2_approvals','flow_v2_starts'):
            assert db.execute('SELECT count(*) FROM '+name).fetchone()[0]==0
    # A new, paid role action with a different reason cannot restore source ACL.
    changed=dict(tool_request=dict(op='library_register',qualification_ref=qref,
        reason='Register the same qualified snapshot with a revised explanation.'))
    s['outputs'].append(changed)
    assert s['provider'].tool_turn('data',packet,4,adopted)==changed
    from app.research_lab.flow_v2 import ResearchFlowV2
    from test_research_lab_dialogue_u2 import ROUTE
    flow=ResearchFlowV2(s['workspace'],ROUTE)
    source=flow._source(registered['dataset_id'])
    flow.register_dataset(source.model_copy(update={'research_allowed':False}))
    def originals():
        with s['workspace'].connection(readonly=True) as db:
            return [tuple(db.execute('SELECT * FROM '+name+' WHERE dataset_id=?',(source.dataset_id,)).fetchone())
                for name in ('flow_sources','flow_v2_facts')]
    before=originals()
    rejected=tools.accept(s['root'],s['project'],s['version'],task['task_id'],packet['binding'],s['chain'],1,changed,turn=5)
    assert rejected['status']=='rejected' and 'library registration changed' in rejected['reason']
    assert originals()==before

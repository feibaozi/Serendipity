"""Actual tool journals feed the same primary/PeerAnswer repair and workspace rules."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_role_transport as transport, research_team_round as rounds, research_team_tools as tools
from app.api.research_metadata_jobs import compile_jobs
from app.research_lab import intraday_catalogue, intraday_selection, team_dispatch as dispatch
from app.research_lab import team_primary_repair, team_assistance_repair, team_consultation as peer
from app.research_lab import team_rejection as rejection, team_workspace as workspace, team_dispatch_summary as summary
from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply


@pytest.fixture
def setup_tool(env, tmp_path, monkeypatch):
    root = env.ws.root
    monkeypatch.setattr(intraday_catalogue, 'SOURCE_ROOT', tmp_path)
    directory = tmp_path / 'cn_sw_index/index_info/full'
    directory.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=['801780.SI'], index_name=['合成银行'], index_type=['L1'])),
        directory / 'all.parquet')
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)

    def create(kind, role, fault=None):
        project = env.f.create('银行与科技盘中联动：核查受限目录及资料边界。', env.d['dataset_id'])
        intraday_selection.select(root, project, [('industry_directory', 'all')])
        chain = ResearchChain(env.ws).create(project, TEAM_OBSERVATION_LIMITS, confirmed_by=getpass.getuser(),
            ttl_seconds=600, mode='live', team_authorization='a' * 64)
        question, materials, version, path = rounds.context(root, project)
        parent_role = 'data' if kind == 'assistance' else role
        first = compile_jobs(question, dict(initial_answer='先核目录与证据。', minimum_delivery='可核资料与限制。',
            assignments=[dict(task_ref='scope', role=parent_role, goal='核资料边界。', completion_criteria='保留依据。',
                refs=['intraday_catalogue'], depends_on=[])]), review_version=version, allowed_refs=materials)
        parent_id = first['assignments'][0]['task_id']
        calls = []

        def send(route, messages, output, *, before_send, build_messages):
            before_send()
            slot = build_messages.__self__.purpose.split(':')[1]
            calls.append(slot)
            body = json.loads(messages[1]['content'])
            inputs = body['task'] if 'task' in body else body
            assignment = json.loads(json.loads(inputs['minimum_delivery'])['assignment'])
            if kind == 'assistance' and assignment['kind'] == 'primary':
                raw = dict(ask_role=dict(role=role, question='请核目录依据。', decision_use='决定证据边界。',
                    refs=['intraday_catalogue'], continuation=None))
            elif slot.startswith('tool_'):
                if kind == 'assistance':
                    raw = dict(status='supported', finding='LOCAL_BAD_TOOL_FINAL', refs=['LOCAL_BAD_REF'])
                else:
                    raw = sample_reply(role, 'intraday_catalogue')
                    if role == 'data':
                        raw['limits'][0]['refs'] = ['LOCAL_BAD_REF']
                    else:
                        raw['method_id'] = 'LOCAL_INVALID_METHOD'
            else:
                raw = dict(tool_request=dict(op='lookup_industry_index', query='801780.SI') if role == 'data'
                           else dict(op='discover'))
            return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

        monkeypatch.setattr(transport.model_channel, 'send_once', send)
        provider = transport.team_provider(root, project, confirm_external=True, review_version=version)
        with closing(sqlite3.connect(path)) as db, db:
            dispatch.start(db, version, question=question, materials=materials, first_reply=first)
            request = dispatch.dispatch(db, version, parent_id)
        raw = provider.role(parent_role, request)
        if kind == 'assistance':
            with closing(sqlite3.connect(path)) as db, db:
                asked = peer.submit_task(db, version, request['binding'], raw['ask_role'])
                request = dispatch.dispatch(db, version, asked['task_id'])
            raw = provider.role(role, request)
        result = tools.accept(root, project, version, request['task_id'], request['binding'], chain, 1, raw, turn=0)
        raw = provider.tool_turn(role, request, 0, result)
        origin = transport.confirm_tool_completion(root, project, version, chain, request, 0, raw)
        retained = deepcopy(origin)
        if fault == 'missing':
            retained = None
        elif fault == 'turn':
            retained['tool_turn'] = 1
        elif fault == 'wire':
            retained['wire_hash'] = 'f' * 64
        elif fault == 'scope':
            retained['source_scope'] = {}
        with closing(sqlite3.connect(path)) as db, db:
            with pytest.raises(ValueError):
                dispatch.collect(db, version, request['task_id'], binding=request['binding'], reply=raw, producer=origin)
            dispatch.collect(db, version, request['task_id'], binding=request['binding'], error='Fixed tool final rejected',
                rejected_reply=raw, producer=retained)
        domain = team_primary_repair if kind == 'primary' else team_assistance_repair
        return dict(project=project, version=version, path=path, request=request, raw=raw, origin=origin,
                    domain=domain, kind=kind, role=role, calls=calls, root=root, parent_id=parent_id)

    return create


@pytest.mark.parametrize('kind,role', [('primary', 'data'), ('primary', 'method'), ('assistance', 'data'), ('assistance', 'method')])
def test_tool_final_repair_keeps_exact_parser_scope_and_actual_old_producer(setup_tool, kind, role):
    s = setup_tool(kind, role)
    with closing(sqlite3.connect(s['path'])) as db, db:
        task_id, version, domain = s['request']['task_id'], s['version'], s['domain']
        sent = dispatch._sent(dispatch._history(db, version), task_id)
        frozen_task = deepcopy(sent['task'])
        base = domain.base(db, version, task_id, project=s['project'])
        assert base['origin_producer'] == s['origin'] and base['source_scope'] == s['origin']['source_scope']
        assert base['reply_packet'] == tools.completion_packet(db, version, sent, 0)
        assert base['origin_ticket'] == transport.task_ticket(s['project'], version, s['request'])
        assert base['origin_ticket'] != base['origin_producer']['ticket']
        safe = rejection.safe_primary_errors if kind == 'primary' else rejection.safe_assistance_errors
        rejection.record(db, version, kind, base['origin_ticket'], raw=s['raw'], origin=base,
            errors=safe(base, s['raw'], ValueError('fixed original contract failure')),
            producer={key: s['origin'][key] for key in ('slot', 'ticket', 'wire_hash')})
        packet = rejection.prepare(db, version, kind, base['origin_ticket'], base_request=base, project=s['project'])
        producer = dict(slot='repair_' + role, ticket=rejection.ticket(s['project'], packet),
                        wire_hash=seal(transport._Provider._messages(packet)))
        ref = next(iter(base['source_scope']))
        raw = (dict(status='unknown', finding='Actual tool receipt retained as evidence', refs=[ref])
               if kind == 'assistance' else sample_reply(role, 'intraday_catalogue'))
        if kind == 'primary' and role == 'data':
            raw['limits'][0]['refs'] = [ref]
        state = domain.receive(db, version, task_id, packet=packet, raw=raw, producer=producer)
        assert state['tasks'][task_id]['state'] == 'returned'
        work = workspace.view(db, state['notebook'])['work'][state['tasks'][task_id]['work_id']]
        assert work['packet'] == frozen_task and work['source_scope'] == base['source_scope']
        assert work['raw']['producer'] == producer and work['raw']['origin_producer'] == s['origin']
        assert work['raw']['question_version'] == frozen_task['binding']
        assert work['raw']['request_binding'] == packet['binding']
        assert domain.require_base(db, version, base, current=False) == base
        if kind == 'assistance':
            parent = dispatch.dispatch(db, version, s['parent_id'])
            dispatch.collect(db, version, s['parent_id'], binding=parent['binding'], reply=sample_reply('data', 'intraday_catalogue'))
        evidence = summary.preview(db, version)
        effective = evidence['items'][0] if kind == 'primary' else evidence['peer_assistance'][0]
        assert effective['producer'] == producer and effective['repair_binding'] == packet['binding']


@pytest.mark.parametrize('fault', ['missing', 'turn', 'wire', 'scope'])
def test_tool_final_without_exact_retained_producer_cannot_become_ordinary_repair(setup_tool, fault):
    s = setup_tool('primary', 'data', fault)
    with closing(sqlite3.connect(s['path'])) as db:
        with pytest.raises(ValueError):
            s['domain'].base(db, s['version'], s['request']['task_id'], project=s['project'])
        assert dispatch.status(db, s['version'])['tasks'][s['request']['task_id']]['state'] == 'failed'

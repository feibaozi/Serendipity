"""Isolated operator-attestation contract tests; no network or real-case writes."""
from contextlib import closing
from copy import deepcopy
import getpass
import json
import sqlite3

import pytest

from app.research_lab import engineering_transport_reconciliation as reconciliation
from app.research_lab import team_dispatch as dispatch
from app.research_lab.planning import canonical, seal
from team_primary_fixture import current_primary
from test_team_dispatch import inputs, sample_reply


def setup(db, ledger):
    current_primary(db, 'p', **inputs())
    state = dispatch.status(db, 'p')
    data, = [key for key, job in state['tasks'].items() if job['role'] == 'data']
    request = dispatch.dispatch(db, 'p', data)
    dispatch.collect(db, 'p', data, binding=request['binding'], reply=sample_reply('data'))
    task, = [key for key, job in dispatch.status(db, 'p')['tasks'].items() if job['role'] == 'method']
    request = dispatch.dispatch(db, 'p', task)
    project = dispatch._history(db, 'p')[0]['event']['project']
    ticket = seal(['precompute_team_task', project, 'p', task, request['binding']])
    from app.api.research_team_tools import messages
    wire = messages('method', request)
    ledger.executescript('CREATE TABLE model_grants(grant_id TEXT,document TEXT);'
        'CREATE TABLE model_receipts(grant_id TEXT,request_key TEXT,input_document TEXT,result TEXT);'
        'CREATE TABLE chain_model_links(chain_id TEXT,grant_id TEXT,round_number INT,project_id TEXT,request_key TEXT);')
    grant = dict(grant_id='grant', project_id=project, chain_id='chain', round_number=1,
        purpose='precompute_team:method', protocol_id='precompute_team:method', mode='live',
        external_allowed=True, packet_hash=seal(wire), prompt_hash=seal(wire[0]['content']))
    result = dict(request_key=ticket, mode='live', status='unknown', error_type='ValueError',
                  http_status=None, elapsed_ms=None)
    ledger.execute('INSERT INTO model_grants VALUES (?,?)', ('grant', canonical(grant)))
    ledger.execute('INSERT INTO model_receipts VALUES (?,?,?,?)', ('grant', ticket, canonical(wire), canonical(result)))
    ledger.execute('INSERT INTO chain_model_links VALUES (?,?,?,?,?)', ('chain', 'grant', 1, project, ticket))
    attestation = dict(kind='engineering_operator_attestation', operator=getpass.getuser(),
        confirmed_historical_local_rejection=True, original_ticket=ticket, wire_hash=seal(wire),
        wrapper_sha256='a'*64, proof_report_hash='b'*64, original_sender_calls=0,
        before_send_calls=0, observed_send_boundary=False,
        explanation='Engineering fixture operator reviewed an exact local preflight rejection.')
    return dict(project=project, task_id=task, original_ticket=ticket, grant_id='grant',
        attestation=attestation, expected_head=dispatch.status(db, 'p')['head']), request, data


@pytest.mark.parametrize('phase', [None, 'local_pre_send_rejected'])
def test_attested_reopen_is_append_only_and_idempotent_after_redispatch(tmp_path, monkeypatch, phase):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, closing(sqlite3.connect(':memory:')) as ledger:
        args, old, data = setup(db, ledger)
        if phase:
            result = json.loads(ledger.execute('SELECT result FROM model_receipts').fetchone()[0])
            result['transport_phase'] = phase
            ledger.execute('UPDATE model_receipts SET result=?', (canonical(result),))
        frozen_receipts = ledger.execute('SELECT * FROM model_receipts').fetchall()
        frozen_journal = dispatch._history(db, 'p')
        binding = reconciliation.reopen(db, ledger, 'p', **args)
        assert dispatch.status(db, 'p')['tasks'][args['task_id']]['state'] == 'ready'
        assert dispatch.status(db, 'p')['tasks'][data]['state'] == 'returned'
        assert reconciliation.reopen(db, ledger, 'p', **args) == binding
        # A reviewed new projection is required; identical old wire cannot be resent.
        with pytest.raises(ValueError, match='changed reviewed wire'):
            dispatch.dispatch(db, 'p', args['task_id'])
        original = dispatch.prepare_skill_messages
        def new_protocol(packet, skills):
            result = original(packet, skills)
            result['messages'][0]['content'] += '\nEngineering new wire protocol fixture.'
            result['manifest']['wire_hash'] = seal(result['messages'])
            result['binding'] = seal(result['manifest'])
            return result
        monkeypatch.setattr(dispatch, 'prepare_skill_messages', new_protocol)
        new = dispatch.dispatch(db, 'p', args['task_id'])
        assert new['binding'] != old['binding']
        assert new['transport_reconciliation_binding'] == binding
        assert reconciliation.reopen(db, ledger, 'p', **args) == binding
        assert ledger.execute('SELECT * FROM model_receipts').fetchall() == frozen_receipts
        assert dispatch._history(db, 'p')[:len(frozen_journal)] == frozen_journal
        assert reconciliation.require_record(db, ledger, 'p', binding)['binding'] == binding


@pytest.mark.parametrize('fault', ['confirmation', 'sender', 'callback', 'boundary', 'wire',
    'ticket', 'grant', 'project', 'head', 'returned', 'http', 'elapsed', 'exception', 'operator',
    'forged_wire', 'prompt', 'reserved', 'authorized', 'provider', 'unknown_phase',
    'content', 'model', 'request_id', 'usage'])
def test_rejects_unconfirmed_or_misbound_unknown_transport(tmp_path, fault):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, closing(sqlite3.connect(':memory:')) as ledger:
        args, _, _ = setup(db, ledger)
        if fault == 'confirmation': args['attestation']['confirmed_historical_local_rejection'] = False
        elif fault == 'sender': args['attestation']['original_sender_calls'] = 1
        elif fault == 'callback': args['attestation']['before_send_calls'] = 1
        elif fault == 'boundary': args['attestation']['observed_send_boundary'] = True
        elif fault == 'wire': args['attestation']['wire_hash'] = 'f'*64
        elif fault == 'ticket': args['original_ticket'] = 'f'*64
        elif fault == 'grant': args['grant_id'] = 'wrong'
        elif fault == 'project': args['project'] = 'other'
        elif fault == 'head': args['expected_head'] = 'f'*64
        elif fault == 'operator': args['attestation']['operator'] = 'other-operator'
        elif fault in ('forged_wire', 'prompt'):
            grant = json.loads(ledger.execute('SELECT document FROM model_grants').fetchone()[0])
            if fault == 'forged_wire':
                wire = json.loads(ledger.execute('SELECT input_document FROM model_receipts').fetchone()[0])
                wire[1]['content'] += ' '
                ledger.execute('UPDATE model_receipts SET input_document=?', (canonical(wire),))
                grant['packet_hash'] = args['attestation']['wire_hash'] = seal(wire)
            else:
                grant['prompt_hash'] = 'f'*64
            ledger.execute('UPDATE model_grants SET document=?', (canonical(grant),))
        else:
            result = json.loads(ledger.execute('SELECT result FROM model_receipts').fetchone()[0])
            key, value = dict(returned=('status', 'returned'), http=('http_status', 200),
                elapsed=('elapsed_ms', 1), exception=('error_type', 'TimeoutError'),
                reserved=('transport_phase', 'reserved'), authorized=('transport_phase', 'transport_authorized'),
                provider=('transport_phase', 'provider_returned'), unknown_phase=('transport_phase', 'other'),
                content=('content', ''), model=('model', 'deepseek-flash'),
                request_id=('request_id', 'provider-id'), usage=('usage', {}))[fault]
            result[key] = value
            ledger.execute('UPDATE model_receipts SET result=?', (canonical(result),))
        before = deepcopy(dispatch._history(db, 'p'))
        with pytest.raises(ValueError): reconciliation.reopen(db, ledger, 'p', **args)
        assert dispatch._history(db, 'p') == before


@pytest.mark.parametrize('fault', ['foreign_source', 'changed_result', 'changed_grant', 'changed_wire'])
def test_read_proof_rechecks_exact_original_ledger(tmp_path, fault):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, closing(sqlite3.connect(':memory:')) as ledger:
        args, _, _ = setup(db, ledger)
        binding = reconciliation.reopen(db, ledger, 'p', **args)
        if fault == 'foreign_source':
            binding = 'f'*64
        elif fault == 'changed_result':
            result = json.loads(ledger.execute('SELECT result FROM model_receipts').fetchone()[0])
            result['local_note'] = 'changed after the attested record'
            ledger.execute('UPDATE model_receipts SET result=?', (canonical(result),))
        elif fault == 'changed_grant':
            grant = json.loads(ledger.execute('SELECT document FROM model_grants').fetchone()[0])
            grant['chain_id'] = 'other'
            ledger.execute('UPDATE model_grants SET document=?', (canonical(grant),))
        else:
            ledger.execute("UPDATE model_receipts SET input_document='[]'")
        with pytest.raises(ValueError):
            reconciliation.require_record(db, ledger, 'p', binding)

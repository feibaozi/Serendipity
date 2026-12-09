"""Accept-layer freeze and replay checks with a controlled in-memory journal."""
from contextlib import nullcontext
from copy import deepcopy
import json
import pytest

from app.api import research_role_transport as transport, research_team_tools as tools
from app.research_lab import specialist_skills
from app.research_lab.specialist_pilot import TRIAL_BINDING_PROTOCOL
from app.research_lab.planning import seal
from test_trial_request_binding import design
from test_team_prototype_runner import sample


@pytest.mark.parametrize('initial_block', [None, 'permission', 'missing_design'])
def test_accept_freezes_effective_request_before_pending_and_reuses_it(monkeypatch, tmp_path, initial_block):
    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def close(self):
            pass

    db = Connection()
    rows = []
    subject = ['role_local_tools', 'version', 'method', 'binding']
    assigned = {'dataset': '{}'}
    sent = dict(task=dict(materials=assigned))
    monkeypatch.setattr(tools.review, 'context', lambda *args: ('question', assigned, 'version', tmp_path / 'journal.db'))
    monkeypatch.setattr(tools.sqlite3, 'connect', lambda *args, **kwargs: db)
    monkeypatch.setattr(tools, '_target', lambda *args: subject)
    monkeypatch.setattr(tools.team_dispatch, '_write', lambda *args: nullcontext())
    from app.research_lab import team_dispatch_summary
    monkeypatch.setattr(team_dispatch_summary, 'proof_scope', lambda *args: nullcontext())
    monkeypatch.setattr(tools.team_dispatch, 'status', lambda *args: dict(
        tasks={'task': dict(role='method', kind='primary', depends_on=[])}, notebook='notebook'))
    monkeypatch.setattr(tools.team_dispatch, '_history', lambda *args: [])
    monkeypatch.setattr(tools.team_dispatch, '_sent', lambda *args: sent)
    monkeypatch.setattr(transport, '_verify_successor_origin', lambda *args: None)
    monkeypatch.setattr(tools.specialist_rounds, 'history', lambda *args: rows)

    def append(db, subject, existing, event):
        binding = str(len(rows))
        rows.append(dict(event=deepcopy(event), binding=binding))
        return binding

    monkeypatch.setattr(tools, '_append', append)
    monkeypatch.setattr(tools.team_dispatch.ws, 'add_tool_source', lambda *args, **kwargs: None)
    monkeypatch.setattr(tools, 'validate_source', lambda *args: {})
    monkeypatch.setattr(tools, 'require_current_result', lambda *args: None)
    monkeypatch.setattr(tools.intraday_reads.chain_budget, 'connection', lambda *args: nullcontext(db))
    monkeypatch.setattr(tools.intraday_reads.chain_budget, '_document', lambda *args: dict(team_authorization='permission'))
    checks = []
    monkeypatch.setattr(tools.intraday_reads, '_check', lambda *args: checks.append('current_permission'))
    from app.api import research_metadata_jobs
    monkeypatch.setattr(research_metadata_jobs, 'has_method_validation_policy', lambda *args: True)
    monkeypatch.setattr(tools, 'consumed_sources', lambda *args: {})
    resolutions = []

    def resolve(*args, **kwargs):
        resolutions.append('resolved')
        raw = args[5]
        return dict(raw, method_design=design('A')), dict(method_source='prior'), None

    monkeypatch.setattr(tools, '_bind_trial_request', resolve)
    actual = []

    def pending(*args):
        actual.append(deepcopy(args[-1]))
        raise tools.review.RoleReceiptPending('test pending original attempt')

    monkeypatch.setattr(tools, '_prototype_result', pending)
    raw = dict(tool_request=dict(op='prototype_run', prototype=sample()))
    if initial_block == 'permission':
        def deny(*args):
            raise ValueError('current chain permission denied')
        monkeypatch.setattr(tools.intraday_reads, '_check', deny)
    elif initial_block == 'missing_design':
        monkeypatch.setattr(tools, '_bind_trial_request', lambda *args, **kwargs: (
            deepcopy(raw['tool_request']), {}, 'Synthetic binding requires a first method_design selected by this role.'))
    if initial_block is not None:
        result = tools.accept(tmp_path, 'project', 'version', 'task', 'binding', 'chain', 1, raw, turn=0)
        assert result['status'] == 'rejected' and actual == [] and len(rows) == 2
        if initial_block == 'missing_design':
            assert 'first method_design' in result['reason']
            assert 'method_design' not in rows[0]['event']['request']['intent']
            frozen = deepcopy(rows)
            monkeypatch.setattr(tools, '_bind_trial_request', lambda *args, **kwargs: (
                (_ for _ in ()).throw(AssertionError('frozen request must not be rebound'))))
            assert tools.accept(tmp_path, 'project', 'version', 'task', 'binding', 'chain', 1, raw, turn=0) == result
            assert rows == frozen and actual == []
        return
    with pytest.raises(tools.review.RoleReceiptPending):
        tools.accept(tmp_path, 'project', 'version', 'task', 'binding', 'chain', 1, raw, turn=0)
    event = rows[0]['event']
    assert event['input_intent'] == raw['tool_request']
    assert event['intent_hash'] == seal(raw['tool_request'])
    assert event['request']['intent']['method_design'] == design('A')
    assert event['effective_intent_hash'] == seal(event['request']['intent'])

    def finish(*args):
        actual.append(deepcopy(args[-1]))
        return dict(status='rejected', reason='Concrete capability gap')

    monkeypatch.setattr(tools, '_prototype_result', finish)
    result = tools.accept(tmp_path, 'project', 'version', 'task', 'binding', 'chain', 1, raw, turn=0)
    assert result['reason'] == 'Concrete capability gap'
    assert resolutions == ['resolved'] and actual[0] == actual[1]
    assert len(checks) == 2 and len(rows) == 2
    assert tools.accept(tmp_path, 'project', 'version', 'task', 'binding', 'chain', 1, raw, turn=0) == result
    assert len(actual) == 2 and len(rows) == 2
    changed = deepcopy(raw)
    changed['tool_request']['prototype']['purpose'] = 'different intent'
    with pytest.raises(ValueError, match='conflicting tool intent'):
        tools.accept(tmp_path, 'project', 'version', 'task', 'binding', 'chain', 1, changed, turn=0)


def test_current_design_projection_is_latest_bounded_selection(monkeypatch):
    packet = dict(manifest=dict(skills=[], trial_binding_protocol=TRIAL_BINDING_PROTOCOL))
    reply = dict(messages=[dict(role='system', content='rules'), dict(role='user',
        content=json.dumps(dict(task=dict(materials={'dataset': '{}'}))))])
    monkeypatch.setattr(specialist_skills, 'prepare_skill_messages', lambda *args: reply)
    turns = [dict(ref='prototype:' + ref * 64,
        request=dict(intent=dict(op='prototype_run', method_design=design(label)), old_raw='PRIVATE_RAW'),
        result=dict(status='rejected', reason='diagnostic'), binding_error=None,
        trial_binding=dict(method_version=seal(design(label))),
        synthetic_authorization=dict(kind='current_team_authorization')) for ref, label in [('a', 'A'), ('b', 'B')]]
    turns.append(dict(ref='tool:' + 'f' * 64, request=dict(intent=dict(op='prototype_capabilities')),
                      result=dict(operators=[])))
    wire = tools.messages('method', packet, turns, reply_packet=dict(trial_binding_protocol=TRIAL_BINDING_PROTOCOL))
    decoded = [json.loads(row['content']) for row in wire[2:] if row['role'] == 'user']
    assert all('current_method_design' not in row for row in decoded[:-1])
    assert decoded[-1]['current_method_design'] == design('B')
    assert decoded[-1]['current_method_version'] == seal(design('B'))
    assert 'PRIVATE_RAW' not in json.dumps(wire)
    assert 'method_design' not in json.loads(wire[2]['content'])['tool_request']

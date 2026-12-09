"""A rejected paid tool final keeps its producing ticket and consumed evidence."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport, research_team_tools as tools
from app.api import research_team_round as rounds
from app.research_lab import team_dispatch as dispatch, team_primary_repair as primary, team_rejection
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env
from test_team_primary_repair_transport import scenario as primary_scenario
from test_team_assistance_repair_transport import scenario as assistance_scenario
from app.research_lab import team_assistance_repair as assistance


@pytest.fixture
def tool_origin(primary_scenario):
    def create(*, wrong_raw=False):
        s = primary_scenario(intraday=True)
        s['tool'] = True
        packet = s['request']
        raw = s['provider'].role('data', packet)
        result = tools.accept(s['root'], s['project'], s['version'], s['task_id'], packet['binding'],
                              s['chain'], 1, raw, turn=0)
        raw = s['provider'].tool_turn('data', packet, 0, result)
        producer = transport.confirm_tool_completion(s['root'], s['project'], s['version'], s['chain'], packet, 0, raw)
        if wrong_raw:
            raw = dict(raw, observed='This text was never returned by the original tool model')
        with closing(sqlite3.connect(s['path'])) as db, db:
            with pytest.raises(ValueError) as failure:
                dispatch.collect(db, s['version'], s['task_id'], binding=packet['binding'], reply=raw, producer=producer)
            dispatch.collect(db, s['version'], s['task_id'], binding=packet['binding'],
                             error='Retained rejected tool final', rejected_reply=raw, producer=producer)
            base = primary.base(db, s['version'], s['task_id'], project=s['project'])
            assert base['origin_producer'] == producer and base['source_scope'] == producer['source_scope']
            errors = team_rejection.safe_primary_errors(base, raw, failure.value)
            initial = {key: producer[key] for key in ('slot', 'ticket', 'wire_hash')}
            team_rejection.record(db, s['version'], 'primary', base['origin_ticket'], raw=raw,
                                  errors=errors, producer=initial, origin=base)
            claim = team_rejection.prepare(db, s['version'], 'primary', base['origin_ticket'],
                                           base_request=base, project=s['project'])
        s.update(base=base, claim=claim, original_producer=producer,
                 ticket=transport.role_repair_ticket(s['project'], s['version'], claim))
        return s
    return create


def test_tool_final_repair_uses_actual_paid_tool_wire_and_accepted_proof(tool_origin):
    s = tool_origin()
    provider, claim, ticket = s['provider'], s['claim'], s['ticket']
    assert provider.known_role_repair('data', claim, ticket) is None
    raw = provider.repair_role('data', claim, ticket)
    producer = dict(slot='repair_data', ticket=ticket, wire_hash=seal(provider._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = primary.receive(db, s['version'], s['task_id'], packet=claim, raw=raw, producer=producer)
        assert state['tasks'][s['task_id']]['state'] == 'returned'
        notebook = dispatch.ws.view(db, state['notebook'])
        work = notebook['work'][state['tasks'][s['task_id']]['work_id']]
        assert work['source_scope'] == s['original_producer']['source_scope']
        assert work['raw']['producer'] == producer
        assert work['packet']['binding'] == work['raw']['question_version']
    provider.released = False
    assert provider.known_role_repair('data', claim, ticket) == raw
    transport.verify_role_repair_completion(s['root'], s['project'], s['version'], s['chain'],
                                            s['task_id'], s['request']['binding'], raw, producer)
    assert s['calls'] == ['data', 'tool_data', 'repair_data']


def test_tool_final_repair_refuses_raw_absent_from_actual_paid_tool(tool_origin):
    s = tool_origin(wrong_raw=True)
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].repair_role('data', s['claim'], s['ticket'])
    assert s['calls'] == before


def test_unknown_tool_final_repair_keeps_original_repair_ticket(tool_origin):
    s = tool_origin()
    s['unknown'] = True
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_role('data', s['claim'], s['ticket'])
    assert s['provider'].known_role_repair('data', s['claim'], s['ticket']) is None
    with pytest.raises(rounds.RoleReceiptPending):
        s['provider'].repair_role('data', s['claim'], s['ticket'])
    assert s['calls'] == ['data', 'tool_data', 'repair_data']


@pytest.mark.parametrize('fault', ['turn', 'scope', 'ticket', 'sibling'])
def test_tool_final_repair_refuses_changed_origin_claim(tool_origin, fault):
    s = tool_origin()
    claim = deepcopy(s['claim'])
    if fault == 'turn':
        claim['evidence']['origin_producer']['tool_turn'] = 1
    elif fault == 'scope':
        claim['evidence']['source_scope'] = {}
    elif fault == 'ticket':
        claim['evidence']['origin_producer']['ticket'] = claim['evidence']['origin_ticket']
    else:
        claim['evidence']['task_id'] = s['sibling']
    claim['binding'] = seal({key: value for key, value in claim.items() if key != 'binding'})
    before = list(s['calls'])
    with pytest.raises(ValueError):
        s['provider'].repair_role('data', claim, transport.role_repair_ticket(s['project'], s['version'], claim))
    assert s['calls'] == before


def test_assistance_tool_final_repair_uses_peer_contract_and_exact_paid_origin(assistance_scenario):
    s = assistance_scenario(helper_role='data', helper_tool=True)
    item = s['failed_helper']()
    helper = item['helper']
    with closing(sqlite3.connect(s['path'])) as db, db:
        base = assistance.base(db, s['version'], helper['task_id'], project=s['project'])
        origin = base['origin_producer']
        assert origin['slot'] == 'tool_data' and origin['source_scope'] == base['source_scope']
        errors = team_rejection.safe_assistance_errors(base, item['raw'], item['error'])
        team_rejection.record(db, s['version'], 'assistance', base['origin_ticket'], raw=item['raw'], errors=errors,
                              producer={key: origin[key] for key in ('slot', 'ticket', 'wire_hash')}, origin=base)
        claim = team_rejection.prepare(db, s['version'], 'assistance', base['origin_ticket'],
                                       base_request=base, project=s['project'])
    ticket = transport.role_repair_ticket(s['project'], s['version'], claim)
    raw = s['provider'].repair_role('data', claim, ticket)
    assert raw['status'] == 'supported' and 'observed' not in raw
    producer = dict(slot='repair_data', ticket=ticket, wire_hash=seal(s['provider']._messages(claim)))
    with closing(sqlite3.connect(s['path'])) as db, db:
        state = assistance.receive(db, s['version'], helper['task_id'], packet=claim, raw=raw, producer=producer)
        assert state['tasks'][helper['task_id']]['state'] == 'returned'
        work = dispatch.ws.view(db, state['notebook'])['work'][state['tasks'][helper['task_id']]['work_id']]
        assert work['source_scope'] == base['source_scope'] and work['raw']['origin_producer'] == origin
    assert s['provider'].known_role_repair('data', claim, ticket) == raw
    transport.verify_role_repair_completion(s['root'], s['project'], s['version'], s['chain'],
                                            helper['task_id'], helper['binding'], raw, producer)
    assert s['calls'] == ['data', 'data', 'tool_data', 'repair_data']


@pytest.mark.parametrize('already_paid', [False, True])
def test_tool_final_repair_rechecks_registered_source_before_send_or_known(tool_origin, already_paid):
    s = tool_origin()
    if already_paid:
        s['provider'].repair_role('data', s['claim'], s['ticket'])
    with closing(sqlite3.connect(s['path'])) as db, db:
        notebook = dispatch.ws.view(db, dispatch.status(db, s['version'])['notebook'])
        ref = next(iter(s['base']['source_scope']))
        dispatch.ws.correct_source(db, notebook['project'], parent=notebook['head'], ref=ref,
                                   value='Changed registered tool evidence', reason='Isolated source integrity test')
    before = list(s['calls'])
    with pytest.raises(ValueError):
        if already_paid:
            s['provider'].known_role_repair('data', s['claim'], s['ticket'])
        else:
            s['provider'].repair_role('data', s['claim'], s['ticket'])
    assert s['calls'] == before

"""Role-rejection contract tests; actual paid provenance is checked by transport/API tests."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.research_lab import specialist_pilot, team_rejection as rejection
from app.research_lab.planning import seal
from test_team_primary_rejection import setup
from test_team_assistance_rejection import setup_failure


def tool_origin(db, *, stage='primary'):
    if stage == 'primary':
        base, raw, error = setup(db)
    else:
        base, raw = setup_failure(db, role='data')
        error = ValueError('Known peer contract rejection')
    ref = 'tool:' + 'c' * 64
    source = dict(value='{"status":"matched","matches":[{"code":"801780.SI"}]}', version='d' * 64)
    base['materials'][ref] = source['value']
    base['source_versions'][ref] = source['version']
    inputs = deepcopy(base['reply_packet']['inputs'])
    inputs['materials'] = deepcopy(base['materials'])
    packet = (specialist_pilot.packet if stage == 'primary' else specialist_pilot.peer_packet)('data', inputs)
    base['reply_packet'] = packet
    base['schema'] = dict(deepcopy(packet['schema']['oneOf'][0]), **{'$defs': deepcopy(packet['schema']['$defs'])})
    base['source_scope'] = {ref: source}
    base['origin_producer'] = dict(slot='tool_data', ticket=seal(['precompute_team_tool', 'p', base['version'], 'data', base['request_binding'], 0]),
                                 wire_hash='e' * 64, tool_turn=0, source_scope=deepcopy(base['source_scope']))
    return base, raw, error


def trim(base):
    return {key: base['origin_producer'][key] for key in ('slot', 'ticket', 'wire_hash')}


def test_tool_origin_rejection_uses_actual_tool_descriptor_not_family_ticket(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, error = tool_origin(db)
        assert base['origin_ticket'] != base['origin_producer']['ticket']
        state = rejection.record(db, 'v', 'primary', base['origin_ticket'], origin=base, raw=raw,
            errors=rejection.safe_primary_errors(base, raw, error), producer=trim(base))
        claim = rejection.prepare(db, 'v', 'primary', base['origin_ticket'], base_request=base, project='p')
        assert state['origin'] == claim['evidence'] == base
        assert claim['request_binding'] == base['origin_ticket']
        assert claim['evidence']['source_scope'] == base['origin_producer']['source_scope']
        repaired = dict(observed=None, refs=[], limits=[dict(kind='missing', text='Still no observation rows.',
                       refs=list(base['source_scope']), recheck='Provide registered observations.')])
        final = rejection.receive(db, 'v', 'primary', base['origin_ticket'], binding=claim['binding'], raw=repaired,
            status='accepted', producer=dict(slot='repair_data', ticket=rejection.ticket('p', claim), wire_hash='f' * 64))
        assert final['status'] == 'accepted'


@pytest.mark.parametrize('fault', ['ordinary_slot', 'turn', 'ticket', 'scope', 'wire', 'missing_origin', 'missing_scope'])
def test_tool_origin_contract_rejects_forged_or_omitted_descriptor(tmp_path, fault):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, error = tool_origin(db)
        if fault == 'ordinary_slot':
            base['origin_producer']['slot'] = 'data'
        elif fault == 'turn':
            base['origin_producer']['tool_turn'] = 1
        elif fault == 'ticket':
            base['origin_producer']['ticket'] = base['origin_ticket']
        elif fault == 'scope':
            base['source_scope'] = {}
        elif fault == 'wire':
            base['origin_producer']['wire_hash'] = 'not-a-wire-hash'
        elif fault == 'missing_origin':
            del base['origin_producer']
        else:
            del base['source_scope']
        with pytest.raises(ValueError):
            rejection.record(db, 'v', 'primary', base['origin_ticket'], origin=base, raw=raw,
                errors=rejection.safe_primary_errors(base, raw, error),
                producer=dict(slot='tool_data', ticket='e' * 64, wire_hash='e' * 64))


def test_original_producer_must_equal_frozen_descriptor_exactly(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, error = tool_origin(db)
        errors = rejection.safe_primary_errors(base, raw, error)
        for producer in (dict(slot='data', ticket=base['origin_ticket'], wire_hash='e' * 64), dict(trim(base), wire_hash='f' * 64)):
            with pytest.raises(ValueError):
                rejection.record(db, 'v', 'primary', base['origin_ticket'], origin=base, raw=raw,
                                 errors=errors, producer=producer)


def test_tool_assistance_keeps_peer_contract_and_original_failure_identity(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, error = tool_origin(db, stage='assistance')
        rejection.record(db, base['version'], 'assistance', base['origin_ticket'], origin=base, raw=raw,
            errors=rejection.safe_assistance_errors(base, raw, error), producer=trim(base))
        claim = rejection.prepare(db, base['version'], 'assistance', base['origin_ticket'], base_request=base, project='p')
        assert claim['evidence']['repair_of_failure'] == base['repair_of_failure']
        reply = dict(status='supported', finding='工具核查仅能确认目录身份。', refs=list(base['source_scope']))
        state = rejection.receive(db, base['version'], 'assistance', base['origin_ticket'], binding=claim['binding'], raw=reply,
            status='accepted', producer=dict(slot='repair_data', ticket=rejection.ticket('p', claim), wire_hash='f' * 64))
        assert state['status'] == 'accepted' and state['origin']['origin_producer']['slot'] == 'tool_data'


def test_tool_scope_must_be_part_of_the_frozen_parsing_materials(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        base, raw, error = tool_origin(db)
        ref, = base['source_scope']
        base['source_versions'][ref] = 'a' * 64
        with pytest.raises(ValueError, match='scope'):
            rejection.record(db, 'v', 'primary', base['origin_ticket'], origin=base, raw=raw,
                errors=rejection.safe_primary_errors(base, raw, error), producer=trim(base))

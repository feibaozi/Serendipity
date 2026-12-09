"""Static register, purpose and actual tool/peer lineage remain distinct."""
from contextlib import closing
import sqlite3

import pytest

from app.api import research_team_tools as tools
from app.research_lab import team_consultation as peer, team_dispatch as dispatch
from app.research_lab.planning import canonical, seal
from team_primary_fixture import current_primary


def test_static_purpose_survives_a_material_lookup(tmp_path, monkeypatch):
    kinds = dict(dataset='availability_evidence', intraday_catalogue='availability_evidence',
        catalog='availability_evidence', alignment='intent', intent_confirmation='intent',
        research_intent='intent', team_capabilities='capability_declaration',
        work_contract='capability_declaration', description_spec='design_preview', future_entry='unclassified_material')
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        dispatch.bootstrap(db, 'v', project='fixture', question='Check the source purpose.',
            materials=dict.fromkeys(kinds, 'Identical reviewed text.'), lead_request_binding=seal('request'),
            authorization_binding=seal('authorization'))
        refs = {'tool:' + seal(key): key for key in kinds}
        # A material lookup carries its authenticated original ref. This fixture
        # isolates static classification; the live lookup validator has separate tests.
        def bound_lookup(_, version, ref):
            return dict(evidence_kind='material_reference', value=canonical(dict(
                operation='material_lookup', status='available', original_ref=refs[ref])))
        monkeypatch.setattr(tools, 'validate_source', bound_lookup)
        for ref, original in refs.items():
            for cited in (original, ref):
                assert peer.evidence_roots(db, 'v', cited) == {original: kinds[original]}
                assert peer.has_material_basis(db, 'v', cited) == (kinds[original] == 'availability_evidence')
        with pytest.raises(ValueError, match='unbound static'):
            peer.evidence_roots(db, 'v', 'missing')


def test_mixed_peer_answer_cannot_upgrade_confirmed_intent_to_observation(tmp_path):
    with closing(sqlite3.connect(tmp_path / 'journal.sqlite')) as db, db:
        refs = ['catalog', 'intent_confirmation']
        setup = current_primary(db, 'v', question='Check the sources.',
            materials=dict(catalog='Registered synthetic catalogue.',
                           intent_confirmation=canonical(dict(minimum_delivery='Document actual evidence.'))),
            decision=dict(initial_answer='Inspect scope.', minimum_delivery='Document actual evidence.', assignments=[
                dict(task_ref='data', role='data', goal='Check actual evidence.', completion_criteria='State limitations.',
                     refs=refs, depends_on=[])]))
        task_id = setup['task_ids']['data']
        request = dispatch.dispatch(db, 'v', task_id)
        asked = peer.submit_task(db, 'v', request['binding'], dict(role='observer', question='Check these sources.',
                                 decision_use='Separate intent from availability.', refs=refs))
        helper = dispatch.dispatch(db, 'v', asked['task_id'])
        dispatch.collect(db, 'v', asked['task_id'], binding=helper['binding'],
            reply=dict(status='supported', finding='The sources have separate purposes.', refs=refs))
        cited = 'peer:' + asked['request_id']
        assert peer.evidence_roots(db, 'v', cited) == dict(catalog='availability_evidence', intent_confirmation='intent')
        assert not peer.has_material_basis(db, 'v', cited)
        dispatch.require_observation_basis(db, 'v', task_id, dict(observed='Catalogue registration.', refs=['catalog']))
        for forbidden in ('intent_confirmation', cited):
            with pytest.raises(dispatch.ObservationBasisRejected):
                dispatch.require_observation_basis(db, 'v', task_id, dict(observed='Coverage confirmed.', refs=[forbidden]))
            dispatch.require_observation_basis(db, 'v', task_id, dict(observed=None, refs=[],
                limits=[dict(kind='missing', text='No qualified coverage.', refs=[forbidden], recheck=None)]))

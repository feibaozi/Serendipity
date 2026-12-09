from concurrent.futures import ThreadPoolExecutor
import json

from fastapi import FastAPI
from fastapi.testclient import TestClient
import numpy as np
import pytest

from app.api.object_graph import router
from app.db import connection
from app.object_graph.models import BindingDraft, ResearchProfile
from app.object_graph.profiles import ClaimDraft, ProfileUpdate, get_profile, update_profile
from app.object_graph.repository import create_object
from app.object_graph.service import bind_node, unbind_node
from app.object_graph.views import index_profile, judgment_package, profile_conflicts, read_views
from test_object_resolution import world


@pytest.fixture
def subject(world):
    root, draft = world
    obj = create_object(draft)['object']
    for domain in ('alpha', 'beta'):
        bind_node(BindingDraft(domain_id=domain, node_id='memory', object_id=obj['object_id'],
                              research_profile=ResearchProfile(role=domain, focus=[domain + ' preference']),
                              reason='fixture identity', evidence=draft.evidence))
    return obj['object_id']


def claim(value='AI accelerator memory', **changes):
    data = {'aspect': 'use_case', 'predicate': 'used_for', 'value': value, 'scope': 'HBM product',
            'stance': 'affirmed', 'sources': [{'source_kind': 'public_document',
            'source_ref': 'fixture/public/product', 'statement': value, 'observed_at': '2026-09-10T10:00:00+08:00'}]}
    data.update(changes)
    return ClaimDraft.model_validate(data)


def write(subject, version=0, claims=None, domain=None, **changes):
    request = ProfileUpdate(expected_version=version, claims=claims or [], domain_id=domain,
                            node_id='memory' if domain else None, **changes)
    return update_profile(subject, request)['profile']


def test_shared_profile_preserves_both_views_without_promoting_preferences(subject):
    first = write(subject, claims=[claim()], domain='alpha')
    second = write(subject, 1, [claim('Scientific accelerator memory')], domain='beta')
    assert len(second['content']['claims']) == 2
    assert {v['domain_id'] for v in second['content']['research_views']} == {'alpha', 'beta'}
    assert get_profile(subject, 1) == first
    assert all('preference' not in f['text'] for f in read_views(subject)[1])


def test_rebinding_keeps_only_current_view_in_new_snapshot_and_preserves_history(subject):
    write(subject, claims=[claim()], domain='alpha')
    before = write(subject, 1, domain='beta')
    unbind_node('alpha', 'memory')
    bind_node(BindingDraft(domain_id='alpha', node_id='memory', object_id=subject,
        research_profile=ResearchProfile(role='alpha revised', focus=['new view']),
        reason='explicit revised binding', evidence=[{'source_kind':'user_confirmation',
            'source_ref':'fixture/revised','statement':'same product, revised view'}]))
    after = write(subject, 2, domain='alpha')
    assert len(after['content']['research_views']) == 2
    assert [v['research_profile']['role'] for v in after['content']['research_views'] if v['domain_id']=='alpha'] == ['alpha revised']
    assert get_profile(subject, before['version']) == before
    assert after['content']['claims'] == before['content']['claims']


def test_duplicate_claim_merges_sources_and_is_idempotent(subject):
    first = write(subject, claims=[claim()])
    extra = claim()
    extra.sources[0].source_ref = 'fixture/second'
    second = write(subject, 1, [extra])
    assert len(second['content']['claims']) == 1
    assert len(second['content']['claims'][0]['sources']) == 2
    assert first['content']['claims'][0]['claim_id'] == second['content']['claims'][0]['claim_id']
    repeated = update_profile(subject, ProfileUpdate(expected_version=2, claims=[extra]))
    assert repeated['created'] is False
    assert repeated['profile']['version'] == 2


def test_conditions_define_distinct_claims_and_not_a_false_conflict(subject):
    profile = write(subject, claims=[claim('available', exclusive=True, conditions=['region A']),
                                      claim('unavailable', exclusive=True, conditions=['region B'])])
    assert len(profile['content']['claims']) == 2
    assert not profile_conflicts(profile['content'])


def test_opposing_claims_survive_and_are_always_in_judgment(subject):
    write(subject, claims=[claim(), claim(stance='denied')])
    package = judgment_package(subject)
    assert len(package['claims']) == 2
    assert len(package['conflicts']) == 1
    assert {c['stance'] for c in package['claims']} == {'affirmed', 'denied'}


def test_multiple_use_cases_are_not_conflicts_but_exclusive_values_are(subject):
    normal = write(subject, claims=[claim('AI'), claim('Science')])
    assert not profile_conflicts(normal['content'])
    exclusive = write(subject, 1, [claim('A', predicate='sole_market', exclusive=True),
                                    claim('B', predicate='sole_market', exclusive=True)])
    assert len(profile_conflicts(exclusive['content'])) == 1


def test_unknown_denial_and_boundaries_never_create_positive_retrieval_facets(subject):
    write(subject, claims=[claim(), claim('cloud service is excluded', aspect='boundary'),
                           claim('export qualification unknown', aspect='unknown', stance='unknown'),
                           claim('not a cloud operator', stance='denied')])
    profile, facets = read_views(subject)
    assert len(facets) == 2
    package = judgment_package(subject)
    assert len(package['claims']) == 3
    assert package['selection_complete'] is False
    assert len(package['omitted_facets']) == 1
    complete = judgment_package(subject, facet_ids=[f['facet_id'] for f in facets])
    assert len(complete['claims']) == 4 and complete['selection_complete']
    assert complete['profile_hash'] == profile['profile_hash']


def test_sources_retract_without_rewriting_old_snapshot_or_hiding_limits(subject):
    first = write(subject, claims=[claim()])
    retracted = write(subject, 1, source_changes=[{'source_ref': 'fixture/public/product', 'status': 'retracted', 'reason': 'source withdrawn'}])
    assert len(read_views(subject)[1]) == 1
    assert get_profile(subject, 1) == first
    assert judgment_package(subject)['claims'][0]['source_state'] == 'retracted'
    assert retracted['version'] == 2
    restored = write(subject, 2, source_changes=[{'source_ref': 'fixture/public/product', 'status': 'active', 'reason': 'source verified again'}])
    assert restored['version'] == 3 and len(read_views(subject)[1]) == 2


def test_unbound_origin_cannot_append_a_research_view(subject):
    unbind_node('alpha', 'memory')
    with pytest.raises(ValueError, match='not_bound'):
        write(subject, claims=[claim()], domain='alpha')
    assert get_profile(subject) is None


def test_losing_version_race_does_not_overwrite_other_contribution(subject):
    def attempt(value):
        try:
            return write(subject, claims=[claim(value)])['version']
        except ValueError as exc:
            return str(exc)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ['AI', 'Science']))
    assert sorted(map(str, results)) == ['1', 'profile_version_conflict']
    assert len(get_profile(subject)['content']['claims']) == 1


def test_failed_projection_rolls_back_entire_snapshot(subject, monkeypatch):
    from app.object_graph import views
    first = write(subject, claims=[claim()])
    monkeypatch.setattr(views, 'retrieval_facets', lambda _: (_ for _ in ()).throw(ValueError('projection_failed')))
    with pytest.raises(ValueError, match='projection_failed'):
        write(subject, 1, [claim('new')])
    assert get_profile(subject) == first


def test_unknown_source_and_cardinality_conflict_do_not_activate_a_version(subject):
    first = write(subject, claims=[claim()])
    with pytest.raises(ValueError, match='source_not_found'):
        write(subject, 1, source_changes=[{'source_ref': 'missing', 'status': 'retracted', 'reason': 'test'}])
    with pytest.raises(ValueError, match='cardinality_conflict'):
        write(subject, 1, [claim('other', exclusive=True)])
    assert get_profile(subject) == first


@pytest.mark.parametrize('date', ['2026-09-10', '2026-09-10T10:00:00', '2999-01-01T00:00:00+00:00'])
def test_source_observation_requires_actual_timezone_aware_nonfuture_date(date):
    data = claim().model_dump()
    data['sources'][0]['observed_at'] = date
    with pytest.raises(ValueError):
        ClaimDraft.model_validate(data)


def test_package_has_no_silent_truncation_and_cannot_mix_versions(subject):
    write(subject, claims=[claim()])
    old = read_views(subject)[1]
    write(subject, 1, [claim('long tail low volume use')])
    new = read_views(subject)[1]
    added = next(f for f in new if f['facet_id'] not in {o['facet_id'] for o in old})
    with pytest.raises(ValueError, match='not_in_version'):
        judgment_package(subject, version=1, facet_ids=[added['facet_id']])
    with pytest.raises(ValueError, match='no_truncation'):
        judgment_package(subject, max_chars=50)


class Embedder:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def encode(self, texts):
        self.calls.append(texts)
        if self.fail:
            raise RuntimeError('embedding failed')
        return np.array([[1.0, 0.0] for _ in texts])


def test_facet_vectors_reuse_unchanged_text_across_profile_versions(subject):
    write(subject, claims=[claim()])
    model = Embedder()
    assert index_profile(subject, embedder=model, model_revision='fixture')['encoded'] == 2
    write(subject, 1, [claim('scientific computing')], domain='beta')
    indexed = index_profile(subject, embedder=model, model_revision='fixture')
    assert indexed['encoded'] == 1 and indexed['reused'] == 2
    assert index_profile(subject, embedder=model, model_revision='fixture')['encoded'] == 0
    assert len(model.calls) == 2
    assert index_profile(subject, embedder=model, model_revision='fixture-v2')['encoded'] == 3


def test_index_failure_writes_no_partial_vector_batch(subject):
    write(subject, claims=[claim()])
    with pytest.raises(RuntimeError, match='embedding failed'):
        index_profile(subject, embedder=Embedder(fail=True), model_revision='fixture')
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT count(*) FROM object_facet_embedding_v2').fetchone()[0] == 0
    finally:
        conn.close()
    assert get_profile(subject)['version'] == 1


def test_profile_api_roundtrip_and_selection_validation(subject):
    app = FastAPI()
    app.include_router(router)
    client = TestClient(app)
    path = '/object-graph/objects/' + subject
    response = client.post(path + '/profiles', json={'expected_version': 0, 'claims': [claim().model_dump()]})
    assert response.status_code == 200
    facets = client.get(path + '/profile-facets').json()['facets']
    package = client.post(path + '/judgment-package', json={'facet_ids': [f['facet_id'] for f in facets]})
    assert package.status_code == 200 and package.json()['selection_complete']
    assert client.post(path + '/judgment-package', json={'claim_ids': ['invented']}).status_code == 422
    assert client.post(path + '/profiles', json={'expected_version': 0}).status_code == 409
    assert client.get(path + '/profiles?version=999').status_code == 404


def test_long_tail_facets_are_complete_and_selected_package_names_every_omission(subject):
    claims = [claim(f'Long tail application {i}: ' + 'specific technical detail ' * 30,
                    predicate=f'application_{i}') for i in range(30)]
    profile = write(subject, claims=claims)
    _, facets = read_views(subject)
    assert {cid for f in facets for cid in f['claim_ids']} == {c['claim_id'] for c in profile['content']['claims']}
    package = judgment_package(subject, facet_ids=[facets[1]['facet_id']])
    assert len(package['claims']) == 1 and len(package['omitted_facets']) == 29
    assert len(json.dumps(package)) < len(json.dumps(profile))


def test_retracting_one_of_multiple_sources_does_not_erase_supported_claim(subject):
    first = claim()
    second = claim()
    second.sources[0].source_ref = 'fixture/independent'
    write(subject, claims=[first, second])
    write(subject, 1, source_changes=[{'source_ref': first.sources[0].source_ref, 'status': 'retracted', 'reason': 'withdrawn'}])
    assert len(read_views(subject)[1]) == 2
    package = judgment_package(subject, claim_ids=[get_profile(subject)['content']['claims'][0]['claim_id']])
    assert len(package['claims'][0]['active_sources']) == 1


def test_later_observation_of_same_source_does_not_reset_profile_or_claim_age(subject):
    original = claim()
    write(subject, claims=[original])
    later = claim()
    later.sources[0].observed_at = '2026-09-11T02:00:00+00:00'
    result = update_profile(subject, ProfileUpdate(expected_version=1, claims=[later]))
    assert result['created'] is False
    assert result['profile']['content']['claims'][0]['sources'][0]['observed_at'] == original.sources[0].observed_at


def test_source_view_config_change_is_not_silently_reinterpreted(subject, world):
    root, _ = world
    path = root / 'config/chains/alpha.json'
    path.write_text(path.read_text(encoding='utf-8') + '\n', encoding='utf-8')
    with pytest.raises(ValueError, match='not_bound'):
        write(subject, claims=[claim()], domain='alpha')
    assert get_profile(subject) is None


def test_invalid_vectors_never_commit(subject):
    write(subject, claims=[claim()])
    class ZeroEmbedder:
        def encode(self, texts):
            return np.zeros((len(texts), 2))
    with pytest.raises(ValueError, match='invalid_facet_embeddings'):
        index_profile(subject, embedder=ZeroEmbedder(), model_revision='fixture')
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT count(*) FROM object_facet_embedding_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_same_revision_cannot_store_mixed_dimensions(subject, world):
    _, draft = world
    write(subject, claims=[claim()])
    index_profile(subject, embedder=Embedder(), model_revision='fixture')
    other = create_object(draft.model_copy(update={'identity': {'definition': 'other', 'scope': 'other'}}))['object']['object_id']
    write(other, claims=[claim('different')])
    class OtherEmbedder:
        def encode(self, texts):
            return np.array([[1.0, 0.0, 0.0] for _ in texts])
    with pytest.raises(ValueError, match='dimension_conflict'):
        index_profile(other, embedder=OtherEmbedder(), model_revision='fixture')


def test_missing_local_runtime_is_explicit_not_a_successful_empty_index(subject, monkeypatch):
    from app.api import object_graph
    monkeypatch.setattr(object_graph, 'index_profile', lambda *a, **kw: (_ for _ in ()).throw(ImportError('missing local dependency')))
    app = FastAPI()
    app.include_router(router)
    result = TestClient(app).post('/object-graph/objects/' + subject + '/profile-index')
    assert result.status_code == 503
    assert result.json()['detail'] == 'local_embedding_dependency_unavailable'

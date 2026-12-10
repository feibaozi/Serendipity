"""Isolated F1 identity -> profiles -> stocks -> batched graph -> runtime tests."""
from copy import deepcopy
from dataclasses import replace
import json

import numpy as np
import pytest
import yaml

from app.db import connection
from app.domains import catalog
from app.object_graph import building, network, relations, resolution, views, workflow
from app.object_graph.creation import initialize_saved_domain_objects
from app.object_graph.identity import normalize_identity
from app.object_graph.models import ObjectDraft
from app.object_graph.profiles import ClaimDraft, ProfileUpdate, get_profile, update_profile
from app.object_graph.repository import create_object
from app.object_graph.service import domain_context, get_domain_binding_status


@pytest.fixture
def graph_world(tmp_path, monkeypatch):
    from app.news_policy.model_transport import GenerativeTransport
    def card(task):
        return {'raw': json.dumps({'cards': [{'id': 'O1', 'definition': 'Fixture object',
            'business': [], 'limits': [], 'refs': list(task['packet']['objects'][0]['claims'])}]})}
    monkeypatch.setattr(GenerativeTransport, 'configured', lambda: card)
    monkeypatch.setattr(connection, 'get_v2_db_path', lambda: tmp_path / 'graph.db')
    monkeypatch.setattr(catalog, 'get_project_root', lambda: tmp_path)
    (tmp_path / 'config/domains').mkdir(parents=True)
    (tmp_path / 'config/chains').mkdir()
    calls = {'identity': [], 'profile': [], 'relations': []}

    def identity(packet, attempt):
        calls['identity'].append(packet)
        identity = normalize_identity(ObjectDraft.model_validate(packet['proposal']))
        same = next((c for c in packet['candidates'] if c['identity'] == identity), None)
        return {'status': 'success', 'run_id': len(calls['identity']), 'content': json.dumps({
            'decision': 'same' if same else 'new', 'candidate_ref': same['ref'] if same else None,
            'reason': 'Exact given definition comparison', 'evidence_refs': ['P1']})}

    def profile(packet):
        calls['profile'].append(packet)
        ref = next(iter(packet['segments']))
        return {'status': 'success', 'run_id': len(calls['profile']), 'content': json.dumps({
            'claims': [{'aspect': 'business', 'value': packet['segments'][ref]['text'],
                        'scope': 'Given fixture scope', 'conditions': [], 'stance': 'affirmed',
                        'evidence_refs': [ref]}], 'note': 'Given materials only'})}

    def relation(packet):
        calls['relations'].append(packet)
        edges = []
        for left, right in packet['allowed_pairs']:
            pair = [left, right]
            terminals = {n['id']: n['terminal'] for n in packet['nodes']}
            if terminals[left]:
                pair.reverse()
            source, target = pair
            edges.append({'source': source, 'target': target,
                'kind': 'company' if terminals[target] else 'horizontal',
                'mechanism': 'Fixture conditional demand transmission', 'condition': 'Only in given use case',
                'evidence_refs': [{'object_id': oid, 'claim_id': packet['profiles'][oid]['claims'][0]['claim_id']}
                                  for oid in pair]})
        return {'status': 'success', 'run_id': len(calls['relations']),
                'content': json.dumps({'edges': edges, 'note': 'Fixture batch'})}

    monkeypatch.setattr(resolution, '_run_model', identity)
    monkeypatch.setattr(building, '_run_model', profile)
    monkeypatch.setattr(relations, '_run_model', relation)
    monkeypatch.setattr(views.news_embedder, 'encode', lambda texts, **kw: np.tile([1., 0.], (len(texts), 1)))
    connection.init_db()
    conn = connection.get_conn()
    try:
        conn.execute('INSERT INTO stock_basic_v2(stock_code,stock_name,ts_code,exchange,source_id,fetched_at) '
                     'VALUES (?,?,?,?,?,?)', ('600000', 'Fixture company', '600000.SH', 'SSE', 'fixture', '2026-10-24'))
        conn.commit()
    finally:
        conn.close()
    return tmp_path, calls


def save_domain(root, domain, names, *, stock=False, null_role=None):
    nodes = []
    for index, (name, definition) in enumerate(names):
        nodes.append({'id': 'n' + str(index), 'name': name, 'description': definition,
            'parent': None, 'a_share_tickers': ['600000'] if stock and index == 0 else [],
            'object_identity': {'role': 'object', 'research_profile': {'role': 'Research object', 'focus': [domain]},
                'proposal': {'kind': 'product_technology', 'name': name, 'definition': definition,
                             'identity': {'scope': definition}},
                'unresolved_reason': '', 'profile_materials': [f'{domain} conditional use of {definition}.']}})
    if null_role:
        nodes.append({'id': 'group', 'name': 'Grouping', 'description': 'Research organization', 'parent': None,
            'object_identity': {'role': null_role, 'proposal': None, 'unresolved_reason': 'Definition not available',
                                'profile_materials': [], 'research_profile': {'role': 'Group', 'focus': [domain]}}})
    chain = {'chain_id': domain, 'layers': [{'layer': 0, 'nodes': nodes}],
             'stock_profiles': [{'symbol': '600000.SH', 'profile_materials': ['Fixture company supplies power units.']}] if stock else []}
    (root / f'config/domains/{domain}.yaml').write_text(yaml.safe_dump({
        'domain': {'id': domain, 'name': domain}, 'chains': [f'chains/{domain}.json']}), encoding='utf-8')
    (root / f'config/chains/{domain}.json').write_text(json.dumps(chain), encoding='utf-8')


def initialize(domain):
    fingerprint = domain_context(domain)[1]
    result = initialize_saved_domain_objects(domain, expected_config_hash=fingerprint)
    assert result['status'] == 'passed', result
    assert building.build_domain_profiles(domain, expected_config_hash=fingerprint)['status'] == 'passed'
    return fingerprint


def runtime():
    conn = connection.get_conn()
    try:
        return network.prepare_runtime(conn, tagger=lambda _: [])
    finally:
        conn.close()


def test_two_domain_end_to_end_shared_profiles_stock_edges_runtime_and_repeat(graph_world, monkeypatch):
    root, calls = graph_world
    save_domain(root, 'alpha', [('Power', 'Power supply units'), ('Server', 'AI server systems')],
                stock=True, null_role='structural_group')
    fingerprint = initialize('alpha')
    first = workflow.complete_domain_graph('alpha', expected_config_hash=fingerprint)
    assert first['status'] == 'passed' and first['created']
    first_runtime = runtime()
    assert len(first_runtime['driver_ids']) == 13
    assert len(first_runtime['profiles']) == 3
    assert len(first_runtime['graph']['edges']) == 3
    assert len(calls['relations']) == 1 and len(calls['relations'][0]['allowed_pairs']) == 3
    terminal = next(n['id'] for n in first_runtime['graph']['profiles'] if n['terminal'])
    stock = get_profile(terminal)['content']
    assert stock['identity']['identity'] == {'registry': 'sse', 'registry_id': '600000', 'jurisdiction': 'cn'}
    assert stock['claims'][0]['sources'][0]['source_ref'].endswith('/stock_profiles/0/profile_materials/0')
    save_domain(root, 'beta', [('Power', 'Power supply units'), ('Power', 'Data center cooling equipment')])
    initialize('beta')
    assert workflow.domain_graph_readiness('alpha')['status'] == 'blocked'
    second = workflow.complete_domain_graph('beta')
    assert second['status'] == 'passed'
    current = runtime()
    assert len(current['profiles']) == 4
    assert set(current['driver_ids'].values()).isdisjoint(current['profiles'])
    shared = next(p for p in current['profiles'].values() if p['identity']['definition'] == 'Power supply units')
    assert {v['domain_id'] for v in shared['research_views']} == {'alpha', 'beta'}
    # One old unchanged server/company pair is reused; changed shared profile is reconsidered.
    assert len(calls['relations']) == 2 and len(calls['relations'][1]['allowed_pairs']) == 5
    assert len(current['graph']['edges']) == 6
    assert len(current['bindings']) == 4
    def forbidden(*args, **kwargs):
        pytest.fail('Successful repeat must not enumerate relation pairs or call any model')
    monkeypatch.setattr(workflow, 'propose_relations', forbidden)
    monkeypatch.setattr(building, '_run_model', forbidden)
    assert workflow.complete_domain_graph('alpha')['llm_calls'] == 0
    assert workflow.complete_domain_graph('beta')['network_id'] == second['network_id']
    assert workflow.domain_graph_readiness('alpha')['status'] == 'ready'


def test_ambiguous_null_does_not_become_structural_ready(graph_world):
    root, calls = graph_world
    save_domain(root, 'alpha', [('Power', 'Power supply units')], null_role='object')
    result = initialize_saved_domain_objects('alpha')
    assert result['status'] == 'partial'
    assert get_domain_binding_status('alpha')['pending_nodes'] == 1
    assert building.build_domain_profiles('alpha')['status'] == 'partial'
    assert workflow.complete_domain_graph('alpha')['status'] == 'partial'
    assert calls['relations'] == []


def test_relation_and_stock_success_reused_after_publication_failure(graph_world, monkeypatch):
    root, calls = graph_world
    save_domain(root, 'alpha', [('Power', 'Power supply units'), ('Server', 'AI server systems')], stock=True)
    initialize('alpha')
    original = workflow.publish_network
    monkeypatch.setattr(workflow, 'publish_network', lambda *a, **kw: (_ for _ in ()).throw(ValueError('network_publication_conflict')))
    assert workflow.complete_domain_graph('alpha')['status'] == 'partial'
    assert len(calls['relations']) == 1
    monkeypatch.setattr(workflow, 'publish_network', original)
    result = workflow.complete_domain_graph('alpha')
    assert result['status'] == 'passed' and result['llm_calls'] == 0
    assert len(calls['relations']) == 1
    assert runtime()['network_id'] == result['network_id']


@pytest.mark.parametrize('mutation,code', [('config', 'configuration_changed'), ('profile', 'network_profiles_changed_during_build')])
def test_inputs_changed_during_relation_call_cannot_publish(graph_world, monkeypatch, mutation, code):
    root, _ = graph_world
    save_domain(root, 'alpha', [('Power', 'Power supply units'), ('Server', 'AI server systems')])
    initialize('alpha')
    original = relations._run_model
    def changed(packet):
        response = original(packet)
        if mutation == 'config':
            path = root / 'config/chains/alpha.json'
            path.write_text(path.read_text() + '\n', encoding='utf-8')
        else:
            oid = next(iter(packet['profiles']))
            previous = get_profile(oid)
            update_profile(oid, ProfileUpdate(expected_version=previous['version'], claims=[ClaimDraft(
                aspect='business', predicate='business_activity', value='Additional actual material', scope='fixture',
                stance='affirmed', sources=[{'source_kind': 'user_confirmation', 'source_ref': 'fixture/new',
                                          'statement': 'Additional actual material', 'observed_at': '2026-09-24T00:00:00+00:00'}])]))
        return response
    monkeypatch.setattr(relations, '_run_model', changed)
    result = workflow.complete_domain_graph('alpha')
    assert result['status'] == 'partial'
    assert any(code in d['code'] or (mutation == 'config' and 'network_binding_stale' in d['code']) for d in result['diagnostics']), result
    conn = connection.get_conn()
    try:
        assert conn.execute('SELECT count(*) FROM matching_network_snapshot_v2').fetchone()[0] == 0
    finally:
        conn.close()


def test_missing_indexes_and_catalog_are_read_only_blockers(graph_world):
    root, calls = graph_world
    save_domain(root, 'alpha', [('Power', 'Power supply units')])
    initialize('alpha')
    assert workflow.complete_domain_graph('alpha')['status'] == 'passed'
    before = deepcopy(calls)
    conn = connection.get_conn()
    try:
        conn.execute('DELETE FROM object_facet_embedding_v2')
        conn.commit()
        assert 'network_index_not_ready' in workflow.domain_graph_readiness('alpha')['error_code']
        assert calls == before
    finally:
        conn.close()
    assert workflow.complete_domain_graph('alpha')['status'] == 'passed'
    assert runtime()['index'].index_hash
    conn = connection.get_conn()
    try:
        driver_id = next(iter(runtime()['driver_ids'].values()))
        conn.execute('DELETE FROM standard_object_v2 WHERE object_id=?', (driver_id,))
        conn.commit()
        assert 'driver_catalog_not_registered' in workflow.domain_graph_readiness('alpha')['error_code']
        assert conn.execute('SELECT 1 FROM standard_object_v2 WHERE object_id=?', (driver_id,)).fetchone() is None
    finally:
        conn.close()


def test_stock_observation_changes_do_not_rebuild_identity_or_graph(graph_world):
    root, calls = graph_world
    save_domain(root, 'alpha', [('Power', 'Power supply units')], stock=True)
    initialize('alpha')
    first = workflow.complete_domain_graph('alpha')
    count = len(calls['profile'])
    conn = connection.get_conn()
    try:
        conn.execute("UPDATE stock_basic_v2 SET area='Updated authoritative record'")
        conn.commit()
    finally:
        conn.close()
    assert workflow.domain_graph_readiness('alpha')['status'] == 'ready'
    second = workflow.complete_domain_graph('alpha')
    assert second['status'] == 'passed' and second['network_id'] == first['network_id']
    assert len(calls['profile']) == count
    assert runtime()['network_id'] == second['network_id']


def test_missing_card_readiness_is_readonly_and_explicit_completion_repairs(graph_world):
    root, calls = graph_world
    save_domain(root, 'alpha', [('Power', 'Power supply units')])
    initialize('alpha')
    assert workflow.complete_domain_graph('alpha')['status'] == 'passed'
    before = deepcopy(calls)
    conn = connection.get_conn()
    try:
        conn.execute('DELETE FROM object_navigation_card_v2')
        conn.commit()
        result = workflow.domain_graph_readiness('alpha')
        assert result['status'] == 'blocked' and 'network_card_not_ready' in result['error_code']
        assert conn.execute('SELECT count(*) FROM object_navigation_card_v2').fetchone()[0] == 0
        assert calls == before
    finally:
        conn.close()
    result = workflow.complete_domain_graph('alpha')
    assert result['status'] == 'passed' and result['llm_calls'] == 1
    assert calls == before
    assert workflow.domain_graph_readiness('alpha')['status'] == 'ready'


@pytest.mark.parametrize('ticker,symbol,exchange,code', [
    ('600000.SZ', '600000.SH', 'SSE', 'stock_record_symbol_mismatch'),
    ('600000', '600000', 'SSE', 'stock_record_symbol_invalid'),
    ('600000', '600000.SH', 'SZSE', 'stock_record_exchange_mismatch'),
])
def test_stock_identity_is_exact_not_guessed(graph_world, ticker, symbol, exchange, code):
    root, calls = graph_world
    save_domain(root, 'alpha', [('Power', 'Power supply units')], stock=True)
    path = root / 'config/chains/alpha.json'
    value = json.loads(path.read_text())
    value['layers'][0]['nodes'][0]['a_share_tickers'] = [ticker]
    path.write_text(json.dumps(value), encoding='utf-8')
    initialize('alpha')
    conn = connection.get_conn()
    try:
        conn.execute('UPDATE stock_basic_v2 SET ts_code=?,exchange=?', (symbol, exchange))
        conn.commit()
    finally:
        conn.close()
    result = workflow.complete_domain_graph('alpha')
    assert result['status'] == 'partial'
    assert result['diagnostics'][0]['code'] == code
    assert not calls['relations']


def synthetic_profiles(size):
    return {f'object_{i:03}': {'identity': {'object_id': f'object_{i:03}', 'kind': 'product_technology'},
        'claims': [{'claim_id': f'claim_{i:03}', 'aspect': 'business', 'stance': 'affirmed',
                    'value': 'Full given conditional business material', 'scope': 'fixture', 'conditions': [],
                    'sources': [{'source_ref': f'fixture/{i}', 'statement': 'Full material'}]}],
        'source_status': {}} for i in range(size)}


def test_relation_packet_lists_only_valid_supporting_refs_without_dropping_context():
    profiles = synthetic_profiles(2)
    profile = profiles['object_000']
    for name, aspect, stance in [('limit', 'boundary', 'affirmed'), ('unknown', 'unknown', 'unknown'),
                                  ('denied', 'business', 'denied'), ('withdrawn', 'product', 'affirmed')]:
        claim = deepcopy(profile['claims'][0])
        claim.update(claim_id=name, aspect=aspect, stance=stance)
        claim['sources'][0]['source_ref'] = 'fixture/' + name
        profile['claims'].append(claim)
    profile['source_status']['fixture/withdrawn'] = {'status': 'retracted'}
    original = deepcopy(profiles)
    packet = relations._packet([('object_000', 'object_001')], profiles,
        {oid: False for oid in profiles}, {oid: 'fingerprint' for oid in profiles})
    assert packet['allowed_supporting_evidence_refs'] == {'object_000': ['claim_000'], 'object_001': ['claim_001']}
    assert packet['profiles'] == original and profiles == original
    answer = relations.RelationExtraction.model_validate({'edges': [{
        'source': 'object_000', 'target': 'object_001', 'kind': 'horizontal',
        'mechanism': 'Business transmission', 'condition': 'Given use',
        'evidence_refs': [{'object_id': 'object_000', 'claim_id': 'claim_000'},
                          {'object_id': 'object_001', 'claim_id': 'claim_001'},
                          {'object_id': 'object_000', 'claim_id': 'limit'}]}], 'note': ''})
    with pytest.raises(ValueError, match='network_edge_reference_invalid'):
        relations._admit(answer, packet)


def test_support_reference_list_reuses_preexisting_successful_pair_cache(graph_world, monkeypatch):
    profiles = synthetic_profiles(2)
    terminals = {oid: False for oid in profiles}
    fingerprints = {oid: relations.digest([p, False]) for oid, p in profiles.items()}
    current = relations._packet([('object_000', 'object_001')], profiles, terminals, fingerprints)
    old = deepcopy(current)
    old.pop('allowed_supporting_evidence_refs')
    assert relations._key(old) != relations._key(current)
    calls = []
    def empty(packet):
        calls.append(packet)
        return {'status': 'success', 'run_id': 1, 'content': '{"edges":[],"note":"No relation"}'}
    monkeypatch.setattr(relations, '_run_model', empty)
    assert relations._extract(old)[2] is None
    result = relations.propose_relations(profiles, [{'id': oid, 'terminal': False} for oid in profiles])
    assert result['status'] == 'passed' and result['llm_calls'] == 0 and len(calls) == 1


@pytest.mark.parametrize('failure,code', [('boundary', 'network_edge_reference_invalid'),
    ('missing_endpoint', 'network_edge_two_endpoint_support_required'),
    ('terminal_outgoing', 'relation_terminal_mismatch'), ('schema', 'relation_extraction_invalid')])
def test_validation_failure_gets_only_one_feedback_reanswer_before_admission(graph_world, monkeypatch, failure, code):
    profiles = synthetic_profiles(2)
    terminal = failure == 'terminal_outgoing'
    if terminal: profiles['object_001']['identity']['kind'] = 'organization'
    limit = deepcopy(profiles['object_000']['claims'][0])
    limit.update(claim_id='limit', aspect='boundary')
    profiles['object_000']['claims'].append(limit)
    base = {'edges': [{'source': 'object_000', 'target': 'object_001',
        'kind': 'company' if terminal else 'horizontal', 'mechanism': 'Given business transmission',
        'condition': 'Given scope', 'evidence_refs': [
            {'object_id': 'object_000', 'claim_id': 'claim_000'},
            {'object_id': 'object_001', 'claim_id': 'claim_001'}]}], 'note': ''}
    calls = []
    def respond(packet):
        calls.append(deepcopy(packet))
        answer = deepcopy(base)
        if len(calls) == 1:
            edge = answer['edges'][0]
            if failure == 'boundary': edge['evidence_refs'].append({'object_id': 'object_000', 'claim_id': 'limit'})
            elif failure == 'missing_endpoint': edge['evidence_refs'].pop()
            elif failure == 'terminal_outgoing': edge['source'], edge['target'] = edge['target'], edge['source']
            else: edge['condition'] = []
        return {'status': 'success', 'run_id': len(calls), 'content': json.dumps(answer)}
    monkeypatch.setattr(relations, '_run_model', respond)
    nodes = [{'id': oid, 'terminal': terminal and oid == 'object_001'} for oid in profiles]
    result = relations.propose_relations(profiles, nodes)
    assert result['status'] == 'passed' and result['llm_calls'] == 2 and len(calls) == 2
    assert 'validation_error' not in calls[0] and calls[1]['validation_error']['code'] == code
    assert calls[0]['profiles'] == calls[1]['profiles'] == profiles
    assert relations.propose_relations(profiles, nodes)['llm_calls'] == 0 and len(calls) == 2


@pytest.mark.parametrize('failure', ['invalid_reference', 'provider'])
def test_validation_reanswer_is_bounded_and_provider_failure_never_retries(graph_world, monkeypatch, failure):
    profiles = synthetic_profiles(2)
    calls = []
    def respond(packet):
        calls.append(packet)
        if failure == 'provider': return {'status': 'failed', 'error_category': 'timeout'}
        return {'status': 'success', 'run_id': len(calls), 'content': json.dumps({'edges': [{
            'source': 'object_000', 'target': 'object_001', 'kind': 'horizontal',
            'mechanism': 'Given business transmission', 'condition': 'Given scope', 'evidence_refs': [
                {'object_id': 'object_000', 'claim_id': 'not-supplied'},
                {'object_id': 'object_001', 'claim_id': 'claim_001'}]}], 'note': ''})}
    monkeypatch.setattr(relations, '_run_model', respond)
    result = relations.propose_relations(profiles, [{'id': oid, 'terminal': False} for oid in profiles])
    assert result['status'] == 'partial'
    assert len(calls) == (1 if failure == 'provider' else 2)
    with connection.get_conn() as conn:
        assert conn.execute("SELECT COUNT(*) FROM object_relation_build_v2 WHERE status='succeeded'").fetchone()[0] == 0


def test_many_pairs_are_batched_and_nulls_cached_incrementally(graph_world, monkeypatch):
    _, calls = graph_world
    profiles = synthetic_profiles(12)
    def empty(packet):
        calls['relations'].append(packet)
        return {'status': 'success', 'run_id': len(calls['relations']), 'content': '{"edges":[],"note":"No justified relation"}'}
    monkeypatch.setattr(relations, '_run_model', empty)
    def run():
        return relations.propose_relations(profiles, [{'id': oid, 'terminal': False} for oid in profiles])
    assert run()['status'] == 'passed'
    assert len(calls['relations']) == 5
    assert [len(p['allowed_pairs']) for p in calls['relations']] == [16, 16, 16, 16, 2]
    assert run()['llm_calls'] == 0
    profiles['object_000']['claims'][0]['value'] = 'Changed given material'
    assert run()['llm_calls'] == 1
    assert len(calls['relations'][-1]['allowed_pairs']) == 11
    assert all('object_000' in pair for pair in calls['relations'][-1]['allowed_pairs'])
    profiles.update({oid: profile for oid, profile in synthetic_profiles(13).items() if oid == 'object_012'})
    assert run()['llm_calls'] == 1
    assert len(calls['relations'][-1]['allowed_pairs']) == 12
    assert all('object_012' in pair for pair in calls['relations'][-1]['allowed_pairs'])


@pytest.mark.parametrize('failure', ['one_endpoint', 'denied', 'retracted', 'unallowed'])
def test_invalid_batch_is_never_cached_as_accepted_pairs(graph_world, monkeypatch, failure):
    profiles = synthetic_profiles(3)
    original = relations._run_model
    def invalid(packet):
        response = original(packet)
        answer = json.loads(response['content'])
        edge = answer['edges'][0]
        if failure == 'one_endpoint':
            edge['evidence_refs'].pop()
        elif failure in {'denied', 'retracted'}:
            oid = edge['source']
            # Mutating the answer reference's supplied source exercises admission directly.
            if failure == 'denied':
                packet['profiles'][oid]['claims'][0]['stance'] = 'denied'
            else:
                packet['profiles'][oid]['source_status'][f'fixture/{int(oid[-3:])}'] = {'status': 'retracted'}
        else:
            edge['target'] = edge['source']
        response['content'] = json.dumps(answer)
        return response
    monkeypatch.setattr(relations, '_run_model', invalid)
    result = relations.propose_relations(profiles, [{'id': oid, 'terminal': False} for oid in profiles])
    assert result['status'] == 'partial'
    conn = connection.get_conn()
    try:
        assert conn.execute("SELECT count(*) FROM object_relation_build_v2 WHERE status='succeeded'").fetchone()[0] == 0
    finally:
        conn.close()


def test_relation_contract_has_its_own_route_and_task_preferences():
    from pathlib import Path
    from app.llm.prompts import get_prompt_contract
    route = get_prompt_contract(relations.CONTRACT)
    assert 'allowed_supporting_evidence_refs' in route.input_fields
    assert route.task_type != building.TASK
    config = yaml.safe_load((Path(__file__).resolve().parents[3] / 'config/llm_routing.yaml').read_text(encoding='utf-8'))
    assert all(route.task_type in rule['tasks'] for rule in config['routing'])
    slots = {slot['slot_id']: slot for slot in config['llm_runtime']['key_slots']}
    assert all(route.task_type in slots[key]['task_types']
               for key in config['llm_runtime']['task_preferences'][route.task_type]['preferred_slots'])


def test_batch_budget_splits_without_truncating_profiles_and_reuses_every_null(graph_world, monkeypatch):
    from app.llm.prompts import get_prompt_contract
    from app.object_graph.repository import json_value
    profiles = synthetic_profiles(8)
    captured = []
    contract = replace(get_prompt_contract(relations.CONTRACT), max_text_chars=2000)
    monkeypatch.setattr(relations, 'get_prompt_contract', lambda _: contract)
    def empty(packet):
        assert len(json_value(packet)) <= contract.max_text_chars
        captured.append(packet)
        for oid, profile in packet['profiles'].items():
            assert profile == profiles[oid]
        return {'status': 'success', 'run_id': len(captured), 'content': '{"edges":[],"note":"null"}'}
    monkeypatch.setattr(relations, '_run_model', empty)
    nodes = [{'id': oid, 'terminal': False} for oid in profiles]
    result = relations.propose_relations(profiles, nodes)
    assert result['status'] == 'passed'
    assert 1 < len(captured) < 28
    assert sum(len(packet['allowed_pairs']) for packet in captured) == 28
    assert relations.propose_relations(profiles, nodes)['llm_calls'] == 0


def test_oversized_pair_fails_closed_without_model_call(graph_world, monkeypatch):
    from app.llm.prompts import get_prompt_contract
    profiles = synthetic_profiles(2)
    contract = replace(get_prompt_contract(relations.CONTRACT), max_text_chars=100)
    monkeypatch.setattr(relations, 'get_prompt_contract', lambda _: contract)
    monkeypatch.setattr(relations, '_run_model', lambda _: pytest.fail('Oversized materials must not be truncated'))
    result = relations.propose_relations(profiles, [{'id': oid, 'terminal': False} for oid in profiles])
    assert result['status'] == 'partial' and result['llm_calls'] == 0
    assert result['diagnostics'][0]['code'] == 'relation_material_budget_exceeded'


def test_dense_pairs_are_bounded_without_losing_material_or_rejudging_success(graph_world, monkeypatch):
    from itertools import combinations
    profiles = synthetic_profiles(20)
    captured = []

    def empty(packet):
        assert 1 <= len(packet['allowed_pairs']) <= 16
        assert all(profile == profiles[oid] for oid, profile in packet['profiles'].items())
        captured.append(packet)
        return {'status': 'success', 'run_id': len(captured),
                'content': '{"edges":[],"note":"No justified relation"}'}

    monkeypatch.setattr(relations, '_run_model', empty)
    nodes = [{'id': oid, 'terminal': False} for oid in profiles]
    first = relations.propose_relations(profiles, nodes)
    assert first['status'] == 'passed'
    pairs = [tuple(pair) for packet in captured for pair in packet['allowed_pairs']]
    assert len(pairs) == len(set(pairs)) == 190
    assert set(pairs) == set(combinations(sorted(profiles), 2))
    assert relations.propose_relations(profiles, nodes)['llm_calls'] == 0
    assert len(captured) == 12


def test_terminal_business_kind_is_bound_without_changing_raw_model_judgment(graph_world, monkeypatch):
    profiles = synthetic_profiles(2)
    profiles['object_001']['identity']['kind'] = 'organization'
    original = relations._run_model
    raw = []

    def horizontal_hint(packet):
        response = original(packet)
        value = json.loads(response['content'])
        value['edges'][0]['kind'] = 'horizontal'
        response['content'] = json.dumps(value)
        raw.append(response['content'])
        return response

    monkeypatch.setattr(relations, '_run_model', horizontal_hint)
    nodes = [{'id': oid, 'terminal': oid == 'object_001'} for oid in profiles]
    result = relations.propose_relations(profiles, nodes)
    assert result['status'] == 'passed'
    assert result['edges'][0]['kind'] == 'company'
    conn = connection.get_conn()
    try:
        saved = conn.execute("SELECT raw_answer,answer_json FROM object_relation_build_v2 WHERE json_type(request_json,'$.allowed_pairs')='array'").fetchone()
        assert saved['raw_answer'] == raw[0]
        original_edge = json.loads(raw[0])['edges'][0]
        bound_edge = json.loads(saved['answer_json'])['edges'][0]
        assert original_edge['kind'] == 'horizontal'
        assert {k: v for k, v in bound_edge.items() if k != 'kind'} == {k: v for k, v in original_edge.items() if k != 'kind'}
    finally:
        conn.close()
    assert relations.propose_relations(profiles, nodes)['llm_calls'] == 0


@pytest.mark.parametrize('mode', ['vertical_to_terminal', 'terminal_outgoing', 'company_to_product',
                                 'invalid_reference', 'missing_target_support'])
def test_terminal_binding_never_repairs_semantic_or_direction_conflicts(graph_world, monkeypatch, mode):
    profiles = synthetic_profiles(2)
    terminal = None if mode == 'company_to_product' else 'object_001'
    if terminal:
        profiles[terminal]['identity']['kind'] = 'organization'
    original = relations._run_model

    def invalid(packet):
        response = original(packet)
        value = json.loads(response['content'])
        edge = value['edges'][0]
        if mode == 'vertical_to_terminal':
            edge['kind'] = 'vertical'
        elif mode == 'terminal_outgoing':
            edge['source'], edge['target'] = edge['target'], edge['source']
            edge['kind'] = 'horizontal'
        elif mode == 'company_to_product':
            edge['kind'] = 'company'
        else:
            edge['kind'] = 'horizontal'
            if mode == 'invalid_reference':
                edge['evidence_refs'][0]['claim_id'] = 'not_supplied'
            else:
                edge['evidence_refs'] = [ref for ref in edge['evidence_refs'] if ref['object_id'] != terminal]
        response['content'] = json.dumps(value)
        return response

    monkeypatch.setattr(relations, '_run_model', invalid)
    result = relations.propose_relations(profiles, [{'id': oid, 'terminal': oid == terminal} for oid in profiles])
    assert result['status'] == 'partial'
    conn = connection.get_conn()
    try:
        assert conn.execute("SELECT COUNT(*) FROM object_relation_build_v2 WHERE status='succeeded'").fetchone()[0] == 0
    finally:
        conn.close()


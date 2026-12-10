from copy import deepcopy
import importlib
import json

import pytest


def module():
    return importlib.import_module('app.news_policy.event_profile')


def article():
    return {'news_id':'fixture', 'title':'Contract update', 'summary':'A company signed a contract. Delivery is planned.',
            'content':'', 'source_id':'fixture', 'published_at':'2026-09-01T09:00:00+08:00'}


def answer():
    return {'events':[{'event_id':'e0','category':'order','actors':['A company'],
        'action_text':'signed a contract','objects':['contract'],'mode':'reported','negated':False,
        'negation_text':'','event_time_text':'','condition_text':'','claim':'A company signed a contract.',
        'evidence_ids':['s1']}], 'unknowns':[]}


def test_material_preserves_original_offsets_and_publication_decay_origin():
    row = article()
    row['summary'] = '  A company signed a contract.\n'
    material = module().make_material(row)
    assert material['text'] == row['title'] + '\n' + row['summary']
    for span in material['spans'].values():
        assert material['text'][span['start']:span['end']] == span['text']
    assert material['decay_origin'] == row['published_at']
    assert material['material_kind'] == 'summary'


def test_content_field_does_not_claim_licensed_full_text():
    row = article()
    row['content'] = 'Some supplied article text.'
    assert module().make_material(row)['material_kind'] == 'provided_text'


def test_valid_events_keep_source_quotes_and_retrieval_union_without_object_judgments():
    material = module().make_material(article())
    profile = module().resolve_events(material, answer())
    assert len(profile['events']) == 1
    assert profile['events'][0]['source_references'][0]['text'] in material['text']
    assert profile['decay_origin'] == article()['published_at']
    units = module().retrieval_inputs(material, profile)['units']
    assert {'raw', 'interpreted_event'} == {u['kind'] for u in units}
    assert not {'direction','score','object_id'} & profile.keys()


@pytest.mark.parametrize('bad', ['ref','actor','action','negation','duplicate','literal','direction'])
def test_invalid_events_fail_instead_of_becoming_unrelated(bad):
    value = answer()
    event = value['events'][0]
    if bad == 'ref':
        event['evidence_ids'] = ['missing']
    elif bad == 'actor':
        event['actors'] = ['Invented company']
    elif bad == 'action':
        event['action_text'] = 'delivered all products'
    elif bad == 'negation':
        event['negated'] = True
    elif bad == 'duplicate':
        value['events'].append(deepcopy(event))
    elif bad == 'literal':
        event['claim'] = 'A company signed a contract for 9999.'
    else:
        event['direction'] = 'positive'
    with pytest.raises(ValueError):
        module().resolve_events(module().make_material(article()), value)


def test_no_identifiable_events_is_a_valid_profile_not_a_relation_decision():
    material = module().make_material(article())
    profile = module().resolve_events(material, {'events':[], 'unknowns':['No identifiable action']})
    assert not profile['events']
    assert all(u['kind'] == 'raw' for u in module().retrieval_inputs(material, profile)['units'])


def test_retrieval_refuses_profile_from_other_material():
    material = module().make_material(article())
    profile = module().resolve_events(material, answer())
    profile['material_id'] = 'other'
    with pytest.raises(ValueError, match='profile_material_mismatch'):
        module().retrieval_inputs(material, profile)


@pytest.mark.parametrize('negated', [True,False])
def test_english_explicit_negation_has_the_same_scope_guards(negated):
    row = article()
    row['summary'] = 'A company did not deliver.'
    value = answer()
    event = value['events'][0]
    event.update(action_text='did not deliver',objects=[],claim='A company did not deliver.',
                 negated=negated,negation_text='not' if negated else '')
    material = module().make_material(row)
    if negated:
        assert module().resolve_events(material,value)['events'][0]['negated'] is True
    else:
        with pytest.raises(ValueError,match='negation_scope_not_explicit'):
            module().resolve_events(material,value)


@pytest.mark.parametrize('phrase', ['没有下调迹象', '没能完成交付'])
def test_chinese_negative_evidence_is_accepted_only_when_cited(phrase):
    row = article()
    row['summary'] = phrase + '。'
    value = answer()
    value['events'][0].update(actors=[], objects=[], action_text=phrase,
        claim=phrase, negated=True, negation_text=phrase)
    material = module().make_material(row)
    assert module().resolve_events(material,value)['events'][0]['negated'] is True
    value['events'][0]['negation_text'] = '没有发生原文未提到的事'
    with pytest.raises(ValueError,match='event_phrase_not_in_evidence'):
        module().resolve_events(material,value)


def test_chinese_character_mei_alone_does_not_prove_negation():
    row = article()
    row['summary'] = '没收资产。'
    value = answer()
    value['events'][0].update(actors=[], objects=[], action_text='没收资产',
        claim='没收资产', negated=True, negation_text='没收资产')
    with pytest.raises(ValueError,match='negation_evidence_required'):
        module().resolve_events(module().make_material(row),value)

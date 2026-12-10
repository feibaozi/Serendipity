from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from app.news_policy.event_profile import make_material, resolve_events
from app.news_policy import recall
from app.news_policy.embeddings import MODEL_REVISION
from app.object_graph.views import retrieval_facets


def profiles():
    return {oid: {'identity': {'object_id':oid, 'kind':'product_technology', 'name':name,
        'aliases':[alias], 'definition':name, 'identity':{'definition':name}},
        'source_status':{}, 'claims':[{'claim_id':'c:'+oid, 'aspect':'product', 'predicate':'makes',
        'value':phrase, 'scope':'specified products', 'conditions':['when demand grows'],
        'stance':'affirmed', 'sources':[{'source_ref':'fixture'}]}]}
        for oid,name,alias,phrase in [('a','Alpha','GPU','server memory'),('b','Beta','HBM','cold plate')]}


def tagger(text):
    return [SimpleNamespace(word=text, flag='n')]


def engine(data=None):
    data = data or profiles()
    vectors = {f['facet_hash']:[1.,0.] for p in data.values() for f in retrieval_facets(p)}
    return recall.TargetedRecall(data, vectors, model_revision=MODEL_REVISION, tagger=tagger)


def material(text):
    return make_material({'news_id':'fixture','published_at':'2026-09-01T09:00:00+08:00',
        'source_id':'fixture','title':text})


class Encoder:
    def __init__(self, vector=(0.,1.)):
        self.vector, self.inputs = vector, []

    def encode(self, texts, *, query):
        assert query is True
        self.inputs.extend(texts)
        return np.tile(self.vector, (len(texts),1))


def test_index_identity_does_not_depend_on_profile_dictionary_insertion_order():
    data = profiles()
    vectors = {f['facet_hash']:([1.,0.] if oid=='a' else [0.,1.])
               for oid,p in data.items() for f in retrieval_facets(p)}
    def make(items):
        return recall.TargetedRecall(items,vectors,model_revision=MODEL_REVISION,tagger=tagger)
    assert make(data).index_hash == make(dict(reversed(list(data.items())))).index_hash


def test_recall_and_network_must_use_the_same_full_profile_snapshot():
    data = profiles()
    index = engine(data)
    index.validate_profiles(deepcopy(data))
    data['a']['claims'][0]['conditions'].append('New condition')
    with pytest.raises(ValueError, match='recall_profile_scope_mismatch'):
        index.validate_profiles(data)


def test_union_names_business_and_vectors_without_top_k_or_final_judgments():
    result = engine().recall(material('GPU server memory'), None, encoder=Encoder((1.,0.)))
    assert result['entry_ids'] == ['a','b']
    assert {h['channel'] for h in result['candidates']['a']} == {'name','business','vector_raw'}
    assert result['retrieval_status'] == 'complete' and result['coverage_complete'] is False
    assert all('direction' not in h and 'decision' not in h for hits in result['candidates'].values() for h in hits)


def test_business_phrase_is_not_split_into_generic_constituents():
    assert engine().recall(material('memory demand'), None, encoder=Encoder())['entry_ids'] == []
    result = engine().recall(material('server memory demand'), None, encoder=Encoder())
    hit = result['candidates']['a'][0]
    assert hit['channel'] == 'business' and hit['claim_ids'] == ['c:a']
    assert hit['conditions'] == ['when demand grows']
    assert hit['quote']['text'] == 'server memory'


def test_event_vector_does_not_replace_raw_or_require_name_hit():
    m = material('Firm signed a contract')
    p = resolve_events(m, {'events':[{'event_id':'e0','category':'order','actors':['Firm'],
        'action_text':'signed','objects':['contract'],'mode':'reported','negated':False,
        'negation_text':'','event_time_text':'','condition_text':'','claim':'Firm signed a contract',
        'evidence_ids':['s0']}], 'unknowns':[]})
    class EventEncoder(Encoder):
        def encode(self, texts, *, query):
            self.inputs.extend(texts)
            return np.asarray([[1.,0.] if t.startswith('{') else [0.,1.] for t in texts])
    encoder = EventEncoder()
    result = engine().recall(m,p,encoder=encoder)
    assert result['entry_ids'] == ['a','b']
    assert all(h['channel'] == 'vector_event' for hits in result['candidates'].values() for h in hits)
    assert m['text'] in encoder.inputs
    assert result['candidates']['a'][0]['evidence_ids'] == ['s0']


def test_ascii_identity_requires_boundaries():
    assert not engine().recall(material('GPUFake'),None,encoder=Encoder())['entry_ids']


def test_retracted_or_negative_claims_do_not_generate_business_or_vector_facets():
    data = profiles()
    data['a']['source_status'] = {'fixture':{'status':'retracted'}}
    data['b']['claims'][0]['stance'] = 'denied'
    result = engine(data).recall(material('server memory and cold plate'),None,encoder=Encoder())
    assert not result['entry_ids']


def test_vector_failure_preserves_lexical_candidates_but_not_complete_status():
    class Broken:
        def encode(self,*args,**kwargs):
            raise RuntimeError('model unavailable')
    result = engine().recall(material('GPU'),None,encoder=Broken())
    assert result['entry_ids'] == ['a'] and result['retrieval_status'] == 'partial'
    assert result['errors'] and result['coverage_complete'] is False


@pytest.mark.parametrize('vector', [[2.,0.],[float('nan'),0.],[1.,0.,0.]])
def test_invalid_query_vectors_are_not_silent_complete_no_entry(vector):
    result = engine().recall(material('unrelated'),None,encoder=Encoder(vector))
    assert result['retrieval_status'] == 'partial' and result['errors']


def test_index_rejects_missing_vectors_or_wrong_identity():
    data = profiles()
    with pytest.raises(ValueError):
        recall.TargetedRecall(data,{},model_revision=MODEL_REVISION,tagger=tagger)
    data['a']['identity']['object_id'] = 'wrong'
    with pytest.raises(ValueError):
        engine(data)


def test_source_and_profile_mismatch_cannot_retrieve():
    m = material('GPU')
    with pytest.raises(ValueError):
        engine().recall(m,{'material_id':'other','material_content_sha256':'bad'},encoder=Encoder())
    m['spans']['s0']['text'] = 'changed'
    with pytest.raises(ValueError):
        engine().recall(m,None,encoder=Encoder())


def test_index_freezes_input_profiles_and_outputs_are_detached():
    data = profiles()
    index = engine(data)
    before = index.recall(material('GPU'),None,encoder=Encoder())
    data['a']['identity']['name'] = 'Changed'
    before['candidates']['a'][0]['term'] = 'mutated'
    assert index.recall(material('GPU'),None,encoder=Encoder())['candidates']['a'][0]['term'] == 'GPU'

from copy import deepcopy
from importlib import import_module
import math

import pytest

from test_standard_readings import answer


def module():
    return import_module('app.news_policy.evaluation')


def events(category='order',mode='reported'):
    return [{'category':category,'mode':mode,'evidence_ids':['s1']}]


def test_transmission_budget_is_shared_by_opposing_outcomes():
    result=module().evaluate_relation(answer(),age_days=3,events=events())
    assert result['basis']=='transmission_only'
    assert result['budget']==1 and result['half_life_days']==3
    assert result['decay_factor']==pytest.approx(0.5)
    assert result['contribution_per_impact']==pytest.approx(0.25)


@pytest.mark.parametrize('category,mode,half_life',[
    ('order','reported',14),('policy','reported',14),('technology','reported',14),
    ('capacity','reported',14),('financial','reported',7),('corporate','reported',7),
    ('risk','reported',7),('price','reported',3),('market','reported',3),('other','reported',3),
    ('order','plan',7),('capacity','forecast',7),('policy','uncertain',3),
])
def test_specific_event_budget_and_duration_are_not_synonyms_for_strong_or_profit(category,mode,half_life):
    value=answer()
    value['a']['status']='not_satisfied'
    value['b']['status']='satisfied'
    value['b']['news_refs']=['s1']
    result=module().evaluate_relation(value,age_days=half_life,events=events(category,mode))
    assert result['basis']=='specific_event' and result['budget']==2
    assert result['half_life_days']==half_life
    assert result['contribution_per_impact']==pytest.approx(0.5)


def test_no_long_duration_from_uncited_or_missing_context():
    value=answer()
    value['b'].update(status='satisfied',news_refs=['s1'])
    for context in ([],[{'category':'order','mode':'reported','evidence_ids':['s2']}],
                    events()+events('market')):
        assert module().evaluate_relation(value,age_days=0,events=context)['half_life_days']==3


def test_more_outcomes_cannot_multiply_the_article_object_budget():
    value=answer()
    value['evaluations']*=5
    result=module().evaluate_relation(value,age_days=0,events=events())
    assert result['contribution_per_impact']*len(value['evaluations'])==pytest.approx(1)
    value['evaluations']=[]
    assert module().evaluate_relation(value,age_days=0,events=events())['contribution_per_impact']==0


@pytest.mark.parametrize('age',[-1,math.inf,math.nan])
def test_invalid_age_is_rejected(age):
    with pytest.raises(ValueError,match='age'):
        module().evaluate_relation(answer(),age_days=age,events=events())


def test_confidence_does_not_change_weight_or_mutate_frozen_judgment():
    value=answer()
    original=deepcopy(value)
    low=module().evaluate_relation(value,age_days=3,events=events())
    assert value==original
    value['confidence']='high'
    assert module().evaluate_relation(value,age_days=3,events=events())==low


def test_directional_totals_keep_neutral_unknown_and_no_net_value():
    value=answer()
    value['evaluations'] += [{**value['evaluations'][0],'direction':d} for d in ('neutral','uncertain')]
    relation={'news_id':'n1','answer':value,'evaluation':module().evaluate_relation(value,age_days=0,events=events())}
    result=module().evaluate_object([relation])
    assert [result[d] for d in ('positive','negative','neutral','uncertain')]==[0.25]*4
    assert result['source_count']==1 and result['impact_count']==4
    assert 'net' not in result and result['event_deduplication']=='exact_source_only'


def test_domain_summary_deduplicates_object_bindings_without_summing_scores():
    value=answer()
    relation={'news_id':'n1','answer':value,'evaluation':module().evaluate_relation(value,age_days=0,events=events())}
    obj={'object_id':'o1','relations':[relation],'evaluation':module().evaluate_object([relation])}
    result=module().summarize_objects([obj,deepcopy(obj)])
    assert result['object_count']==1 and result['objects_with_positive']==result['objects_with_negative']==1
    assert result['objects_with_both']==1 and result['source_count']==1
    assert 'positive' not in result and 'net' not in result

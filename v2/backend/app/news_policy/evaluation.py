"""Deterministic evidence weights over frozen readings; not investment scores."""
import math

RULE_VERSION = 'text_evidence_decay_v1'
DIRECTIONS = ('positive','negative','neutral','uncertain')
HALF_LIVES = {'policy':14,'order':14,'technology':14,'capacity':14,
              'financial':7,'corporate':7,'risk':7,'price':3,'market':3,'other':3}


def evaluate_relation(answer, *, age_days, events):
    if not math.isfinite(age_days) or age_days < 0:
        raise ValueError('invalid_text_impact_age')
    supported = answer['b']['status']=='satisfied'
    budget = 2.0 if supported else 1.0
    refs = {ref for item in answer['evaluations'] for ref in item['news_refs']}
    durations = []
    if supported:
        for event in events:
            if not refs.intersection(event['evidence_ids']):
                continue
            duration = HALF_LIVES[event['category']]
            if event['mode'] in {'plan','forecast'}:
                duration = min(duration,7)
            elif event['mode']=='uncertain':
                duration = min(duration,3)
            durations.append(duration)
    half_life = min(durations) if durations else 3
    decay = 2.0 ** (-age_days/half_life)
    count = len(answer['evaluations'])
    return {'rule_version':RULE_VERSION,'unit':'evidence_units',
            'basis':'specific_event' if supported else 'transmission_only',
            'budget':budget,'half_life_days':half_life,'decay_factor':decay,
            'contribution_per_impact':budget*decay/count if count else 0.0}


def evaluate_object(relations):
    totals = {direction:[] for direction in DIRECTIONS}
    for relation in relations:
        contribution = relation['evaluation']['contribution_per_impact']
        for item in relation['answer']['evaluations']:
            totals[item['direction']].append(contribution)
    return {'rule_version':RULE_VERSION,'unit':'evidence_units',
            **{direction:math.fsum(values) for direction,values in totals.items()},
            'source_count':len({r['news_id'] for r in relations}),
            'impact_count':sum(len(values) for values in totals.values()),
            'event_deduplication':'exact_source_only'}


def summarize_objects(objects):
    unique = {obj['object_id']:obj for obj in objects}
    values = list(unique.values())
    return {'rule_version':RULE_VERSION,'object_count':len(values),
            **{'objects_with_'+direction:sum(obj['evaluation'][direction]>0 for obj in values)
               for direction in DIRECTIONS},
            'objects_with_both':sum(obj['evaluation']['positive']>0 and obj['evaluation']['negative']>0
                                    for obj in values),
            'source_count':len({r['news_id'] for obj in values for r in obj['relations']}),
            'aggregation':'unique_object_distribution_no_score_sum',
            'event_deduplication':'exact_source_only'}

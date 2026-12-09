"""Lead work over one independently permitted, immutable supplement source."""
from copy import deepcopy
from typing import Annotated

from pydantic import Field, RootModel

from . import specialist_rounds, team_dispatch as team, team_disposition
from . import team_supplement_review as review
from .team_peer_update_review import Maintain, RequestRevision, Hold
from .planning import seal


class SupplementDecision(RootModel[Annotated[Maintain | RequestRevision | Hold, Field(discriminator='action')]]):
    pass


INSTRUCTION = ('你是本题负责人，审阅绑定原题、前版汇总和原工作件的获准合成补充。'
    '补充仅是已确认的合成口径声明，不是正式研究观测。保留前版及原角色成果。'
    '明确维持、要求原角色局部修订，或有据暂留。request_revision须给reason、focus、decision_use和完整refs；'
    '研究办法和样例由原角色选择。除_question外，全部实际输入须由refs覆盖，不能用窄引用扩大要求。'
    '你可先留进度或向同事求助；不能代用户批准正式计算、启动或结项。')


def _project(db, version):
    rows = team._history(db, version)
    if not rows or rows[0]['event']['op'] != 'prepare':
        raise ValueError('supplement owner requires its actual prepared project')
    return rows[0]['event']['project']


def _subject(version, source_binding):
    return ['team_supplement_owner', version, source_binding]


def history(db, version, source_binding):
    return specialist_rounds.history(db, _subject(version, source_binding))


def _append(db, version, source_binding, event):
    rows = history(db, version, source_binding)
    return team_disposition._append(db, _subject(version, source_binding), rows, event)


def require_origin(db, version, origin, activation=None):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_origin(db, version, origin, activation, scope_memo={}, visiting=frozenset())


def _require_origin(db, version, origin, activation=None, *, scope_memo, visiting):
    from . import team_owner_work as owner
    if not isinstance(origin, dict) or set(origin) != {'stage', 'request_binding'} or origin['stage'] != 'supplement_review':
        raise ValueError('supplement owner has no exact episode origin')
    if activation is None:
        matches = [record for record in owner.records(db, version) if record['stage_origin'] == origin]
        if len(matches) != 1:
            raise ValueError('supplement owner has no unique saved activation')
        activation = matches[0]['activation']
    if (not isinstance(activation, dict) or set(activation) != {'stage', 'source_binding'}
            or activation['stage'] != 'supplement_review'):
        raise ValueError('supplement owner has no exact source activation')
    row = review.require_source(db, _project(db, version), version, activation['source_binding'])
    if row['event']['episode_binding'] != origin['request_binding']:
        raise ValueError('supplement owner episode differs from its actual source')
    return row


def select_episode(db, version, project, source_binding):
    from . import team_owner_work as owner
    if _project(db, version) != project:
        raise ValueError('supplement owner belongs to another project')
    row = review.require_source(db, project, version, source_binding)
    origin = dict(stage='supplement_review', request_binding=row['event']['episode_binding'])
    existing = [record for record in owner.records(db, version) if record['stage_origin'] == origin]
    if len(existing) > 1:
        raise ValueError('supplement source has duplicate owner episodes')
    if existing:
        record, = existing
        if record['state'] == 'completed':
            return None
        require_origin(db, version, origin, record['activation'])
        return {key: deepcopy(record[key]) for key in ('stage_origin', 'activation', 'owner_work_id')}
    review.require_source(db, project, version, source_binding, current=True)
    from . import team_supplement_dispatch
    team_supplement_dispatch.register_source(db, version, source_binding)
    return dict(stage_origin=origin, activation=dict(stage='supplement_review', source_binding=source_binding),
                owner_work_id=seal([project, version, origin]))


def _business_from_source(db, row, version):
    from . import team_supplement_dispatch
    body = deepcopy(row['event']['packet'])
    body.pop('binding')
    registered = team_supplement_dispatch.require_registered_source(db, version, body['supplement_ref'])
    if registered['source_binding'] != row['binding'] or registered['value'] != body['materials'][registered['ref']]:
        raise ValueError('supplement business lost its exact registered source')
    body['source_versions'][registered['ref']] = registered['version']
    schema = SupplementDecision.model_json_schema()
    schema['$defs']['RequestRevision']['properties']['refs']['items'] = dict(type='string', enum=sorted(body['materials']))
    body.update(stage='supplement_review', review_version=version, source_binding=row['binding'],
                episode_binding=row['event']['episode_binding'], schema=schema, instruction=INSTRUCTION)
    return dict(body, binding=seal(body))


def business_request(db, version, origin):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _business_from_source(db, _require_origin(db, version, origin, scope_memo={}, visiting=frozenset()), version)


def require_business_request(db, version, origin, packet, *, current):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_business_request(db, version, origin, packet, current=current,
                                         scope_memo={}, visiting=frozenset())


def _require_business_request(db, version, origin, packet, *, current, scope_memo, visiting):
    row = _require_origin(db, version, origin, scope_memo=scope_memo, visiting=visiting)
    actual = _business_from_source(db, row, version)
    if packet != actual:
        raise ValueError('supplement business differs from its exact frozen source')
    if current:
        review.require_source(db, packet['project'], version, row['binding'], current=True)
    return actual


def _decision(materials, raw):
    decision = SupplementDecision.model_validate(raw).model_dump()
    if decision['action'] == 'request_revision':
        if set(decision['refs']) - set(materials) or set(materials) - {'_question'} - set(decision['refs']):
            raise ValueError('supplement revision requires its complete reviewed input scope')
    return decision


def require_decision(db, version, origin, packet, raw):
    from . import team_owner_work as owner
    require_business_request(db, version, origin, packet['current_business_request'], current=True)
    return _decision(owner.require_input_scope(db, version, packet)['materials'], raw)


def _result(db, version, source_binding, result_binding, *, scope_memo, visiting):
    from . import team_owner_work as owner
    key = ('supplement_result', version, source_binding, result_binding)
    if key in visiting:
        raise ValueError('cyclic supplement result ancestry')
    source = review.require_source(db, _project(db, version), version, source_binding)
    rows = history(db, version, source_binding)
    matches = [row for row in rows if row['binding'] == result_binding and row['event']['op'] == 'owner_result']
    if len(matches) != 1:
        raise ValueError('supplement business has no exact owner result')
    row, = matches
    event = row['event']
    if key in scope_memo:
        original, value = scope_memo[key]
        if original != row or owner.require_result(db, version, event['owner_work_id'], event['owner_step_binding']) != value['receipt']:
            raise ValueError('cached supplement result differs from its exact original')
        return deepcopy(original), deepcopy(value)
    visiting = visiting | {key}
    receipt = owner.require_result(db, version, event['owner_work_id'], event['owner_step_binding'])
    state = owner.replay(db, version, event['owner_work_id'])
    packet = next(item['packet'] for item in state['steps'] if item['packet']['binding'] == event['owner_step_binding'])
    owner._require_step(db, version, packet, current=False, scope_memo=scope_memo, visiting=visiting)
    scope = owner._require_input_scope(db, version, packet, memo=scope_memo, visiting=visiting)
    decision = _decision(scope['materials'], receipt['value'])
    expected = dict(op='owner_result', episode_binding=source['event']['episode_binding'], source_binding=source_binding,
        owner_work_id=receipt['owner_work_id'], owner_step_binding=receipt['step_binding'], owner_result_binding=receipt['result_binding'],
        status='hold' if decision['action'] == 'hold' else 'accepted', decision=decision,
        producer=receipt['producer'], input_scope_fingerprint=seal(scope))
    if (event != expected or receipt['output_kind'] != 'business_decision'
            or packet['stage_origin'] != dict(stage='supplement_review', request_binding=source['event']['episode_binding'])
            or packet['activation'] != dict(stage='supplement_review', source_binding=source_binding)):
        raise ValueError('supplement result differs from its actual owner and complete input')
    applications = [item['event']['application'] for item in rows if item['event']['op'] == 'owner_application'
                    and item['event']['owner_result_binding'] == result_binding]
    if len(applications) > 1:
        raise ValueError('supplement owner result has duplicate dispatch applications')
    value = dict(source_snapshot=source, receipt=receipt, decision=decision, producer=receipt['producer'], input_scope=scope,
        result_binding=result_binding, application=applications[0] if applications else None, effective_origin='owner_work')
    if receipt['application'] == dict(kind='business_decision', binding=result_binding):
        scope_memo[key] = (deepcopy(row), deepcopy(value))
    return row, value


def require_result(db, version, source_binding, result_binding, *, scope_memo=None, visiting=frozenset()):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _result(db, version, source_binding, result_binding,
            scope_memo={} if scope_memo is None else scope_memo, visiting=visiting)[1]


def _require_dispatch_application(db, version, value, *, scope_memo, visiting):
    if value['decision']['action'] == 'hold':
        if value['application'] is not None:
            raise ValueError('held supplement decision cannot revise or acknowledge work')
        return
    app = value['application']
    if app is None:
        raise ValueError('supplement decision has no actual dispatch application')
    rows = [row for row in team._history(db, version) if row['binding'] == app['binding']]
    if len(rows) != 1 or rows[0]['event']['op'] != app['kind']:
        raise ValueError('supplement owner decision lost its exact dispatch application')
    team._require_supplement_update_row(db, version, rows[0], scope_memo=scope_memo, visiting=visiting)


def require_application_target(db, version, owner_receipt, result_binding):
    from . import team_owner_work as owner
    state = owner.replay(db, version, owner_receipt['owner_work_id'])
    packet = next(item['packet'] for item in state['steps'] if item['packet']['binding'] == owner_receipt['step_binding'])
    if packet['stage_origin']['stage'] != 'supplement_review':
        raise ValueError('supplement application needs its exact owner stage')
    row, value = _result(db, version, packet['activation']['source_binding'], result_binding, scope_memo={}, visiting=frozenset())
    if (value['receipt'] != owner_receipt or owner_receipt['application'] is not None
            or state['state'] != 'applying' or state['claim']['binding'] != owner_receipt['step_binding']):
        raise ValueError('supplement target is not the exact current applying owner')
    _require_dispatch_application(db, version, value, scope_memo={}, visiting=frozenset())
    return row


def require_owner_review(db, version, source_binding, result_binding):
    from . import team_owner_work as owner
    with owner._read_snapshot(db):
        return _require_owner_review(db, version, source_binding, result_binding, scope_memo={}, visiting=frozenset())


def _require_owner_review(db, version, source_binding, result_binding, *, scope_memo, visiting):
    row, value = _result(db, version, source_binding, result_binding, scope_memo=scope_memo, visiting=visiting)
    if value['receipt']['application'] != dict(kind='business_decision', binding=result_binding):
        raise ValueError('supplement owner result is not fully applied')
    _require_dispatch_application(db, version, value, scope_memo=scope_memo, visiting=visiting)
    scope_memo[('supplement_result', version, source_binding, result_binding)] = (deepcopy(row), deepcopy(value))
    return value


def receive_continuation(db, version, owner_receipt):
    from . import team_owner_work as owner
    with team._write(db):
        state = owner.replay(db, version, owner_receipt['owner_work_id'])
        packet = next(item['packet'] for item in state['steps'] if item['packet']['binding'] == owner_receipt['step_binding'])
        receipt = owner.require_result(db, version, owner_receipt['owner_work_id'], owner_receipt['step_binding'])
        if receipt != owner_receipt or receipt['output_kind'] != 'business_decision':
            raise ValueError('supplement continuation needs its exact accepted owner receipt')
        source = require_origin(db, version, packet['stage_origin'], packet['activation'])
        previous = [row for row in history(db, version, source['binding']) if row['event']['op'] == 'owner_result'
                    and row['event']['owner_work_id'] == receipt['owner_work_id']
                    and row['event']['owner_step_binding'] == receipt['step_binding']]
        if previous:
            return require_owner_review(db, version, source['binding'], previous[0]['binding'])['result_binding']
        decision = require_decision(db, version, packet['stage_origin'], packet, receipt['value'])
        scope = owner.require_input_scope(db, version, packet)
        result_binding = _append(db, version, source['binding'], dict(op='owner_result',
            episode_binding=source['event']['episode_binding'], source_binding=source['binding'],
            owner_work_id=receipt['owner_work_id'], owner_step_binding=receipt['step_binding'],
            owner_result_binding=receipt['result_binding'], status='hold' if decision['action'] == 'hold' else 'accepted',
            decision=decision, producer=receipt['producer'], input_scope_fingerprint=seal(scope)))
        if decision['action'] != 'hold':
            application = team.apply_supplement_owner(db, version, source['binding'], result_binding)
            _append(db, version, source['binding'], dict(op='owner_application', owner_result_binding=result_binding,
                                                      application=application))
        else:
            team._append(db, version, team._history(db, version), dict(op='supplement_hold_recorded',
                task_id=source['event']['packet']['task_id'], source_binding=source['binding'],
                owner_result_binding=result_binding))
        return result_binding


def safe_errors(packet, value, error):
    refs = value.get('refs', []) if isinstance(value, dict) else []
    if (isinstance(value, dict) and value.get('action') == 'request_revision'
            and (set(refs) - set(packet['materials']) or set(packet['materials']) - {'_question'} - set(refs))):
        return [dict(path=['business_decision', 'refs'], rule='complete_material_references')]
    return [dict(path=['business_decision'], rule='supplement_review_scope')]


def signature(packet, value, errors):
    raw_refs = value.get('refs') if isinstance(value, dict) else None
    refs = [ref for ref in raw_refs if isinstance(ref, str) and ref in packet['materials']] if isinstance(raw_refs, list) else []
    action = value.get('action') if isinstance(value, dict) else None
    return dict(action=action if isinstance(action, str) and action in ('maintain', 'request_revision', 'hold') else None,
                refs=sorted(set(refs)), issues=errors['issues'])

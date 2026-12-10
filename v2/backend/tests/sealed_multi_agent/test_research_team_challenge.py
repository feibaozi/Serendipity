from copy import deepcopy
import getpass

import pytest

from app.api import research_team_actions as actions, research_team_challenge as k4, research_team_followup as follow
from app.research_lab import team_dispatch, team_workspace as ws
from app.research_lab.planning import canonical, seal
from test_research_lab_data_registration import e
from test_research_team_followup import setup_task


CLAIM = 'No observation rows.'
REPORT = CLAIM + '\nThe row count is zero.\nCaveat: missing records.\nSome records are absent.\nTable A: 17 rows recorded.'


@pytest.fixture
def case(e):
    args, scope, _, _ = setup_task(e, 'wait_material')
    actions.submit_supplement(*args, **scope, branch='data', ref='dataset', value=REPORT)
    task, = follow.next_work(*args, **scope)
    def run(ticket, reply):
        follow.authorize_local(*args, **scope, ticket=ticket)
        return follow.advance(*args, **scope, ticket=ticket, local_review=lambda *_: reply)
    branch = run(task['ticket'], dict(outcome='maintain', reason='Keep the existing reading.', ref='dataset'))
    lead = run(branch['lead']['ticket'], dict(specialist_receipt=branch['receipt'], outcome='maintain',
               next_step='stop_round', reason='Retain original claim.'))
    def mark(quote, kind, origin, value):
        return dict(ref='supplement', digest=seal(REPORT), start=REPORT.index(quote), quote=quote,
                    kind=kind, origin=origin, comparison='table-A:row-count', value=value)
    marks = dict(claim=mark(CLAIM, 'claim', 'author', '0'),
                 synonym=mark('The row count is zero.', 'observation', 'secondary', '0'),
                 limit=mark('Caveat: missing records.', 'limitation', 'author', 'missing'),
                 caveat_copy=mark('Some records are absent.', 'observation', 'secondary', 'missing'),
                 count=mark('Table A: 17 rows recorded.', 'observation', 'instrument:table-A', '17'))
    return args, scope, lead, dict(parent=lead['receipt'], passages=marks)


def register(case, key, **changes):
    args, scope, lead, index = case
    p = lead['packet']
    target = dict(prior_work=p['branches']['data']['work_id'], claim='claim', observation=key,
                  impact='Withdraw the zero-row assertion for table A only.')
    return k4.register(*args, **scope, parent_receipt=lead['receipt'], target=target | changes, verified=index)


@pytest.mark.parametrize('key', ['claim', 'synonym', 'limit', 'caveat_copy'])
def test_no_independent_objection(case, key):
    assert register(case, key) == dict(state='held', ticket=None)


def test_same_document_distinct_observation_after_maintain(case):
    args, scope, parent, _ = case
    old = deepcopy(parent['packet']['branches'])
    opened = register(case, 'count')
    assert opened == register(case, 'count')
    bound = dict(**scope, parent_receipt=parent['receipt'], ticket=opened['ticket'])
    def book():
        with actions._current(*args, scope['expected_version'], scope['expected_summary']) as (db, _):
            return ws.view(db, team_dispatch.status(db, scope['expected_version'])['notebook'])
    original = book()
    release = k4.authorize_local(*args, **bound, confirmed_by=getpass.getuser())
    claim = k4.claim_local(*args, **bound, authorized_ticket=release)
    assert claim['role'] == 'challenge' and claim['request']['external_allowed'] is False
    assert k4.claim_local(*args, **bound, authorized_ticket=release) is None
    raw = dict(claim_ref='claim', quote=CLAIM, refs=['claim','observation'], verdict='withdraw',
               basis=dict(ref='observation', quote='Table A: 17 rows recorded.'), reason='The table contains rows.')
    with pytest.raises(ValueError):
        k4.collect(*args, **bound, binding='foreign', raw=raw)
    with pytest.raises(ValueError):
        k4.collect(*args, **bound, binding=claim['request']['binding'], raw=dict(raw, basis=dict(ref='claim', quote=CLAIM)))
    review = k4.collect(*args, **bound, binding=claim['request']['binding'], raw=raw)
    assert review == k4.collect(*args, **bound, binding=claim['request']['binding'], raw=raw)
    wid = review['changes'][0]['work_id']
    choice = dict(binding=review['binding'], work_id=wid, outcome='adopt', reason='Withdraw only the table A assertion.')
    with pytest.raises(ValueError):
        k4.dispose(*args, **bound, choice=dict(choice, work_id=old['method']['work_id']))
    result = k4.dispose(*args, **bound, choice=choice)
    assert result == k4.dispose(*args, **bound, choice=choice) and result['receipt']
    assert result['prior_work'] == old['data']['work_id'] and result['quote'] == CLAIM
    assert book() == original and parent['packet']['branches'] == old


def test_foreign_index_stale_locator_and_unauthorized_claim(case):
    args, scope, parent, index = case
    with pytest.raises(ValueError):
        register(case, 'count', prior_work='sibling')
    index['passages']['count']['start'] += 1
    with pytest.raises(ValueError):
        register(case, 'count')
    index['passages']['count']['start'] -= 1
    ticket = register(case, 'count')['ticket']
    with pytest.raises(ValueError):
        k4.claim_local(*args, **scope, parent_receipt=parent['receipt'], ticket=ticket, authorized_ticket='other')
    index['parent'] = 'other'
    with pytest.raises(ValueError):
        register(case, 'count')


@pytest.mark.parametrize('verdict', ['unknown', 'no_supported_objection'])
def test_no_objection_is_not_validation_or_a_correction(case, verdict):
    args, scope, parent, index = case
    original = canonical(parent['packet']['branches']['data']['reply'])
    index['passages']['claim'].update(ref='prior_reply', start=original.index(CLAIM), digest=seal(original))
    ticket = register(case, 'count')['ticket']
    bound = dict(**scope, parent_receipt=parent['receipt'], ticket=ticket)
    release = k4.authorize_local(*args, **bound, confirmed_by=getpass.getuser())
    request = k4.claim_local(*args, **bound, authorized_ticket=release)['request']
    review = k4.collect(*args, **bound, binding=request['binding'], raw=dict(
        claim_ref='claim', quote=CLAIM, verdict=verdict, basis=None, refs=['claim'],
        reason='The dates in the observation need verification.'))
    choice = dict(binding=review['binding'], work_id=review['changes'][0]['work_id'],
                  outcome='adopt', reason='Reviewed.')
    with pytest.raises(ValueError, match='no supported objection'):
        k4.dispose(*args, **bound, choice=choice)
    result = k4.dispose(*args, **bound, choice=dict(choice, outcome='defer'))
    assert result['impact'] is None and result['verdict'] == verdict

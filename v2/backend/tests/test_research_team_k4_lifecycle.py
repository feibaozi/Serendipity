"""Formal lifecycle acceptance fixture: real intake/lifespan, synthetic registration, fixed replies.

No isolated driver, source-index stub, manual wake tick or external transport.
Missing independent provenance is a durable hold, not an infrastructure failure.
"""
import asyncio
from contextlib import AsyncExitStack, closing
import json
from time import monotonic

import httpx
import pytest

from app.api import research_team_inbox as inbox
from app.api import research_team_followup as follow
from app.main import create_app
from app.research_lab import model_channel
from app.research_lab import specialist_rounds, team_dispatch
from app.research_lab.planning import canonical, seal
import test_research_team_actions as original
from test_research_lab_data_registration import e
from test_research_team_followup import setup_task


@pytest.fixture
def lifecycle_case(e, monkeypatch):
    monkeypatch.setattr(inbox.api, 'WORKSPACE_ROOT', e.ws.root)
    monkeypatch.setattr(model_channel, 'send_once', lambda *a, **kw: pytest.fail('no external transport'))

    async def exercise(source, *, opt_in=False, forged=False):
        user = source == 'user_answer'
        (root, project), scope, _, _ = setup_task(e, 'ask_user' if user else 'wait_material')
        branch = 'method' if user else 'data'
        app = create_app()
        calls = []

        def local(role, ticket, packet):
            calls.append((role, ticket))
            if len(calls) > 2 or role not in (branch, 'lead'):
                raise AssertionError('independent challenge must not be invoked')
            assert not packet['external_allowed'] and not packet['authorized_to_execute']
            if role != 'lead':
                return dict(ref=packet['ref'], outcome='revise', reason='The supplement changes the reading.')
            original = packet['branches'][branch]
            # User wording cannot verify a source. A registered unit cannot prove
            # there are observation rows. Quoting a prior limitation is not an observation.
            quote = original['reply']['reason'] if user else original['reply']['limits'][0]['text']
            new_quote = ('complete days' if user else
                         '"volume_unit":"lot"' if source == 'registered_field' else 'Synthetic')
            assert new_quote in original['followup']['value']
            return dict(specialist_receipt=packet['specialist_receipt'], outcome='unresolved',
                        reason='The cited passages do not establish an independent counterexample.',
                        next_step='targeted_review', target=dict(basis='testable_alternative',
                        prior_work=original['work_id'], prior_quote=quote, supplement_quote=new_quote,
                        check='Does the new passage independently test that assertion?',
                        if_confirmed='Narrow only that assertion.', if_refuted='Keep the original limitation.'))

        app.state.local_team_reviewer = local
        path = f'/api/v2/research-lab/projects/{project}/team-review/inbox'
        transport = httpx.ASGITransport(app=app, client=('127.0.0.1', 8974))
        async with httpx.AsyncClient(transport=transport, base_url='http://localhost') as client:
            if user:
                material = dict(ref='user_answer', value='Compare complete days.')
            else:
                option = await client.get(path+'/dataset-option', params=dict(version=scope['expected_version'],
                    summary=scope['expected_summary'], decision=scope['expected_decision'], branch=branch))
                assert option.status_code == 200
                material = dict(ref='dataset', preview_hash=option.json()['preview_hash'])
            body = dict(**scope, branch=branch, material=material, allow_local_review=True, allow_local_lead=True)
            if opt_in:
                body.update(allow_local_challenge=True, local_successor_rounds=1)
            if forged:
                body['material']['verified'] = dict(origin='independent instrument', comparison='row count')
            posted = await client.post(path, json=body)
            if forged:
                assert posted.status_code == 422
                errors = posted.json()['detail']
                assert any(v['loc'][-1] == 'verified' and v['type'] == 'extra_forbidden' for v in errors)
                assert not inbox._read(root, 'project=?', (project,)) and not calls
                return
            assert posted.status_code == 202, posted.text
            wake = posted.json()['wake']
            assert (await client.post(path, json=body)).json()['wake'] == wake
            assert (await client.get(path)).json()[0]['state'] == 'pending' and not calls
        # The submitting client has disconnected; only the production lifespan drives work.
        async with app.router.lifespan_context(app):
            deadline = monotonic() + 12
            async with httpx.AsyncClient(transport=transport, base_url='http://localhost') as reader:
                while monotonic() < deadline:
                    item, = (await reader.get(path)).json()
                    successor = (item.get('local_lead') or {}).get('successor') or {}
                    if (successor.get('state') == ('held' if opt_in else 'proposed')
                            and (opt_in or successor.get('wake_state') == 'returned')):
                        break
                    await asyncio.sleep(.05)
                else:
                    pytest.fail(f'No expected disposition: {item}')
                assert item['wake'] == wake
                if opt_in:
                    assert successor['reason'] == 'missing_independent_source'
                else:
                    assert successor['round_limit'] == 0
                assert (await reader.get(path)).json() == [item]
        assert [r for r,_ in calls] == [branch, 'lead'] and len(set(t for _,t in calls)) == 2
        assert len(inbox._read(root, 'project=?', (project,))) == 1
        assert not (root/'k4-local.sqlite').exists()
        with e.ws.connection(readonly=True) as db:
            for table in ('model_receipts', 'flow_v2_plans', 'flow_v2_starts'):
                assert db.execute('SELECT count(*) FROM '+table).fetchone()[0] == 0
    return lambda *a, **kw: asyncio.run(exercise(*a, **kw))


@pytest.mark.parametrize('source', ['user_answer', 'registered_field', 'source_label'])
def test_parent_lifecycle_does_not_consume_ungranted_pair(lifecycle_case, source):
    lifecycle_case(source)


def test_client_cannot_certify_its_own_origin(lifecycle_case):
    lifecycle_case('registered_field', forged=True)


@pytest.mark.parametrize('source', ['user_answer', 'registered_field', 'source_label'])
def test_explicit_k4_consent_without_independent_source_pauses(lifecycle_case, source):
    lifecycle_case(source, opt_in=True)


@pytest.mark.parametrize('case', ['returned','equivalent','wrong_comparison','no_reader',
                                  'lost_lead','lost_challenge','race','wrong_receipt',
                                  'native','wrong_value','partial','plan_field'])
def test_formal_registered_challenge(e, monkeypatch, case):
    # Test-only archived converter specification, fixed BEFORE the role reply.
    # It anchors the original assertion only. The lookup cannot supply a new observation.
    archive = dict(field='volume_unit', value='lot' if case=='equivalent' else 'share')
    archive_path = e.tmp/'archived-converter.json'
    archive_path.write_text(canonical(archive), encoding='utf-8')
    render = lambda record: 'The converter reports ' + record['field'] + ' as ' + record['value'] + '.'
    native_quotes = dict(native='volume_unit=lot', wrong_value='volume_unit=share',
                         partial='Previously volume_unit=lot', plan_field='unit=stock_trading_day')
    quote = native_quotes.get(case, render(archive))
    old = original.sample_reply
    def fixed(role, ref):
        raw = old(role,ref)
        if role=='data':
            raw.update(observed=quote, refs=[ref])
        return raw
    monkeypatch.setattr(original,'sample_reply',fixed)
    monkeypatch.setattr(inbox.api,'WORKSPACE_ROOT',e.ws.root)
    monkeypatch.setattr(model_channel,'send_once',lambda *a,**kw:pytest.fail('no external transport'))
    (root,project),scope,_,_ = setup_task(e,'wait_material')
    version, summary = scope['expected_version'], scope['expected_summary']
    dataset = e.f.read(project)['dataset_id']
    option = inbox.dataset_option(root,project,version,summary,scope['expected_decision'],'data')
    app = create_app()
    trace = []
    def lookup(parent):
        # Match the structured archive's deterministic rendering to a committed,
        # version-bound original work; do not infer provenance from matching words.
        _,_,_,path = inbox.actions.context(root,project)
        with closing(inbox._journal(path)) as db:
            saved = inbox.team_dispatch_summary.status(db,version)
            w, = follow._work(db,saved,project,version,scope['expected_decision'])
        assert w['lead']['receipt']==parent
        record = json.loads(archive_path.read_bytes())
        prior = w['packet']['prior_reply']
        quote = render(record)
        assert prior['observed']==quote and prior['refs']==['dataset']
        text = canonical(prior)
        field = 'adjustment' if case=='wrong_comparison' else record['field']
        return dict(parent=parent, passages=dict(original=dict(ref='prior_reply',digest=seal(text),
            start=text.index(quote),quote=quote,kind='claim',origin=seal(record),
            comparison=canonical([dataset,'semantics',field]),value=record['value'])))
    def reviewer(role,ticket,p):
        trace.append(role)
        assert p['external_allowed'] is False and p['authorized_to_execute'] is False
        obs = '"volume_unit":"lot"'
        if role=='data':
            return dict(ref='dataset',outcome='maintain',reason='Maintain the old reading.')
        if role=='challenge':
            assert p['stage']=='independent_challenge'
            if case=='lost_challenge':
                raise TimeoutError()
            return dict(claim_ref='claim',quote=quote,basis=dict(ref='observation',quote=obs),
                        refs=['claim','observation'],verdict='narrow',reason='Only the registered unit is supported.')
        if p.get('stage')=='independent_disposition':
            if case=='lost_lead':
                raise TimeoutError()
            choice = p['review']
            return dict(binding='foreign' if case=='wrong_receipt' else choice['binding'],work_id=choice['changes'][0]['work_id'],
                        outcome='adopt',reason='Correct only the disputed unit.')
        item=p['branches']['data']
        return dict(next_step='targeted_review',outcome='maintain',reason='Independently check the unit.',
                    specialist_receipt=p['specialist_receipt'],target=dict(basis='conflict',prior_work=item['work_id'],
                    prior_quote=quote,supplement_quote=obs,check='Compare the frozen specifications.',
                    if_confirmed='Narrow the unit assertion.',if_refuted='Keep the unit.'))
    app.state.local_team_reviewer=reviewer
    if case!='no_reader' and case not in native_quotes:
        app.state.local_team_challenge_index=lookup
    async def run():
        path=f'/api/v2/research-lab/projects/{project}/team-review/inbox'
        body=dict(**scope,branch='data',material=dict(ref='dataset',preview_hash=option['preview_hash']),
                  allow_local_review=True,allow_local_lead=True,local_successor_rounds=1,allow_local_challenge=True)
        transport=httpx.ASGITransport(app=app,client=('127.0.0.1',8974))
        async with httpx.AsyncClient(transport=transport,base_url='http://localhost') as client:
            post=await client.post(path,json=body)
            assert post.status_code==202
            assert (await client.post(path,json=dict(body,allow_local_challenge=False))).status_code==409
        async with AsyncExitStack() as workers:
            await workers.enter_async_context(app.router.lifespan_context(app))
            if case=='race':
                await workers.enter_async_context(app.router.lifespan_context(app))
            async with httpx.AsyncClient(transport=transport,base_url='http://localhost') as reader:
                end=monotonic()+12
                while monotonic()<end:
                    row,=(await reader.get(path)).json()
                    s=(row.get('local_lead') or {}).get('successor') or {}
                    if (s.get('wake_state') in ('held','returned') and s.get('state') in ('held','returned')
                            or case=='lost_lead' and s.get('state')=='lead_claimed' and len(trace)==4
                            or case=='lost_challenge' and s.get('state')=='branch_claimed' and len(trace)==3
                            or case=='wrong_receipt' and s.get('wake_state')=='blocked'):
                        break
                    await asyncio.sleep(.05)
                else:
                    pytest.fail(str(row))
        if case in ('returned','race'):
            assert s['state']=='returned' and s['verdict']=='narrow'
            assert isinstance(s['decision_receipt'],str) and len(s['decision_receipt'])==64
            assert s['next_step'] is None and s['stage']=='independent_challenge'
        elif case=='wrong_receipt':
            assert s['state']=='blocked' and 'decision_receipt' not in s
        elif case not in ('lost_lead','lost_challenge'):
            assert s['reason']==('no_supported_objection' if case=='equivalent' else 'missing_independent_source')
        assert not inbox.consume_wake(root,local_review=reviewer)
        if case in native_quotes:
            _,_,_,journal = inbox.actions.context(root,project)
            with closing(inbox._journal(journal)) as db:
                first, held = specialist_rounds.history(db, ['team_successor', s['parent']])
                assert first['event']['target']['prior_quote'] == quote
                actual = held['event'].get('registered_assertion')
                if case == 'native':
                    history = team_dispatch._history(db,version)
                    job = team_dispatch._state(history)['tasks']['data']
                    sent = team_dispatch._sent(history,'data')
                    text = canonical(job['reply'])
                    assert actual == dict(work=job['work_id'], request=job['binding'],
                        material_hash=seal(sent['task']['materials']['dataset']),
                        index=dict(parent=s['parent'], passages=dict(original=dict(ref='prior_reply', digest=seal(text),
                            start=text.index(quote), quote=quote, kind='claim',
                            origin=canonical([option['preview_hash'],'semantics','volume_unit']),
                            comparison=canonical([dataset,'semantics','volume_unit']), value='lot'))))
                else:
                    assert actual is None
        assert row['wake']==post.json()['wake'] and not (root/'k4-local.sqlite').exists()
    asyncio.run(run())
    roles = ['data','lead']
    if case in ('returned','race','lost_lead','wrong_receipt','lost_challenge'):
        roles.append('challenge')
        if case!='lost_challenge':
            roles.append('lead')
    assert trace==roles

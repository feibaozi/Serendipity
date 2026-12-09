"""Round interruption is derived from real dialogue and chain metadata."""
from contextlib import closing
import getpass
import sqlite3

import pytest

from app.api.research_team_round import lead_request
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
from app.research_lab import team_research_rounds as research, team_summary_work
from app.research_lab.chain_budget import ResearchChain
from app.research_lab.planning import canonical, seal
from test_research_lab_dialogue_u2 import env
from test_round_intent_confirmation import understood, confirm
from test_team_lead_owner_work import decision, paid
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


def published(e, db):
    project, body = understood(e)
    fact = confirm(e, project, body).json()
    chain = ResearchChain(e.ws).create(project,
        dict(model_calls=0,tokens=0,cost_micros=0,compute_attempts=0,rounds=0),
        confirmed_by=getpass.getuser(),ttl_seconds=600,mode='simulation')
    question = e.f.read(project)['original_text']
    materials = dict(catalog='Synthetic catalogue.', intent_confirmation=canonical(fact))
    bare = lead_request(question, materials, 'v')
    dispatch.bootstrap(db,'v',project=project,question=question,materials=materials,
        lead_request_binding=seal(bare),authorization_binding=seal(['fixture-authorization']))
    first = dispatch._history(db,'v')[0]
    work = owner.ensure(db,'v',project,dict(stage='lead',request_binding=seal(bare)),
        dict(stage='lead',prepare_binding=first['binding']))
    packet = owner.prepare(db,'v',work)
    raw = decision()
    task = raw['assignments'][0]
    raw['minimum_delivery'] = fact['minimum_delivery']
    raw['assignments'] = [dict(task,task_ref=name,refs=sorted(packet['materials'])) for name in ('one','two')]
    owner.receive(db,'v',work,step_binding=packet['binding'],raw=dict(business_decision=raw),producer=paid(packet))
    publication = dispatch.require_primary_publication(db,'v')
    return project, chain, research.publish(db,'v',project,publication['binding'])


def actual_collect(db, task):
    request = dispatch.dispatch(db,'v',task)
    dispatch.collect(db,'v',task,binding=request['binding'],reply=sample_reply('data','catalog'))
    return dispatch._history(db,'v')[-1]['binding']


def interrupt(e, db, project):
    with e.ws.connection(readonly=True) as meta:
        meta.execute('BEGIN')
        return research.record_interruption(db,'v',project,metadata=meta)


def stop(e, chain):
    ResearchChain(e.ws).stop(chain,'user_stop','User explicitly paused this research.')


def test_user_stop_preserves_missing_main_tasks_and_late_original_work(env, tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db, db:
        project, chain, current = published(env,db)
        first,last = current['task_ids']
        first_ref = actual_collect(db,first)
        research.collect(db,'v',project,current['round_id'],first,first_ref)
        stop(env,chain)
        saved = interrupt(env,db,project)
        assert saved['interruption']['reason'] == 'user_stop'
        assert saved['unreceived_task_ids'] == [last]
        assert interrupt(env,db,project) == saved
        last_ref = actual_collect(db,last)
        late = research.collect(db,'v',project,current['round_id'],last,last_ref)
        assert late['ready_binding'] is None
        assert list(late['late_replies']) == [last]
        assert late['unreceived_task_ids'] == [last]
        assert research.collect(db,'v',project,current['round_id'],last,last_ref) == late
        assert research.collect(db,'v',project,current['round_id'],first,first_ref) == late
        with pytest.raises(ValueError,match='interrupted round'):
            research.record_review(db,'v',project,current['round_id'],'unissued','unissued')


def test_changed_user_epoch_interrupts_published_intent(env,tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        project,_,current = published(env,db)
        before = interrupt(env,db,project)
        assert before is None
        assert research.rounds(db, 'v', project)[current['round_id']]['interruption'] is None
        env.f.answer(project,'Please change the observation period.',expected_epoch=0,targets=['population'])
        changed = interrupt(env,db,project)
        assert changed['interruption']['reason'] == 'user_intent_changed'
        assert changed['interruption']['original_epoch'] == 0
        assert changed['interruption']['current_epoch'] == 1
        assert changed['unreceived_task_ids'] == current['task_ids']
        assert changed['replies'] == {} and changed['late_replies'] == {}


def test_ready_history_remains_visible_but_review_is_interrupted(env,tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        project,chain,current = published(env,db)
        for task in current['task_ids']:
            ready = research.collect(db,'v',project,current['round_id'],task,actual_collect(db,task))
        stop(env,chain)
        stopped = interrupt(env,db,project)
        assert stopped['ready_binding'] == ready['ready_binding']
        assert stopped['unreceived_task_ids'] == []
        assert stopped['interruption'] is not None
        with pytest.raises(ValueError,match='interrupted round'):
            research.record_review(db,'v',project,current['round_id'],'unissued','unissued')


def test_applied_decision_is_preserved_after_user_stop(env,tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        project,chain,current = published(env,db)
        for task in current['task_ids']:
            research.collect(db,'v',project,current['round_id'],task,actual_collect(db,task))
        episode = team_summary_work.select_episode(db,'v',project)
        work = owner.ensure(db,'v',project,episode['stage_origin'],episode['activation'])
        packet = owner.prepare(db,'v',work)
        owner.receive(db,'v',work,step_binding=packet['binding'],
            raw=dict(business_decision=answer(packet['current_business_request']['evidence'])),producer=paid(packet))
        applied = research.record_review(db,'v',project,current['round_id'],work,packet['binding'])
        assert applied['review']['phase'] == 'applied'
        stop(env,chain)
        assert interrupt(env,db,project) is None
        assert research.rounds(db, 'v', project)[current['round_id']] == applied


def test_non_user_chain_stop_does_not_create_a_research_interruption(env,tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        project,chain,current = published(env,db)
        ResearchChain(env.ws).stop(chain,'no_progress','Engineering fixture exhausted its approach.')
        assert interrupt(env,db,project) is None
        assert research.rounds(db, 'v', project)[current['round_id']]['interruption'] is None


def test_metadata_must_be_a_real_consistent_read(env,tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        project,_,_ = published(env,db)
        with env.ws.connection(readonly=True) as meta:
            with pytest.raises(ValueError,match='consistent metadata'):
                research.record_interruption(db,'v',project,metadata=meta)

"""A helper replacement uses its actual stalled owner as the assignment author."""
from contextlib import closing
import json
import sqlite3
import pytest
from app.api.research_team_round import lead_request
from app.research_lab import team_dispatch as dispatch,team_owner_work as owner
from app.research_lab import team_stalled_work as stalled,team_action_repair as action
from app.research_lab import team_rejection as rejection,team_consultation as peer
from app.research_lab.planning import seal,canonical
from test_team_lead_owner_work import decision,paid,progress


def test_enabled_helper_successor_recovers_actual_stalled_assignment_author(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        question='Check the synthetic source boundary.'
        materials=dict(catalog='Reviewed synthetic source only.',team_capabilities=canonical(dict(
            role_design=True,dispatch_policy='research_continuation_v1',authorized_to_execute=False)))
        bare=lead_request(question,materials,'v')
        dispatch.bootstrap(db,'v',project='fixture',question=question,materials=materials,
            lead_request_binding=seal(bare),authorization_binding=seal(['fixture-authorization']))
        first=dispatch._history(db,'v')[0]
        work=owner.ensure(db,'v','fixture',dict(stage='lead',request_binding=seal(bare)),
            dict(stage='lead',prepare_binding=first['binding']))
        packet=owner.prepare(db,'v',work)
        initial=decision();initial['assignments'][0]['method_delivery']=None
        assert owner.receive(db,'v',work,step_binding=packet['binding'],
            raw=dict(business_decision=initial),producer=paid(packet))['state']=='completed'
        data=next(iter(dispatch.status(db,'v')['tasks']))
        sent=dispatch.dispatch(db,'v',data)
        request=peer.submit_task(db,'v',sent['binding'],dict(role='observer',question='Check source boundary.',
            decision_use='Help decide what is supported.',refs=sorted(materials),continuation=None))
        helper=request['task_id'];sent=dispatch.dispatch(db,'v',helper)
        dispatch.checkpoint(db,'v',helper,binding=sent['binding'],progress=progress()['task_progress'])
        sent=dispatch.dispatch(db,'v',helper)
        with pytest.raises(ValueError) as caught:
            dispatch.checkpoint(db,'v',helper,binding=sent['binding'],progress=progress()['task_progress'])
        bad=dict(task_progress=progress()['task_progress'])
        dispatch.collect(db,'v',helper,binding=sent['binding'],error=str(caught.value),rejected_reply=bad)
        base=action.base(db,'v',helper,project='fixture')
        rejection.record(db,'v','task_action',base['origin_ticket'],raw=bad,
            errors=rejection.safe_action_errors(base,bad,caught.value),producer=base['origin_producer'],origin=base)
        repair=rejection.prepare(db,'v','task_action',base['origin_ticket'],base_request=base,project='fixture')
        action.receive(db,'v',helper,packet=repair,raw=dict(hold=True,reason='Need a different helper approach.',
            reopen_when='A new helper has a concrete plan.'),producer=dict(slot='repair_observer',
            ticket=rejection.ticket('fixture',repair),wire_hash='a'*64))
        family=rejection.replay(db,'v','task_action',base['origin_ticket'])
        source=dict(stage='task_action',request_binding=base['origin_ticket'],
            terminal_result_binding=family['result']['binding'],terminal_status='hold')
        selected=stalled.select_episode(db,'v','fixture',source,legacy_debt=[])
        lead=owner.ensure(db,'v','fixture',selected['stage_origin'],selected['activation'])
        packet=owner.prepare(db,'v',lead)
        choice=dict(action='replace_task',reason='A new helper will check the same boundary.',
            new_task=dict(role='challenge',goal='Check the same helper request.',completion_criteria='Cite sources and limits.',
                refs=sorted(packet['materials']),depends_on=[],approach='Independently inspect the reviewed evidence.',
                decision_use='Answer the original helper request.',method_delivery=None),redirects=[])
        assert owner.receive(db,'v',lead,step_binding=packet['binding'],
            raw=dict(business_decision=choice),producer=paid(packet))['state']=='completed'
        new=dispatch.status(db,'v')['tasks'][helper]['replaced_by']
        job=dispatch.status(db,'v')['tasks'][new]
        assert job['kind']=='assistance' and job['task_material_protocol']=='owner_task_materials_v1'
        request=dispatch.dispatch(db,'v',new)
        assert dispatch.dispatch(db,'v',new)==request
        sent=dispatch._sent(dispatch._history(db,'v'),new)
        actual=stalled.require_owner_review(db,'v',selected['activation']['source_binding'],
            owner.require_result(db,'v',lead,packet['binding'])['application']['binding'])
        assert set(sent['task']['materials'])<=set(actual['input_scope']['materials'])
        assignment=json.loads(sent['task']['assignment'])
        assert assignment['request_id']==job['request_id']
        assert assignment['parent_task_id']==data

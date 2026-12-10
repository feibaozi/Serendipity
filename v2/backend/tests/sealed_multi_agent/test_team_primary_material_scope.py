"""First owner publication uses the same selected-material scope as later work."""
from contextlib import closing
from copy import deepcopy
import json
import sqlite3

import pytest

from app.research_lab import team_dispatch as dispatch, team_workspace as workspace, team_work_assignment as assignment
from app.research_lab.method_validation import task_contract
from app.research_lab.planning import canonical
from test_team_task_material_scope import initial_owner, lead_start, env
from test_team_lead_owner_transport import accept


def test_first_assignment_default_does_not_choose_material_evidence():
    raw=dict(assignments=[dict(task_ref='method',goal='Design without guessing evidence.')])
    bound=assignment.bind_primary_scope(raw,{'dataset':'Authorized metadata.'},assignment.TASK_MATERIAL_PROTOCOL)
    assert bound['assignments'][0]['refs']==['_question']
    assert 'refs' not in raw['assignments'][0]


@pytest.mark.parametrize('role',['data','method'])
def test_paid_first_publication_keeps_full_source_and_dispatches_only_explicit_scope(initial_owner,role):
    s=initial_owner
    assert s['packet']['task_material_protocol']==assignment.TASK_MATERIAL_PROTOCOL
    accept(s,s['packet'],dict(business_decision=dict(initial_answer='Metadata supports a scoped design only.',
        minimum_delivery='Preserve evidence limits.',assignments=[dict(task_ref='first-narrow',role=role,
        goal='Read the original question before choosing further evidence.',
        completion_criteria='State the next evidence needed without guessing.',depends_on=[],
        method_delivery='candidate' if role=='method' else None)])))
    with closing(sqlite3.connect(s['path'])) as db,db:
        current=dispatch.status(db,s['version']);job,=current['tasks'].values()
        row=dispatch.require_primary_origin(db,s['version'],job['task_id'])
        full=dispatch.require_input_scope(db,s['version'],job['task_id'])
        selected=assignment.selected_scope(db,s['version'],job['task_id'])
        assert full['row']==row and selected['row']==row
        assert 'dataset' in full['scope']['materials']
        assert selected['scope']['materials']=={'_question':s['question']}
        notebook=workspace.view(db,current['notebook'])
        dataset=json.loads(notebook['sources']['dataset']);dataset['engineering_unselected_revision']=True
        workspace.correct_source(db,notebook['project'],parent=notebook['head'],ref='dataset',
            value=canonical(dataset),reason='Fixed engineering change outside this selected task.')
        request=dispatch.dispatch(db,s['version'],job['task_id'])
        sent=dispatch._sent(dispatch._history(db,s['version']),job['task_id'])
        assert set(sent['task']['materials'])=={'_question'}
        assert not sent['task']['context']
        assert 'dataset' not in json.loads(request['messages'][1]['content']).get('materials',{})
        historical=assignment.selected_scope(db,s['version'],job['task_id'],request_binding=request['binding'])
        assert historical['scope']==selected['scope']
        if role=='method':
            assert task_contract(sent['task'])['method_delivery']=='candidate'
            assert 'research_design' in sent['method_packet']['schema']['oneOf'][0]['properties']
        assert full['scope']['materials']['dataset']!=workspace.view(db,current['notebook'])['sources']['dataset']

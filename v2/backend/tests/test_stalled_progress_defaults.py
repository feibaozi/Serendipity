from contextlib import closing
from copy import deepcopy
import sqlite3
import pytest
from app.api import research_role_transport as transport
from app.research_lab import team_dispatch as dispatch, specialist_rounds
from test_library_metadata_tools import initial_owner, lead_start, env
from test_team_role_receipt_boundaries import prepare_data


@pytest.mark.parametrize('explicit_wait',[False,True])
def test_stalled_progress_uses_intake_defaults_for_paid_comparison(initial_owner,explicit_wait,monkeypatch):
    s=initial_owner
    task,request=prepare_data(s)
    raw=dict(task_progress=dict(summary='Inspected the assigned synthetic material.',
        evidence_refs=['dataset'],unresolved='Coverage remains unknown.',next_action='continue'))
    if explicit_wait:raw['task_progress']['wait_for']=None
    s['outputs'].append(deepcopy(raw))
    assert s['provider'].role('data',request)==raw
    with closing(sqlite3.connect(s['path'])) as db,db:
        dispatch.checkpoint(db,s['version'],task['task_id'],binding=request['binding'],progress=raw['task_progress'])
        checkpoint=dispatch._history(db,s['version'])[-1]['event']
    packet=dict(tasks=[dict(task_id=task['task_id'],source_scope={},returned=None,
        progress=dict(progress_binding=checkpoint['progress_binding']))],materials={})
    before=list(s['calls'])
    with specialist_rounds.read_snapshot(s['path']) as db:
        transport._stalled_business_inputs_paid(db,s['root'],s['project'],s['version'],s['chain'],packet,
            visiting=frozenset(),owner_memo={},scope_memo={})
    assert s['calls']==before
    assert ('wait_for' in raw['task_progress'])==explicit_wait and checkpoint['progress']['wait_for'] is None
    altered=deepcopy(raw);altered['task_progress']['summary']='Different scientific opinion.'
    monkeypatch.setattr(transport,'_known_reply',lambda *a,**kw:altered)
    with specialist_rounds.read_snapshot(s['path']) as db,pytest.raises(ValueError,match='actual paid role reply'):
        transport._stalled_business_inputs_paid(db,s['root'],s['project'],s['version'],s['chain'],packet,
            visiting=frozenset(),owner_memo={},scope_memo={})

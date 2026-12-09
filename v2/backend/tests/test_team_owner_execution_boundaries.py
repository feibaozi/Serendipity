"""Owner platform failures keep original paid input; role mistakes return to the author."""
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_role_transport as transport
from app.research_lab import team_owner_work as owner
from app.research_lab.team_execution_errors import PlatformExecutionBlocked
from app.research_lab.planning import seal
from test_team_task_material_scope import initial_owner, lead_start, env


def decision():
    return dict(business_decision=dict(initial_answer='Preserve metadata limits.',minimum_delivery='Scoped evidence.',
        assignments=[dict(task_ref='data',role='data',goal='Read metadata.',completion_criteria='Cite metadata.',
                          refs=['dataset'],depends_on=[],method_delivery=None)]))


def paid(s,packet,raw):
    ticket=transport.owner_work_ticket(s['project'],s['version'],packet)
    s['outputs'].append(raw)
    actual=s['provider'].owner_work(packet,ticket)
    producer=dict(slot='owner_work',ticket=ticket,wire_hash=seal(s['provider']._messages(packet)))
    return actual,producer


@pytest.mark.parametrize('boundary',['source','application'])
def test_owner_platform_failure_preserves_claim_paid_raw_and_can_resume_same_step(initial_owner,monkeypatch,boundary):
    s=initial_owner;packet=s['packet'];raw=decision();actual,producer=paid(s,packet,raw)
    with closing(sqlite3.connect(s['path'])) as db,db:
        before=deepcopy(owner.history(db,s['version'],s['wid']))
        with monkeypatch.context() as scoped:
            if boundary=='source':
                def source(*args,**kwargs): raise ValueError('fixed internal source binding fault')
                scoped.setattr(owner,'require_step',source)
            else:
                def application(*args,**kwargs): raise sqlite3.OperationalError('fixed internal storage fault')
                scoped.setattr(owner.team,'publish_primary',application)
            with pytest.raises(PlatformExecutionBlocked) as blocked:
                owner.receive(db,s['version'],s['wid'],step_binding=packet['binding'],raw=actual,producer=producer)
        assert blocked.value.code==('owner_step_binding_invalid' if boundary=='source' else 'owner_application_failed')
        assert owner.history(db,s['version'],s['wid'])==before
        assert owner.replay(db,s['version'],s['wid'])['state']=='claimed'
        assert transport._known_reply(s['root'],s['project'],'owner_work',producer['ticket'],s['chain'], expected_wire_hash=seal(s['provider']._messages(packet)))==raw
        resumed=owner.receive(db,s['version'],s['wid'],step_binding=packet['binding'],raw=actual,producer=producer)
        assert resumed['state']=='completed'
    assert s['calls']==['owner_work']


def test_paid_owner_bad_format_and_invalid_graph_are_role_rejections_then_same_author_repairs(initial_owner):
    s=initial_owner;packet=s['packet']
    bad,producer=paid(s,packet,dict(business_decision=dict(initial_answer='Missing task contract.')))
    with closing(sqlite3.connect(s['path'])) as db,db:
        rejected=owner.receive(db,s['version'],s['wid'],step_binding=packet['binding'],raw=bad,producer=producer)
        assert rejected['state']=='rejected'
        revised=owner.prepare(db,s['version'],s['wid'])
    cyclic=decision();cyclic['business_decision']['assignments'][0]['depends_on']=['data']
    raw,producer=paid(s,revised,cyclic)
    with closing(sqlite3.connect(s['path'])) as db,db:
        rejected=owner.receive(db,s['version'],s['wid'],step_binding=revised['binding'],raw=raw,producer=producer)
        assert rejected['state']=='rejected'
        repaired=owner.prepare(db,s['version'],s['wid'])
    raw,producer=paid(s,repaired,decision())
    with closing(sqlite3.connect(s['path'])) as db,db:
        done=owner.receive(db,s['version'],s['wid'],step_binding=repaired['binding'],raw=raw,producer=producer)
        assert done['state']=='completed'
        assert len(done['steps'])==3
        assert [item['status'] for item in done['steps']]==['rejected','rejected','accepted']
    assert s['calls']==['owner_work']*3

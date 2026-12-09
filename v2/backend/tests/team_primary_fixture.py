"""Current primary setup for local domain tests; descriptors are not paid proof.

Transport and API tests must obtain their owner receipts through ModelAccess.
This helper deliberately runs the real parser, compiler and publication guards.
"""
from app.api.research_team_round import lead_request
from app.research_lab import team_dispatch as dispatch, team_owner_work as owner
from app.research_lab.planning import seal


def prepare_lead(db, version, *, question, materials, project='local-domain-fixture'):
    request = lead_request(question, materials, version)
    state = dispatch.bootstrap(db, version, project=project, question=question, materials=materials,
        lead_request_binding=seal(request),
        authorization_binding=seal(['local-domain-fixture-only', project, version]))
    first, = dispatch._history(db, version)
    work_id = owner.ensure(db, version, project, dict(stage='lead', request_binding=seal(request)),
        dict(stage='lead', prepare_binding=first['binding']))
    packet = owner.prepare(db, version, work_id)
    producer = dict(slot='owner_work', ticket=owner.ticket(packet), wire_hash=seal(packet))
    return dict(state=state, owner_work_id=work_id, packet=packet, producer=producer)


def current_primary(db, version, *, question, materials, decision, project='local-domain-fixture'):
    claim = prepare_lead(db, version, question=question, materials=materials, project=project)
    result = owner.receive(db, version, claim['owner_work_id'], step_binding=claim['packet']['binding'],
        raw=dict(business_decision=decision), producer=claim['producer'])
    assert result['state']=='completed', result
    publication = dispatch.require_primary_publication(db, version)
    receipt = owner.require_result(db, version, claim['owner_work_id'], claim['packet']['binding'])
    assert receipt['application']==dict(kind='business_decision', binding=publication['binding'])
    state = dispatch.status(db, version)
    ids = {assignment['task_ref']:assignment['task_id'] for assignment in state['first_reply']['assignments']}
    assert ids=={assignment['task_ref']:seal([version, seal(decision), assignment['task_ref']])
                 for assignment in decision['assignments']}
    return dict(state=state, task_ids=ids, receipt=receipt, publication=publication)

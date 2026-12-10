"""Current same-topic intent is retained when the owner omits mechanical source refs."""
import json
import sqlite3

from test_research_lab_dialogue_u2 import env
from test_team_user_delivery_intent_api import (
    test_user_delivery_intent_reaches_original_lead_and_new_work_after_client_exit as run_intent,
)


def test_owner_assignment_inherits_full_scope_and_intent_after_client_exit(env, monkeypatch):
    run_intent(env, monkeypatch, continue_after_assignment=False, omit_assignment_refs=True)
    proof_path = env.ws.root / 'user-delivery-intent-resident-proof.json'
    proof = json.loads(proof_path.read_text(encoding='utf-8'))
    path = env.ws.root / ('team-review-' + proof['final']['review_version'] + '.sqlite')
    with sqlite3.connect(path) as db:
        events = [json.loads(row[0])['event'] for row in db.execute('select body from specialist_rounds order by rowid')]
    assignments = [event for event in events if event.get('op') == 'owner_work_assigned']
    assignment, = assignments
    claim, = [event['packet'] for event in events if event.get('op') == 'claim'
              and event['packet']['binding'] == assignment['owner_step_binding']]
    assert claim['assignment_scope_protocol'] == 'owner_assignment_scope_v1'
    result, = [event for event in events if event.get('op') == 'result'
               and event.get('step_binding') == claim['binding']]
    assert result['status'] == 'accepted'
    assert 'refs' not in result['raw']['assign_work']['tasks'][0]
    assert set(assignment['assignments'][0]['refs']) == set(claim['materials']) - {'_question'}
    assert assignment['input_scope']['source_versions'] == claim['source_versions']
    proof.update(natural_assignment_scope_protocol=claim['assignment_scope_protocol'],
                 original_assign_work_refs_omitted=True, effective_refs=assignment['assignments'][0]['refs'])
    proof_path.write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding='utf-8')

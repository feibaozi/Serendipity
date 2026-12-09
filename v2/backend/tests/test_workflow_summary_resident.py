"""Current owner chooses work while the platform supplies its paired identities."""
import json
import sqlite3

import pytest

from test_research_lab_data_registration import e
from test_team_design_readiness_api import (
    test_current_entry_exposes_checks_and_never_approves_or_starts as run_readiness,
)


@pytest.mark.parametrize('validated', [False, True])
def test_summary_omits_paired_identities_and_keeps_effective_public_versions(e, monkeypatch, validated):
    run_readiness(e, monkeypatch, execution_present=validated, validate_method=validated,
                  simplified_summary=True)
    root = e.ws.root
    proof = json.loads((root/'formal-readiness-proof.json').read_text(encoding='utf-8'))
    submitted, = json.loads((root/'simplified-summary-inputs.json').read_text(encoding='utf-8'))
    job = proof['job']
    with sqlite3.connect(root/('team-review-'+job['review_version']+'.sqlite')) as db:
        events = [json.loads(row[0])['event']
                  for row in db.execute('select body from specialist_rounds order by rowid')]
    raw = submitted['raw']['business_decision']
    for item in raw['items']:
        assert 'role' not in item and 'work_id' not in item
        assert {'task_id', 'outcome', 'reason', 'basis'} <= set(item)
    assert set(raw['plan_selection']) == {'data_work_id', 'method_work_id'}
    result, = [event for event in events if event.get('op') == 'result'
               and event.get('raw') == submitted['raw']]
    assert result['status'] == 'accepted'
    claim, = [event['packet'] for event in events if event.get('op') == 'claim'
              and event['packet']['binding'] == result['step_binding']]
    assert claim['summary_binding_protocol'] == 'summary_work_binding_v1'
    # Public summaries are reconstructed through the same saved summary receipt.
    from app.research_lab import team_dispatch_summary as summary
    with sqlite3.connect(root/('team-review-'+job['review_version']+'.sqlite')) as db:
        saved = summary.require_owner_summary(db, job['review_version'], job['plan']['summary_receipt'])
    effective = saved['event']['summary']
    assert proof['public']['summary_receipt'] == saved['binding']
    assert proof['public']['summary'] == effective
    by_task = {item['task_id']: item for item in submitted['evidence']['items']}
    for item in effective['items']:
        assert item['role'] == by_task[item['task_id']]['role']
        assert item['work_id'] == by_task[item['task_id']]['work_id']
        original, = [value for value in raw['items'] if value['task_id'] == item['task_id']]
        assert all(item[key] == original[key] for key in ('outcome', 'reason', 'basis'))
    for role in ('data', 'method'):
        selected = effective['plan_selection']
        source = by_task[selected[role+'_task_id']]
        assert source['role'] == role and source['work_id'] == raw['plan_selection'][role+'_work_id']
    proof.update(kind='fixed_provider_simplified_summary', validated=validated, original_raw=submitted['raw'],
                 effective_summary=effective, natural_summary_binding_protocol=claim['summary_binding_protocol'])
    (root/'workflow-summary-proof.json').write_text(json.dumps(proof, ensure_ascii=False, indent=2), encoding='utf-8')

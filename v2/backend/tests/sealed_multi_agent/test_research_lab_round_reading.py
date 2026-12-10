import json
from pathlib import Path

AUDITS = Path(__file__).resolve().parents[2] / 'docs/audits'
RUN = AUDITS / '2026-11-18-research-lab-description-execution'


def frozen():
    detail = json.loads((RUN/'result-detail.json').read_text(encoding='utf8'))
    states = json.loads((AUDITS/'2026-11-19-research-lab-28125-readonly.json').read_text(encoding='utf8'))['states']
    return detail, {(s['project'], s['approval_id']): s['preview'] for s in states}


def test_frozen_reading_binding():
    detail, states = frozen()
    verified = json.loads((RUN/'verification.json').read_text(encoding='utf8'))
    p = detail['provenance']
    assert all(p[k] == verified[k] for k in ('project_id','approval_id','attempt_id','plan_hash','source_hash','snapshot_sha256'))
    assert detail['result']['observation_count'] == verified['observation_count'] == 669
    preview = states.pop((p['project_id'],p['approval_id']))
    assert preview['round_stop_preview'] and not preview['research_problem_solved']
    assert preview['unresolved_questions'] == []
    assert next(iter(states.values()))['unresolved_questions']

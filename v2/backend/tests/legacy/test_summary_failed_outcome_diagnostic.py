from app.research_lab import team_rejection


def test_stopped_task_outcome_diagnostic_points_to_each_invalid_choice():
    packet = dict(items=[
        dict(task_id='stopped', role='method', work_id=None, state='stopped'),
        dict(task_id='returned', role='method', work_id='work', state='returned'),
    ])
    raw = dict(items=[
        dict(task_id='stopped', role='method', work_id=None, outcome='maintain'),
        dict(task_id='returned', role='method', work_id='work', outcome='adopt'),
    ])
    diagnostic = team_rejection.safe_errors(packet, raw, ValueError('failed or blocked task requires unresolved'))
    assert diagnostic['issues'] == [dict(path=['items', 0, 'outcome'], rule='contract_rule')]
    raw['items'][0]['outcome'] = 'unresolved'
    assert team_rejection.safe_errors(packet, raw, ValueError())['issues'] == [
        dict(path=[], rule='contract_rule')]

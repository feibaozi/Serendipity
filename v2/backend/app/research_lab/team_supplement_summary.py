"""Supplement facts derived from immutable applied owner and dispatch prefixes."""
import json
from . import specialist_rounds, team_dispatch as dispatch, team_owner_work as owner
from . import team_supplement_review as review, team_supplement_work as stage


def records(db, version, rows):
    state = dispatch._state(rows)
    prefix = {row['binding'] for row in rows}
    facts = []
    for row in rows:
        event = row['event']
        if event['op'] not in ('supplement_revision_requested', 'supplement_maintained', 'supplement_hold_recorded'):
            continue
        actual = stage.require_owner_review(db, version, event['source_binding'], event['owner_result_binding'])
        packet = actual['source_snapshot']['event']['packet']
        if event['op'] == 'supplement_hold_recorded':
            if (event != dict(op='supplement_hold_recorded', task_id=packet['task_id'],
                    source_binding=actual['source_snapshot']['binding'], owner_result_binding=actual['result_binding'])
                    or actual['decision']['action'] != 'hold' or actual['application'] is not None):
                raise ValueError('supplement hold marker differs from its actual completed owner')
        else:
            dispatch._require_supplement_update_row(db, version, row)
        receipt = actual['receipt']
        applications = [item for item in owner.history(db, version, receipt['owner_work_id'])
                        if item['event']['op'] == 'application' and item['event']['step_binding'] == receipt['step_binding']]
        if len(applications) != 1:
            raise ValueError('supplement facts require the exact final owner application')
        review_applications = [item for item in stage.history(db, version, event['source_binding'])
                               if item['event']['op'] == 'owner_application'
                               and item['event']['owner_result_binding'] == actual['result_binding']]
        if len(review_applications) != (0 if actual['decision']['action'] == 'hold' else 1):
            raise ValueError('supplement facts lost their exact dispatch application receipt')
        new_work = None
        task = state['tasks'][packet['task_id']]
        if (event['op'] == 'supplement_revision_requested' and task['state'] == 'returned'
                and task.get('work_id') != packet['prior_work']
                and task.get('supplement_revision', {}).get('binding') == row['binding']):
            from .team_peer_update_review import work_record
            work = work_record(db, version, packet['task_id'], task['work_id'])
            if (work['completion']['binding'] not in prefix
                    or json.loads(work['work']['packet']['assignment']).get('supplement_revision') != task['supplement_revision']):
                raise ValueError('supplement facts name work outside their actual producing prefix')
            new_work = task['work_id']
        facts.append(dict(source_binding=event['source_binding'], owner_result_binding=actual['result_binding'],
            previous_summary_receipt=packet['previous_summary_receipt'], decision=actual['decision'],
            application=actual['application'], task_id=packet['task_id'], prior_work=packet['prior_work'],
            new_work_id=new_work, owner_application_binding=applications[0]['binding'],
            review_application_binding=review_applications[0]['binding'] if review_applications else None))
    return facts


def pending_sources(db, version, rows, *, workspace_binding=None):
    project = rows[0]['event']['project']
    workspace_rows = specialist_rounds.history(db, ['team-workspace', dispatch._state(rows)['notebook']])
    if workspace_binding is not None:
        positions = [i for i, row in enumerate(workspace_rows) if row['binding'] == workspace_binding]
        if len(positions) != 1:
            raise ValueError('supplement pending facts require their exact workspace prefix')
        workspace_rows = workspace_rows[:positions[0] + 1]
    registered = {row['event']['source_binding'] for row in workspace_rows if row['event']['op'] == 'supplement_source'}
    handled = {row['event']['source_binding'] for row in rows if row['event']['op'] in
               ('supplement_revision_requested', 'supplement_maintained', 'supplement_hold_recorded')}
    return [dict(source_binding=binding) for binding in sorted(registered - handled)
            if review.require_source(db, project, version, binding)]


def subject_allowed(db, version, subject):
    if not isinstance(subject, list) or len(subject) < 2:
        return False
    if subject[1] == version:
        return True
    project = dispatch._history(db, version)[0]['event']['project']
    if (subject[0] in ('team_synthetic_supplement_permissions', 'team_supplement_review_sources', 'team_disposition',
                      'team-contract-continuation')
            and len(subject) >= 3 and subject[1:3] == [project, version]):
        return True
    if subject[0] == 'team_plan_material_gate' and len(subject) == 4 and subject[1:3] == [project, version]:
        from .team_plan_material_supplement import require_gate
        rows = specialist_rounds.history(db, subject)
        if not rows:
            return False
        request = require_gate(db, project, version, rows[0]['binding'],
                               rows[0]['event']['request']['previous_summary'])
        return request['request_id'] == subject[3]
    if subject[0] == 'team_plan_material_resume' and len(subject) == 3:
        from . import team_supplement
        return any(team_supplement.pending_subject(db, project, version, permission) == subject
                   for permission in team_supplement.permissions(db, project, version))
    if subject[0] == 'team_branch_resume' and len(subject) == 3:
        rows = specialist_rounds.history(db, subject)
        return bool(rows and rows[0]['event'].get('project') == project
                    and rows[0]['event'].get('version') == version
                    and rows[0]['event'].get('decision') == subject[1]
                    and rows[0]['event'].get('branch') == subject[2])
    return False

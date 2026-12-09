"""Task-local data-tool outcomes from the accepted notebook events."""
import json
from copy import deepcopy
import math
import re

from .planning import seal

FACT_BASIS = ('data_tool_counts 仅统计独立单步工具回执：qualified_nonempty 要求完整且非空，'
    'registered/inspected 为成功动作数，adopted 为单步采用的登记数；不含批次内部阶段。'
    'data_batch_facts 按批次方案版本独立列示实绩，qualified 含完整空片，阶段数含显式复用；'
    'matching_rows 为原片行数，未经去重。不同批次或版本不得直接加总为有效量；'
    '单步 adopted=0 不表示批次未采用。平台事实不代替作者判断，也不授权正式研究计算。')


_BATCH_FIELDS = {'operation', 'batch_id', 'version', 'state_hash', 'status', 'counts', 'parts',
    'part_count', 'parts_has_more', 'qualification_count_basis', 'row_count_basis',
    'formal_execution_authorized', 'project_id', 'task_id', 'parts_order'}
_BATCH_STATES = {'pending', 'completed', 'needs_author', 'cancelled', 'replaced', 'partial'}
_ISSUES = {'partial_scan', 'empty_part', 'adoption_condition_unmet', 'stage_unavailable',
    'partition_unavailable', 'local_research_permission_unavailable', 'source_or_registration_not_current',
    'timestamp_transform_required', 'trading_date_unestablished', 'scalar_fields_required',
    'snapshot_field_absent', 'candidate_version_unavailable', 'key_column_unavailable', 'partition_limit',
    'source_version_changed', 'key_source_unavailable', 'generation_permission_or_source_not_current',
    'invalid_generated_keys', 'row_group_byte_limit', 'batch_byte_limit', 'empty_generated_set'}


def review_batches(values):
    """One strict wire contract for current and frozen platform facts, never plans."""
    def require(condition):
        if not condition:
            raise ValueError('invalid batch task facts')
    def natural(value):
        return type(value) is int and value >= 0
    require(isinstance(values, list))
    identities = set()
    for value in values:
        require(isinstance(value, dict) and _BATCH_FIELDS <= set(value)
                and set(value) <= _BATCH_FIELDS | {'generation'})
        require(value['operation'] == 'library_batch' and isinstance(value['status'], str) and value['status'] in _BATCH_STATES)
        for field in ('batch_id', 'version', 'state_hash'):
            require(isinstance(value[field], str) and re.fullmatch('[a-f0-9]{64}', value[field]) is not None)
        for field in ('project_id', 'task_id'):
            require(isinstance(value[field], str) and bool(value[field]))
        identity = value['batch_id']
        require(identity not in identities)
        identities.add(identity)
        require(value['formal_execution_authorized'] is False
            and value['parts_order'] == 'issues_first_then_ordinal'
            and value['qualification_count_basis'] == 'complete_qualification_actions_including_empty'
            and value['row_count_basis'] == 'per_part_raw_matching_rows_not_deduplicated')
        counts = value['counts']
        require(isinstance(counts, dict) and set(counts) == {'qualified','registered','inspected','adopted'}
            and all(natural(n) for n in counts.values()))
        require(natural(value['part_count']) and all(n <= value['part_count'] for n in counts.values()))
        require(type(value['parts_has_more']) is bool and isinstance(value['parts'], list)
            and len(value['parts']) == min(32, value['part_count'])
            and value['parts_has_more'] == (value['part_count'] > 32))
        ordinals = set()
        for part in value['parts']:
            require(isinstance(part, dict) and set(part) == {'ordinal','status','issue','completed_stages','matching_rows','reused'})
            require(natural(part['ordinal']) and part['ordinal'] < value['part_count'] and part['ordinal'] not in ordinals
                and isinstance(part['status'], str) and part['status'] in {'ready','completed','blocked','skipped','paused','stopped'}
                and (part['issue'] is None or isinstance(part['issue'], str) and part['issue'] in _ISSUES)
                and type(part['reused']) is bool
                and (part['matching_rows'] is None or natural(part['matching_rows'])))
            ordinals.add(part['ordinal'])
            stages = part['completed_stages']
            require(isinstance(stages, list) and stages == [s for s in ('qualification','register','inspect','adopt') if s in stages])
        if 'generation' in value:
            g = value['generation']
            metrics = {'rows_decoded','decode_bytes','verification_bytes','verification_count','invalid_keys',
                'read_attempts','repeated_row_groups','repeated_decode_bytes'}
            require(isinstance(g, dict) and {'phase','complete'} <= set(g)
                and set(g) <= metrics | {'phase','complete','elapsed_seconds','issue'})
            require(isinstance(g['phase'], str) and g['phase'] in {'scan','expand','complete','partial'} and type(g['complete']) is bool)
            require(all(natural(g[k]) for k in metrics & set(g)))
            if 'elapsed_seconds' in g:
                require(type(g['elapsed_seconds']) in (int,float) and math.isfinite(g['elapsed_seconds']) and g['elapsed_seconds'] >= 0)
            require('issue' not in g or isinstance(g['issue'], str) and g['issue'] in _ISSUES)
    return deepcopy(values)


def review_batch_result(value):
    """Validate the public parent receipt, including the fixed CAS conflict signal."""
    if not isinstance(value, dict) or value.get('operation') not in ('library_batch', 'library_batch_control'):
        raise ValueError('invalid batch tool facts')
    facts = {key: item for key, item in value.items() if key in _BATCH_FIELDS or key == 'generation'}
    extras = set(value) - set(facts)
    facts['operation'] = 'library_batch'
    if value.get('status') == 'conflict':
        if (value['operation'] != 'library_batch_control'
                or extras != {'code','previous_status','current_status','reason'}
                or value['code'] != 'batch_state_changed'
                or not isinstance(value['previous_status'], str)
                or value['previous_status'] not in _BATCH_STATES | {'conflict'}
                or value['reason'] != 'Review the current execution and control facts before another business decision.'):
            raise ValueError('invalid batch conflict facts')
        facts['status'] = value['current_status']
    elif extras:
        raise ValueError('invalid batch tool facts')
    review_batches([facts])
    return deepcopy(value)


def submitted_batches(rows):
    """Read the immutable execution snapshot of the exact submitted work."""
    return {event['work_id']: review_batches(event['data_batch_facts'])
            for row in rows if (event := row['event'])['op'] in ('collect', 'repair_success')
            and 'data_batch_facts' in event}


def review_counts(value):
    fields = {'qualified_nonempty', 'registered', 'inspected', 'adopted'}
    if (not isinstance(value, dict) or set(value) != fields
            or any(type(n) is not int or n < 0 for n in value.values())):
        raise ValueError('invalid data task facts')
    return dict(value)


def initialize(db):
    db.execute("""
        CREATE INDEX IF NOT EXISTS team_data_task_sources
        ON specialist_rounds(subject, json_extract(body,'$.event.task_id'), seq)
        WHERE json_extract(body,'$.event.op')='tool_source'
          AND json_extract(body,'$.event.role')='data'
    """)


def submitted_counts(rows):
    """Action totals frozen at submission, keyed by the exact submitted work."""
    return {event['work_id']: review_counts(event['data_tool_counts'])
            for row in rows if (event := row['event'])['op'] in ('collect', 'repair_success')
            and 'data_tool_counts' in event}


def task_data_facts(db, version, task_id):
    from . import team_dispatch, team_workspace

    notebook = 'dispatch:' + seal(team_dispatch._subject(version))
    subject = team_workspace._subject(notebook)
    rows = db.execute("""
        SELECT binding, body FROM specialist_rounds WHERE subject=?
          AND json_extract(body,'$.event.task_id')=?
          AND json_extract(body,'$.event.op')='tool_source'
          AND json_extract(body,'$.event.role')='data'
        ORDER BY seq
    """, (seal(subject), task_id))
    counts = dict(qualified_nonempty=0, registered=0, inspected=0, adopted=0)
    receipts = []
    for binding, body in rows:
        document = json.loads(body)
        if seal(document) != binding or document['decision']['subject'] != subject:
            raise ValueError('invalid data task evidence')
        event = document['event']
        result = json.loads(event['value'])
        op = result.get('operation')
        if op not in ('library_qualify', 'library_register', 'catalogue_inspect', 'catalogue_adopt'):
            continue
        receipt = dict(operation=op, status=result['status'], ref=event['ref'])
        if op == 'library_qualify':
            receipt['matching_rows'] = result.get('matching_rows')
            if result.get('scan_complete') and result['status'] == 'available' and result['matching_rows'] > 0:
                counts['qualified_nonempty'] += 1
        elif result['status'] == 'available':
            if op == 'catalogue_adopt':
                counts['adopted'] += len(result['adopted'])
            else:
                key = 'registered' if op == 'library_register' else 'inspected'
                counts[key] += 1
        receipts.append(receipt)
    from .library_batch import task_summaries
    batches = review_batches(task_summaries(db, version, task_id))
    if any(item['task_id'] != task_id for item in batches):
        raise ValueError('batch task facts belong to another task')
    return dict(counts=counts, receipts=receipts, batches=batches, count_basis=FACT_BASIS)

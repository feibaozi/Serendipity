"""Resolve an explicit role source choice from verified, referenced tool receipts."""
import json
from pathlib import Path
from types import SimpleNamespace
from . import dialogue, specialist_rounds, team_dispatch_summary
from .planning import DatasetCapability, seal
from .understanding_v2 import DataFacts


class SourceSelectionError(ValueError):
    pass


def _registered_source(root, dataset_id):
    from .library_qualification import verify_registered
    verify_registered(root, dataset_id)
    with dialogue.connection(root) as db:
        row = db.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(dataset_id,)).fetchone()
        fact = db.execute('SELECT source_hash,document FROM flow_v2_facts WHERE dataset_id=?',(dataset_id,)).fetchone()
    if row is None or fact is None:
        raise SourceSelectionError('source_selection_registration_missing')
    source = DatasetCapability.model_validate_json(row['document'])
    facts = DataFacts.model_validate_json(fact['document'])
    source_hash = seal(source.model_dump())
    if (source.dataset_id != dataset_id or facts.dataset_id != dataset_id or not source.research_allowed
            or not facts.research_allowed or fact['source_hash'] != source_hash):
        raise SourceSelectionError('source_selection_version_or_permission_changed')
    from .planning import ResearchWorkspace
    ResearchWorkspace._snapshot(SimpleNamespace(root=Path(root)),source)
    return dict(dataset_id=dataset_id,source=source,facts=facts)


def resolve_document_source(root, project, doc):
    dialogue.read_dialogue(root, project)
    binding = doc['binding']
    selected = _registered_source(root,binding['dataset_id'])
    if (binding['source_hash'] != seal(selected['source'].model_dump())
            or binding['facts_hash'] != seal(selected['facts'].model_dump())):
        raise SourceSelectionError('source_selection_version_or_permission_changed')
    return selected


def resolve(root, project, version, packet, reviews, design):
    from app.api import research_team_tools as tools
    pair = team_dispatch_summary.selected_pair(packet,reviews)
    if pair is None:
        raise SourceSelectionError('source_selection_work_required')
    data, method = pair
    path = Path(root)/('team-review-'+version+'.sqlite')
    chosen = {}
    refs = []
    proofs = []
    qualifications = []
    method_refs = design['evidence_refs']
    with specialist_rounds.read_snapshot(path) as db:
        def receipt(item, ref, operation='catalogue_adopt'):
            scope = item['material_scope']
            value = scope['materials'].get(ref)
            if value is None or not ref.startswith('tool:'):
                return None
            event = tools.validate_source(db,version,ref)
            if event['value'] != value:
                raise SourceSelectionError('source_selection_material_changed')
            result = json.loads(value)
            if result.get('operation') == 'material_lookup' and result.get('status') == 'available':
                tools.require_current_result(root,dict(project=project,review_version=version),result)
                ref = result['original_ref']
                event = tools.validate_source(db,version,ref)
                if event['value'] != result['value']:
                    raise SourceSelectionError('source_selection_material_changed')
                result = json.loads(event['value'])
            if result.get('operation') != operation or result.get('status') not in (('available','partial') if operation=='catalogue_profile' else ('available',)):
                return None
            return ref,event,result

        for ref in data['reply']['refs']:
            found = receipt(data,ref)
            if found is None:
                continue
            original,event,result = found
            if event['task_id'] != data['task_id'] or event['request_binding'] != data['request_binding']:
                raise SourceSelectionError('source_selection_task_mismatch')
            seen = False
            for method_ref in method_refs:
                candidate = receipt(method,method_ref)
                if candidate is not None and candidate[0] == original and candidate[1] == event:
                    seen = True
            if not seen:
                raise SourceSelectionError('source_selection_method_reference_required')
            tools.require_current_result(root,dict(project=project,review_version=version),result)
            refs.append(original)
            proofs.append(dict(ref=original,task_id=event['task_id'],request_binding=event['request_binding'],
                               result_binding=event['result_binding'],reason=result['reason']))
            for entry in result['adopted']:
                inspection=entry['inspection']
                identity=(inspection['dataset_id'],inspection['source_version'],inspection['facts_version'],inspection['snapshot_sha256'])
                chosen[identity]=inspection
        if chosen:
            for method_ref in method_refs:
                candidate=receipt(method,method_ref)
                if candidate is None or candidate[0] in refs:
                    continue
                original,event,result=candidate
                if not any(event['task_id']==item['task_id'] and event['request_binding']==item['request_binding'] for item in pair):
                    raise SourceSelectionError('source_selection_task_mismatch')
                tools.require_current_result(root,dict(project=project,review_version=version),result)
                refs.append(original)
                proofs.append(dict(ref=original,task_id=event['task_id'],request_binding=event['request_binding'],
                                   result_binding=event['result_binding'],reason=result['reason']))
                for entry in result['adopted']:
                    inspection=entry['inspection']
                    identity=(inspection['dataset_id'],inspection['source_version'],inspection['facts_version'],inspection['snapshot_sha256'])
                    chosen[identity]=inspection
        for ref in data['reply']['refs']:
            found=receipt(data,ref,'catalogue_profile')
            if found is None:
                continue
            original,event,result=found
            if event['task_id']!=data['task_id'] or event['request_binding']!=data['request_binding']:
                raise SourceSelectionError('source_selection_task_mismatch')
            tools.require_current_result(root,dict(project=project,review_version=version),result)
            qualifications.append(dict(ref=original,result_binding=event['result_binding'],result=result))
    if not chosen:
        raise SourceSelectionError('source_selection_adoption_required')
    if len(chosen)!=1:
        raise SourceSelectionError('source_selection_ambiguous_inputs')
    inspection=next(iter(chosen.values()))
    selected=_registered_source(root,inspection['dataset_id'])
    selected['source_selection']=dict(adopt_refs=sorted(set(refs)),receipts=proofs,inspection=inspection,
        qualifications=[q for q in qualifications if all(q['result'][k]==inspection[k]
            for k in ('dataset_id','source_version','facts_version','snapshot_sha256'))])
    return selected

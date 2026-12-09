"""Prepare an adopted role design without converting role choices into user choices."""
import json

from . import dialogue, specialist_rounds, team_dispatch_summary
from .admission import ASSOCIATION, registration_admission
from .data_catalogue import read_method_admission, read_registration
from .planning import canonical, seal
from .specialist_pilot import ResearchDesign
from .team_association_handoff import publish_plan
from .understanding_v2 import compile_proposal


ORIGIN = 'role_team_design_v1'


def adopted(packet, summary):
    revision = summary.get('design_revision')
    if revision is not None:
        if (not packet.get('user_clarifications')
                or revision['clarification_binding'] != packet['user_clarifications'][-1]['binding']):
            raise ValueError('revised design has no current confirmed clarification')
        design = ResearchDesign.model_validate(revision['design'])
        if design.execution is not None:
            raise ValueError('clarification design is read-only')
        return design.model_dump()
    if summary['next_step'] != 'prepare_plan' or summary.get('intraday_recipe_ref') is not None:
        return None
    pair = team_dispatch_summary.selected_pair(packet, summary)
    if pair is None:
        return None
    _, method = pair
    reviews = team_dispatch_summary.effective_choices(packet, summary)
    method_review = reviews.get(method['task_id'], {})
    if (method_review.get('outcome') != 'adopt' or not method['reply'].get('research_design')
            or (method_review.get('delivery') or {}).get('status') == 'blocked'):
        return None
    directory = json.loads(packet['materials'].get('dataset', packet['materials'].get('team_capabilities', '{}')))
    if directory.get('role_design') is not True:
        return None
    return ResearchDesign.model_validate(method['reply']['research_design']).model_dump()


def _current(root, project, version, summary):
    from app.api.research_team_round import context

    question, materials, current, path = context(root, project)
    if current != version or not path.is_file():
        raise ValueError('missing or changed role design review')
    with specialist_rounds.read_snapshot(path) as db:
        saved = team_dispatch_summary.status(db, version)
        if saved['state'] != 'summarized' or saved['receipt'] != summary:
            raise ValueError('current committed summary required')
        from . import chain_budget
        from app.api.research_role_transport import verify_summary_completion
        chain = chain_budget.project_status(root, project)['chain']
        verify_summary_completion(root, project, version, chain['chain_id'] if chain else None, summary)
        packet = saved['evidence']
        if (not team_dispatch_summary.evidence_is_current(db, version, packet) or packet['question'] != question
                or packet['materials'] != dict(materials, _question=question)):
            raise ValueError('role design materials changed')
        design = adopted(packet, saved['summary'])
        if design is None:
            raise ValueError('no adopted role design')
        return question, packet, saved['summary'], design


def _candidate(root, project, version, summary, current):
    """Inspect independent prerequisites before deciding whether a plan can publish."""
    from app.api.research_metadata_jobs import has_method_validation_policy

    question, packet, reviews, design = current
    execution = design['execution']
    checks = {key: dict(status='not_checked', reasons=[]) for key in
              ('method_validation', 'data_review', 'method_review', 'data_registration', 'method_admission', 'execution')}
    if execution is None:
        checks['execution'] = dict(status='blocked', reasons=['execution_operator_not_selected'])
    session = dialogue.read_dialogue(root, project)
    dataset_id = session['dataset_id']
    selection = None
    selection_error = None
    table_method = execution is not None and execution['method_id']=='registered_table_program_v1'
    if dataset_id is None or table_method:
        from .role_source_selection import resolve, SourceSelectionError
        try:
            selection = resolve(root,project,version,packet,reviews,design)
            if dataset_id is not None and selection['dataset_id']!=dataset_id:
                raise SourceSelectionError('source_selection_differs_from_user_constraint')
            dataset_id = selection['dataset_id']
        except (SourceSelectionError, ValueError) as error:
            selection_error = str(error)
    checks['source_selection'] = dict(status='blocked' if selection_error else 'ready',
        reasons=[selection_error] if selection_error else [])
    pair = team_dispatch_summary.selected_pair(packet, reviews)
    if pair is None:
        for key in ('method_validation', 'data_review', 'method_review'):
            checks[key]['reasons'] = ['role_work_not_selected']
    else:
        data, method_item = pair
        choices = team_dispatch_summary.effective_choices(packet, reviews)
        for key, item in (('data_review', data), ('method_review', method_item)):
            choice = choices.get(item['task_id'], {})
            ready = (choice.get('outcome') == 'adopt' and choice.get('plan_readiness') == 'ready'
                     and not ((choice.get('delivery') or {}).get('scope') == 'required'
                              and choice['delivery']['status'] == 'blocked'))
            if key == 'data_review':
                ready = ready and (selection is not None or dataset_id is not None and 'dataset' in design['evidence_refs'] and 'dataset' in item['reply']['refs'])
            checks[key] = dict(status='ready' if ready else 'blocked',
                reasons=[] if ready else ['data_and_method_readiness_required'],
                task_id=item['task_id'], work_id=item['work_id'])
        if has_method_validation_policy(method_item['material_scope']['materials']):
            validated = (json.loads(method_item['assignment']).get('method_delivery') == 'validated_method'
                         and method_item['reply'].get('disposition') == 'design'
                         and method_item['reply'].get('validation') is not None)
            checks['method_validation'] = dict(status='ready' if validated else 'blocked',
                reasons=[] if validated else ['method_validation_required'],
                task_id=method_item['task_id'], work_id=method_item['work_id'])
            if validated:
                # _current has already proved the exact summary, including trial provenance.
                checks['method_validation']['evidence'] = method_item['reply'].get('validation')
        else:
            checks['method_validation']['reasons'] = ['method_validation_not_recorded']

    if table_method:
        from .registered_table_method import freeze
        checks['data_registration'] = dict(status='ready' if selection else 'blocked',
            reasons=[] if selection else ['registered_source_selection_required'],dataset_id=dataset_id)
        if selection:
            checks['data_registration'].update(source_hash=seal(selection['source'].model_dump()),
                facts_hash=seal(selection['facts'].model_dump()))
        doc=context_packet=None
        if selection and pair is not None and checks['method_validation']['status']=='ready':
            try:
                spec,proof=freeze(root,project,version,pair[1],design,selection)
            except ValueError as error:
                checks['execution']=dict(status='blocked',reasons=[str(error)])
                checks['method_admission']=dict(status='blocked',reasons=['registered_program_not_frozen'])
            else:
                checks['execution']=dict(status='ready',reasons=[],method_id=execution['method_id'])
                checks['method_admission']=dict(status='ready',reasons=[],method_id=execution['method_id'],
                    registered_spec_hash=seal(spec))
                facts=selection['facts'].model_dump()
                binding=dict(origin=ORIGIN,project_id=project,epoch=session['epoch'],review_version=version,
                    summary_receipt=summary,task_selection=reviews['plan_selection'],design=design,design_hash=seal(design),
                    dataset_id=dataset_id,source_selection=selection['source_selection'],
                    source_hash=seal(selection['source'].model_dump()),facts_hash=seal(facts),
                    registered_method=proof,registered_spec=spec,registered_spec_hash=seal(spec))
                doc=dict(origin=ORIGIN,binding=binding,understanding=dict(schema_version='registered_table_plan_v1',
                    original_text=question,method_candidate=execution['method_id'],design=design))
                context_packet=dict(context=dict(turns=[dict(turn_id='t0',text=question)],required_turns={},epoch=session['epoch']),
                    capability_ref=seal(facts))
        else:
            checks['execution']=dict(status='blocked',reasons=['registered_program_prerequisites_required'])
        blockers=list(dict.fromkeys(reason for check in checks.values() if check['status']=='blocked' for reason in check['reasons']))
        if checks['method_validation']['status']!='ready' and 'method_validation_required' not in blockers:
            blockers.append('method_validation_required')
        if blockers:doc=context_packet=None
        return doc,context_packet,blockers,checks

    registration = None
    try:
        if dataset_id is None:
            raise FileNotFoundError('role source choice required')
        registration = read_registration(root, dataset_id)
    except FileNotFoundError:
        checks['data_registration'] = dict(status='blocked', reasons=['registered_data_unavailable'])
    except ValueError as error:
        # An unsupported registration key says nothing about the presence of data.
        checks['data_registration'] = dict(status='blocked',
            reasons=['daily_method_requires_daily_registration' if str(error) == 'invalid dataset ID' else 'registered_data_integrity_failed'])
    else:
        assessment = registration_admission(registration.get('program'), registration.get('spec'))
        reasons = list(assessment['blockers'])
        checks['data_registration'] = dict(status='blocked' if reasons else 'ready', reasons=reasons,
            dataset_id=dataset_id, scope=assessment['scope'])
        if registration.get('source') is not None:
            checks['data_registration']['source_hash'] = seal(registration['source'])
            checks['data_registration']['facts_hash'] = seal(registration['facts'])
            checks['data_registration']['registration_preview'] = registration['preview_hash']

    admission = None
    if execution is None:
        checks['method_admission']['reasons'] = ['method_for_admission_not_selected']
    elif checks['data_registration']['status'] != 'ready':
        checks['method_admission']['reasons'] = ['data_registration_required']
        checks['execution']['reasons'] = ['data_registration_required']
    else:
        try:
            admission = read_method_admission(root, dataset_id, execution['method_id'])
        except (FileNotFoundError, ValueError):
            checks['method_admission'] = dict(status='blocked', reasons=['registered_method_admission_unavailable'])
        else:
            if (seal(registration['facts']) != admission['capability_ref']
                    or seal(registration['source']) != admission['source_ref']):
                raise ValueError('role design registration binding changed')
            checks['method_admission'] = dict(status='ready' if admission['ready'] else 'blocked',
                reasons=[] if admission['ready'] else admission['blockers'] or ['registered_method_not_admitted'],
                method_id=execution['method_id'], admission_hash=admission['admission_hash'],
                registration_ref=admission['registration_ref'])

    doc = context_packet = None
    if execution is not None and admission is not None and admission['ready']:
        facts = registration['facts']
        symbols = facts['symbols'] if execution['symbols'] == 'registered_source' else execution['symbols']
        text = canonical(design)
        proof = [dict(turn_id='adopted_method_design', quote=text)]

        def choice(value):
            return dict(value=value, origin='suggested', evidence=proof)

        association = execution['method_id'] == ASSOCIATION
        proposal = dict(schema_version='understanding_v2', original_text=question,
            narrative=dict(question=design['output'], purpose='association' if association else 'description',
                requested_mode='retrospective', evidence=dict(purpose=proof, requested_mode=proof)),
            population=choice(symbols), method_candidate=execution['method_id'])
        proposal.update({key: choice(execution[key]) for key in (
            ('signal', 'outcome', 'decision_time') if association else ('metric',))})
        context = dict(turns=[dict(turn_id='t0', text=question), dict(turn_id='adopted_method_design', text=text)],
                       required_turns={}, epoch=session['epoch'])
        compiled = compile_proposal(proposal, context, facts, adopted_design=True)
        ready = compiled['status'] == 'ready_for_confirmation'
        checks['execution'] = dict(status='ready' if ready else 'blocked',
            reasons=[] if ready else [item['code'] for item in compiled['blockers']],
            method_id=execution['method_id'])
        if ready and pair is not None:
            binding = dict(origin=ORIGIN, project_id=project, epoch=session['epoch'], review_version=version,
                summary_receipt=summary, task_selection=reviews['plan_selection'], design=design,
                dataset_id=dataset_id, source_selection=selection['source_selection'] if selection else None,
                facts_hash=seal(facts),
                design_hash=seal(design), source_hash=admission['source_ref'], registration_ref=admission['registration_ref'],
                admission_hash=admission['admission_hash'])
            doc = dict(origin=ORIGIN, binding=binding, understanding=proposal)
            context_packet = dict(context=context, capability_ref=seal(facts))
    elif execution is not None and not checks['execution']['reasons']:
        checks['execution']['reasons'] = ['method_admission_required']

    blockers = list(dict.fromkeys(reason for check in checks.values() if check['status'] == 'blocked'
                                  for reason in check['reasons']))
    if checks['method_validation']['status'] != 'ready' and 'method_validation_required' not in blockers:
        blockers.append('method_validation_required')
    if pair is None and execution is not None:
        blockers.append('data_and_method_readiness_required')
    if doc is None and not blockers:
        blockers.append('plan_prerequisites_not_checked')
    if blockers:
        doc = context_packet = None
    return doc, context_packet, blockers, checks


def _document(root, project, version, summary):
    doc, packet, blockers, _ = _candidate(root,project,version,summary,_current(root,project,version,summary))
    if blockers:
        raise ValueError('adopted design is no longer executable')
    return doc,packet


def validate(root, project, doc):
    binding = doc['binding']
    current, packet = _document(root,project,binding['review_version'],binding['summary_receipt'])
    if current != doc:
        raise ValueError('adopted design provenance changed')
    return packet,binding


def prepare(flow, project, version, summary):
    root = flow.ws.root
    current = _current(root,project,version,summary)
    _, _, blockers, readiness = _candidate(root,project,version,summary,current)
    if blockers:
        return dict(kind='role_design_preview',preview=dict(project=project,review_version=version,
                    design=current[3],blockers=blockers,readiness=readiness,execution_authorized=False))
    return publish_plan(flow,project,version,summary,_document)

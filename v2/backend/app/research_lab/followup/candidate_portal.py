"""Read projections and small human forms; no model or execution dispatch."""
import getpass
import json

from ..dialogue import connection, read_dialogue
from ..planning import seal
from ..admission import DESCRIPTION
from .candidate_registration import submit_parameters


def sources(root):
    with connection(root) as conn:
        rows=conn.execute('SELECT document FROM flow_sources').fetchall()
    items=[]
    for row in rows:
        source=json.loads(row['document'])
        if source['research_allowed']:
            items.append(dict(dataset_id=source['dataset_id'],source_hash=seal(source),
                symbols=source['symbols'],start=source['calendar'][0],end=source['calendar'][-1]))
    return dict(items=items)


def read_candidate(root,project):
    session=read_dialogue(root,project)
    with connection(root) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='next_plan_candidates'").fetchone():
            return dict(candidate=None)
        row=conn.execute('SELECT owner,document FROM next_plan_candidates WHERE project_id=?',(project,)).fetchone()
    if row is None:return dict(candidate=None)
    if row['owner']!=getpass.getuser():raise PermissionError('candidate ownership required')
    record=json.loads(row['document'])
    with connection(root) as conn:
        history=[]
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name='candidate_source_changes'").fetchone():
            history=[json.loads(r['document']) for r in conn.execute(
                'SELECT document FROM candidate_source_changes WHERE project_id=? ORDER BY epoch DESC',(project,))]
    from .candidate_scope import status
    return dict(candidate=record['candidate'],dataset_id=record['dataset_id'],scope_status=status(root,project),
                source_hash=record['source_hash'],epoch=session['epoch'],source_changes=history)


def source_change_preview(root,project,dataset_id,expected_epoch):
    current=read_candidate(root,project)
    session=read_dialogue(root,project)
    if current['candidate'] is None or session['epoch']!=expected_epoch:
        raise ValueError('candidate missing or stale epoch')
    with connection(root) as conn:
        def source(key):
            row=conn.execute('SELECT document FROM flow_sources WHERE dataset_id=?',(key,)).fetchone()
            if row is None:raise ValueError('registered source required')
            value=json.loads(row['document'])
            return dict(dataset_id=key,source_hash=seal(value),symbols=value['symbols'],
                start=value['calendar'][0],end=value['calendar'][-1],volume_unit=value['volume_unit'],
                adjustment=value['adjustment'],available_time=value['available_time'],
                research_allowed=value['research_allowed'])
        old=source(current['dataset_id']);new=source(dataset_id)
    if not new['research_allowed']:raise ValueError('research permission required')
    if dataset_id==current['dataset_id'] and new['source_hash']==current['source_hash']:
        raise ValueError('source unchanged')
    preview=dict(project_id=project,epoch=expected_epoch,candidate_hash=current['candidate']['candidate_hash'],
        old=old,new=new,previous_binding_hash=current['source_hash'],
        old_source_drifted=old['source_hash']!=current['source_hash'],
        session_hash=seal({k:session[k] for k in ('original_text','dataset_id','epoch','answers','proposal_id','plan','status')}),
        invalidates=['parameters','proposal','plan','current_approval','scope_confirmation'],
        requires=['new_parameters','new_plan_preview','new_human_confirmation','explicit_start'],
        approved=False,execution_started=False)
    return dict(preview,preview_hash=seal(preview))


def submit_form(flow,project,form):
    record=read_candidate(flow.ws.root,project)
    candidate=record['candidate']
    if candidate is None:raise ValueError('candidate required')
    source=flow._source(record['dataset_id'])
    if not form['symbols'] or len(set(form['symbols']))!=len(form['symbols']) or not set(form['symbols'])<=set(source.symbols):
        raise ValueError('select registered symbols')
    description=candidate['method_candidate']==DESCRIPTION
    if description and (form['threshold'] is not None or form['horizon_sessions'] is not None):
        raise ValueError('description cannot specify returns or event threshold')
    if not description and (form['threshold'] is None or form['horizon_sessions'] is None):
        raise ValueError('association requires threshold and return horizon')
    parameters=dict(purpose='description' if description else 'association',
                    symbols=form['symbols'],lookback_sessions=form['lookback_sessions'],
                    baseline_stat='mean',exclude_current=True,mode='retrospective')
    if not description:
        parameters.update(threshold=form['threshold'],horizon_sessions=form['horizon_sessions'],
            price_basis='adjusted_close',anchor='signal_close',decision_time='after_close')
    text='用户明确确认以下研究参数（未批准计划或启动）：'+json.dumps(parameters,ensure_ascii=False)
    evidence=[dict(turn_id='t'+str(len(flow.read(project)['answers'])+1),quote=text)]
    slot=lambda value:dict(origin='user_explicit',value=value,evidence=evidence)
    proposal=dict(schema_version='understanding_v2',original_text=candidate['question'],
        narrative=dict(question=candidate['question'],purpose='description' if description else 'association',
            requested_mode='retrospective',evidence=dict(purpose=evidence,requested_mode=evidence)),
        population=slot(form['symbols']),method_candidate=candidate['method_candidate'],issues=[])
    metric=dict(lookback_sessions=form['lookback_sessions'],baseline_stat='mean',exclude_current=True)
    if description:proposal['metric']=slot(dict(kind='volume_metric',**metric))
    else:
        proposal.update(signal=slot(dict(kind='volume_ratio',**metric,comparison='greater_or_equal',threshold=form['threshold'])),
            outcome=slot(dict(kind='price_return',price_basis='adjusted_close',anchor='signal_close',
                              horizon_sessions=form['horizon_sessions'],benchmark=None)),decision_time=slot('after_close'))
    return submit_parameters(flow,project,expected_epoch=form['expected_epoch'],
        expected_source_hash=form['source_hash'],expected_scope_hash=form['scope_record_hash'],user_text=text,understanding=proposal)

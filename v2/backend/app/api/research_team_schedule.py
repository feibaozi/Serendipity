"""Read-only explanations of existing lifecycle facts, never a scheduler."""


def task_explanation(task, tasks):
    state = task['state']
    role = task['role']
    wait = []
    responsible = role
    labels = {'ready': '业务就绪', 'waiting': '等待依赖', 'blocked': '依赖受阻',
              'dispatched': '已派发', 'returned': '已交件', 'failed': '交件待修订',
              'waiting_input': '等待接回条件', 'awaiting_coordination': '等待负责人', 'stopped': '明确停止'}
    description = labels.get(state, '保留原状态')
    resume = '按正常入口当场核对来源、版本及权限。'
    if state in ('waiting', 'blocked'):
        for parent_id in task.get('depends_on', []):
            parent = tasks[parent_id]
            reviewed = parent_id in task.get('review_dependencies', [])
            wait.append(dict(kind='reviewed_delivery' if reviewed else 'delivery', task_id=parent_id,
                             work_id=parent.get('work_id'), state=parent['state']))
        description += '：' + '；'.join((tasks[item['task_id']].get('goal') or '依赖任务') + ('（指定版本负责人实审）' if item['kind']=='reviewed_delivery' else '（适用交件）') for item in wait)
        resume = '等待所列依赖满足原任务图条件；退修和旧版本不能替代适用交件。'
    elif state == 'dispatched':
        description = '已派发，等待原回件；刷新不会重发。'
        resume = '接收原票回件；运输未知先核原票。'
    elif state == 'waiting_input':
        waiting = (task.get('progress') or {}).get('wait_for')
        wait = [waiting] if waiting else []
        if task.get('waiting_peer'):
            wait.append(dict(kind='peer_reply', request_id=task['waiting_peer']))
        description = '等待已登记的同事回复或接回条件。'
        resume = '条件满足后由正常服务重新核证并接回原任务。'
    elif state == 'awaiting_coordination':
        responsible = 'lead'
        description = '当前步骤等待负责人协调，独立任务可继续。'
        resume = '负责人处理原协调请求。'
    elif state == 'failed':
        resume = '原作者接回拒因修订；平台故障另见调度诊断。'
    elif state == 'returned':
        if task.get('kind') == 'assistance':
            responsible = 'requester'
            description = '协助回信已交付，可由原请求者直接使用。'
            resume = '原请求者按本任务判断使用回信；主任务交件仍由负责人实审。'
        else:
            responsible = 'lead'
            if task.get('work_reviews', {}).get(task.get('work_id')):
                description = '当前交件版本已有负责人阶段实审记录。'
            resume = '交件及后续以已保存负责人决定为准，不自动续作。'
    elif state == 'stopped':
        responsible = 'lead'
        description = '负责人已明确停止本任务的相关步骤。'
        resume = '保持停止；仅有明确的新处置来源时接续。'
    return dict(description=description, state_label=labels.get(state, state), responsible=responsible,
                resume_when=resume, wait_for=wait)


def _owner(record):
    state = record['state']
    labels = dict(ready='负责人业务就绪', claimed='负责人原票待回', applying='负责人决定待应用',
                  waiting='负责人等待条件', rejected='负责人待修订', no_progress='负责人待处置无进展',
                  paused='负责人已暂停', completed='负责人阶段已完成', superseded='已由后续决定取代')
    waiting = (record.get('progress') or {}).get('wait_for')
    if state == 'waiting' and record.get('steps'):
        receipt = record['steps'][-1].get('receipt')
        if receipt and receipt['output_kind'] in ('ask_role','assign_work') and receipt['value']['continuation'] is None:
            waiting = dict(kind='peer_reply' if receipt['output_kind']=='ask_role' else 'assigned_work',
                           application_binding=(receipt.get('application') or {}).get('binding'),
                           role=receipt['value'].get('role'))
    return dict(owner_work_id=record['owner_work_id'], stage=record['stage_origin']['stage'],
                stage_origin=record['stage_origin'], state=state, description=labels.get(state,state),
                state_label=labels.get(state,state), responsible='lead', wait_for=waiting,
                step_binding=(record.get('claim') or {}).get('binding'),
                resume_when=('保持原终态；不因查询重开。' if state in ('completed','superseded','paused') else
                             '沿原负责人工作和原票核证，按已登记条件接续。'))


def _held_deliveries(owners):
    """Only a review-capable episode can hold its exact frozen submission."""
    result = set()
    for record in owners:
        if record['state'] not in ('waiting', 'paused') or record['stage_origin']['stage'] not in ('summary', 'task_review'):
            continue
        packet = record.get('claim')
        if packet is None:
            continue
        evidence = packet['current_business_request']['evidence']
        result.update((item['task_id'], item['work_id']) for item in evidence['items']
                      if item['state'] == 'returned' and item.get('work_id'))
    return result


def _research_round(saved):
    """Project the latest persisted round, without re-deriving readiness."""
    if not saved:
        return None
    current = list(saved.values())[-1]
    review = current['review']
    interruption = current['interruption']
    return dict(round_id=current['round_id'], number=len(saved),
        task_ids=current['task_ids'],
        replies=[dict(task_id=task, work_id=reply['work_id']) for task, reply in current['replies'].items()],
        unreceived_task_ids=current['unreceived_task_ids'], ready_binding=current['ready_binding'],
        published_task_ids=current['published_task_ids'],
        stopped_task_ids=sorted(current['stopped_slots']),resolution_ready=current['resolution_ready'],
        resolution_review=current['resolution_review'],slot_dispositions=current['slot_dispositions'],
        review=None if review is None else {key: review[key] for key in
            ('phase', 'owner_work_id', 'step_binding', 'result_binding', 'binding')},
        interruption=None if interruption is None else dict(reason=interruption['reason']),
        late_replies=[dict(task_id=task, work_id=reply['work_id']) for task, reply in current['late_replies'].items()],
        late_owner_reply_count=len(current['late_owner_replies']))


def scheduling_status(root, project):
    # Lazy imports keep the pure explanation reusable by the existing round view.
    from . import research_team_round as round_api, research_team_worker as worker
    from app.research_lab import team_dispatch, team_dispatch_summary, team_owner_work, project_closure
    from app.research_lab import team_transport_state, chain_budget, team_research_rounds, specialist_rounds

    _, _, version, path = round_api.context(root, project)
    closure = project_closure.status(root, project)
    state, owners, summary, research_round = None, [], None, None
    if path.is_file():
        with specialist_rounds.read_snapshot(path) as db, team_dispatch_summary.proof_scope(db):
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone():
                if team_dispatch._history(db, version):
                    state = team_dispatch.status(db, version)
                    summary = team_dispatch_summary.status(db, version)
                owners = team_owner_work.records(db, version)
                research_round = _research_round(team_research_rounds.rounds(db, version, project))
    jobs = [job.model_dump() for job in worker.jobs(root, project)]
    diagnostics = worker.wake_diagnostics(root, project)
    transport = team_transport_state.project_status(root, project)
    chain = chain_budget.project_status(root,project)['chain']
    authorization_state = chain['effective_state'] if chain else 'missing'
    authorization = dict(state=authorization_state, team_authorization_present=bool(chain and chain.get('team_authorization')),
        description={'active':'研究链当前有效；新发送仍须现场核实际授权、材料与账户。',
                     'expired':'研究链当前已到期；已付回件保留，新发送须按原权限边界核证。',
                     'stopped':'研究链当前已停止；不因页面刷新恢复。',
                     'missing':'未登记研究链；读取页面不授予模型或计算权限。'}.get(authorization_state,'保留研究链原状态；发送前再核当前权限。'))
    stopped = bool(summary and summary['state']=='summarized' and summary['summary']['next_step']=='stop_round')
    project_state = 'closed' if closure['closed'] else 'round_stopped' if stopped else 'open'
    tasks = []
    for task_id, task in (state['tasks'] if state else {}).items():
        item = {key: task.get(key) for key in ('role','kind','state','goal','completion_criteria','binding','work_id','depends_on','review_dependencies','request_id','parent_task_id')}
        tasks.append(dict(task_id=task_id, **item, **task_explanation(task,state['tasks'])))
    owner_views = [_owner(record) for record in owners]
    attention = []
    # A missing consumer is an observation, not a new queue or a decision to resume.
    active_job = any(job['review_version']==version and job['state'] in ('queued','running','waiting','blocked','needs_reconciliation') for job in jobs)
    if project_state == 'open' and not active_job:
        for item in tasks + owner_views:
            if item['state'] in ('ready','claimed','applying','dispatched','rejected','no_progress','awaiting_coordination'):
                attention.append(dict(code='work_without_current_queue', responsible=item['responsible'],
                                      task_id=item.get('task_id'), owner_work_id=item.get('owner_work_id'),
                                      binding=item.get('binding') or item.get('step_binding'),
                                      description='存在未处置工作事实，未见当前版本活动队列；需平台核对原承接。',
                                      resume_when='平台核对原队列及负责人承接，不因查询自动派工。'))
        decided = summary and summary['state']=='summarized'
        held = _held_deliveries(owners)
        if not decided:
            for item in tasks:
                if (item['state']=='returned' and item['kind']=='primary'
                        and (item['task_id'], item['work_id']) not in held):
                    attention.append(dict(code='delivery_without_review_consumer',responsible='lead',
                                          task_id=item['task_id'],work_id=item['work_id'],binding=item['binding'],
                                          description='实际交件已保存，未见当前队列或已保存的后续决定、等待处置。',
                                          resume_when='平台核对原交件的负责人审阅承接；不自动创建或推进工作。'))
    return dict(project_id=project,review_version=version,
                project=dict(state=project_state,closure_state='closed' if closure['closed'] else 'open',
                             review_state=state['state'] if state else 'not_started',
                             description={'open':'课题开放；本轮尚未启动。' if state is None else '课题开放。',
                                          'round_stopped':'负责人已明确停止本轮，课题尚未结项。',
                                          'closed':'用户已确认结项。'}[project_state]),
                research_round=research_round,
                tasks=tasks,owner_works=owner_views,jobs=jobs,authorization=authorization,diagnostics=diagnostics,transport=transport,attention=attention,
                permission_checkpoints=[dict(action='dispatch',description='业务就绪不表示已获发送许可；发送时核材料、目的地、账户与原票。'),
                                        dict(action='synthetic_execution',description='执行时核工具、输入和具体合成许可。'),
                                        dict(action='formal_execution',description='正式计算须具体计划真实批准并明确启动。'),
                                        dict(action='closure',description='结项须用户确认。')])

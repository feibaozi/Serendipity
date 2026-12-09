"""Read-only display contract, not a scheduler or a model routing configuration."""


def topology(resources=None,sources=None, *, recorded=False):
    # Logical channels are not physical workers. Runtime owners supply capacities.
    stages=[
        ('collection_source','采集入库','collection_wait','intake_wait'),
        ('source','首次解析','intake_wait','dispatch_wait'),
        ('recall','本地召回','dispatch_wait','screening_wait'),
        ('screening','筛选传播','screening_wait','navigation_wait'),
        ('navigation','导航整理','navigation_wait','consumption_wait'),
        ('consumption','关联消费','consumption_wait','join_wait'),
        ('shared_eligibility','共享资格','dispatch_wait','shared_wait'),
        ('shared','共享解释','shared_wait','join_wait'),
        ('branch_join','分支汇合','join_wait','archive_wait'),
        ('archive','归档','archive_wait','closeout_wait'),
        ('batch_closeout','批末收尾','closeout_wait','batch_return'),
    ]
    return {
        'contract':'news_live_topology_v1','scope':'last_observed_batch' if recorded else 'unrecorded',
        'nodes':[{'id':key,'kind':'waiting'} for key in dict.fromkeys(
            key for _,_,start,end in stages for key in (start,end))],
        'edges':[dict(stage=key,label=label,source=start,target=end,kind='business',
            capacity=None,capacity_status='not_a_dedicated_pool') for key,label,start,end in stages],
        'recall_channels':[dict(id=channel,kind='logical_channel',independent_timing=False)
            for channel in ('name','business','vector_raw','vector_event')],
        'screening_operations':['entry','horizontal','vertical','company'],
        'collection':{'sources':sources,'execution':'sequential','status':'recorded' if sources is not None else 'unknown'},
        'resources':resources or {},'capacity_status':'recorded_resources_only' if recorded else 'unknown',
        'stage_bindings_status':'observed_registration_context_only_not_full_route_catalog',
        'resource_semantics':'shared_by_pool_id; stage projections must not add capacity',
        'history_semantics':'latest bounded observations, not a complete transition log',
    }

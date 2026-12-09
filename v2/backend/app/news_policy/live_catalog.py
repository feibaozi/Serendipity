"""Configured display inventory. No clients, leases, probes or model requests."""
import yaml

from app.db.connection import get_project_root
from app.news_policy import model_transport as transport
from app.news_policy.live_topology import topology


def configured_topology(config, model, screening, sources):
    resources, aliases = {}, {}
    generation = ['source', 'shared_eligibility', 'shared', 'navigation']

    def add(provider, keys, stages, resource_id=None):
        resource_id = resource_id or provider
        limits = transport.account_limits(provider, len(keys))
        resources[resource_id] = dict(kind='account_pool', provider=provider,
            capacity=sum(x.concurrency for x in limits) if limits else None,
            capacity_status='known' if limits else 'unknown', availability='not_checked',
            registration_status='configured', configured_enabled=bool(keys), stages=stages,
            accounts=[dict(account_alias=x.account_id, capacity=x.concurrency) for x in limits])
        runtime = transport.observed_pool_id(provider, keys)
        if runtime:
            aliases[runtime] = resource_id

    valid = (model.get('active') and model.get('api_endpoint', '').rstrip('/') == 'https://api.deepseek.com/v1'
             and config.get(model.get('api_key_env', '')))
    keys = transport.numbered_keys(config, model['api_key_env']) if valid else []
    screening_keys = transport.numbered_keys(config, 'DEEPSEEK_API_KEY')
    shared = screening == 'deepseek' and keys == screening_keys
    add('deepseek', keys, generation + (['screening'] if shared else []))
    if screening == 'deepseek' and not shared:
        add('deepseek', screening_keys, ['screening'], 'deepseek_screening')
    if screening == 'jev':
        add('typesafe', transport.jev_keys(config), ['screening'])
    ark = bool(config.get('ARK_READING_API_KEY') and config.get('ARK_READING_MODEL') and
        config.get('ARK_READING_MESSAGES_URL') == 'https://ark.cn-beijing.volces.com/api/compatible/v1/messages')
    resources['volcengine_ark'] = dict(kind='account_pool', provider='volcengine_ark',
        capacity=transport.ARK_CAPACITY if ark else None, capacity_status='known' if ark else 'unknown',
        availability='not_checked', registration_status='configured', configured_enabled=ark,
        stages=generation, role='fallback',
        accounts=[dict(account_alias='ark', capacity=transport.ARK_CAPACITY)] if ark else [])
    aliases[transport.ARK_OBSERVER.id] = 'volcengine_ark'
    result = topology(resources, sources)
    result.update(scope='current_configuration', capacity_status='configured_resources_only',
        stage_bindings_status='configured_routes', runtime_pool_aliases=aliases)
    result['collection']['status'] = 'configured'
    return result


def read_configured_topology(conn):
    from app.data_history.news_incremental import configured_news_sources
    from app.news_policy.screening_route import screening_default
    model = yaml.safe_load((get_project_root() / 'config/llm_routing.yaml').read_text(encoding='utf-8'))[
        'available_models']['deepseek-flash']
    return configured_topology(transport.settings(), model, screening_default(conn), configured_news_sources())

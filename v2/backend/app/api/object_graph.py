"""Backend admission of explicit identities/bindings, not automatic LLM building."""

from fastapi import APIRouter, HTTPException, Query
from fastapi import BackgroundTasks
from app.object_graph.manual import Decision, review as identity_review, decide as decide_identity
from datetime import datetime
from typing import Literal
from app.db.connection import get_conn
from app.news_policy.navigation_views import bound_node_view

from app.object_graph.models import BindingDraft, ObjectDraft
from app.object_graph.repository import create_object, get_object
from app.object_graph.service import bind_node, get_node_binding, is_structural_group, unbind_node, node_context
from app.object_graph.resolution import DomainResolutionRequest, ResolutionRequest, get_resolution, initialize_domain_objects, resolve_node
from app.object_graph.service import get_domain_binding_status
from app.object_graph.profiles import ProfileUpdate, get_profile, update_profile
from app.object_graph.models import Key, StrictModel
from app.object_graph.views import judgment_package, read_views, index_profile
from app.object_graph.network import NetworkPublication, publish_network, read_network
from app.object_graph.catalog_service import get_object_panorama, list_object_catalog
from app.object_graph.edge_enrichment import build_diffusion_matrix, classify_network_edges
from pydantic import Field


router = APIRouter(prefix='/object-graph', tags=['object-graph'])


@router.get('/identity-review')
def read_identity_review(domain_id: str = Query(min_length=1,max_length=160)):
    try:
        return identity_review(domain_id)
    except (ValueError,FileNotFoundError) as exc:
        raise HTTPException(status_code=409,detail=str(exc)) from exc


@router.post('/identity-decisions')
def save_identity_decision(payload: Decision, background_tasks: BackgroundTasks):
    if not payload.confirm:
        raise HTTPException(
            status_code=403,
            detail='付费 LLM 确认闸门未开启：请显式确认（confirm=true）以保存身份决策并触发后续图谱构建。',
        )
    try:
        result = decide_identity(payload)
    except (ValueError,FileNotFoundError) as exc:
        raise HTTPException(status_code=409,detail=str(exc)) from exc
    if result['created']:
        from app.scheduler.runs import create_daily_run, execute_daily_run
        try:
            run = create_daily_run(symbols=[],full_market=False,profile='domain_creation',max_retries=0,
                theme_domain_ids=[payload.domain_id],object_identity_config_hash=result.get('config_hash') or payload.config_hash)
            background_tasks.add_task(execute_daily_run,run['run_id'])
            result['run_id']=run['run_id']
        except Exception:
            result['continuation_error']='身份已保存，但构建任务未创建，请显式重新执行领域构建。'
    return result


@router.get('/target-impacts')
def read_target_impacts(as_of: datetime, target_type: Literal['domain', 'theme', 'chain_node', 'stock'],
                        target_id: str = Query(min_length=1, max_length=160),
                        domain_id: str | None = Query(default=None, min_length=1, max_length=160)):
    from app.news_policy.projections import target_impacts
    conn = get_conn()
    try:
        return target_impacts(conn, target_type=target_type, target_id=target_id,
                              domain_id=domain_id, as_of=as_of)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        code = str(exc)
        status = (404 if code == 'research_node_not_found' else 422 if code in {
            'timezone_aware_cutoff_required', 'domain_id_required', 'domain_id_invalid',
            'exchange_qualified_stock_symbol_required', 'unsupported_text_target_type'} else 409)
        raise HTTPException(status_code=status, detail=code) from exc
    finally:
        conn.close()


@router.get('/shared-impacts')
def read_shared_impacts(as_of: datetime, market: str = 'CN_A'):
    from app.news_policy.projections import shared_impacts
    conn = get_conn()
    try:
        return shared_impacts(conn, as_of=as_of, market=market)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post('/network')
def publish_matching_network(payload: NetworkPublication):
    conn = get_conn()
    try:
        return publish_network(conn, payload)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get('/network')
def read_matching_network(network_id: str | None = Query(default=None, min_length=1, max_length=160)):
    conn = get_conn()
    try:
        return read_network(conn, network_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        conn.close()


@router.get('/node-impacts')
def read_node_impacts(as_of: datetime,
                      domain_id: str = Query(min_length=1, max_length=160),
                      node_id: str = Query(min_length=1, max_length=160)):
    if as_of.tzinfo is None:
        raise HTTPException(status_code=422, detail='timezone_aware_cutoff_required')
    try:
        node, fingerprint = node_context(domain_id, node_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404 if str(exc) == 'research_node_not_found' else 422,
                            detail=str(exc)) from exc
    conn = get_conn()
    try:
        result = bound_node_view(conn, domain_id, node_id, config_hash=fingerprint, as_of=as_of)
        if result['status']=='unbound' and is_structural_group(node['raw_node'].get('object_identity')):
            result['status']='structural_null'
        if result['status'] == 'bound':
            obj = conn.execute('SELECT name FROM standard_object_v2 WHERE object_id=?',
                               (result['object_id'],)).fetchone()
            result['object_name'] = obj['name']
        return {**result, 'node_name': node['name']}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        conn.close()


class ProfileSelection(StrictModel):
    version: int | None = Field(default=None, ge=1)
    facet_ids: list[Key] = Field(default_factory=list, max_length=2000)
    claim_ids: list[Key] = Field(default_factory=list, max_length=2000)
    max_chars: int = Field(default=24000, ge=1000, le=120000)


@router.post('/objects/{object_id}/profiles')
def append_profile(object_id: str, payload: ProfileUpdate):
    try:
        return update_profile(object_id, payload)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get('/objects/{object_id}/profiles')
def read_profile(object_id: str, version: int | None = Query(default=None, ge=1)):
    profile = get_profile(object_id, version)
    if profile is None:
        raise HTTPException(status_code=404, detail='object_profile_not_found')
    return profile


@router.get('/objects/{object_id}/profile-facets')
def profile_facets(object_id: str, version: int | None = Query(default=None, ge=1)):
    try:
        profile, facets = read_views(object_id, version)
        return {'object_id': object_id, 'version': profile['version'], 'profile_hash': profile['profile_hash'], 'facets': facets}
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post('/objects/{object_id}/judgment-package')
def build_judgment_package(object_id: str, payload: ProfileSelection):
    try:
        return judgment_package(object_id, **payload.model_dump())
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post('/objects/{object_id}/profile-index')
def build_profile_index(object_id: str, version: int | None = Query(default=None, ge=1)):
    try:
        return index_profile(object_id, version=version)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (ValueError, FileNotFoundError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ImportError as exc:
        raise HTTPException(status_code=503, detail='local_embedding_dependency_unavailable') from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail='local_embedding_execution_failed') from exc


@router.post('/initialize')
def initialize_objects(payload: DomainResolutionRequest):
    if not payload.confirm_paid_llm:
        raise HTTPException(
            status_code=403,
            detail='付费 LLM 确认闸门未开启：请显式传入 confirm_paid_llm=true 以执行领域标准对象初始化。',
        )
    try:
        return initialize_domain_objects(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get('/readiness')
def identity_readiness(domain_id: str = Query(min_length=1, max_length=160)):
    try:
        return get_domain_binding_status(domain_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post('/resolutions')
def resolve_identity(payload: ResolutionRequest):
    if not payload.confirm_paid_llm:
        raise HTTPException(
            status_code=403,
            detail='付费 LLM 确认闸门未开启：请显式传入 confirm_paid_llm=true 以执行节点对象身份消歧。',
        )
    try:
        return resolve_node(payload)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409 if str(exc) == 'active_binding_conflict' else 422, detail=str(exc)) from exc


@router.get('/resolutions/{resolution_id}')
def read_resolution(resolution_id: str):
    result = get_resolution(resolution_id)
    if result is None:
        raise HTTPException(status_code=404, detail='resolution_not_found')
    return result


@router.post('/objects')
def register_object(payload: ObjectDraft):
    return create_object(payload)


class EdgeRoleClassifyRequest(StrictModel):
    mode: Literal['heuristic', 'llm'] = 'heuristic'
    confirm_paid_llm: bool = False
    dry_run: bool = True
    only_unclassified: bool = True
    batch_size: int = Field(default=20, ge=1, le=500)


@router.post('/edges/classify-roles')
def classify_edge_roles_endpoint(payload: EdgeRoleClassifyRequest):
    try:
        return classify_network_edges(
            mode=payload.mode,
            confirm_paid_llm=payload.confirm_paid_llm,
            dry_run=payload.dry_run,
            only_unclassified=payload.only_unclassified,
            batch_size=payload.batch_size,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get('/diffusion-matrix')
def read_diffusion_matrix(
    domain_id: str | None = Query(default=None, min_length=1, max_length=160),
    min_exposure_weight: float | None = Query(default=None, ge=0.0, le=1.0),
):
    return build_diffusion_matrix(
        domain_id=domain_id,
        min_exposure_weight=min_exposure_weight,
    )


@router.get('/catalog')
def read_object_catalog(
    kind: str | None = Query(default=None, min_length=1, max_length=64),
    domain_id: str | None = Query(default=None, min_length=1, max_length=160),
    q: str | None = Query(default=None, max_length=160),
    has_recent_news: bool | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=10000),
):
    return list_object_catalog(
        kind=kind,
        domain_id=domain_id,
        q=q,
        has_recent_news=has_recent_news,
        limit=limit,
        offset=offset,
    )


@router.get('/objects/{object_id}/panorama')
def read_object_panorama(
    object_id: str,
    news_limit: int = Query(default=20, ge=1, le=100),
):
    try:
        return get_object_panorama(object_id, news_limit=news_limit)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get('/objects/{object_id}')
def read_object(object_id: str):
    obj = get_object(object_id)
    if obj is None:
        raise HTTPException(status_code=404, detail='standard_object_not_found')
    return obj


@router.get('/objects/{object_id}/research')
def read_object_research(object_id: str, as_of: datetime):
    from app.news_policy.navigation_views import object_view
    from app.object_graph.repository import object_row
    if as_of.tzinfo is None:
        raise HTTPException(status_code=422, detail='timezone_aware_cutoff_required')
    conn = get_conn()
    try:
        obj = object_row(conn.execute('SELECT * FROM standard_object_v2 WHERE object_id=?', (object_id,)).fetchone())
        if obj is None:
            raise HTTPException(status_code=404, detail='standard_object_not_found')
        return {'object': obj, 'object_view': object_view(conn, object_id, as_of=as_of)}
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    finally:
        conn.close()


@router.post('/bindings')
def create_binding(payload: BindingDraft):
    try:
        return bind_node(payload)
    except (LookupError, FileNotFoundError) as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409 if str(exc) == 'active_binding_conflict' else 422, detail=str(exc)) from exc


@router.get('/bindings')
def read_binding(domain_id: str = Query(min_length=1, max_length=160),
                 node_id: str = Query(min_length=1, max_length=160)):
    try:
        return get_node_binding(domain_id, node_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.delete('/bindings')
def end_binding(domain_id: str = Query(min_length=1, max_length=160),
                node_id: str = Query(min_length=1, max_length=160)):
    return unbind_node(domain_id, node_id)

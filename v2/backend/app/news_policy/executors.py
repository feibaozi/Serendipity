"""Official model assembly; no experimental imports, implicit databases or new scoring."""
from datetime import datetime, timezone
from contextlib import ExitStack
import threading
from uuid import uuid4
from pathlib import Path
from app.shared.llm.observation import current, bind
from app.news_policy.live_snapshot import ArticleObserver

from app.db.connection import get_project_root
from app.news_policy.daily import NewsExecutors, run_daily_news
from app.news_policy.model_transport import GenerativeTransport, JevClient
from app.news_policy.screening_route import CONTRACTS, scoped_provider, screening_default
from app.news_policy.deepseek_screening import DeepSeekScreening, DeepSeekScreeningClient
from app.news_policy.screening_executor import JevScreening
from app.object_graph.network import prepare_runtime, validate_current
from app.news_policy.workflow import NewsWorkflow

MODEL_BATCH_LOCK = threading.Lock()


def run_with_models(conn, *, runtime, source_cutoff, archive_root, model, jev, tagger, encoder=None,
                    news_ids=None, rematch_current_graph=False, screening_for=None, contract_for=None,
                    mode=None, intraday_strict=None, target_eod_date=None):
    screening_factory = DeepSeekScreening if isinstance(jev, DeepSeekScreeningClient) else JevScreening
    screening = screening_factory(runtime['index'],client=jev,encoder=encoder)
    def shared(packet):
        if not isinstance(packet.get('prompt'),str) or not packet['prompt'].strip():
            raise ValueError('shared_frozen_prompt_missing')
        return model({'prompt':packet['prompt'],
                      'packet':{key:value for key,value in packet.items() if key!='prompt'}})
    def source(task):
        return model({**task, 'execution_mode': 'source_low'})

    executors = NewsExecutors(source=source,eligibility=model,
        shared=shared,
        screening=None,navigation=model,screening_batch=screening)
    workflow = NewsWorkflow(conn, index=runtime['index'], client=jev, encoder=encoder,
                            observer=current.get()[0] if current.get() else None,
                            screening_factory=screening_factory,
                            screening_for=screening_for,
                            validate=lambda worker_conn: validate_current(worker_conn, runtime),
                            generation_unavailable=lambda: getattr(model, 'unavailable', False))
    before = conn.total_changes
    result = run_daily_news(conn,source_cutoff=source_cutoff,archive_root=archive_root,
        executors=executors,tagger=tagger,encoder=encoder,runtime=runtime,news_ids=news_ids,
        rematch_current_graph=rematch_current_graph,article_map=workflow.map,contract_for=contract_for,
        mode=mode,intraday_strict=intraday_strict,target_eod_date=target_eod_date)
    return {**result, 'writes_performed':workflow.writes_performed or conn.total_changes != before}


def _run_configured(conn, *, source_cutoff, archive_root, news_ids=None, rematch_current_graph=False,
                    mode=None, intraday_strict=None, target_eod_date=None):
    if source_cutoff.tzinfo is None or source_cutoff > datetime.now(timezone.utc):
        raise ValueError('nonfuture_timezone_aware_source_cutoff_required')
    tokenizer = None
    tokenizer_lock = threading.Lock()

    def tagger(text):
        nonlocal tokenizer
        with tokenizer_lock:
            if tokenizer is None:
                import jieba
                import jieba.posseg
                cache = get_project_root() / '_tmp/news-runtime'
                cache.mkdir(parents=True,exist_ok=True)
                base = jieba.Tokenizer()
                base.tmp_dir,base.cache_file = str(cache),'jieba.cache'
                tokenizer = jieba.posseg.POSTokenizer(base)
            return list(tokenizer.cut(text))

    try:
        runtime = prepare_runtime(conn,tagger=tagger)
        model = GenerativeTransport.configured()
        provider = screening_default(conn)
        if provider not in CONTRACTS:
            raise ValueError('unknown_news_screening_provider')
    except (LookupError,ValueError,ImportError) as error:
        return {'status':'blocked','quality_status':'blocked','error_code':str(error).split(':',1)[0],
            'error':str(error),'writes_performed':False,'cleanup_authorized':False}
    with ExitStack() as stack:
        clients, client_lock = {}, threading.Lock()
        selections, selection_lock = {}, threading.Lock()

        def selected(worker_conn, news_id):
            with selection_lock:
                route = selections.get(news_id)
            if route is None:
                route = scoped_provider(worker_conn,news_id,runtime,provider)
                with selection_lock:
                    route = selections.setdefault(news_id,route)
            return route

        def screening_for(worker_conn, news_id):
            route = selected(worker_conn,news_id)
            with client_lock:
                if route not in clients:
                    clients[route] = stack.enter_context(DeepSeekScreeningClient() if route == 'deepseek' else JevClient())
            return (DeepSeekScreening if route == 'deepseek' else JevScreening), clients[route]

        return run_with_models(conn,runtime=runtime,source_cutoff=source_cutoff,archive_root=archive_root,
                               model=model,jev=None,tagger=tagger,news_ids=news_ids,
                               rematch_current_graph=rematch_current_graph,screening_for=screening_for,
                               contract_for=lambda c,n:CONTRACTS[selected(c,n)],
                               mode=mode,intraday_strict=intraday_strict,target_eod_date=target_eod_date)


def run_configured_daily_news(conn, *, source_cutoff, archive_root, news_ids=None, rematch_current_graph=False,
                              observation_batch_id=None, mode=None, intraday_strict=None, target_eod_date=None):
    if not MODEL_BATCH_LOCK.acquire(blocking=False):
        return {'status':'blocked','quality_status':'blocked','error_code':'news_model_run_in_progress',
                'writes_performed':False,'cleanup_authorized':False}
    observer=None
    try:
        try:
            path=next(row[2] for row in conn.execute('PRAGMA database_list') if row[1]=='main')
            if path:
                observer=ArticleObserver(Path(path).parent/'news_observation.sqlite3',
                    observation_batch_id or 'direct-'+uuid4().hex,[],resume=True)
        except Exception:
            pass
        from app.shared.llm.observation import phase, emit
        with bind(observer,None), phase('processing_batch'):
            result=_run_configured(conn,source_cutoff=source_cutoff,archive_root=archive_root,news_ids=news_ids,
                                  rematch_current_graph=rematch_current_graph,
                                  mode=mode,intraday_strict=intraday_strict,target_eod_date=target_eod_date)
            emit('batch_outcome','batch_outcome','returned',outcome=result.get('status'))
            return result
    finally:
        if observer is not None:
            observer.close()
        MODEL_BATCH_LOCK.release()

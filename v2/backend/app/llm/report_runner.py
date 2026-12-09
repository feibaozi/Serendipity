"""Bounded research-report attempts with durable receipts and application admission."""
import json
import time
from dataclasses import replace

from app.llm import task_store
from app.llm.prompts import bind_task_contract


def run_report_task(router, task, validate):
    if task.task_type != 'L5_research_event_report':
        raise ValueError('research_report_task_required')
    task = bind_task_contract(task)
    candidates = task.preferred_models or router.gateway.get_task_chain(task.task_type)
    seen, last = set(), {'status':'failed','error_category':'provider_error'}
    if not candidates:
        return last
    # Report-table caching is authoritative; never read the old text-only router cache.
    for slot in router.pool.eligible_slots(task.task_type, task.domain_id, candidates):
        if slot.model_id in seen or slot.model_id not in candidates:
            continue
        seen.add(slot.model_id)
        task = replace(task, max_tokens=router.gateway.models[slot.model_id]['max_output'])
        run_id = task_store.insert_run(task,model=slot.model_id,key_slot=slot.slot_id,status='running',
            selection_reason=router.pool.get_selection_reason(slot,task.task_type,task.domain_id,candidates))
        started, acquired, content, validated = time.monotonic(), False, '', None
        receipt = {'requested_model':slot.model_id,'requested_max_tokens':task.max_tokens,'usage':None}
        category, retry_next = '', False
        try:
            acquired = slot.acquire(timeout=float(router.runtime.get('default_timeout_sec',90)))
            if not acquired:
                raise TimeoutError('slot_acquire_timeout')
            slot.wait_for_rate_window()
            receipt = router.gateway.call_model_response(slot.model_id,task.messages,
                temperature=task.temperature,task_id=task.task_type,max_tokens=task.max_tokens)
            content = receipt.pop('content', '')
            if receipt.get('finish_reason') != 'stop':
                category = 'output_truncated' if receipt.get('finish_reason') == 'length' else 'incomplete_response'
            elif not content.strip():
                category = 'empty_response'
            else:
                try:
                    validated = validate(content)
                except ValueError:
                    category = 'invalid_report'
        except Exception as error:
            receipt = getattr(error,'model_response',receipt)
            status = getattr(error,'status_code',None) or getattr(getattr(error,'response',None),'status_code',None)
            receipt.update(error_type=type(error).__name__,http_status=status)
            category = ('account_unavailable' if status==402 else
                        'authentication_failed' if status in {401,403} else
                        'rate_limited' if status==429 else 'provider_error')
            retry_next = (status in {401,402,403,408,429} or (isinstance(status,int) and 500<=status<600)
                          or isinstance(error,TimeoutError)
                          or type(error).__name__ in {'APIConnectionError','APITimeoutError'})
            slot.record_failure(category)
        finally:
            if acquired:
                slot.release()
        succeeded = not category
        task_store.update_run(run_id,status='success' if succeeded else 'failed',
            latency_ms=int((time.monotonic()-started)*1000),error_category=category,error_text=category,
            output_text=content,output_json=json.dumps({'response_receipt':receipt},ensure_ascii=False))
        last = {'status':'success' if succeeded else 'failed','content':content,
                'model':receipt.get('model') or slot.model_id,'key_slot':slot.slot_id,
                'selection_reason':'explicit_report_route','run_id':run_id,
                'error_category':category,'execution':receipt,'fallback_used':len(seen)>1,
                'validated':validated}
        if succeeded:
            slot.record_success()
        if succeeded or not retry_next:
            return last
    return last

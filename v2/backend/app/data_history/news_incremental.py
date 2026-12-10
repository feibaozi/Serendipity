from __future__ import annotations

from typing import Any, Callable

from app.data_history.datahubco_news_import import import_datahubco_news_incremental
from app.data_sources.datahubco_news_client import DatahubcoNewsError, datahubco_news_settings
from app.data_sources.tushare_relay_client import TushareRelayError, tushare_relay_settings
from app.shared.llm.observation import emit, current, bind, register_sources


def configured_news_sources():
    sources = ["akshare_news/news_cctv"]
    if datahubco_news_settings().get("api_key"):
        sources.append("datahubco/news")
    if tushare_relay_settings().get("api_key"):
        sources.extend(["tushare_relay/news", "tushare_relay/cctv_news"])
    return sources


def collect_news_incremental(*, cutoff_at: str,
                             on_news_ids: Callable[[list[str]], None] | None = None) -> dict[str, Any]:
    """Collect existing date-window adapters independently, then match once."""
    sources = configured_news_sources()
    register_sources(sources)
    results = []
    for source_id in sources:
        emit('collect:'+source_id,'collection_source','running',source_id=source_id)
        def admitted(news_ids):
            if on_news_ids is not None:
                on_news_ids(news_ids)
            context=current.get()
            if context:
                for news_id in news_ids:
                    with bind(context[0],news_id):
                        emit('intake:'+source_id,'intake','returned',source_id=source_id)
                    try:
                        context[0](news_id,'collected','collection')
                    except Exception:
                        pass
        try:
            result = import_datahubco_news_incremental(
                source_id=source_id, cutoff_at=cutoff_at, on_news_ids=admitted,
            )
        except Exception as exc:
            # Preserve other sources' progress; a failed source keeps its checkpoint.
            error_entry: dict[str, Any] = {"type": type(exc).__name__}
            if isinstance(exc, (TushareRelayError, DatahubcoNewsError)):
                error_entry["kind"] = exc.kind
                if exc.retry_after is not None:
                    error_entry["retry_after"] = exc.retry_after
            result = {
                "source_id": source_id, "status": "failed",
                "checkpoint_advanced": False,
                "errors": [error_entry],
            }
        results.append(result)
        emit('collect:'+source_id,'collection_source','returned',source_id=source_id,outcome=result['status'])
    complete = [item for item in results if item["status"] in {"succeeded", "empty"}]
    retained_rows = any(int(item.get("written_count") or 0) for item in results)
    status = "succeeded" if len(complete) == len(results) else "partial" if complete or retained_rows else "failed"
    return {
        "status": status,
        "quality_status": "passed" if status == "succeeded" else "partial",
        "cutoff_at": cutoff_at,
        "source_count": len(results),
        "sources": results,
        "received_count": sum(int(item.get("received_count") or 0) for item in results),
        "written_count": sum(int(item.get("written_count") or 0) for item in results),
        "news_ids": list(dict.fromkeys(
            news_id for item in results for news_id in item.get("news_ids", [])
        )),
        "errors": [
            {**error, "source_id": item["source_id"]}
            for item in results for error in item.get("errors", [])
        ],
        "writes_performed": any(int(item.get("written_count") or 0) for item in results),
    }

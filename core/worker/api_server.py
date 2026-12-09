"""FastAPI endpoints exposed by the local Serendipity worker."""

from __future__ import annotations

import json
import uuid

from fastapi import FastAPI, Query
from fastapi.middleware.cors import CORSMiddleware


app = FastAPI(title="Serendipity Worker API", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.get("/api/health")
def health():
    return {"status": "ok", "version": "0.1.0", "service": "worker"}


@app.get("/api/themes/hot")
def get_theme_scores(d: str = Query(alias="date"), domain: str = Query(...)):
    return {"date": d, "domain": domain, "themes": [], "note": "Dashboard data pipeline is handled by Streamlit runtime tables"}


@app.get("/api/chain/bottleneck")
def get_bottleneck(d: str = Query(alias="date"), theme: str = Query(...), domain: str = Query(...)):
    return {"date": d, "theme": theme, "domain": domain, "ranking": [], "note": "Chain analysis is served from runtime tables"}


@app.get("/api/stock/score")
def get_stock_score(d: str = Query(alias="date"), stock_code: str = Query(...), domain: str = Query(...)):
    return {"date": d, "stock_code": stock_code, "domain": domain, "score": None, "note": "Stock scoring is served from runtime tables"}


@app.get("/api/backtest/status")
def get_backtest_status(run_id: str = Query(...)):
    from db.connection import get_conn

    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM task_queue WHERE task_id=?", (run_id,)).fetchone()
    finally:
        conn.close()
    if row:
        return {"run_id": run_id, "status": row["status"], "progress_pct": row["progress_pct"]}
    return {"run_id": run_id, "status": "not_found"}


@app.post("/api/backtest/start")
def start_backtest(params: dict):
    from db.connection import get_conn

    task_id = str(uuid.uuid4())
    conn = get_conn()
    try:
        conn.execute(
            "INSERT INTO task_queue (task_id, task_type, task_profile, priority, params) VALUES (?,?,?,?,?)",
            (task_id, "backtest", "CPU_HEAVY", 3, json.dumps(params, ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()
    return {"task_id": task_id, "status": "submitted"}


@app.post("/api/llm/health-check")
def llm_health_check():
    return {"models": {}, "note": "LLM health check is handled in the Streamlit system management page"}

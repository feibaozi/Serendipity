"""Python Event-Driven Strategy SDK with Subprocess Isolation & Strict Time-Stepped DataAPI (Package Q3B).

Provides a familiar JoinQuant-style lifecycle:
- ``initialize(ctx)``
- ``before_trading_start(ctx, day)``
- ``handle_bar(ctx, bar_slice)``
- ``after_trading_end(ctx, day)``
and order primitives:
- ``ctx.order_target_percent(instrument_id, weight)``
- ``ctx.order_shares(instrument_id, shares)``
- ``ctx.order_value(instrument_id, value)``

Security & Zero-Lookahead Guarantees:
1. Reuses Q1B ``validate_python_factor_ast`` to block dangerous imports, disk writes, and dunder escapes.
2. Runs inside a dedicated child Python subprocess with wall-clock timeout and RSS memory watchdog.
3. ``TimeSteppedDataAPI`` strictly enforces ``date <= ctx.current_day``; any attempt to query
   ``> current_day`` immediately raises ``LookAheadViolationError``.
4. Outputs standardized ``TargetIntent`` objects fed directly into ``AStockExecutionModel``.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import threading
from time import perf_counter
from typing import Any, Mapping
import uuid

import polars as pl
import psutil

from app.quant_studio.backtest_event import run_event_backtest
from app.quant_studio.backtest_vectorized import BacktestRunConfig
from app.quant_studio.config import QuantStudioConfig, get_quant_config
from app.quant_studio.contracts import TargetIntent
from app.quant_studio.data_provider import QdcDuckDbPanelProvider
from app.quant_studio.python_runner import (
    ALLOWED_IMPORTS,
    FORBIDDEN_ATTR_NAMES,
    FORBIDDEN_CALL_NAMES,
    FactorExecutionError,
    FactorExecutionMemoryError,
    FactorExecutionTimeoutError,
    FactorSecurityError,
)


class LookAheadViolationError(RuntimeError):
    """Raised when a Python SDK strategy attempts to read market data beyond current_day."""


class StrategySecurityError(FactorSecurityError):
    """Raised when user Python strategy code violates AST security policy."""


class BaseEventStrategy:
    """Optional base class for structured Python event-driven strategies."""

    def initialize(self, ctx: Any) -> None:
        pass

    def before_trading_start(self, ctx: Any, day: str) -> None:
        pass

    def handle_bar(self, ctx: Any, bar_slice: dict[str, dict[str, Any]]) -> None:
        pass

    def after_trading_end(self, ctx: Any, day: str) -> None:
        pass


_WORKER_SCRIPT = r'''
import json
import math
import sys
from pathlib import Path
import polars as pl
import numpy as np


class LookAheadViolationError(RuntimeError):
    pass


class BaseEventStrategy:
    def initialize(self, ctx):
        pass
    def before_trading_start(self, ctx, day):
        pass
    def handle_bar(self, ctx, bar_slice):
        pass
    def after_trading_end(self, ctx, day):
        pass


class TimeSteppedDataAPI:
    def __init__(self, panel_df: pl.DataFrame, trade_days: list[str]):
        self._panel = panel_df.sort(["trade_day", "instrument_id"])
        self._trade_days = trade_days
        self._current_day = trade_days[0] if trade_days else ""
        self._day_slices: dict[str, dict[str, dict]] = {}
        for rec in self._panel.to_dicts():
            td = str(rec["trade_day"])
            inst = str(rec["instrument_id"])
            self._day_slices.setdefault(td, {})[inst] = rec

    def _set_day(self, day: str) -> None:
        self._current_day = day

    def _guard_date(self, requested_date: str | None) -> None:
        if requested_date is not None and str(requested_date) > self._current_day:
            raise LookAheadViolationError(
                f"LookAheadViolationError: requested date '{requested_date}' > current_day '{self._current_day}'"
            )

    def get_current_slice(self) -> dict[str, dict]:
        return dict(self._day_slices.get(self._current_day, {}))

    def get_price(self, instrument_id: str, trade_day: str | None = None, field: str = "close"):
        target_day = self._current_day if trade_day is None else str(trade_day)
        self._guard_date(target_day)
        bar = self._day_slices.get(target_day, {}).get(instrument_id)
        return None if bar is None else bar.get(field)

    def get_history(self, instruments=None, fields=None, count: int = 20, end_date: str | None = None) -> pl.DataFrame:
        eff_end = self._current_day if end_date is None else str(end_date)
        self._guard_date(eff_end)
        elig_days = [d for d in self._trade_days if d <= eff_end][-max(1, int(count)):]
        df = self._panel.filter(pl.col("trade_day").is_in(elig_days))
        if instruments is not None:
            df = df.filter(pl.col("instrument_id").is_in(list(instruments)))
        if fields is not None:
            cols = ["trade_day", "instrument_id"] + [c for c in fields if c in df.columns and c not in {"trade_day", "instrument_id"}]
            df = df.select(cols)
        return df


class StrategyContext:
    def __init__(self, data_api: TimeSteppedDataAPI, params: dict, initial_capital: float):
        self.data = data_api
        self.params = dict(params or {})
        self.initial_capital = float(initial_capital)
        self.current_day = ""
        self.user_data = {}
        self._day_intents: dict[str, dict] = {}
        self.all_intents: list[dict] = []

    def _begin_day(self, day: str) -> None:
        self.current_day = day
        self.data._set_day(day)
        self._day_intents = {}

    def _flush_day(self) -> None:
        for it in self._day_intents.values():
            self.all_intents.append(it)
        self._day_intents = {}

    def order_target_percent(self, instrument_id: str, target_weight: float, reason: str = "sdk_target_pct") -> None:
        w = max(0.0, min(1.0, float(target_weight)))
        self._day_intents[instrument_id] = {
            "trade_day": self.current_day,
            "instrument_id": str(instrument_id),
            "target_weight": w,
            "target_qty": None,
            "side": "rebalance" if w > 0 else "sell",
            "order_type": "next_open",
            "reason": str(reason),
        }

    def order_shares(self, instrument_id: str, target_shares: float, reason: str = "sdk_shares") -> None:
        q = max(0.0, float(target_shares))
        self._day_intents[instrument_id] = {
            "trade_day": self.current_day,
            "instrument_id": str(instrument_id),
            "target_weight": None,
            "target_qty": q,
            "side": "rebalance" if q > 0 else "sell",
            "order_type": "next_open",
            "reason": str(reason),
        }

    def order_value(self, instrument_id: str, target_value: float, reason: str = "sdk_value") -> None:
        px = self.data.get_price(instrument_id, field="close")
        q = max(0.0, float(target_value) / float(px)) if (px is not None and float(px) > 0) else 0.0
        self.order_shares(instrument_id, q, reason=reason)


def main():
    payload_path = Path(sys.argv[1])
    out_path = Path(sys.argv[2])
    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    code = payload["code"]
    params = payload.get("params") or {}
    initial_capital = float(payload.get("initial_capital") or 1_000_000.0)
    panel = pl.read_parquet(payload["panel_path"])
    trade_days = sorted(panel["trade_day"].unique().to_list())

    ns = {
        "__builtins__": __builtins__,
        "pl": pl,
        "np": np,
        "math": math,
        "BaseEventStrategy": BaseEventStrategy,
        "LookAheadViolationError": LookAheadViolationError,
    }
    try:
        exec(compile(code, "<user_strategy_sdk>", "exec"), ns, ns)

        # Support either a BaseEventStrategy subclass named Strategy (or any subclass) OR module-level functions
        strat_obj = None
        if "Strategy" in ns and isinstance(ns["Strategy"], type):
            strat_obj = ns["Strategy"]()
        else:
            for val in ns.values():
                if isinstance(val, type) and issubclass(val, BaseEventStrategy) and val is not BaseEventStrategy:
                    strat_obj = val()
                    break

        data_api = TimeSteppedDataAPI(panel, trade_days)
        ctx = StrategyContext(data_api, params, initial_capital)

        init_fn = getattr(strat_obj, "initialize", None) if strat_obj else ns.get("initialize")
        before_fn = getattr(strat_obj, "before_trading_start", None) if strat_obj else ns.get("before_trading_start")
        bar_fn = getattr(strat_obj, "handle_bar", None) if strat_obj else ns.get("handle_bar")
        after_fn = getattr(strat_obj, "after_trading_end", None) if strat_obj else ns.get("after_trading_end")

        if bar_fn is None:
            raise ValueError("Strategy must define handle_bar(ctx, bar_slice) or a BaseEventStrategy subclass")

        if callable(init_fn):
            init_fn(ctx)

        for td in trade_days:
            ctx._begin_day(td)
            bar_slice = data_api.get_current_slice()
            if callable(before_fn):
                before_fn(ctx, td)
            bar_fn(ctx, bar_slice)
            if callable(after_fn):
                after_fn(ctx, td)
            ctx._flush_day()

        out_path.write_text(
            json.dumps({"ok": True, "intents": ctx.all_intents, "trading_days": len(trade_days)}, ensure_ascii=False),
            encoding="utf-8",
        )
    except LookAheadViolationError as exc:
        out_path.write_text(
            json.dumps({"ok": False, "error_type": "LookAheadViolationError", "error": str(exc)}, ensure_ascii=False),
            encoding="utf-8",
        )
        sys.exit(2)
    except Exception as exc:
        out_path.write_text(
            json.dumps({"ok": False, "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False),
            encoding="utf-8",
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
'''


def validate_python_strategy_ast(code: str) -> str:
    """Validate user Python SDK strategy code with ADR-18 AST security gate and return SHA-256."""
    if not code or not code.strip():
        raise StrategySecurityError("Python strategy code is empty")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise StrategySecurityError(f"Python syntax error at line {exc.lineno}: {exc.msg}") from exc

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                mod = alias.name
                top = mod.split(".")[0]
                if mod not in ALLOWED_IMPORTS and top not in ALLOWED_IMPORTS:
                    violations.append(f"Forbidden import: '{mod}' (line {node.lineno})")
        elif isinstance(node, ast.ImportFrom):
            if node.level and node.level > 0:
                violations.append(f"Relative import not allowed (line {node.lineno})")
            mod = node.module or ""
            top = mod.split(".")[0]
            if mod not in ALLOWED_IMPORTS and top not in ALLOWED_IMPORTS:
                violations.append(f"Forbidden from-import: '{mod}' (line {node.lineno})")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALL_NAMES:
                violations.append(f"Forbidden call: '{node.func.id}()' (line {node.lineno})")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_ATTR_NAMES:
                violations.append(f"Forbidden method call: '.{node.func.attr}()' (line {node.lineno})")
        elif isinstance(node, ast.Attribute) and node.attr in FORBIDDEN_ATTR_NAMES:
            violations.append(f"Forbidden attribute access: '.{node.attr}' (line {node.lineno})")

    if violations:
        raise StrategySecurityError("; ".join(violations))
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def run_python_strategy_in_subprocess(
    *,
    code: str,
    panel: pl.DataFrame,
    params: Mapping[str, Any] | None = None,
    initial_capital: float = 1_000_000.0,
    timeout_seconds: float = 60.0,
    max_memory_mb: int = 2048,
) -> dict[str, Any]:
    """Execute a Python SDK strategy inside an isolated subprocess and return TargetIntent list."""
    code_sha = validate_python_strategy_ast(code)
    if panel.is_empty():
        raise ValueError("Empty panel passed to Python SDK runner")

    work_dir = Path(tempfile.mkdtemp(prefix=f"quant_sdk_{uuid.uuid4().hex[:8]}_"))
    t0 = perf_counter()
    try:
        panel_path = work_dir / "panel.parquet"
        worker_path = work_dir / "worker.py"
        payload_path = work_dir / "payload.json"
        out_path = work_dir / "result.json"

        panel.write_parquet(panel_path)
        worker_path.write_text(_WORKER_SCRIPT, encoding="utf-8")
        payload_path.write_text(
            json.dumps(
                {
                    "code": code,
                    "params": dict(params or {}),
                    "initial_capital": float(initial_capital),
                    "panel_path": str(panel_path),
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        env = {k: v for k, v in os.environ.items() if k in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "PYTHONPATH"}}
        proc = subprocess.Popen(
            [sys.executable, str(worker_path), str(payload_path), str(out_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            env=env,
        )

        mem_exceeded = False
        timed_out = False

        def _watchdog() -> None:
            nonlocal mem_exceeded
            try:
                p = psutil.Process(proc.pid)
                while proc.poll() is None:
                    rss_mb = p.memory_info().rss / (1024 * 1024)
                    if rss_mb > max_memory_mb:
                        mem_exceeded = True
                        proc.kill()
                        return
                    threading.Event().wait(0.1)
            except Exception:
                return

        t_watch = threading.Thread(target=_watchdog, daemon=True)
        t_watch.start()
        try:
            stdout, stderr = proc.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            proc.kill()
            stdout, stderr = proc.communicate()

        if timed_out:
            raise FactorExecutionTimeoutError(f"Python SDK strategy exceeded timeout ({timeout_seconds}s)")
        if mem_exceeded:
            raise FactorExecutionMemoryError(f"Python SDK strategy exceeded RSS memory limit ({max_memory_mb} MB)")

        if out_path.is_file():
            res = json.loads(out_path.read_text(encoding="utf-8"))
            if not res.get("ok"):
                err_type = res.get("error_type", "")
                err_msg = res.get("error", "Unknown strategy error")
                if err_type == "LookAheadViolationError":
                    raise LookAheadViolationError(err_msg)
                raise FactorExecutionError(f"{err_type}: {err_msg}")
            intents = [TargetIntent.model_validate(x) for x in res.get("intents", [])]
            return {
                "code_sha256": code_sha,
                "intents": intents,
                "trading_days": int(res.get("trading_days") or 0),
                "elapsed_seconds": round(perf_counter() - t0, 3),
            }

        raise FactorExecutionError(f"Strategy subprocess failed (rc={proc.returncode}): {stderr or stdout}")
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def run_python_sdk_backtest(
    *,
    strategy_id: str,
    code: str,
    params: Mapping[str, Any] | None = None,
    universe_id: str = "HS300",
    benchmark_code: str = "000300.XSHG",
    start_date: str | None = None,
    end_date: str | None = None,
    initial_capital: float = 1_000_000.0,
    panel: pl.DataFrame | None = None,
    benchmark_returns: Mapping[str, float] | None = None,
    corporate_actions: Mapping[str, Any] | None = None,
    persist: bool = False,
    write_db: bool = False,
    timeout_seconds: float = 60.0,
    quant_config: QuantStudioConfig | None = None,
) -> dict[str, Any]:
    """End-to-end execution of a Python SDK strategy through ``AStockExecutionModel``."""
    qcfg = quant_config or get_quant_config()
    if panel is None:
        prov = QdcDuckDbPanelProvider(qcfg)
        panel = prov.get_panel(
            start_date=start_date,
            end_date=end_date,
            universe=universe_id,
            columns=[
                "trade_day",
                "instrument_id",
                "open",
                "high",
                "low",
                "close",
                "hfq_close",
                "volume_shares",
                "amount_yuan",
                "ret_1d",
                "up_limit",
                "down_limit",
                "is_st",
                "is_suspended",
                "is_limit_up",
                "is_limit_down",
                "is_one_word_limit_up",
                "is_one_word_limit_down",
                "is_tradable",
            ],
        )
    sdk_res = run_python_strategy_in_subprocess(
        code=code,
        panel=panel,
        params=params,
        initial_capital=initial_capital,
        timeout_seconds=timeout_seconds,
    )
    bt_cfg = BacktestRunConfig(
        strategy_id=strategy_id,
        engine_type="event_astock",
        universe_id=universe_id,
        benchmark_code=benchmark_code,
        start_date=start_date,
        end_date=end_date,
        initial_capital=initial_capital,
    )
    bt_res = run_event_backtest(
        bt_cfg,
        panel=panel,
        intents=sdk_res["intents"],
        benchmark_returns=benchmark_returns,
        corporate_actions=corporate_actions,
        persist=persist,
        write_db=write_db,
        quant_config=qcfg,
    )
    bt_res["code_sha256"] = sdk_res["code_sha256"]
    bt_res["sdk_elapsed_seconds"] = sdk_res["elapsed_seconds"]
    return bt_res

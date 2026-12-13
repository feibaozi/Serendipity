"""Subprocess-isolated Python factor runner with AST security gate, read-only DataAPI & resource limits.

Strictly enforces ADR-18:
- Never executes user code via bare ``exec()`` in the FastAPI main process.
- AST static security gate rejects dangerous imports, disk writes, network calls, and dunder escapes.
- Runs in a dedicated child Python subprocess with read-only ``DataAPI``, wall-clock timeout
  (default 60s), and RSS memory watchdog (default 2048 MB).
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
import threading
from time import perf_counter
from typing import Any
import uuid

import polars as pl
import psutil

from app.quant_studio.config import QuantStudioConfig, get_quant_config


class FactorSecurityError(ValueError):
    """Raised when user Python factor code violates AST security policy."""


class FactorExecutionTimeoutError(TimeoutError):
    """Raised when isolated Python factor subprocess exceeds wall-clock timeout."""


class FactorExecutionMemoryError(MemoryError):
    """Raised when isolated Python factor subprocess exceeds RSS memory cap."""


class FactorExecutionError(RuntimeError):
    """Raised when isolated Python factor subprocess exits with an error."""


ALLOWED_IMPORTS: frozenset[str] = frozenset(
    {
        "math",
        "statistics",
        "numpy",
        "pandas",
        "polars",
        "scipy",
        "scipy.stats",
        "scipy.linalg",
        "scipy.optimize",
        "datetime",
        "collections",
        "functools",
        "itertools",
        "typing",
    }
)

FORBIDDEN_CALL_NAMES: frozenset[str] = frozenset(
    {
        "open",
        "eval",
        "exec",
        "compile",
        "__import__",
        "getattr",
        "setattr",
        "delattr",
        "globals",
        "locals",
        "vars",
        "breakpoint",
        "input",
        "exit",
        "quit",
        "system",
        "popen",
        "remove",
        "unlink",
        "rmdir",
        "rmtree",
        "makedirs",
        "mkdir",
    }
)

FORBIDDEN_ATTR_NAMES: frozenset[str] = frozenset(
    {
        "__subclasses__",
        "__bases__",
        "__mro__",
        "__globals__",
        "__builtins__",
        "__class__",
        "__dict__",
        "__code__",
        "__import__",
        "__loader__",
        "__spec__",
        "write_parquet",
        "write_csv",
        "write_json",
        "write_ipc",
        "write_text",
        "write_bytes",
        "to_csv",
        "to_parquet",
        "to_pickle",
        "to_sql",
        "to_excel",
        "to_json",
        "to_feather",
        "save",
        "savez",
        "savefig",
        "unlink",
        "rmdir",
        "remove",
        "mkdir",
        "rename",
        "replace",
        "chmod",
        "chown",
        "system",
        "popen",
    }
)


def compute_code_sha256(code: str) -> str:
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def audit_python_factor_ast(code: str) -> dict[str, Any]:
    """Statically inspect user Python factor code via AST; raises FactorSecurityError on violation."""
    if not code or not code.strip():
        raise FactorSecurityError("Python factor code is empty")
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        raise FactorSecurityError(f"Python syntax error at line {exc.lineno}: {exc.msg}") from exc

    violations: list[str] = []
    entry_funcs: set[str] = set()

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name in {"compute_factor", "compute"}:
            entry_funcs.add(node.name)

        elif isinstance(node, ast.Import):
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
                violations.append(f"Forbidden builtin/call: '{node.func.id}()' (line {node.lineno})")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in FORBIDDEN_ATTR_NAMES:
                violations.append(f"Forbidden method call: '.{node.func.attr}()' (line {node.lineno})")

        elif isinstance(node, ast.Attribute):
            if node.attr in FORBIDDEN_ATTR_NAMES:
                violations.append(f"Forbidden attribute access: '.{node.attr}' (line {node.lineno})")

        elif isinstance(node, ast.Name):
            if node.id in {"__builtins__", "__import__", "__loader__", "__spec__"}:
                violations.append(f"Forbidden identifier: '{node.id}' (line {node.lineno})")

    if violations:
        raise FactorSecurityError("AST security gate blocked user code: " + "; ".join(violations))

    if not entry_funcs:
        raise FactorSecurityError(
            "User Python factor must define 'def compute_factor(data_api, params):' "
            "(or 'def compute(data_api, params):')"
        )

    entry = "compute_factor" if "compute_factor" in entry_funcs else "compute"
    return {
        "passed": True,
        "entry_function": entry,
        "code_sha256": compute_code_sha256(code),
    }


_WORKER_BOOTSTRAP = r'''
import json
import math
import sys
from pathlib import Path

import numpy as np
import polars as pl


def _load_pandas():
    import pandas as pd
    return pd


class ReadOnlyDataAPI:
    """Read-only data view injected into isolated Python factor subprocess."""

    def __init__(self, panel_path: str, index_path: str | None) -> None:
        self._panel_path = panel_path
        self._index_path = index_path
        self._cached_panel: pl.DataFrame | None = None

    def get_panel(
        self,
        columns=None,
        start_date=None,
        end_date=None,
        as_pandas: bool = False,
    ):
        lf = pl.scan_parquet(self._panel_path)
        if start_date:
            lf = lf.filter(pl.col("trade_day") >= str(start_date)[:10])
        if end_date:
            lf = lf.filter(pl.col("trade_day") <= str(end_date)[:10])
        if columns is not None:
            avail = set(lf.collect_schema().names())
            cols = ["trade_day", "instrument_id"]
            for c in columns:
                if c not in cols and c in avail:
                    cols.append(c)
            lf = lf.select(cols)
        df = lf.collect()
        return df.to_pandas() if as_pandas else df

    def get_trade_days(self):
        return (
            pl.scan_parquet(self._panel_path)
            .select("trade_day")
            .unique()
            .sort("trade_day")
            .collect()["trade_day"]
            .to_list()
        )

    def get_index_returns(self, as_pandas: bool = False):
        if not self._index_path or not Path(self._index_path).is_file():
            df = pl.DataFrame(schema={"trade_day": pl.Utf8, "close": pl.Float64, "index_ret": pl.Float64})
        else:
            df = pl.read_parquet(self._index_path)
        return df.to_pandas() if as_pandas else df


def _normalize_output(result) -> pl.DataFrame:
    if isinstance(result, pl.DataFrame):
        df = result
    elif "pandas" in sys.modules and isinstance(result, sys.modules["pandas"].DataFrame):
        df = pl.from_pandas(result)
    else:
        raise TypeError(f"compute_factor must return a polars or pandas DataFrame, got {type(result).__name__}")

    col_map = {}
    for c in df.columns:
        cl = str(c).lower()
        if cl in {"trade_day", "trade_date", "date"} and "trade_day" not in col_map.values():
            col_map[c] = "trade_day"
        elif cl in {"instrument_id", "symbol", "ts_code", "code"} and "instrument_id" not in col_map.values():
            col_map[c] = "instrument_id"
        elif cl in {"raw_value", "factor_value", "value", "factor"} and "raw_value" not in col_map.values():
            col_map[c] = "raw_value"
    df = df.rename(col_map)
    missing = {"trade_day", "instrument_id", "raw_value"} - set(df.columns)
    if missing:
        raise ValueError(f"Factor output missing required columns: {sorted(missing)}")

    return (
        df.select(
            pl.col("trade_day").cast(pl.Utf8),
            pl.col("instrument_id").cast(pl.Utf8),
            pl.when(pl.col("raw_value").cast(pl.Float64).is_finite())
            .then(pl.col("raw_value").cast(pl.Float64))
            .otherwise(None)
            .alias("raw_value"),
        )
        .unique(subset=["trade_day", "instrument_id"], keep="last")
        .sort(["trade_day", "instrument_id"])
    )


def main() -> None:
    cfg = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    user_code = Path(cfg["code_path"]).read_text(encoding="utf-8")
    entry_name = cfg["entry_function"]
    params = cfg.get("params") or {}
    data_api = ReadOnlyDataAPI(cfg["panel_path"], cfg.get("index_path"))

    # Restricted builtins (blocks open/eval/exec/__import__ for non-whitelisted modules)
    allowed_roots = {
        "math", "statistics", "numpy", "pandas", "polars", "scipy",
        "datetime", "collections", "functools", "itertools", "typing",
    }
    real_import = __import__

    def _safe_import(name, globals=None, locals=None, fromlist=(), level=0):
        if level != 0 or name.split(".")[0] not in allowed_roots:
            raise ImportError(f"Import blocked by Quant Studio sandbox: {name}")
        return real_import(name, globals, locals, fromlist, level)

    safe_builtins = {
        "__import__": _safe_import,
        "abs": abs, "all": all, "any": any, "bool": bool, "dict": dict,
        "enumerate": enumerate, "filter": filter, "float": float, "frozenset": frozenset,
        "int": int, "isinstance": isinstance, "len": len, "list": list, "map": map,
        "max": max, "min": min, "pow": pow, "range": range, "reversed": reversed,
        "round": round, "set": set, "slice": slice, "sorted": sorted, "str": str,
        "sum": sum, "tuple": tuple, "zip": zip, "Exception": Exception,
        "ValueError": ValueError, "TypeError": TypeError, "KeyError": KeyError,
        "ZeroDivisionError": ZeroDivisionError, "RuntimeError": RuntimeError,
    }
    ns = {"__builtins__": safe_builtins, "np": np, "pl": pl, "math": math}
    if "pd" in user_code or "pandas" in user_code:
        ns["pd"] = _load_pandas()
    exec(compile(user_code, "<user_factor>", "exec"), ns, ns)
    fn = ns.get(entry_name)
    if not callable(fn):
        raise RuntimeError(f"Entry function '{entry_name}' not found or not callable")
    result = fn(data_api, params)
    out_df = _normalize_output(result)
    out_df.write_parquet(cfg["output_path"], compression="zstd")


if __name__ == "__main__":
    main()
'''


def _kill_process_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
        children = parent.children(recursive=True)
        for child in children:
            try:
                child.kill()
            except psutil.Error:
                pass
        parent.kill()
    except psutil.Error:
        pass


def run_python_factor_isolated(
    code: str,
    panel: pl.DataFrame,
    *,
    params: dict[str, Any] | None = None,
    index_returns: pl.DataFrame | None = None,
    config: QuantStudioConfig | None = None,
    timeout_seconds: float = 60.0,
    max_memory_mb: int = 2048,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Execute user Python factor code inside an isolated subprocess with hard guards."""
    t0 = perf_counter()
    ast_info = audit_python_factor_ast(code)
    cfg = config or get_quant_config()
    cfg.ensure_lake_dirs()

    run_dir = cfg.quant_lake_root / ".sandbox_runs" / uuid.uuid4().hex
    run_dir.mkdir(parents=True, exist_ok=True)
    peak_rss_mb = 0.0
    mem_exceeded = False
    timed_out = False

    try:
        panel_path = run_dir / "input_panel.parquet"
        panel.write_parquet(panel_path, compression="zstd")

        index_path: str | None = None
        if index_returns is not None and not index_returns.is_empty():
            idx_p = run_dir / "input_index.parquet"
            index_returns.write_parquet(idx_p, compression="zstd")
            index_path = str(idx_p)

        code_path = run_dir / "user_factor.py"
        code_path.write_text(code, encoding="utf-8")

        worker_path = run_dir / "worker.py"
        worker_path.write_text(_WORKER_BOOTSTRAP, encoding="utf-8")

        output_path = run_dir / "output_factor.parquet"
        manifest_path = run_dir / "job.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "code_path": str(code_path),
                    "entry_function": ast_info["entry_function"],
                    "panel_path": str(panel_path),
                    "index_path": index_path,
                    "output_path": str(output_path),
                    "params": params or {},
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        # Clean minimal env for child subprocess (no secrets leaked into child env!)
        safe_env = {
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"PATH", "SYSTEMROOT", "TEMP", "TMP", "WINDIR", "COMSPEC", "PATHEXT", "NUMBER_OF_PROCESSORS"}
        }
        safe_env["PYTHONIOENCODING"] = "utf-8"

        proc = subprocess.Popen(
            [sys.executable, "-I", str(worker_path), str(manifest_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            cwd=str(run_dir),
            env=safe_env,
        )

        stop_watch = threading.Event()

        def _monitor_rss() -> None:
            nonlocal peak_rss_mb, mem_exceeded
            while not stop_watch.is_set():
                try:
                    p = psutil.Process(proc.pid)
                    rss = p.memory_info().rss
                    for ch in p.children(recursive=True):
                        try:
                            rss += ch.memory_info().rss
                        except psutil.Error:
                            pass
                    rss_mb = rss / (1024 * 1024)
                    if rss_mb > peak_rss_mb:
                        peak_rss_mb = rss_mb
                    if max_memory_mb > 0 and rss_mb > max_memory_mb:
                        mem_exceeded = True
                        _kill_process_tree(proc.pid)
                        return
                except psutil.Error:
                    return
                stop_watch.wait(0.05)

        watcher = threading.Thread(target=_monitor_rss, daemon=True)
        watcher.start()
        try:
            stdout, stderr = proc.communicate(timeout=timeout_seconds)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_process_tree(proc.pid)
            try:
                proc.communicate(timeout=5.0)
            except Exception:
                pass
            raise FactorExecutionTimeoutError(
                f"Python factor subprocess exceeded timeout ({timeout_seconds:.1f}s) and was terminated"
            )
        finally:
            stop_watch.set()
            watcher.join(timeout=1.0)

        if mem_exceeded:
            raise FactorExecutionMemoryError(
                f"Python factor subprocess exceeded memory cap ({max_memory_mb} MB; peak={peak_rss_mb:.1f} MB)"
            )

        if proc.returncode != 0:
            err_tail = (stderr or stdout or "").strip()[-1200:]
            raise FactorExecutionError(
                f"Python factor subprocess failed (exit={proc.returncode}): {err_tail}"
            )

        if not output_path.is_file():
            raise FactorExecutionError("Python factor subprocess produced no output parquet")

        out_df = pl.read_parquet(output_path)
        profile = {
            "code_sha256": ast_info["code_sha256"],
            "entry_function": ast_info["entry_function"],
            "elapsed_seconds": round(perf_counter() - t0, 3),
            "peak_memory_mb": round(peak_rss_mb, 2),
            "timeout_seconds": timeout_seconds,
            "max_memory_mb": max_memory_mb,
            "row_count": out_df.height,
            "isolated_subprocess": True,
        }
        return out_df, profile
    finally:
        shutil.rmtree(run_dir, ignore_errors=True)

"""Read-only Choice Excel add-in bridge for the V2 data layer.

The bridge assumes the Choice desktop client is already started and logged in.
It deliberately exposes only deterministic scalar formulas and daily OHLCV
queries; persistence and source selection remain in the caller.
"""

from __future__ import annotations

import gc
import math
import os
import re
import subprocess
import time
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Iterable

import pandas as pd


DEFAULT_CHOICE_ADDIN_PROGID = "QsExcelWinAddin.Connect"
DEFAULT_CHOICE_TIMEOUT_SECONDS = 20.0
_EXCEL_ERROR_TEXTS = {
    "#DIV/0!",
    "#N/A",
    "#NAME?",
    "#NULL!",
    "#NUM!",
    "#REF!",
    "#VALUE!",
}
_PENDING_TEXTS = {"REFRESHING", "LOADING", "CALCULATING", "正在刷新", "正在加载"}
_DAILY_FIELDS = ("open", "high", "low", "close", "volume", "amount")


class ChoiceExcelError(RuntimeError):
    """Base error for the local Choice Excel data channel."""


class ChoiceExcelUnavailableError(ChoiceExcelError):
    """The local Excel/Choice add-in channel is not ready."""


class ChoiceExcelQueryError(ChoiceExcelError):
    """Choice returned an Excel formula error."""


@dataclass(frozen=True)
class ChoiceCellResult:
    value: Any = None
    error: str | None = None


def _excel_literal(value: Any) -> str:
    """Encode a scalar as a safe Excel formula literal."""

    if value is None:
        return '""'
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, (datetime, date)):
        return f'"{value:%Y%m%d}"'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
            return '""'
        return str(value)
    text = str(value).replace('"', '""')
    return f'"{text}"'


def _normalize_trade_date(value: str | date | datetime) -> str:
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y%m%d")
    digits = re.sub(r"[^0-9]", "", str(value))
    if len(digits) != 8:
        raise ValueError(f"Trade date must be YYYYMMDD or YYYY-MM-DD: {value}")
    return digits


def _formula_error(text: Any) -> str | None:
    normalized = str(text or "").strip().upper()
    if normalized in _EXCEL_ERROR_TEXTS:
        return normalized
    return None


class ChoiceExcelClient:
    """Small, read-only wrapper around the registered Choice Excel add-in."""

    def __init__(
        self,
        *,
        addin_progid: str = DEFAULT_CHOICE_ADDIN_PROGID,
        timeout_seconds: float = DEFAULT_CHOICE_TIMEOUT_SECONDS,
    ) -> None:
        self.addin_progid = addin_progid
        self.timeout_seconds = max(1.0, float(timeout_seconds))
        self._excel: Any = None
        self._pythoncom: Any = None
        self._excel_pid: int | None = None
        self._started = False

    def __enter__(self) -> "ChoiceExcelClient":
        self.start()
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> None:
        self.close()

    def start(self) -> None:
        if self._started:
            return
        if os.name != "nt":
            raise ChoiceExcelUnavailableError("Choice Excel bridge requires Windows.")
        try:
            import pythoncom
            import win32com.client as win32
        except ImportError as exc:
            raise ChoiceExcelUnavailableError(
                "pywin32 is required for the Choice Excel bridge."
            ) from exc

        excel = None
        try:
            pythoncom.CoInitialize()
            excel = win32.DispatchEx("Excel.Application")
            self._excel_pid = self._process_id(excel)
            excel.Visible = False
            excel.DisplayAlerts = False
            excel.ScreenUpdating = False
            self._ensure_addin(excel)
        except Exception as exc:
            if excel is not None:
                try:
                    excel.Quit()
                except Exception:
                    pass
                excel = None
            self._excel_pid = None
            if self._pythoncom is None:
                try:
                    pythoncom.CoUninitialize()
                except Exception:
                    pass
            raise ChoiceExcelUnavailableError(
                "Choice Excel add-in is unavailable; start and log in to Choice first."
            ) from exc

        self._pythoncom = pythoncom
        self._excel = excel
        self._started = True

    def close(self) -> None:
        excel = self._excel
        excel_pid = self._excel_pid
        self._excel = None
        self._excel_pid = None
        self._started = False
        if excel is not None:
            try:
                for addin in excel.COMAddIns:
                    if str(addin.ProgId).strip().lower() == self.addin_progid.lower():
                        addin.Connect = False
                        break
                addin = None
            except Exception:
                pass
            try:
                excel.Quit()
            except Exception:
                pass
        excel = None
        if excel_pid is not None:
            try:
                subprocess.run(
                    ["taskkill", "/PID", str(excel_pid), "/T", "/F"],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=5,
                )
            except Exception:
                pass
        gc.collect()
        if self._pythoncom is not None:
            try:
                self._pythoncom.CoUninitialize()
            except Exception:
                pass
            self._pythoncom = None

    def query_formulas(self, formulas: Iterable[str]) -> list[ChoiceCellResult]:
        """Evaluate formulas in one temporary workbook and return cell results."""

        if not self._started or self._excel is None:
            raise ChoiceExcelUnavailableError("Choice Excel client has not been started.")
        formula_list = [str(formula) for formula in formulas]
        if not formula_list:
            return []

        book = None
        sheet = None
        cells: list[Any] = []
        cell = None
        try:
            book = self._excel.Workbooks.Add()
            sheet = book.Worksheets.Item(1)
            for row_number, formula in enumerate(formula_list, 1):
                cell = sheet.Cells.Item(row_number, 1)
                cell.Formula = formula
                cells.append(cell)

            deadline = time.monotonic() + self.timeout_seconds
            pending = True
            while pending:
                self._excel.Calculate()
                texts = [str(cell.Text or "").strip() for cell in cells]
                values = [cell.Value2 for cell in cells]
                pending = any(
                    value is None and not text
                    or str(value or "").strip().upper() in _PENDING_TEXTS
                    or text.upper() in _PENDING_TEXTS
                    for value, text in zip(values, texts)
                )
                if not pending:
                    break
                if time.monotonic() >= deadline:
                    raise ChoiceExcelQueryError("Choice Excel formula refresh timed out.")
                time.sleep(0.2)

            results: list[ChoiceCellResult] = []
            for cell in cells:
                text = str(cell.Text or "").strip()
                error = _formula_error(text)
                results.append(ChoiceCellResult(value=None if error else cell.Value2, error=error))
            return results
        except ChoiceExcelError:
            raise
        except Exception as exc:
            raise ChoiceExcelQueryError("Choice Excel formula evaluation failed.") from exc
        finally:
            if book is not None:
                try:
                    book.Close(SaveChanges=False)
                except Exception:
                    pass
            cell = None
            cells.clear()
            sheet = None
            book = None
            gc.collect()

    def query_scalar(
        self,
        function_name: str,
        arguments: Iterable[Any],
        *,
        allow_formula_error: bool = False,
    ) -> ChoiceCellResult:
        function = str(function_name).strip().upper()
        if not re.fullmatch(r"[A-Z][A-Z0-9_]*", function):
            raise ValueError(f"Invalid Choice formula function: {function_name}")
        formula = f"={function}({','.join(_excel_literal(arg) for arg in arguments)})"
        result = self.query_formulas([formula])[0]
        if result.error and not allow_formula_error:
            raise ChoiceExcelQueryError(f"Choice formula {function} returned {result.error}.")
        return result

    def query_daily_ohlcv(
        self,
        stock_code: str,
        trade_dates: Iterable[str | date | datetime],
    ) -> pd.DataFrame:
        """Read daily OHLCV fields for one stock and a set of trade dates."""

        normalized_dates = [_normalize_trade_date(value) for value in trade_dates]
        if not normalized_dates:
            return pd.DataFrame(columns=["stock_code", "trade_date", *_DAILY_FIELDS])

        formulas: list[str] = []
        for trade_date in normalized_dates:
            for field in _DAILY_FIELDS:
                formulas.append(
                    f"=EM_S_DQ_{field.upper()}({_excel_literal(stock_code)},{_excel_literal(trade_date)})"
                )
        cells = self.query_formulas(formulas)

        rows: list[dict[str, Any]] = []
        for date_index, trade_date in enumerate(normalized_dates):
            offset = date_index * len(_DAILY_FIELDS)
            row: dict[str, Any] = {
                "stock_code": str(stock_code),
                "trade_date": trade_date,
            }
            for field, cell in zip(_DAILY_FIELDS, cells[offset : offset + len(_DAILY_FIELDS)]):
                row[field] = None if cell.error else cell.value
            rows.append(row)
        return pd.DataFrame(rows, columns=["stock_code", "trade_date", *_DAILY_FIELDS])

    def query_daily_close(self, stock_code: str, trade_date: str | date | datetime) -> float | None:
        """Return one daily close, or None when Choice has no value for the date."""

        result = self.query_scalar(
            "EM_S_DQ_CLOSE",
            [stock_code, _normalize_trade_date(trade_date)],
            allow_formula_error=True,
        )
        if result.error or result.value in (None, ""):
            return None
        return float(result.value)

    def _ensure_addin(self, excel: Any) -> None:
        addin = None
        for addin in excel.COMAddIns:
            if str(addin.ProgId).strip().lower() != self.addin_progid.lower():
                continue
            if not bool(addin.Connect):
                addin.Connect = True
            if not bool(addin.Connect):
                raise ChoiceExcelUnavailableError("Choice Excel add-in is not connected.")
            addin = None
            return
        addin = None
        raise ChoiceExcelUnavailableError(
            f"Choice Excel add-in {self.addin_progid} is not registered."
        )

    @staticmethod
    def _process_id(excel: Any) -> int | None:
        try:
            import win32process

            _, process_id = win32process.GetWindowThreadProcessId(excel.Hwnd)
            return int(process_id) or None
        except Exception:
            return None


__all__ = [
    "ChoiceCellResult",
    "ChoiceExcelClient",
    "ChoiceExcelError",
    "ChoiceExcelQueryError",
    "ChoiceExcelUnavailableError",
]

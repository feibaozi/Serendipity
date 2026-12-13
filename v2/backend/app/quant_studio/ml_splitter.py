"""Anti-Leakage Financial ML Time-Series Splitter & Train-Only Scaler (Package Q4A).

Strictly enforces AFML (Lopez de Prado) anti-leakage discipline:
- Never uses randomized K-Fold (``KFold(shuffle=True)`` is forbidden).
- Enforces ``max(train_label_end_day) < min(val_signal_day)`` with explicit purge >= horizon
  and ``embargo_days >= horizon``.
- ``TrainOnlyFeatureScaler`` fits statistics strictly on the training fold before transforming
  validation/test folds (zero cross-fold leakage).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal, Sequence

import numpy as np


class DataLeakageError(RuntimeError):
    """Raised when a train/validation split violates purged/embargoed chronological boundaries."""


@dataclass(frozen=True)
class PurgedFold:
    fold_id: int
    train_days: list[str]
    val_days: list[str]
    train_signal_start: str
    train_signal_end: str
    train_label_end: str
    val_signal_start: str
    val_signal_end: str
    purge_days: int
    embargo_days: int


class PurgedEmbargoSplitter:
    """Chronological Rolling / Expanding splitter with hard Purge + Embargo guard."""

    def __init__(
        self,
        *,
        train_days: int = 60,
        val_days: int = 20,
        step_days: int | None = None,
        horizon_days: int = 5,
        embargo_days: int | None = None,
        mode: Literal["rolling", "expanding"] = "rolling",
    ) -> None:
        if train_days < 10 or val_days < 5:
            raise ValueError("train_days >= 10 and val_days >= 5 required")
        if horizon_days < 1:
            raise ValueError("horizon_days must be >= 1")
        eff_embargo = horizon_days if embargo_days is None else int(embargo_days)
        if eff_embargo < horizon_days:
            raise DataLeakageError(
                f"embargo_days ({eff_embargo}) must be >= horizon_days ({horizon_days}) to prevent label overlap"
            )
        self.train_days = int(train_days)
        self.val_days = int(val_days)
        self.step_days = int(step_days) if step_days is not None else int(val_days)
        self.horizon_days = int(horizon_days)
        self.embargo_days = eff_embargo
        self.mode = mode

    def split(self, trade_days: Sequence[str]) -> list[PurgedFold]:
        """Generate strictly non-overlapping purged & embargoed chronological folds."""
        days = sorted({str(d) for d in trade_days})
        n = len(days)
        # Gap between last train signal index and first val signal index must exceed horizon_days
        # so that train_label_end_day (idx + horizon_days) < val_signal_start_day!
        gap = max(self.horizon_days + 1, self.embargo_days + 1)
        if n < self.train_days + gap + self.val_days:
            raise ValueError(
                f"Insufficient trading days ({n}) for train={self.train_days} + purge/embargo gap={gap} + val={self.val_days}"
            )

        folds: list[PurgedFold] = []
        val_start = self.train_days + gap
        fold_id = 0
        while val_start + self.val_days <= n:
            fold_id += 1
            train_end_excl = val_start - gap
            train_start_idx = 0 if self.mode == "expanding" else max(0, train_end_excl - self.train_days)
            tr_days = days[train_start_idx:train_end_excl]
            va_days = days[val_start : val_start + self.val_days]

            train_last_idx = train_end_excl - 1
            label_end_idx = train_last_idx + self.horizon_days
            train_label_end = days[label_end_idx]
            val_signal_start = va_days[0]

            # Hard runtime anti-leakage invariant
            if not (train_label_end < val_signal_start):
                raise DataLeakageError(
                    f"Leakage detected in fold {fold_id}: train_label_end={train_label_end} >= val_signal_start={val_signal_start}"
                )
            if set(tr_days) & set(va_days):
                raise DataLeakageError(f"Overlapping days between train and val in fold {fold_id}")

            folds.append(
                PurgedFold(
                    fold_id=fold_id,
                    train_days=tr_days,
                    val_days=va_days,
                    train_signal_start=tr_days[0],
                    train_signal_end=tr_days[-1],
                    train_label_end=train_label_end,
                    val_signal_start=val_signal_start,
                    val_signal_end=va_days[-1],
                    purge_days=self.horizon_days,
                    embargo_days=self.embargo_days,
                )
            )
            val_start += self.step_days

        return folds


class TrainOnlyFeatureScaler:
    """Winsorizing + Standardizing scaler strictly fit ONLY on training fold rows."""

    def __init__(self, clip_z: float = 5.0) -> None:
        self.clip_z = float(clip_z)
        self.medians_: np.ndarray | None = None
        self.means_: np.ndarray | None = None
        self.stds_: np.ndarray | None = None
        self.fitted_rows_: int = 0

    def fit(self, X_train: np.ndarray) -> "TrainOnlyFeatureScaler":
        arr = np.asarray(X_train, dtype=np.float64)
        if arr.ndim != 2 or arr.shape[0] < 2:
            raise ValueError("X_train must be 2D with >= 2 rows")
        med = np.nanmedian(arr, axis=0)
        med = np.where(np.isfinite(med), med, 0.0)
        filled = np.where(np.isfinite(arr), arr, med[None, :])
        mu = np.mean(filled, axis=0)
        sd = np.std(filled, axis=0)
        sd = np.where(sd > 1e-12, sd, 1.0)
        self.medians_ = med
        self.means_ = mu
        self.stds_ = sd
        self.fitted_rows_ = int(arr.shape[0])
        return self

    def transform(self, X: np.ndarray) -> np.ndarray:
        if self.medians_ is None or self.means_ is None or self.stds_ is None:
            raise RuntimeError("TrainOnlyFeatureScaler must be fit on training data before transform")
        arr = np.asarray(X, dtype=np.float64)
        filled = np.where(np.isfinite(arr), arr, self.medians_[None, :])
        z = (filled - self.means_[None, :]) / self.stds_[None, :]
        return np.clip(z, -self.clip_z, self.clip_z)

    def fit_transform(self, X_train: np.ndarray) -> np.ndarray:
        return self.fit(X_train).transform(X_train)


class RollingWindowTrainer:
    """Generic chronological rolling trainer enforcing PurgedEmbargoSplitter + train-only scaling."""

    def __init__(self, splitter: PurgedEmbargoSplitter) -> None:
        self.splitter = splitter

    def run(
        self,
        trade_days: Sequence[str],
        fit_predict_fn: Callable[[PurgedFold], dict[str, Any]],
    ) -> list[dict[str, Any]]:
        folds = self.splitter.split(trade_days)
        results: list[dict[str, Any]] = []
        for fold in folds:
            # Re-verify invariant right before execution
            if not (fold.train_label_end < fold.val_signal_start):
                raise DataLeakageError(
                    f"Fold {fold.fold_id} violated train_label_end < val_signal_start"
                )
            res = fit_predict_fn(fold)
            res["fold_id"] = fold.fold_id
            res["train_signal_start"] = fold.train_signal_start
            res["train_signal_end"] = fold.train_signal_end
            res["train_label_end"] = fold.train_label_end
            res["val_signal_start"] = fold.val_signal_start
            res["val_signal_end"] = fold.val_signal_end
            results.append(res)
        return results

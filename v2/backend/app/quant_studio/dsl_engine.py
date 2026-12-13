"""Safe recursive-descent AST DSL engine with 60+ vectorized Polars/NumPy operators (zero eval())."""
from __future__ import annotations

from dataclasses import dataclass
import math
import re
from typing import Any

import numpy as np
import polars as pl


class DslSyntaxError(ValueError):
    """Raised when a factor DSL expression has invalid syntax or unknown symbols."""


# ---------------------------------------------------------------------------
# Lexer & AST Nodes (zero eval(), zero exec())
# ---------------------------------------------------------------------------

_TOKEN_SPEC = [
    ("NUMBER", r"(?:\d+\.\d*|\.\d+|\d+)(?:[eE][+-]?\d+)?"),
    ("IDENT", r"[A-Za-z_][A-Za-z0-9_]*"),
    ("OP", r"\*\*|<=|>=|==|!=|[+\-*/^(),<>&|~]"),
    ("WS", r"\s+"),
]
_TOKEN_RE = re.compile("|".join(f"(?P<{name}>{pat})" for name, pat in _TOKEN_SPEC))


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    pos: int


@dataclass(frozen=True)
class NumberNode:
    value: float


@dataclass(frozen=True)
class IdentNode:
    name: str


@dataclass(frozen=True)
class UnaryOpNode:
    op: str
    operand: Any


@dataclass(frozen=True)
class BinOpNode:
    op: str
    left: Any
    right: Any


@dataclass(frozen=True)
class CallNode:
    func: str
    args: tuple[Any, ...]


def tokenize_dsl(expr: str) -> list[Token]:
    if not expr or not expr.strip():
        raise DslSyntaxError("DSL expression is empty")
    tokens: list[Token] = []
    pos = 0
    n = len(expr)
    while pos < n:
        m = _TOKEN_RE.match(expr, pos)
        if not m:
            raise DslSyntaxError(f"Unexpected character {expr[pos]!r} at position {pos}")
        kind = m.lastgroup or ""
        if kind != "WS":
            tokens.append(Token(kind=kind, value=m.group(0), pos=pos))
        pos = m.end()
    return tokens


class _DslParser:
    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.idx = 0

    def _peek(self) -> Token | None:
        return self.tokens[self.idx] if self.idx < len(self.tokens) else None

    def _eat(self, expected: str | None = None) -> Token:
        tok = self._peek()
        if tok is None:
            raise DslSyntaxError("Unexpected end of DSL expression")
        if expected is not None and tok.value != expected:
            raise DslSyntaxError(f"Expected {expected!r} at pos {tok.pos}, got {tok.value!r}")
        self.idx += 1
        return tok

    def parse(self) -> Any:
        node = self._parse_or()
        if self._peek() is not None:
            tok = self._peek()
            raise DslSyntaxError(f"Unexpected trailing token {tok.value!r} at pos {tok.pos}")
        return node

    def _parse_or(self) -> Any:
        node = self._parse_and()
        while (tok := self._peek()) is not None and tok.value == "|":
            self._eat()
            node = BinOpNode("|", node, self._parse_and())
        return node

    def _parse_and(self) -> Any:
        node = self._parse_cmp()
        while (tok := self._peek()) is not None and tok.value == "&":
            self._eat()
            node = BinOpNode("&", node, self._parse_cmp())
        return node

    def _parse_cmp(self) -> Any:
        node = self._parse_add()
        while (tok := self._peek()) is not None and tok.value in {"<", "<=", ">", ">=", "==", "!="}:
            op = self._eat().value
            node = BinOpNode(op, node, self._parse_add())
        return node

    def _parse_add(self) -> Any:
        node = self._parse_mul()
        while (tok := self._peek()) is not None and tok.value in {"+", "-"}:
            op = self._eat().value
            node = BinOpNode(op, node, self._parse_mul())
        return node

    def _parse_mul(self) -> Any:
        node = self._parse_pow()
        while (tok := self._peek()) is not None and tok.value in {"*", "/"}:
            op = self._eat().value
            node = BinOpNode(op, node, self._parse_pow())
        return node

    def _parse_pow(self) -> Any:
        node = self._parse_unary()
        if (tok := self._peek()) is not None and tok.value in {"**", "^"}:
            self._eat()
            node = BinOpNode("**", node, self._parse_pow())
        return node

    def _parse_unary(self) -> Any:
        tok = self._peek()
        if tok is not None and tok.value in {"+", "-", "~"}:
            op = self._eat().value
            return UnaryOpNode(op, self._parse_unary())
        return self._parse_primary()

    def _parse_primary(self) -> Any:
        tok = self._peek()
        if tok is None:
            raise DslSyntaxError("Unexpected end of expression while parsing primary")
        if tok.kind == "NUMBER":
            self._eat()
            return NumberNode(float(tok.value))
        if tok.kind == "IDENT":
            self._eat()
            if (nxt := self._peek()) is not None and nxt.value == "(":
                self._eat("(")
                args: list[Any] = []
                if (close_tok := self._peek()) is None or close_tok.value != ")":
                    while True:
                        args.append(self._parse_or())
                        if (sep := self._peek()) is not None and sep.value == ",":
                            self._eat(",")
                        else:
                            break
                self._eat(")")
                return CallNode(func=tok.value, args=tuple(args))
            return IdentNode(name=tok.value)
        if tok.value == "(":
            self._eat("(")
            node = self._parse_or()
            self._eat(")")
            return node
        raise DslSyntaxError(f"Unexpected token {tok.value!r} at pos {tok.pos}")


def parse_dsl(expr: str) -> Any:
    """Parse a factor DSL string into an immutable AST."""
    return _DslParser(tokenize_dsl(expr)).parse()


def collect_dsl_identifiers(node: Any) -> set[str]:
    if isinstance(node, IdentNode):
        return {node.name}
    if isinstance(node, UnaryOpNode):
        return collect_dsl_identifiers(node.operand)
    if isinstance(node, BinOpNode):
        return collect_dsl_identifiers(node.left) | collect_dsl_identifiers(node.right)
    if isinstance(node, CallNode):
        out: set[str] = set()
        for arg in node.args:
            out |= collect_dsl_identifiers(arg)
        return out
    return set()


# ---------------------------------------------------------------------------
# 60+ Vectorized Operator Registry (Time-Series, Cross-Sectional, Math)
# ---------------------------------------------------------------------------

DSL_OPERATOR_CATALOG: dict[str, dict[str, str]] = {
    # Time-series operators (26)
    "Ts_Mean": {"group": "time_series", "sig": "Ts_Mean(x, d)", "desc": "滚动 d 日均值"},
    "Ts_Std": {"group": "time_series", "sig": "Ts_Std(x, d)", "desc": "滚动 d 日标准差"},
    "Ts_Var": {"group": "time_series", "sig": "Ts_Var(x, d)", "desc": "滚动 d 日方差"},
    "Ts_Sum": {"group": "time_series", "sig": "Ts_Sum(x, d)", "desc": "滚动 d 日累计和"},
    "Ts_Min": {"group": "time_series", "sig": "Ts_Min(x, d)", "desc": "滚动 d 日最小值"},
    "Ts_Max": {"group": "time_series", "sig": "Ts_Max(x, d)", "desc": "滚动 d 日最大值"},
    "Ts_Median": {"group": "time_series", "sig": "Ts_Median(x, d)", "desc": "滚动 d 日中位数"},
    "Ts_Rank": {"group": "time_series", "sig": "Ts_Rank(x, d)", "desc": "滚动 d 日时序分位排名 [0,1]"},
    "Ts_Decay": {"group": "time_series", "sig": "Ts_Decay(x, d)", "desc": "线性衰减加权移动平均"},
    "Ts_Ema": {"group": "time_series", "sig": "Ts_Ema(x, d)", "desc": "指数加权移动平均 EMA"},
    "Ts_Corr": {"group": "time_series", "sig": "Ts_Corr(x, y, d)", "desc": "滚动 d 日皮尔逊相关系数"},
    "Ts_Cov": {"group": "time_series", "sig": "Ts_Cov(x, y, d)", "desc": "滚动 d 日协方差"},
    "Ts_Delta": {"group": "time_series", "sig": "Ts_Delta(x, d)", "desc": "d 日差分 x_t - x_{t-d}"},
    "Ts_Delay": {"group": "time_series", "sig": "Ts_Delay(x, d)", "desc": "滞后 d 日取值 x_{t-d}"},
    "Ts_PctChange": {"group": "time_series", "sig": "Ts_PctChange(x, d)", "desc": "d 日变化率 x_t/x_{t-d}-1"},
    "Ts_ArgMax": {"group": "time_series", "sig": "Ts_ArgMax(x, d)", "desc": "滚动 d 日最大值距今天数"},
    "Ts_ArgMin": {"group": "time_series", "sig": "Ts_ArgMin(x, d)", "desc": "滚动 d 日最小值距今天数"},
    "Ts_Skew": {"group": "time_series", "sig": "Ts_Skew(x, d)", "desc": "滚动 d 日偏度"},
    "Ts_Kurt": {"group": "time_series", "sig": "Ts_Kurt(x, d)", "desc": "滚动 d 日峰度"},
    "Ts_Product": {"group": "time_series", "sig": "Ts_Product(x, d)", "desc": "滚动 d 日连乘"},
    "Ts_Count": {"group": "time_series", "sig": "Ts_Count(cond, d)", "desc": "滚动 d 日条件成立次数"},
    "Ts_ZScore": {"group": "time_series", "sig": "Ts_ZScore(x, d)", "desc": "滚动 d 日时序 Z-Score"},
    "Ts_Quantile": {"group": "time_series", "sig": "Ts_Quantile(x, d, q)", "desc": "滚动 d 日 q 分位数"},
    "Ts_Mad": {"group": "time_series", "sig": "Ts_Mad(x, d)", "desc": "滚动 d 日平均绝对偏差"},
    "Ts_Slope": {"group": "time_series", "sig": "Ts_Slope(x, d)", "desc": "滚动 d 日线性回归斜率"},
    "Ts_Rsi": {"group": "time_series", "sig": "Ts_Rsi(x, d)", "desc": "d 日相对强弱指标 RSI"},
    # Cross-sectional operators (12)
    "Cs_Rank": {"group": "cross_section", "sig": "Cs_Rank(x)", "desc": "当日横截面百分比排名 [0,1]"},
    "Cs_PctRank": {"group": "cross_section", "sig": "Cs_PctRank(x)", "desc": "当日横截面百分比排名别名"},
    "Cs_ZScore": {"group": "cross_section", "sig": "Cs_ZScore(x)", "desc": "当日横截面 Z-Score 标准化"},
    "Cs_Demean": {"group": "cross_section", "sig": "Cs_Demean(x)", "desc": "当日横截面去均值"},
    "Cs_Scale": {"group": "cross_section", "sig": "Cs_Scale(x)", "desc": "当日横截面按绝对值和归一化"},
    "Cs_Neutralize": {"group": "cross_section", "sig": "Cs_Neutralize(x)", "desc": "申万行业+对数市值横截面 OLS 残差中性化"},
    "Cs_Industry_Mean": {"group": "cross_section", "sig": "Cs_Industry_Mean(x)", "desc": "申万一级行业横截面均值"},
    "Cs_Industry_Demean": {"group": "cross_section", "sig": "Cs_Industry_Demean(x)", "desc": "申万一级行业内去均值"},
    "Cs_Industry_Rank": {"group": "cross_section", "sig": "Cs_Industry_Rank(x)", "desc": "申万一级行业内分位排名"},
    "Cs_Winsorize": {"group": "cross_section", "sig": "Cs_Winsorize(x, n)", "desc": "当日横截面 n*MAD 去极值"},
    "Cs_Quantile": {"group": "cross_section", "sig": "Cs_Quantile(x, q)", "desc": "当日横截面 q 分位数"},
    "Cs_FillMedian": {"group": "cross_section", "sig": "Cs_FillMedian(x)", "desc": "当日横截面中位数填充缺失"},
    # Math / Elementwise / Conditional operators (26)
    "Abs": {"group": "math", "sig": "Abs(x)", "desc": "绝对值"},
    "Log": {"group": "math", "sig": "Log(x)", "desc": "自然对数（x<=0 置 NULL）"},
    "Log1p": {"group": "math", "sig": "Log1p(x)", "desc": "ln(1+x)"},
    "Exp": {"group": "math", "sig": "Exp(x)", "desc": "自然指数 e^x"},
    "Sqrt": {"group": "math", "sig": "Sqrt(x)", "desc": "平方根（x<0 置 NULL）"},
    "Sign": {"group": "math", "sig": "Sign(x)", "desc": "符号函数 -1/0/+1"},
    "Square": {"group": "math", "sig": "Square(x)", "desc": "平方 x^2"},
    "Power": {"group": "math", "sig": "Power(x, p)", "desc": "幂函数 x^p"},
    "Clip": {"group": "math", "sig": "Clip(x, lo, hi)", "desc": "上下界截断"},
    "Max": {"group": "math", "sig": "Max(x, y)", "desc": "逐元素较大值"},
    "Min": {"group": "math", "sig": "Min(x, y)", "desc": "逐元素较小值"},
    "If": {"group": "conditional", "sig": "If(cond, a, b)", "desc": "条件选择"},
    "Where": {"group": "conditional", "sig": "Where(cond, a, b)", "desc": "条件选择别名"},
    "IsNull": {"group": "conditional", "sig": "IsNull(x)", "desc": "是否缺失 (1/0)"},
    "IsNotNull": {"group": "conditional", "sig": "IsNotNull(x)", "desc": "是否非缺失 (1/0)"},
    "FillNa": {"group": "conditional", "sig": "FillNa(x, v)", "desc": "标量填充缺失值"},
    "Coalesce": {"group": "conditional", "sig": "Coalesce(a, b)", "desc": "首个非空值"},
    "Sin": {"group": "math", "sig": "Sin(x)", "desc": "正弦"},
    "Cos": {"group": "math", "sig": "Cos(x)", "desc": "余弦"},
    "Tanh": {"group": "math", "sig": "Tanh(x)", "desc": "双曲正切"},
    "Floor": {"group": "math", "sig": "Floor(x)", "desc": "向下取整"},
    "Ceil": {"group": "math", "sig": "Ceil(x)", "desc": "向上取整"},
    "Round": {"group": "math", "sig": "Round(x, n)", "desc": "四舍五入"},
    "SafeDiv": {"group": "math", "sig": "SafeDiv(x, y)", "desc": "安全除法（分母为 0 置 NULL）"},
    "Inv": {"group": "math", "sig": "Inv(x)", "desc": "倒数 1/x"},
    "Neg": {"group": "math", "sig": "Neg(x)", "desc": "取反 -x"},
    # Explicit global-sample operator (intentionally fails lookahead auditor if misused!)
    "Global_Mean": {"group": "diagnostic", "sig": "Global_Mean(x)", "desc": "全区间均值（仅作前视泄漏反例检测）"},
}

_CANONICAL_OPS: dict[str, str] = {k.lower(): k for k in DSL_OPERATOR_CATALOG}
# Friendly aliases
_CANONICAL_OPS.update(
    {
        "shift": "Ts_Delay",
        "delay": "Ts_Delay",
        "delta": "Ts_Delta",
        "rank": "Cs_Rank",
        "zscore": "Cs_ZScore",
        "demean": "Cs_Demean",
        "scale": "Cs_Scale",
        "neutralize": "Cs_Neutralize",
        "mean": "Ts_Mean",
        "std": "Ts_Std",
        "sum": "Ts_Sum",
        "ema": "Ts_Ema",
        "corr": "Ts_Corr",
        "cov": "Ts_Cov",
        "ln": "Log",
    }
)


class _DslEvaluator:
    """Evaluates a parsed DSL AST onto a Polars DataFrame sorted by (instrument_id, trade_day)."""

    def __init__(self, df: pl.DataFrame) -> None:
        self.df = df.sort(["instrument_id", "trade_day"])
        self._tmp_idx = 0

    def _next_col(self) -> str:
        self._tmp_idx += 1
        return f"__dsl_v{self._tmp_idx}"

    def _materialize(self, expr_or_col: pl.Expr | str) -> str:
        if isinstance(expr_or_col, str):
            return expr_or_col
        name = self._next_col()
        self.df = self.df.with_columns(expr_or_col.cast(pl.Float64).alias(name))
        return name

    def _as_int(self, node: Any, name: str) -> int:
        if isinstance(node, NumberNode):
            return int(round(node.value))
        if isinstance(node, UnaryOpNode) and node.op == "-" and isinstance(node.operand, NumberNode):
            return -int(round(node.operand.value))
        raise DslSyntaxError(f"{name} expects an integer literal parameter")

    def _as_float(self, node: Any, name: str) -> float:
        if isinstance(node, NumberNode):
            return float(node.value)
        if isinstance(node, UnaryOpNode) and node.op == "-" and isinstance(node.operand, NumberNode):
            return -float(node.operand.value)
        raise DslSyntaxError(f"{name} expects a numeric literal parameter")

    def eval_node(self, node: Any) -> pl.Expr:
        if isinstance(node, NumberNode):
            return pl.lit(float(node.value), dtype=pl.Float64)

        if isinstance(node, IdentNode):
            if node.name in self.df.columns:
                return pl.col(node.name).cast(pl.Float64)
            # Convenient aliases
            aliases = {
                "volume": "volume_shares",
                "amount": "amount_yuan",
                "turnover": "turnover_free",
                "returns": "ret_1d",
                "ret": "ret_1d",
                "vwap": "_vwap_auto",
            }
            if node.name == "vwap":
                if "_vwap_auto" not in self.df.columns:
                    self.df = self.df.with_columns(
                        pl.when(pl.col("volume_shares") > 0)
                        .then(pl.col("amount_yuan") / pl.col("volume_shares"))
                        .otherwise(pl.col("close"))
                        .alias("_vwap_auto")
                    )
                return pl.col("_vwap_auto").cast(pl.Float64)
            mapped = aliases.get(node.name)
            if mapped and mapped in self.df.columns:
                return pl.col(mapped).cast(pl.Float64)
            raise DslSyntaxError(f"Unknown panel field identifier: {node.name!r}")

        if isinstance(node, UnaryOpNode):
            sub = self.eval_node(node.operand)
            if node.op == "+":
                return sub
            if node.op == "-":
                return -sub
            if node.op == "~":
                return pl.when(sub == 0).then(1.0).otherwise(0.0)
            raise DslSyntaxError(f"Unsupported unary op: {node.op}")

        if isinstance(node, BinOpNode):
            left = self.eval_node(node.left)
            right = self.eval_node(node.right)
            if node.op == "+":
                return left + right
            if node.op == "-":
                return left - right
            if node.op == "*":
                return left * right
            if node.op == "/":
                rc = self._materialize(right)
                lc = self._materialize(left)
                return pl.when(pl.col(rc).abs() > 1e-12).then(pl.col(lc) / pl.col(rc)).otherwise(None)
            if node.op == "**":
                return left.pow(right)
            if node.op == "<":
                return (left < right).cast(pl.Float64)
            if node.op == "<=":
                return (left <= right).cast(pl.Float64)
            if node.op == ">":
                return (left > right).cast(pl.Float64)
            if node.op == ">=":
                return (left >= right).cast(pl.Float64)
            if node.op == "==":
                return (left == right).cast(pl.Float64)
            if node.op == "!=":
                return (left != right).cast(pl.Float64)
            if node.op == "&":
                return ((left != 0) & (right != 0)).cast(pl.Float64)
            if node.op == "|":
                return ((left != 0) | (right != 0)).cast(pl.Float64)
            raise DslSyntaxError(f"Unsupported binary op: {node.op}")

        if isinstance(node, CallNode):
            return self._eval_call(node)

        raise DslSyntaxError(f"Unknown AST node type: {type(node)}")

    def _eval_call(self, node: CallNode) -> pl.Expr:
        op = _CANONICAL_OPS.get(node.func.lower())
        if op is None:
            raise DslSyntaxError(f"Unknown DSL operator: {node.func!r}")
        args = node.args

        # --- Time-series operators ---
        if op == "Ts_Mean":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return pl.col(c).rolling_mean(window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Std":
            c = self._materialize(self.eval_node(args[0]))
            d = max(2, self._as_int(args[1], op))
            return pl.col(c).rolling_std(window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Var":
            c = self._materialize(self.eval_node(args[0]))
            d = max(2, self._as_int(args[1], op))
            return pl.col(c).rolling_var(window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Sum":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return pl.col(c).rolling_sum(window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Min":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return pl.col(c).rolling_min(window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Max":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return pl.col(c).rolling_max(window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Median":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return pl.col(c).rolling_median(window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Delay":
            c = self._materialize(self.eval_node(args[0]))
            d = self._as_int(args[1], op)
            return pl.col(c).shift(d).over("instrument_id")

        if op == "Ts_Delta":
            c = self._materialize(self.eval_node(args[0]))
            d = self._as_int(args[1], op)
            return (pl.col(c) - pl.col(c).shift(d)).over("instrument_id")

        if op == "Ts_PctChange":
            c = self._materialize(self.eval_node(args[0]))
            d = self._as_int(args[1], op)
            prev = pl.col(c).shift(d).over("instrument_id")
            return pl.when(prev.abs() > 1e-12).then(pl.col(c) / prev - 1.0).otherwise(None)

        if op == "Ts_Ema":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return pl.col(c).ewm_mean(span=d, adjust=False, min_samples=1).over("instrument_id")

        if op == "Ts_Decay":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return self._numpy_rolling_per_inst(c, d, _rolling_decay)

        if op == "Ts_Cov":
            cx = self._materialize(self.eval_node(args[0]))
            cy = self._materialize(self.eval_node(args[1]))
            d = max(2, self._as_int(args[2], op))
            return pl.rolling_cov(pl.col(cx), pl.col(cy), window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Corr":
            cx = self._materialize(self.eval_node(args[0]))
            cy = self._materialize(self.eval_node(args[1]))
            d = max(2, self._as_int(args[2], op))
            return pl.rolling_corr(pl.col(cx), pl.col(cy), window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Skew":
            c = self._materialize(self.eval_node(args[0]))
            d = max(3, self._as_int(args[1], op))
            return pl.col(c).rolling_skew(window_size=d, bias=False).over("instrument_id")

        if op == "Ts_Kurt":
            c = self._materialize(self.eval_node(args[0]))
            d = max(4, self._as_int(args[1], op))
            return self._numpy_rolling_per_inst(c, d, _rolling_kurt)

        if op == "Ts_Rank":
            c = self._materialize(self.eval_node(args[0]))
            d = max(2, self._as_int(args[1], op))
            return self._numpy_rolling_per_inst(c, d, _rolling_rank)

        if op == "Ts_ArgMax":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return self._numpy_rolling_per_inst(c, d, _rolling_argmax)

        if op == "Ts_ArgMin":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return self._numpy_rolling_per_inst(c, d, _rolling_argmin)

        if op == "Ts_Product":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return self._numpy_rolling_per_inst(c, d, _rolling_prod)

        if op == "Ts_Count":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            return (pl.col(c) != 0).cast(pl.Float64).rolling_sum(window_size=d, min_samples=1).over("instrument_id")

        if op == "Ts_ZScore":
            c = self._materialize(self.eval_node(args[0]))
            d = max(2, self._as_int(args[1], op))
            m = pl.col(c).rolling_mean(window_size=d, min_samples=d).over("instrument_id")
            s = pl.col(c).rolling_std(window_size=d, min_samples=d).over("instrument_id")
            return pl.when(s > 1e-12).then((pl.col(c) - m) / s).otherwise(None)

        if op == "Ts_Quantile":
            c = self._materialize(self.eval_node(args[0]))
            d = max(1, self._as_int(args[1], op))
            q = min(1.0, max(0.0, self._as_float(args[2], op)))
            return pl.col(c).rolling_quantile(quantile=q, window_size=d, min_samples=d).over("instrument_id")

        if op == "Ts_Mad":
            c = self._materialize(self.eval_node(args[0]))
            d = max(2, self._as_int(args[1], op))
            return self._numpy_rolling_per_inst(c, d, _rolling_mad)

        if op == "Ts_Slope":
            c = self._materialize(self.eval_node(args[0]))
            d = max(2, self._as_int(args[1], op))
            return self._numpy_rolling_per_inst(c, d, _rolling_slope)

        if op == "Ts_Rsi":
            c = self._materialize(self.eval_node(args[0]))
            d = max(2, self._as_int(args[1], op))
            diff_c = self._materialize((pl.col(c) - pl.col(c).shift(1)).over("instrument_id"))
            up_c = self._materialize(pl.when(pl.col(diff_c) > 0).then(pl.col(diff_c)).otherwise(0.0))
            dn_c = self._materialize(pl.when(pl.col(diff_c) < 0).then(-pl.col(diff_c)).otherwise(0.0))
            avg_up = pl.col(up_c).rolling_mean(window_size=d, min_samples=d).over("instrument_id")
            avg_dn = pl.col(dn_c).rolling_mean(window_size=d, min_samples=d).over("instrument_id")
            return pl.when((avg_up + avg_dn) > 1e-12).then(100.0 * avg_up / (avg_up + avg_dn)).otherwise(None)

        # --- Cross-sectional operators ---
        if op in {"Cs_Rank", "Cs_PctRank"}:
            c = self._materialize(self.eval_node(args[0]))
            cnt = pl.col(c).is_finite().sum().over("trade_day")
            rk = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None).rank(method="average").over("trade_day")
            return pl.when(cnt > 1).then((rk - 1.0) / (cnt - 1.0)).when(cnt == 1).then(0.5).otherwise(None)

        if op == "Cs_ZScore":
            c = self._materialize(self.eval_node(args[0]))
            clean = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
            m = clean.mean().over("trade_day")
            s = clean.std().over("trade_day")
            return pl.when(s > 1e-12).then((clean - m) / s).otherwise(None)

        if op == "Cs_Demean":
            c = self._materialize(self.eval_node(args[0]))
            clean = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
            return clean - clean.mean().over("trade_day")

        if op == "Cs_Scale":
            c = self._materialize(self.eval_node(args[0]))
            clean = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
            denom = clean.abs().sum().over("trade_day")
            return pl.when(denom > 1e-12).then(clean / denom).otherwise(None)

        if op == "Cs_Industry_Mean":
            c = self._materialize(self.eval_node(args[0]))
            grp = ["trade_day", "sw_l1_code"] if "sw_l1_code" in self.df.columns else ["trade_day"]
            clean = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
            return clean.mean().over(grp)

        if op == "Cs_Industry_Demean":
            c = self._materialize(self.eval_node(args[0]))
            grp = ["trade_day", "sw_l1_code"] if "sw_l1_code" in self.df.columns else ["trade_day"]
            clean = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
            return clean - clean.mean().over(grp)

        if op == "Cs_Industry_Rank":
            c = self._materialize(self.eval_node(args[0]))
            grp = ["trade_day", "sw_l1_code"] if "sw_l1_code" in self.df.columns else ["trade_day"]
            clean = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
            cnt = clean.is_not_null().sum().over(grp)
            rk = clean.rank(method="average").over(grp)
            return pl.when(cnt > 1).then((rk - 1.0) / (cnt - 1.0)).when(cnt == 1).then(0.5).otherwise(None)

        if op == "Cs_Winsorize":
            c = self._materialize(self.eval_node(args[0]))
            n_mad = self._as_float(args[1], op) if len(args) > 1 else 3.0
            clean = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
            med = clean.median().over("trade_day")
            mad = (clean - med).abs().median().over("trade_day") * 1.4826
            lo = med - n_mad * mad
            hi = med + n_mad * mad
            return pl.when(mad > 1e-12).then(clean.clip(lo, hi)).otherwise(clean)

        if op == "Cs_Quantile":
            c = self._materialize(self.eval_node(args[0]))
            q = min(1.0, max(0.0, self._as_float(args[1], op)))
            clean = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
            return clean.quantile(q).over("trade_day")

        if op == "Cs_FillMedian":
            c = self._materialize(self.eval_node(args[0]))
            clean = pl.when(pl.col(c).is_finite()).then(pl.col(c)).otherwise(None)
            return clean.fill_null(clean.median().over("trade_day"))

        if op == "Cs_Neutralize":
            c = self._materialize(self.eval_node(args[0]))
            return self._cs_neutralize_col(c)

        # --- Diagnostic full-sample operator (intentionally fails lookahead auditor) ---
        if op == "Global_Mean":
            c = self._materialize(self.eval_node(args[0]))
            return pl.col(c) - pl.col(c).mean()

        # --- Math / Elementwise / Conditional operators ---
        if op == "Abs":
            return self.eval_node(args[0]).abs()
        if op == "Log":
            c = self._materialize(self.eval_node(args[0]))
            return pl.when(pl.col(c) > 0).then(pl.col(c).log()).otherwise(None)
        if op == "Log1p":
            c = self._materialize(self.eval_node(args[0]))
            return pl.when(pl.col(c) > -1.0).then(pl.col(c).log1p()).otherwise(None)
        if op == "Exp":
            return self.eval_node(args[0]).clip(-50.0, 50.0).exp()
        if op == "Sqrt":
            c = self._materialize(self.eval_node(args[0]))
            return pl.when(pl.col(c) >= 0).then(pl.col(c).sqrt()).otherwise(None)
        if op == "Sign":
            return self.eval_node(args[0]).sign()
        if op == "Square":
            c = self._materialize(self.eval_node(args[0]))
            return pl.col(c) * pl.col(c)
        if op == "Power":
            return self.eval_node(args[0]).pow(self.eval_node(args[1]))
        if op == "Clip":
            return self.eval_node(args[0]).clip(self._as_float(args[1], op), self._as_float(args[2], op))
        if op == "Max":
            a = self._materialize(self.eval_node(args[0]))
            b = self._materialize(self.eval_node(args[1]))
            return pl.max_horizontal(pl.col(a), pl.col(b))
        if op == "Min":
            a = self._materialize(self.eval_node(args[0]))
            b = self._materialize(self.eval_node(args[1]))
            return pl.min_horizontal(pl.col(a), pl.col(b))
        if op in {"If", "Where"}:
            cond = self._materialize(self.eval_node(args[0]))
            a = self._materialize(self.eval_node(args[1]))
            b = self._materialize(self.eval_node(args[2]))
            return pl.when(pl.col(cond) != 0).then(pl.col(a)).otherwise(pl.col(b))
        if op == "IsNull":
            return self.eval_node(args[0]).is_null().cast(pl.Float64)
        if op == "IsNotNull":
            return self.eval_node(args[0]).is_not_null().cast(pl.Float64)
        if op == "FillNa":
            return self.eval_node(args[0]).fill_null(self._as_float(args[1], op))
        if op == "Coalesce":
            a = self._materialize(self.eval_node(args[0]))
            b = self._materialize(self.eval_node(args[1]))
            return pl.coalesce([pl.col(a), pl.col(b)])
        if op == "Sin":
            return self.eval_node(args[0]).sin()
        if op == "Cos":
            return self.eval_node(args[0]).cos()
        if op == "Tanh":
            return self.eval_node(args[0]).tanh()
        if op == "Floor":
            return self.eval_node(args[0]).floor()
        if op == "Ceil":
            return self.eval_node(args[0]).ceil()
        if op == "Round":
            n_dec = self._as_int(args[1], op) if len(args) > 1 else 0
            return self.eval_node(args[0]).round(n_dec)
        if op == "SafeDiv":
            a = self._materialize(self.eval_node(args[0]))
            b = self._materialize(self.eval_node(args[1]))
            return pl.when(pl.col(b).abs() > 1e-12).then(pl.col(a) / pl.col(b)).otherwise(None)
        if op == "Inv":
            c = self._materialize(self.eval_node(args[0]))
            return pl.when(pl.col(c).abs() > 1e-12).then(1.0 / pl.col(c)).otherwise(None)
        if op == "Neg":
            return -self.eval_node(args[0])

        raise DslSyntaxError(f"Unimplemented operator: {op}")

    def _numpy_rolling_per_inst(self, col_name: str, window: int, fn: Any) -> pl.Expr:
        out_col = self._next_col()
        insts = self.df["instrument_id"].to_numpy()
        vals = self.df[col_name].to_numpy().astype(np.float64, copy=False)
        out = np.full(len(vals), np.nan, dtype=np.float64)
        if len(vals) > 0:
            # df is sorted by (instrument_id, trade_day)
            change_idx = np.flatnonzero(insts[1:] != insts[:-1]) + 1
            starts = np.concatenate(([0], change_idx))
            ends = np.concatenate((change_idx, [len(vals)]))
            for s, e in zip(starts, ends):
                seg = vals[s:e]
                if len(seg) >= window:
                    out[s:e] = fn(seg, window)
        self.df = self.df.with_columns(pl.Series(name=out_col, values=out, dtype=pl.Float64))
        return pl.col(out_col)

    def _cs_neutralize_col(self, col_name: str) -> pl.Expr:
        """Cross-sectional OLS residualization against sw_l1_code dummies + ln(market_cap)."""
        out_col = self._next_col()
        days = self.df["trade_day"].to_numpy()
        y_all = self.df[col_name].to_numpy().astype(np.float64, copy=False)
        has_mc = "market_cap" in self.df.columns
        mc_all = (
            self.df["market_cap"].to_numpy().astype(np.float64, copy=False)
            if has_mc
            else np.full(len(y_all), np.nan)
        )
        has_ind = "sw_l1_code" in self.df.columns
        ind_all = self.df["sw_l1_code"].to_list() if has_ind else [None] * len(y_all)
        res = np.full(len(y_all), np.nan, dtype=np.float64)

        day_indices: dict[str, list[int]] = {}
        for idx, d in enumerate(days):
            day_indices.setdefault(str(d), []).append(idx)

        for idx_list in day_indices.values():
            arr_idx = np.asarray(idx_list, dtype=np.int64)
            y = y_all[arr_idx]
            valid = np.isfinite(y)
            if has_mc:
                mc = mc_all[arr_idx]
                log_mc = np.where(np.isfinite(mc) & (mc > 0), np.log(np.where(mc > 0, mc, 1.0)), np.nan)
                valid = valid & np.isfinite(log_mc)
            else:
                log_mc = None
            if int(valid.sum()) < 5:
                continue
            v_idx = arr_idx[valid]
            yv = y[valid]
            cols_x: list[np.ndarray] = [np.ones(len(yv), dtype=np.float64)]
            if log_mc is not None:
                lmv = log_mc[valid]
                std_lm = float(np.std(lmv))
                if std_lm > 1e-12:
                    cols_x.append((lmv - float(np.mean(lmv))) / std_lm)
            if has_ind:
                inds = [ind_all[i] or "__MISSING__" for i in v_idx]
                uniq = sorted(set(inds))
                if len(uniq) > 1:
                    for u in uniq[1:]:
                        cols_x.append(np.asarray([1.0 if x == u else 0.0 for x in inds], dtype=np.float64))
            X = np.column_stack(cols_x)
            beta, *_ = np.linalg.lstsq(X, yv, rcond=None)
            res[v_idx] = yv - X @ beta

        self.df = self.df.with_columns(pl.Series(name=out_col, values=res, dtype=pl.Float64))
        return pl.col(out_col)


def _rolling_decay(seg: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(seg), np.nan, dtype=np.float64)
    weights = np.arange(1, w + 1, dtype=np.float64)
    w_sum = float(np.sum(weights))
    for i in range(w - 1, len(seg)):
        win = seg[i - w + 1 : i + 1]
        if np.all(np.isfinite(win)):
            out[i] = float(np.dot(win, weights) / w_sum)
    return out


def _rolling_rank(seg: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(seg), np.nan, dtype=np.float64)
    for i in range(w - 1, len(seg)):
        win = seg[i - w + 1 : i + 1]
        cur = win[-1]
        if not np.isfinite(cur):
            continue
        fin = win[np.isfinite(win)]
        if len(fin) < 2:
            continue
        out[i] = (np.sum(fin < cur) + 0.5 * np.sum(fin == cur)) / len(fin)
    return out


def _rolling_argmax(seg: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(seg), np.nan, dtype=np.float64)
    for i in range(w - 1, len(seg)):
        win = seg[i - w + 1 : i + 1]
        if np.all(np.isfinite(win)):
            out[i] = float((w - 1) - int(np.argmax(win)))
    return out


def _rolling_argmin(seg: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(seg), np.nan, dtype=np.float64)
    for i in range(w - 1, len(seg)):
        win = seg[i - w + 1 : i + 1]
        if np.all(np.isfinite(win)):
            out[i] = float((w - 1) - int(np.argmin(win)))
    return out


def _rolling_prod(seg: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(seg), np.nan, dtype=np.float64)
    for i in range(w - 1, len(seg)):
        win = seg[i - w + 1 : i + 1]
        if np.all(np.isfinite(win)):
            out[i] = float(np.prod(win))
    return out


def _rolling_mad(seg: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(seg), np.nan, dtype=np.float64)
    for i in range(w - 1, len(seg)):
        win = seg[i - w + 1 : i + 1]
        if np.all(np.isfinite(win)):
            out[i] = float(np.mean(np.abs(win - np.mean(win))))
    return out


def _rolling_slope(seg: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(seg), np.nan, dtype=np.float64)
    x = np.arange(w, dtype=np.float64)
    xc = x - np.mean(x)
    denom = float(np.dot(xc, xc))
    if denom <= 1e-12:
        return out
    for i in range(w - 1, len(seg)):
        win = seg[i - w + 1 : i + 1]
        if np.all(np.isfinite(win)):
            out[i] = float(np.dot(xc, win - np.mean(win)) / denom)
    return out


def _rolling_kurt(seg: np.ndarray, w: int) -> np.ndarray:
    out = np.full(len(seg), np.nan, dtype=np.float64)
    for i in range(w - 1, len(seg)):
        win = seg[i - w + 1 : i + 1]
        if np.all(np.isfinite(win)):
            m = float(np.mean(win))
            d = win - m
            v = float(np.mean(d * d))
            if v > 1e-18:
                out[i] = float(np.mean(d**4) / (v * v) - 3.0)
    return out


def evaluate_dsl_factor(
    expression: str,
    panel: pl.DataFrame,
) -> pl.DataFrame:
    """Safely parse and evaluate a DSL expression over a PIT panel (zero eval()).

    Returns standardized ``pl.DataFrame(["trade_day", "instrument_id", "raw_value"])``.
    """
    ast_node = parse_dsl(expression)
    if panel.is_empty():
        return pl.DataFrame(
            schema={"trade_day": pl.Utf8, "instrument_id": pl.Utf8, "raw_value": pl.Float64}
        )
    evaluator = _DslEvaluator(panel)
    expr = evaluator.eval_node(ast_node)
    out_col = evaluator._materialize(expr)
    return (
        evaluator.df.select(
            "trade_day",
            "instrument_id",
            pl.when(pl.col(out_col).is_finite())
            .then(pl.col(out_col).cast(pl.Float64))
            .otherwise(None)
            .alias("raw_value"),
        )
        .sort(["trade_day", "instrument_id"])
    )


def list_dsl_operators() -> list[dict[str, str]]:
    """Return metadata catalog of all 60+ built-in DSL operators for frontend autocomplete."""
    return [
        {"name": name, **meta}
        for name, meta in DSL_OPERATOR_CATALOG.items()
        if meta.get("group") != "diagnostic"
    ]

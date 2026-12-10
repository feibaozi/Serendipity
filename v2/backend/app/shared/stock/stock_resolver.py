"""Helpers for resolving A-share stock names and tickers."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, Iterable, List


MANUAL_TICKER_MAP: Dict[str, str] = {
    "兆易创新": "603986",
    "北京兆易创新": "603986",
    "兆易创新科技集团股份有限公司": "603986",
    "韦尔股份": "603501",
    "韦尔": "603501",
    "上海韦尔半导体股份有限公司": "603501",
    "\u946b\u94c2\u80a1\u4efd": "003038",
    "\u6c38\u81fb\u80a1\u4efd": "603381",
    "通威股份": "600438",
    "大全能源": "688303",
    "新特能源": "01799",
    "隆基绿能": "601012",
    "TCL中环": "002129",
    "晶澳科技": "002459",
    "爱旭股份": "600732",
    "钧达股份": "002865",
    "捷佳伟创": "300724",
    "晶科能源": "688223",
    "天合光能": "688599",
    "阿特斯": "688472",
    "阳光电源": "300274",
    "固德威": "688390",
    "锦浪科技": "300763",
    "德业股份": "605117",
    "工业富联": "601138",
    "浪潮信息": "000977",
    "中科曙光": "603019",
    "紫光股份": "000938",
    "中际旭创": "300308",
    "新易盛": "300502",
    "光迅科技": "002281",
    "天孚通信": "300394",
    "沪电股份": "002463",
    "胜宏科技": "300476",
    "深南电路": "002916",
    "鹏鼎控股": "002938",
    "英维克": "002837",
    "申菱环境": "301018",
    "高澜股份": "300499",
    "同飞股份": "300990",
    "麦格米特": "002851",
    "欧陆通": "300870",
    "科华数据": "002335",
    "中恒电气": "002364",
    "金盘科技": "688676",
    "风华高科": "000636",
    "三环集团": "300408",
    "顺络电子": "002138",
    "江海股份": "002484",
    "华特气体": "688268",
    "金宏气体": "688106",
    "凯美特气": "002549",
    "南大光电": "300346",
    "晶瑞电材": "300655",
    "上海新阳": "300236",
    "江丰电子": "300666",
    "有研新材": "600206",
    "安集科技": "688019",
    "鼎龙股份": "300054",
    "中芯国际": "688981",
    "长电科技": "600584",
    "通富微电": "002156",
    "华天科技": "002185",
    "晶方科技": "603005",
}



MANUAL_CODE_NAME_MAP: Dict[str, str] = {
    "000960": "\u9521\u4e1a\u80a1\u4efd",
    "000962": "\u4e1c\u65b9\u94bd\u4e1a",
    "300726": "\u5b8f\u8fbe\u7535\u5b50",
    "600497": "\u9a70\u5b8f\u950c\u9517",
    "688106": "\u91d1\u5b8f\u6c14\u4f53",
    "688146": "\u4e2d\u8239\u7279\u6c14",
    "688268": "\u534e\u7279\u6c14\u4f53",
    "002428": "\u4e91\u5357\u9517\u4e1a",
    "300319": "\u9ea6\u6377\u79d1\u6280",
    "300602": "\u98de\u8363\u8fbe",
    "300811": "\u94c2\u79d1\u65b0\u6750",
    "301511": "\u5fb7\u798f\u79d1\u6280",
    "600110": "\u8bfa\u5fb7\u80a1\u4efd",
    "600703": "\u4e09\u5b89\u5149\u7535",
    "603186": "\u534e\u6b63\u65b0\u6750",
    "603912": "\u4f73\u529b\u56fe",
    "688047": "\u9f99\u82af\u4e2d\u79d1",
    "688123": "\u805a\u8fb0\u80a1\u4efd",
    "688195": "\u817e\u666f\u79d1\u6280",
    "688388": "\u5609\u5143\u79d1\u6280",
    "688515": "\u88d5\u592a\u5fae",
    "688519": "\u5357\u4e9a\u65b0\u6750",
    "000880": "\u6f4d\u67f4\u91cd\u673a",
    "002245": "\u851a\u84dd\u9502\u82af",
    "002340": "\u683c\u6797\u7f8e",
    "002518": "\u79d1\u58eb\u8fbe",
    "002706": "\u826f\u4fe1\u80a1\u4efd",
    "002922": "\u4f0a\u6208\u5c14",
    "300014": "\u4ebf\u7eac\u9502\u80fd",
    "300153": "\u79d1\u6cf0\u7535\u6e90",
}

KNOWN_NON_A_SHARE_NAMES = {
    "广达",
    "超微电脑",
}

OVERSEAS_HINTS = (
    "港股",
    "美股",
    "日股",
    "台股",
    "韩股",
    "香港",
    "美国",
    "日本",
    "台湾",
    "韩国",
    "海外",
    "境外",
    ".HK",
    ".US",
    ".TW",
    ".JP",
    "ADR",
)

_PAREN_PATTERN = re.compile(r"[\(\uff08][^\)\uff09]*[\)\uff09]")
_SPACE_PATTERN = re.compile(r"\s+")


def _decode_literal_escapes(value: str) -> str:
    text = str(value or "")
    if "\\u" not in text and "\\x" not in text:
        return text
    try:
        return text.encode("utf-8").decode("unicode_escape")
    except Exception:
        return text


def is_a_share_code(value: str) -> bool:
    return bool(re.fullmatch(r"\d{6}", str(value or "").strip()))


def normalize_company_name(name: str) -> str:
    clean = _decode_literal_escapes(str(name or ""))
    clean = _PAREN_PATTERN.sub("", clean)
    clean = _SPACE_PATTERN.sub("", clean).strip()
    clean = re.sub(r"(A股|港股|美股|H股)$", "", clean)
    return clean


def _looks_overseas_name(raw_name: str) -> bool:
    raw = _decode_literal_escapes(str(raw_name or ""))
    normalized = normalize_company_name(raw)
    if not normalized:
        return True
    if normalized in KNOWN_NON_A_SHARE_NAMES:
        return True
    upper = raw.upper()
    if any(hint in raw for hint in OVERSEAS_HINTS) or any(hint in upper for hint in (".HK", ".US", ".TW", ".JP", "ADR")):
        return True
    if re.fullmatch(r"[A-Z0-9 ._-]+", normalized.upper()):
        return True
    return False


from app.db.connection import get_project_root


def _repo_root() -> Path:
    return get_project_root()


def _iter_chain_nodes(data: dict) -> Iterable[dict]:
    if data.get("layers"):
        for layer in data.get("layers", []) or []:
            for node in layer.get("nodes", []) or []:
                yield node
        return

    global_chain = ((data.get("structure") or {}).get("global_chain") or {})
    for node in global_chain.get("nodes", []) or []:
        yield node
    for subchain in global_chain.get("children", []) or []:
        for node in subchain.get("nodes", []) or []:
            yield node

    for node in data.get("nodes", []) or []:
        yield node


@lru_cache(maxsize=1)
def _load_chain_name_map() -> Dict[str, str]:
    mapping = dict(MANUAL_TICKER_MAP)
    chains_dir = _repo_root() / "config" / "chains"
    if not chains_dir.exists():
        return mapping

    for path in chains_dir.glob("*.json"):
        try:
            raw = path.read_text(encoding="utf-8")
            raw = re.sub(r"^\s*//.*$", "", raw, flags=re.MULTILINE)
            data = json.loads(raw)
        except Exception:
            continue

        for node in _iter_chain_nodes(data):
            tickers = [str(code).strip() for code in node.get("a_share_tickers", []) or [] if is_a_share_code(code)]
            a_share_names = [normalize_company_name(name) for name in ((node.get("stocks") or {}).get("a_share") or [])]
            supplier_names = [
                normalize_company_name(name)
                for name in node.get("key_suppliers", []) or []
                if not _looks_overseas_name(name)
            ]

            if a_share_names and len(a_share_names) == len(tickers):
                for name, code in zip(a_share_names, tickers):
                    mapping.setdefault(name, code)

            if supplier_names and len(supplier_names) == len(tickers):
                for name, code in zip(supplier_names, tickers):
                    mapping.setdefault(name, code)

    return mapping


@lru_cache(maxsize=1)
def _load_ticker_name_map() -> Dict[str, str]:
    reverse: Dict[str, str] = {}
    for name, code in _load_chain_name_map().items():
        normalized_code = str(code or "").strip()
        normalized_name = normalize_company_name(name)
        if is_a_share_code(normalized_code) and normalized_name and not is_a_share_code(normalized_name):
            reverse.setdefault(normalized_code, normalized_name)
    return reverse


def resolve_a_share_name(code: str) -> str:
    normalized_code = str(code or "").strip()
    if not is_a_share_code(normalized_code):
        return ""
    return _load_ticker_name_map().get(normalized_code) or MANUAL_CODE_NAME_MAP.get(normalized_code, normalized_code)


def resolve_a_share_ticker(name: str) -> str:
    if is_a_share_code(name):
        return str(name).strip()
    clean = normalize_company_name(name)
    if is_a_share_code(clean):
        return clean
    code = _load_chain_name_map().get(clean, "")
    return code if is_a_share_code(code) else ""


def is_resolved_a_share_name(name: str) -> bool:
    return bool(resolve_a_share_ticker(name))


_A_SHARE_CODE_WITH_SUFFIX = re.compile(r"^(\d{6})(?:\.(?:SH|SZ|BJ))?$", re.IGNORECASE)
_A_SHARE_CODE_IN_TEXT = re.compile(r"(?<!\d)(\d{6})(?:\.(?:SH|SZ|BJ))?(?!\d)", re.IGNORECASE)
_A_SHARE_CODE_KEYS = ("stock_code", "code", "ticker", "ts_code", "symbol")
_A_SHARE_NAME_KEYS = ("stock_name", "company_name", "name", "company")
_NON_A_SHARE_MARKERS = ("未上市", "非上市", "无A股", "暂无A股", "N/A", "NA")


def _normalize_a_share_code(value: Any) -> str:
    match = _A_SHARE_CODE_WITH_SUFFIX.fullmatch(str(value or "").strip())
    return match.group(1) if match else ""


def _has_non_a_share_marker(value: Any) -> bool:
    text = _decode_literal_escapes(str(value or "")).strip()
    normalized = normalize_company_name(text)
    return normalized in _NON_A_SHARE_MARKERS or any(marker in normalized for marker in _NON_A_SHARE_MARKERS[:4])


def _mapping_name_without_code(value: Any, code: str) -> str:
    text = _decode_literal_escapes(str(value or "")).strip()
    if not text:
        return ""
    if code:
        text = re.sub(
            rf"(?<!\d){re.escape(code)}(?:\.(?:SH|SZ|BJ))?(?!\d)",
            "",
            text,
            flags=re.IGNORECASE,
        )
    text = re.sub(r"[()\[\]{}<>\uff08\uff09\u3010\u3011]", " ", text)
    return re.sub(r"^[\s,|:/_-]+|[\s,|:/_-]+$", "", text).strip()


def _parse_a_share_mapping_item(item: Any) -> tuple[str, str]:
    """Return ``(company_name, six_digit_code)`` from one mapping item."""
    if isinstance(item, dict):
        code = ""
        for key in _A_SHARE_CODE_KEYS:
            code = _normalize_a_share_code(item.get(key))
            if code:
                break
        name = ""
        for key in _A_SHARE_NAME_KEYS:
            value = item.get(key)
            if value not in (None, "", []):
                name = _mapping_name_without_code(value, code)
                if name:
                    break
        if not code and len(item) == 1:
            key, value = next(iter(item.items()))
            code = _normalize_a_share_code(key)
            name = _mapping_name_without_code(value, code)
        return name, code

    if isinstance(item, (list, tuple)) and len(item) == 2:
        first_code = _normalize_a_share_code(item[0])
        second_code = _normalize_a_share_code(item[1])
        if first_code:
            return _mapping_name_without_code(item[1], first_code), first_code
        if second_code:
            return _mapping_name_without_code(item[0], second_code), second_code

    text = _decode_literal_escapes(str(item or "")).strip()
    code_match = _A_SHARE_CODE_IN_TEXT.search(text)
    code = _normalize_a_share_code(code_match.group(0)) if code_match else ""
    return _mapping_name_without_code(text, code), code


def _mapping_items(value: Any) -> list[Any]:
    if value in (None, "", []):
        return []
    if isinstance(value, list):
        return list(value)
    if isinstance(value, dict):
        return [{"code": key, "name": item} for key, item in value.items()]
    return [value]


def normalize_a_share_mapping_node(node: dict[str, Any]) -> dict[str, Any]:
    """Normalize trusted code/name evidence into the canonical node shape.

    New-domain generation is strict about the persisted shape, but LLMs may
    express the same evidence as objects or strings such as ``600887 伊利股份``.
    This boundary parser only uses supplied values or the existing local stock
    resolver; unresolved evidence is left untouched so the creation gate still
    blocks it instead of inventing a mapping.
    """
    if not isinstance(node, dict):
        return node

    raw_stocks = node.get("stocks")
    stocks = dict(raw_stocks) if isinstance(raw_stocks, dict) else {}
    flat_stock_values: dict[str, Any] = {}
    for bucket in ("a_share", "overseas", "non_a_share"):
        flat_key = f"stocks.{bucket}"
        if flat_key not in node:
            continue
        flat_stock_values[bucket] = node[flat_key]
        if bucket not in stocks or stocks.get(bucket) in (None, "", []):
            stocks[bucket] = node[flat_key]

    if isinstance(raw_stocks, dict):
        raw_a_share = stocks.get("a_share")
    else:
        raw_a_share = raw_stocks if raw_stocks not in (None, "", []) else stocks.get("a_share")
    raw_a_share_items = _mapping_items(raw_a_share)
    name_records = [_parse_a_share_mapping_item(item) for item in raw_a_share_items]
    raw_ticker_items = _mapping_items(node.get("a_share_tickers"))
    ticker_records = [_parse_a_share_mapping_item(item) for item in raw_ticker_items]

    if not name_records and not ticker_records:
        if not flat_stock_values:
            return dict(node)
        normalized = dict(node)
        normalized["stocks"] = stocks
        for bucket in flat_stock_values:
            normalized.pop(f"stocks.{bucket}", None)
        return normalized

    ticker_codes_by_index = [code for _, code in ticker_records]
    ticker_names_by_index = [name for name, _ in ticker_records]
    pairs: list[tuple[str, str]] = []
    used_codes: set[str] = set()
    used_name_indexes: set[int] = set()
    unresolved_names = 0
    unresolved_ticker_items = sum(
        1
        for item, (_, code) in zip(raw_ticker_items, ticker_records)
        if str(item or "").strip() and not code and not _has_non_a_share_marker(item)
    )
    overseas_names: list[str] = []
    non_a_share_names: list[str] = []

    def add_pair(name: str, code: str) -> bool:
        clean_name = _mapping_name_without_code(name, code)
        clean_code = _normalize_a_share_code(code)
        if not clean_code or not clean_name or _looks_overseas_name(clean_name):
            return False
        if clean_code in used_codes:
            return True
        pairs.append((clean_name, clean_code))
        used_codes.add(clean_code)
        return True

    for index, (name, embedded_code) in enumerate(name_records):
        raw_name_item = raw_a_share_items[index] if index < len(raw_a_share_items) else name
        raw_ticker_item = raw_ticker_items[index] if index < len(raw_ticker_items) else ""
        code = embedded_code or (ticker_codes_by_index[index] if index < len(ticker_codes_by_index) else "")
        name = name or (ticker_names_by_index[index] if index < len(ticker_names_by_index) else "")
        if _has_non_a_share_marker(raw_name_item) or _has_non_a_share_marker(raw_ticker_item):
            non_a_share_name = name or _mapping_name_without_code(raw_name_item, code)
            if non_a_share_name and not _has_non_a_share_marker(non_a_share_name):
                if non_a_share_name not in non_a_share_names:
                    non_a_share_names.append(non_a_share_name)
            used_name_indexes.add(index)
            continue
        if code and not name:
            resolved_name = resolve_a_share_name(code)
            if resolved_name != code:
                name = resolved_name
        if name and not code:
            code = resolve_a_share_ticker(name)
        if _looks_overseas_name(name):
            raw_item = raw_a_share_items[index] if index < len(raw_a_share_items) else name
            if isinstance(raw_item, dict):
                raw_item = next(
                    (raw_item.get(key) for key in _A_SHARE_NAME_KEYS if raw_item.get(key) not in (None, "", [])),
                    name,
                )
            overseas_name = str(raw_item or name).strip()
            if overseas_name and overseas_name not in overseas_names:
                overseas_names.append(overseas_name)
            used_name_indexes.add(index)
            continue
        if add_pair(name, code):
            used_name_indexes.add(index)
        elif name:
            unresolved_names += 1

    unresolved_codes = unresolved_ticker_items
    for index, (ticker_name, code) in enumerate(ticker_records):
        if not code and index < len(raw_ticker_items) and _has_non_a_share_marker(raw_ticker_items[index]):
            continue
        if code in used_codes:
            continue
        name = ticker_name
        if not name:
            resolved_name = resolve_a_share_name(code)
            if resolved_name != code:
                name = resolved_name
        if not add_pair(name, code):
            unresolved_codes += 1

    for index, (name, code) in enumerate(name_records):
        if index in used_name_indexes or not name or _looks_overseas_name(name):
            continue
        if not code:
            code = resolve_a_share_ticker(name)
        if not add_pair(name, code):
            unresolved_names += 1

    if not pairs or unresolved_names or unresolved_codes:
        return dict(node)

    normalized = dict(node)
    stocks["a_share"] = [name for name, _ in pairs]
    stocks["overseas"] = list(dict.fromkeys(list(stocks.get("overseas") or []) + overseas_names))
    stocks["non_a_share"] = list(dict.fromkeys(list(stocks.get("non_a_share") or []) + non_a_share_names))
    normalized["stocks"] = stocks
    normalized["a_share_tickers"] = [code for _, code in pairs]
    for bucket in flat_stock_values:
        normalized.pop(f"stocks.{bucket}", None)
    return normalized


def normalize_a_share_mapping_chain(chain_data: dict[str, Any]) -> dict[str, Any]:
    """Normalize every node in a standard ``layers`` chain without side effects."""
    if not isinstance(chain_data, dict):
        return chain_data
    normalized = dict(chain_data)
    if isinstance(chain_data.get("layers"), list):
        normalized["layers"] = []
        for layer in chain_data["layers"]:
            if not isinstance(layer, dict):
                normalized["layers"].append(layer)
                continue
            current = dict(layer)
            current["nodes"] = [
                normalize_a_share_mapping_node(node) if isinstance(node, dict) else node
                for node in (layer.get("nodes") or [])
            ]
            normalized["layers"].append(current)
    return normalized


def build_a_share_records_for_node(node: dict) -> List[dict]:
    records: List[dict] = []
    seen = set()

    def add_record(stock_name: str, stock_code: str, source: str) -> None:
        normalized_name = normalize_company_name(stock_name)
        normalized_code = str(stock_code or "").strip()
        key = normalized_code or normalized_name
        if not key or key in seen:
            return
        seen.add(key)
        records.append({
            "stock_name": normalized_name or str(stock_name or "").strip(),
            "stock_code": normalized_code,
            "source": source,
        })

    for name in ((node.get("stocks") or {}).get("a_share") or []):
        add_record(name, resolve_a_share_ticker(name), "stocks.a_share")

    for name in node.get("key_suppliers", []) or []:
        code = resolve_a_share_ticker(name)
        if code:
            add_record(name, code, "key_suppliers")

    for code in node.get("a_share_tickers", []) or []:
        code = str(code or "").strip()
        if is_a_share_code(code):
            add_record(resolve_a_share_name(code), code, "a_share_tickers")

    return records

"""Chain JSON loader for config/chains/*.json."""

import json
import re
from pathlib import Path
from typing import List, Dict, Optional

from core.stock.stock_resolver import build_a_share_records_for_node
from utils.logger import logger


class ChainLoader:
    """Load and query chain definitions."""

    def __init__(self, chains_dir: str = "config/chains"):
        self._chains_dir = Path(chains_dir)
        self._cache: Dict[str, dict] = {}

    def load(self, chain_id: str) -> dict:
        """Load one chain, accepting either filename stem or internal chain_id."""
        if chain_id in self._cache:
            return self._cache[chain_id]

        json_path = self._resolve_chain_path(chain_id)
        if not json_path:
            raise FileNotFoundError(f"Chain file not found: {self._chains_dir / f'{chain_id}.json'}")

        data = self._read_json(json_path)
        cache_keys = {chain_id, json_path.stem, str(data.get("chain_id", "")).strip()}
        for key in cache_keys:
            if key:
                self._cache[key] = data
        logger.info(f"Loaded chain: {data.get('chain_name', chain_id)} ({len(self._get_all_nodes(data))} nodes)")
        return data

    def _resolve_chain_path(self, chain_id: str) -> Optional[Path]:
        normalized = str(chain_id).replace("chains/", "").replace(".json", "")
        direct = self._chains_dir / f"{normalized}.json"
        if direct.exists():
            return direct
        for f in self._chains_dir.glob("*.json"):
            try:
                data = self._read_json(f)
            except Exception:
                continue
            if data.get("chain_id") == normalized:
                return f
        return None

    def _read_json(self, path: Path) -> dict:
        raw = path.read_text(encoding="utf-8")
        raw = re.sub(r"^\s*//.*$", "", raw, flags=re.MULTILINE)
        return json.loads(raw)

    def list_available(self) -> List[dict]:
        """List available chains."""
        chains = []
        for f in self._chains_dir.glob("*.json"):
            try:
                data = self._read_json(f)
                chains.append({
                    "chain_id": data.get("chain_id", f.stem),
                    "chain_name": data.get("chain_name", f.stem),
                    "root_product": data.get("root_product", ""),
                    "node_count": len(self._get_all_nodes(data)),
                })
            except Exception:
                pass
        return chains

    def get_bottleneck_nodes(self, chain_id: str) -> List[dict]:
        """Return nodes with supply_data for bottleneck scoring."""
        data = self.load(chain_id)
        nodes = []
        for node in self._get_all_nodes(data):
            if node.get("supply_data"):
                sd = node["supply_data"]
                gs = node.get("global_supply", {})
                nodes.append({
                    "id": node["id"],
                    "name": node["name"],
                    "key_suppliers": node.get("key_suppliers", []),
                    "supply_gap_pct": pd_to_float(sd.get("supply_gap_pct", 0)),
                    "expansion_cycle_months": pd_to_float(sd.get("expansion_cycle_months", 0)),
                    "price_change_6m": pd_to_float(sd.get("price_change_6m", 0)),
                    "domestic_substitution_rate": pd_to_float(sd.get("domestic_substitution_rate", "100")),
                    "import_dependency": pd_to_float(gs.get("china_import_dependency", sd.get("china_import_dependency", "0"))),
                    "supplier_concentration": pd_to_float(sd.get("supplier_concentration", 0.5)),
                    "sanctions_risk": parse_bool(sd.get("sanctions_risk", False)),
                })
        return nodes

    def get_flat_node_list(self, chain_id: str) -> List[dict]:
        """Return a flat list of chain nodes."""
        return self._get_all_nodes(self.load(chain_id))

    def get_a_share_records_for_node(self, chain_id: str, node_id: str) -> List[dict]:
        """Return resolved A-share stock records for one node."""
        data = self.load(chain_id)
        for node in self._get_all_nodes(data):
            if node["id"] == node_id:
                return build_a_share_records_for_node(node)
        return []

    def get_chain_a_share_tickers(self, chain_id: str) -> List[str]:
        """Return deduplicated A-share tickers referenced by a chain."""
        tickers = []
        seen = set()
        for node in self.get_flat_node_list(chain_id):
            for record in build_a_share_records_for_node(node):
                code = str(record.get("stock_code", "")).strip()
                if code and code not in seen:
                    seen.add(code)
                    tickers.append(code)
        return tickers

    def _get_all_nodes(self, data: dict) -> List[dict]:
        """Support legacy layers/nodes and v2 structure.global_chain chain JSON."""
        nodes = []
        if data.get("layers"):
            for layer in data.get("layers", []):
                for node in layer.get("nodes", []):
                    payload = dict(node)
                    payload["id"] = payload.get("id") or payload.get("node_id") or payload.get("name")
                    nodes.append({
                        "layer": layer.get("name", ""),
                        **payload,
                    })
            return nodes

        global_chain = ((data.get("structure") or {}).get("global_chain") or {})
        if global_chain.get("children"):
            for subchain in global_chain.get("children", []) or []:
                layer_name = subchain.get("name") or subchain.get("sub_chain_id") or ""
                for node in subchain.get("nodes", []) or []:
                    payload = dict(node)
                    payload["id"] = payload.get("id") or payload.get("node_id") or payload.get("name")
                    payload.setdefault("parent", subchain.get("sub_chain_id") or subchain.get("id"))
                    nodes.append({
                        "layer": layer_name,
                        **payload,
                    })
            return nodes

        for node in data.get("nodes", []):
            payload = dict(node)
            payload["id"] = payload.get("id") or payload.get("node_id") or payload.get("name")
            nodes.append({
                "layer": data.get("root_product", data.get("chain_name", "")),
                **payload,
            })
        return nodes

    def get_suppliers_for_node(self, chain_id: str, node_id: str) -> List[str]:
        """Return supplier names for a node."""
        data = self.load(chain_id)
        for node in self._get_all_nodes(data):
            if node["id"] == node_id:
                if node.get("key_suppliers"):
                    return node.get("key_suppliers", [])
                stocks = node.get("stocks", {}) or {}
                suppliers = list(stocks.get("a_share", []) or []) + list(stocks.get("overseas", []) or [])
                if suppliers:
                    return suppliers
                return [record["stock_name"] for record in build_a_share_records_for_node(node)]
        return []


def parse_bool(val) -> bool:
    """Convert common truthy values to bool."""
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.lower() in ("true", "yes", "1")
    return bool(val)


def pd_to_float(val) -> float:
    """Convert numeric strings, including percentages, to float."""
    if isinstance(val, (int, float)):
        return float(val)
    if isinstance(val, str):
        val = val.replace("%", "").replace("+", "").replace("<", "").replace(">", "").strip()
        try:
            return float(val)
        except ValueError:
            return 0.0
    return 0.0


_loader: Optional[ChainLoader] = None


def get_chain_loader() -> ChainLoader:
    global _loader
    if _loader is None:
        _loader = ChainLoader()
    return _loader

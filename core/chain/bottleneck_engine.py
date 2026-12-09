"""产业链瓶颈识别引擎 — 纯函数，领域自适应维度"""

from typing import List, Dict
from datetime import date
from data.models import BottleneckScore
from core.domain.domain_loader import DomainConfig


def score_bottleneck(
    node_id: str,
    node_name: str,
    theme_name: str,
    supply_gap_pct: float,          # 供需缺口百分比
    expansion_cycle_months: int,     # 扩产周期(月)
    price_change_6m: float,          # 近6月价格涨幅(%)
    domestic_substitution_rate: float,  # 国产化率(%)
    import_dependency: float,        # 进口依赖度(%)
    supplier_concentration: float,   # 来源国集中度(0-1)
    sanctions_risk: bool,            # 是否有制裁风险
    config: DomainConfig,
) -> BottleneckScore:
    """
    瓶颈评分。维度从 DomainConfig 动态读取，不同领域可配置不同维度。

    通用维度池:
      - supply_rigidity: 供需缺口 + 扩产周期
      - demand_explosion: 需求增速
      - price_signal: 价格涨幅
      - supply_security: 进口依赖 + 来源集中 + 制裁风险
      - domestic_substitution: 国产化率
    """
    dims = {str(d.name).strip().replace(" ", "_"): d.weight for d in config.bottleneck_dimensions}
    breakdown = {}

    # 供给刚性
    if 'supply_rigidity' in dims:
        gap_score = min(supply_gap_pct / 70 * 20, 20)
        cycle_score = min(expansion_cycle_months / 24 * 15, 15)
        breakdown['supply_rigidity'] = round(gap_score + cycle_score, 1)

    # 需求爆发力
    if 'demand_explosion' in dims:
        breakdown['demand_explosion'] = min(supply_gap_pct / 100 * 30, 30)

    # 价格信号
    if 'price_signal' in dims:
        breakdown['price_signal'] = min(max(price_change_6m / 300 * 25, 0), 25)

    # 供应链安全
    if 'supply_security' in dims:
        import_score = min(import_dependency / 100 * 10, 10)
        conc_score = min(supplier_concentration * 8, 8)
        sanction_score = 7 if sanctions_risk else 0
        breakdown['supply_security'] = round(import_score + conc_score + sanction_score, 1)

    # 国产替代
    if 'domestic_substitution' in dims:
        breakdown['domestic_substitution'] = max(10 - domestic_substitution_rate / 10, 0)

    # 加权总分
    total = 0.0
    for dim_name, weight in dims.items():
        if dim_name in breakdown:
            total += breakdown[dim_name] * weight

    return BottleneckScore(
        date=date.today(),
        domain_id=config.id,
        theme_name=theme_name,
        node_id=node_id,
        node_name=node_name,
        total_score=round(total, 1),
        score_breakdown=breakdown,
        supply_gap_pct=supply_gap_pct,
        rank_position=0,
    )


def _as_float(value, default: float = 0.0) -> float:
    if value is None or value == "":
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "y", "?", "?", "?"}
    return False


def _extract_supply_metrics(node: Dict) -> Dict:
    """Normalize legacy top-level fields and modern supply_data into scoring inputs."""
    supply_data = node.get("supply_data") if isinstance(node.get("supply_data"), dict) else {}

    def pick(key: str, default=0):
        return node.get(key, supply_data.get(key, default))

    return {
        "supply_gap_pct": _as_float(pick("supply_gap_pct", 0)),
        "expansion_cycle_months": int(_as_float(pick("expansion_cycle_months", 0))),
        "price_change_6m": _as_float(pick("price_change_6m", 0)),
        "domestic_substitution_rate": _as_float(pick("domestic_substitution_rate", 100), 100),
        "import_dependency": _as_float(pick("import_dependency", 0)),
        "supplier_concentration": _as_float(pick("supplier_concentration", 0)),
        "sanctions_risk": _as_bool(pick("sanctions_risk", False)),
    }


def score_chain(
    chain_data: List[dict],
    theme_name: str,
    config: DomainConfig,
) -> List[BottleneckScore]:
    """对产业链所有节点进行瓶颈评分并排序"""
    scores = []
    for node in chain_data:
        metrics = _extract_supply_metrics(node)
        s = score_bottleneck(
            node_id=node.get('id', ''),
            node_name=node.get('name', ''),
            theme_name=theme_name,
            **metrics,
            config=config,
        )
        scores.append(s)
    scores.sort(key=lambda s: s.total_score, reverse=True)
    for i, s in enumerate(scores):
        s.rank_position = i + 1
    return scores


if __name__ == '__main__':
    from core.domain.domain_loader import load_domain
    from core.pipeline import resolve_domain_id
    config = load_domain(resolve_domain_id(None))
    test_node = {
        'id': 'inp_substrate', 'name': '磷化铟(InP)衬底',
        'supply_gap_pct': 70, 'expansion_cycle_months': 20,
        'price_change_6m': 280, 'domestic_substitution_rate': 10,
        'import_dependency': 85, 'supplier_concentration': 0.7,
        'sanctions_risk': True,
    }
    score = score_bottleneck(**test_node, theme_name='光通信', config=config)
    print(f'{score.node_name}: {score.total_score} (breakdown: {score.score_breakdown})')

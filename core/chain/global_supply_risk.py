"""全球供应链风险分析 —— 进口依赖度+来源国集中度+制裁风险"""
from typing import List, Dict

def analyze_supply_risk(node_name: str, import_dependency: float, supplier_concentration: float, sanctions_risk: bool, capacity_by_country: Dict[str, str] = None) -> dict:
    """分析单个节点的全球供应链风险等级"""
    risk_score = 0
    if import_dependency > 80: risk_score += 40
    elif import_dependency > 50: risk_score += 25
    elif import_dependency > 20: risk_score += 10
    if supplier_concentration > 0.7: risk_score += 35
    elif supplier_concentration > 0.4: risk_score += 20
    if sanctions_risk: risk_score += 25
    level = 'extreme' if risk_score >= 70 else ('high' if risk_score >= 45 else ('medium' if risk_score >= 20 else 'low'))
    result = {'node': node_name, 'risk_score': risk_score, 'risk_level': level, 'import_dependency': import_dependency, 'supplier_concentration': supplier_concentration, 'sanctions_risk': sanctions_risk}
    if capacity_by_country: result['capacity_by_country'] = capacity_by_country
    return result

def rank_supply_risks(nodes: List[dict]) -> List[dict]:
    """对多个节点的供应链风险进行排序"""
    results = [analyze_supply_risk(**n) for n in nodes]
    return sorted(results, key=lambda r: r['risk_score'], reverse=True)

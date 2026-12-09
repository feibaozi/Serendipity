"""LLM 成本追踪"""

from datetime import datetime
from typing import Dict, List


class CostTracker:
    def __init__(self, monthly_budget_cny: float = 30):
        self.monthly_budget = monthly_budget_cny
        self.calls: List[Dict] = []

    def record(self, task_id: str, model_id: str, tokens_in: int, tokens_out: int, cost: float):
        self.calls.append({
            'timestamp': datetime.now().isoformat(),
            'task_id': task_id,
            'model_id': model_id,
            'tokens_in': tokens_in,
            'tokens_out': tokens_out,
            'cost': cost,
        })

    def month_total(self) -> float:
        """本月累计费用"""
        return round(sum(c['cost'] for c in self.calls), 4)

    def month_remaining(self) -> float:
        return round(self.monthly_budget - self.month_total(), 2)

    def is_over_budget(self) -> bool:
        return self.month_total() >= self.monthly_budget

    def summary(self) -> dict:
        """费用摘要"""
        by_task = {}
        for c in self.calls:
            t = c['task_id']
            if t not in by_task:
                by_task[t] = 0.0
            by_task[t] += c['cost']

        return {
            'total': self.month_total(),
            'remaining': self.month_remaining(),
            'budget': self.monthly_budget,
            'usage_pct': round(self.month_total() / max(self.monthly_budget, 0.01) * 100, 1),
            'by_task': {k: round(v, 4) for k, v in sorted(by_task.items(), key=lambda x: -x[1])},
            'call_count': len(self.calls),
        }

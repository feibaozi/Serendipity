"""任务-模型兼容性检测器"""

import yaml
from pathlib import Path
from typing import List, Dict

from app.db.connection import get_project_root

# ── YAML 缓存避免重复读盘 ──
_task_registry_cache: Dict = None
_model_registry_cache: Dict = None
PROJECT_ROOT = get_project_root()


def _resolve_config_path(path: str) -> Path:
    config_path = Path(path)
    if config_path.is_absolute():
        return config_path
    return PROJECT_ROOT / config_path


def load_task_registry(path: str = "config/task_registry.yaml") -> Dict:
    global _task_registry_cache
    if _task_registry_cache is None:
        raw = yaml.safe_load(_resolve_config_path(path).read_text(encoding="utf-8"))
        _task_registry_cache = raw.get('tasks', {})
    return _task_registry_cache


def load_model_registry(path: str = "config/llm_routing.yaml") -> Dict:
    global _model_registry_cache
    if _model_registry_cache is None:
        raw = yaml.safe_load(_resolve_config_path(path).read_text(encoding="utf-8"))
        _model_registry_cache = raw.get('available_models', {})
    return _model_registry_cache


def check_compatibility(task_id: str, model_id: str) -> List[str]:
    """检查任务与模型的兼容性, 返回警告列表"""
    tasks = load_task_registry()
    models = load_model_registry()

    task = tasks.get(task_id, {})
    model = models.get(model_id, {})

    if not task or not model:
        return [f"Unknown task({task_id}) or model({model_id})"]

    warnings = []
    req = task.get('requirements', {})

    # CTX-01: 上下文不足
    ctx_min = req.get('context_min', 0)
    ctx_model = model.get('context_window', 0)
    if ctx_min > ctx_model * 0.8:
        warnings.append(f"CRITICAL: Context too small (need {ctx_min}, model has {ctx_model})")

    # REA-01: 推理不足
    if req.get('reasoning') == 'high' and not model.get('supports_reasoning'):
        warnings.append("WARNING: Task needs reasoning but model doesn't support it")

    # LANG-01: 中文不足
    lang_quality = model.get('language_quality', {})
    if req.get('language') == 'zh' and lang_quality.get('zh', 5) < 3:
        warnings.append(f"WARNING: Chinese quality low ({lang_quality.get('zh')}/5)")

    # JSON-01: JSON 模式缺失
    if req.get('output_format') == 'json' and not model.get('supports_json_mode'):
        warnings.append("WARNING: Model lacks JSON mode support")

    return warnings if warnings else ["OK"]


def get_auto_excluded_models(task_id: str) -> List[str]:
    """返回此任务应自动灰显（不可选）的模型列表"""
    tasks = load_task_registry()
    models = load_model_registry()

    task = tasks.get(task_id, {})
    if not task:
        return list(models.keys())

    excluded = []
    req = task.get('requirements', {})

    for model_id, model in models.items():
        # Hard exclusions
        if req.get('context_min', 0) > model.get('context_window', 0):
            excluded.append(model_id)
            continue
        if req.get('reasoning') == 'high' and not model.get('supports_reasoning'):
            excluded.append(model_id)
            continue
        if req.get('language') == 'zh' and model.get('language_quality', {}).get('zh', 5) < 3:
            excluded.append(model_id)
            continue

    return excluded


if __name__ == '__main__':
    for task_id in ['L1_news_nlp', 'L7_supply_chain', 'L9_earnings_call']:
        print(f"\n{task_id}:")
        for model in ['deepseek-flash', 'glm-4.7-flash']:
            result = check_compatibility(task_id, model)
            print(f"  vs {model}: {result}")
        excluded = get_auto_excluded_models(task_id)
        if excluded:
            print(f"  Auto-excluded: {excluded}")

from __future__ import annotations

import sys
from pathlib import Path


def load_shared_router():
    project_root = Path(__file__).resolve().parents[4]
    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))
    from app.shared.llm.llm_gateway import LLMGateway
    from app.shared.llm.task_router import LLMTask, llm_error_label
    from app.llm.task_router import V2LLMTaskRouter

    config_path = project_root / "config" / "llm_routing.yaml"

    def build_router() -> V2LLMTaskRouter:
        gateway = LLMGateway(config_path=str(config_path))
        return V2LLMTaskRouter(gateway=gateway, config_path=str(config_path))

    return LLMTask, build_router, llm_error_label


def friendly_error(category: str) -> str:
    messages = {
        "policy_rejected": "当前请求未通过模型安全校验，请改为请求事实整理、风险边界或后续观察点。",
        "parameter_unsupported": "当前模型不支持本次调用参数，已记录模型兼容性问题。",
        "account_unavailable": "当前模型账户或订阅不可用，请在「系统管理 → 任务路由与槽位体检」检查 LLM 凭证状态。",
        "authentication_failed": "当前模型凭证不可用，请检查 LLM 配置。",
        "rate_limited": "当前模型请求频率受限，请稍后重试。",
        "timeout": "当前模型响应超时，请稍后重试。",
        "network_error": "当前模型暂时无法连接，请稍后重试。",
        "compatibility": "当前模型与该任务不兼容，已按路由处理。",
        "empty_response": "当前模型返回了空内容，请稍后重试。",
        "output_truncated": "模型达到本次输出上限，报告未保存；请先核对生成预算。",
        "incomplete_response": "模型未正常结束，报告未保存；请先核对调用回执。",
        "invalid_report": "当前模型返回的复盘内容不完整；本次结果未保存。",
    }
    return messages.get(category, "当前模型暂时不可用，请稍后重试。")


__all__ = ["friendly_error", "load_shared_router"]

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

_PROJECT_ROOT = Path(__file__).resolve().parents[5]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.shared.llm.task_router import LLMTask


@dataclass(frozen=True)
class PromptContract:
    task_type: str
    prompt_version: str
    schema_version: str
    system_prompt: str
    input_fields: tuple[str, ...]
    output_schema: dict[str, Any]
    forbidden_output: tuple[str, ...]
    max_text_chars: int
    model: dict[str, Any]
    failure_policy: str


_LEGACY_TASK_TYPES = (
    "L0a_domain_wizard",
    "L0b_preview_chat",
    "L0b_v2_data_source_audit_smoke",
    "L1_exception_evidence_review",
    "L5_research_event_report",
    "L5_daily_brief_comment",
)
_PROMPT_DIR = Path(__file__).resolve().parent
_CACHE: dict[str, PromptContract] | None = None


def _contract_from_dict(data: dict[str, Any], *, source: str) -> PromptContract:
    required = (
        "task_type",
        "prompt_version",
        "schema_version",
        "system_prompt",
        "input_fields",
        "output_schema",
        "forbidden_output",
        "max_text_chars",
        "model",
        "failure_policy",
    )
    missing = [field for field in required if data.get(field) in (None, "")]
    if missing:
        raise ValueError(f"Prompt contract {source} missing fields: {', '.join(missing)}")
    task_type = str(data["task_type"]).strip()
    prompt_version = str(data["prompt_version"]).strip()
    schema_version = str(data["schema_version"]).strip()
    max_text_chars = int(data["max_text_chars"])
    if max_text_chars <= 0:
        raise ValueError(f"Prompt contract {source} max_text_chars must be positive")
    output_schema = data["output_schema"]
    if not isinstance(output_schema, dict) or output_schema.get("type") != "object":
        raise ValueError(f"Prompt contract {source} output_schema must be an object schema")
    input_fields = tuple(str(item).strip() for item in data["input_fields"] if str(item).strip())
    forbidden_output = tuple(str(item).strip() for item in data["forbidden_output"] if str(item).strip())
    return PromptContract(
        task_type=task_type,
        prompt_version=prompt_version,
        schema_version=schema_version,
        system_prompt=str(data["system_prompt"]).strip(),
        input_fields=input_fields,
        output_schema=output_schema,
        forbidden_output=forbidden_output,
        max_text_chars=max_text_chars,
        model=dict(data["model"] or {}),
        failure_policy=str(data["failure_policy"]).strip(),
    )


def _load_contracts() -> dict[str, PromptContract]:
    contracts: dict[str, PromptContract] = {}
    for path in sorted(_PROMPT_DIR.glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Prompt contract must be an object: {path}")
        contract = _contract_from_dict(data, source=str(path))
        if contract.task_type in contracts:
            raise ValueError(f"Duplicate Prompt contract: {contract.task_type}")
        contracts[contract.task_type] = contract

    # Existing V2 consumers are deliberately registered as legacy contracts in
    # this slice. Their current prompt text and response behavior remain intact;
    # future text tasks must ship a versioned JSON contract before use.
    for task_type in _LEGACY_TASK_TYPES:
        contracts.setdefault(
            task_type,
            PromptContract(
                task_type=task_type,
                prompt_version="legacy",
                schema_version="legacy",
                system_prompt="Existing V2 task contract; prompt body remains owned by its consumer.",
                input_fields=(),
                output_schema={"type": "object"},
                forbidden_output=(),
                max_text_chars=200000,
                model={},
                failure_policy="preserve_existing_behavior",
            ),
        )
    return contracts


def _contracts() -> dict[str, PromptContract]:
    global _CACHE
    if _CACHE is None:
        _CACHE = _load_contracts()
    return _CACHE


def get_prompt_contract(task_type: str) -> PromptContract:
    key = str(task_type or "").strip()
    if not key:
        raise ValueError("task_type is required")
    contract = _contracts().get(key)
    if contract is None:
        raise ValueError(f"Unregistered V2 LLM task type: {key}")
    return contract


def bind_task_contract(task: LLMTask) -> LLMTask:
    """Attach the registered version pair before payload hashing and routing."""
    contract = get_prompt_contract(task.task_type)
    prompt_version = str(task.prompt_version or "legacy")
    schema_version = str(task.schema_version or "legacy")
    if prompt_version not in {"legacy", contract.prompt_version}:
        raise ValueError(
            f"Prompt version mismatch for {task.task_type}: {prompt_version} != {contract.prompt_version}"
        )
    # An explicit schema version is an intentional cache/schema bump. The
    # registry still supplies the default for a legacy task, while allowing a
    # caller to run a newly staged schema before its registry file is promoted.
    if prompt_version == "legacy" and contract.prompt_version != "legacy":
        prompt_version = contract.prompt_version
    if schema_version == "legacy" and contract.schema_version != "legacy":
        schema_version = contract.schema_version
    if prompt_version == task.prompt_version and schema_version == task.schema_version:
        return task
    return replace(task, prompt_version=prompt_version, schema_version=schema_version)


__all__ = ["PromptContract", "bind_task_contract", "get_prompt_contract"]

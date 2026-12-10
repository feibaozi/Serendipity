import pytest

from app.llm.prompts import bind_task_contract, get_prompt_contract
from app.llm.task_router import LLMTask


def test_all_new_text_tasks_have_complete_contracts():
    for task_type in (
        "source_extract_v1",
        "entity_link_v1",
        "news_object_match_v1",
        "event_normalize_v1",
        "impact_mechanism_v1",
        "text_signal_extract_v1",
        "object_identity_resolve_v1",
    ):
        contract = get_prompt_contract(task_type)
        if task_type == "impact_mechanism_v1":
            assert contract.prompt_version == "impact_mechanism_v6"
            assert contract.schema_version == "impact_mechanism_schema_v2"
        elif task_type == "news_object_match_v1":
            assert contract.prompt_version == "news_object_match_v3"
            assert contract.schema_version == "news_object_match_schema_v2"
        elif task_type == "object_identity_resolve_v1":
            assert contract.prompt_version == "object_identity_resolve_v3"
            assert contract.schema_version == "object_identity_resolve_schema_v1"
        else:
            assert contract.prompt_version == task_type
            assert contract.schema_version.endswith("_v1")
        assert contract.output_schema["type"] == "object"
        assert contract.max_text_chars > 0

    impact_contract = get_prompt_contract("impact_mechanism_v1")
    assert "statement" in impact_contract.system_prompt
    assert "effects" in impact_contract.system_prompt
    assert "不要使用 content" in impact_contract.system_prompt
    assert "effects" in impact_contract.output_schema["required"]

    relation_contract = get_prompt_contract("news_object_match_v1")
    assert "decisions" in relation_contract.output_schema["required"]


def test_registry_binds_versions_and_rejects_unknown_or_mismatched_tasks():
    task = LLMTask(task_type="source_extract_v1", messages=[])
    bound = bind_task_contract(task)
    assert bound.prompt_version == "source_extract_v1"
    assert bound.schema_version == "source_extract_schema_v1"

    with pytest.raises(ValueError, match="Unregistered"):
        bind_task_contract(LLMTask(task_type="unknown_v2_task", messages=[]))
    with pytest.raises(ValueError, match="Prompt version mismatch"):
        bind_task_contract(
            LLMTask(
                task_type="source_extract_v1",
                messages=[],
                prompt_version="source_extract_v2",
            )
        )


def test_existing_tasks_keep_legacy_contract_without_changing_behavior():
    task = bind_task_contract(LLMTask(task_type="L0b_preview_chat", messages=[]))
    assert task.prompt_version == "legacy"
    assert task.schema_version == "legacy"

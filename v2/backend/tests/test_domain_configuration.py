from __future__ import annotations

import json

import yaml
import pytest

pytestmark = pytest.mark.usefixtures('creation_stock_registry')


def _draft(domain_id: str = "demo_domain") -> tuple[str, str]:
    from app.domains.configuration import SCORING_OVERRIDES_V2_KEYS
    root_id = f"{domain_id}_root"
    layers = [
        {"layer": 0, "name": "全局主线", "nodes": [{"id": root_id, "name": "示范产业链", "children": []}]},
        {"layer": 1, "name": "一级子产业链", "nodes": []},
        {"layer": 2, "name": "关键细分环节", "nodes": []},
    ]
    subchains = []
    details = []
    for sub_index in range(5):
        sub_id = f"{domain_id}_sub_{sub_index}"
        subchains.append(sub_id)
        detail_ids = []
        for detail_index in range(5):
            detail_id = f"{domain_id}_detail_{sub_index}_{detail_index}"
            detail_ids.append(detail_id)
            code = f"{sub_index + 1:02d}{detail_index + 1:02d}01"
            details.append(
                {
                    "id": detail_id,
                    "name": f"细分环节{sub_index + 1}-{detail_index + 1}",
                    "parent": sub_id,
                    "mapping_scope": "a_share",
                    "a_share_tickers": [code],
                    "stocks": {"a_share": [f"示范公司{sub_index + 1}-{detail_index + 1}"], "overseas": []},
                    "supply_data": {"supply_gap_pct": 10, "expansion_cycle_months": 12, "price_change_6m": 20},
                    "evidence_status": "proxy",
                }
            )
        layers[1]["nodes"].append({"id": sub_id, "name": f"子产业链{sub_index + 1}", "parent": root_id, "children": detail_ids})
    layers[2]["nodes"] = details
    layers[0]["nodes"][0]["children"] = subchains
    for layer in layers:
        for node in layer["nodes"]:
            node["object_identity"] = {
                "role": "object",
                "research_profile": {"role": node["name"], "focus": ["测试领域范围"]},
                "proposal": {"kind": "industry_segment", "name": node["name"], "definition": node["name"],
                             "identity": {"scope": "测试范围"}},
                "unresolved_reason": "",
                "profile_materials": [f"{node['name']}的业务范围仅用于该测试夹具，不代表真实公司事实。"],
            }

    domain_yaml = yaml.safe_dump(
        {
            "domain": {"id": domain_id, "name": "示范领域", "description": "用于接口验收的领域"},
            "history": {"effective_from": "2024-09-02", "config_version": "domain_config_test_v1", "chain_version": "chain_config_test_v1"},
            "data_sources": {"market": [{"name": "Tushare", "frequency": "日频"}]},
            "keywords": {"high": ["示范"], "medium": ["产业链"]},
            "catalyst_calendar": [],
            "chains": [f"chains/{domain_id}.json"],
            "scoring_overrides_v2": {
                section: {key: 1 / len(keys) for key in sorted(keys)}
                for section, keys in SCORING_OVERRIDES_V2_KEYS.items()
            },
        },
        allow_unicode=True,
        sort_keys=False,
    )
    chain_json = json.dumps(
        {
            "chain_id": domain_id,
            "chain_name": "示范产业链",
            "root_product": "示范产品",
            "layers": layers,
            "stock_profiles": [
                {"symbol": f"{node['a_share_tickers'][0]}.SZ", "profile_materials": [
                    f"{node['stocks']['a_share'][0]}的业务资料仅用于测试，不代表实际公司事实。"]}
                for node in details
            ],
        },
        ensure_ascii=False,
    )
    return domain_yaml, chain_json


def test_domain_config_preview_passes_and_rejects_incomplete_draft():
    from app.domains.configuration import validate_domain_draft

    domain_yaml, chain_json = _draft()
    passed = validate_domain_draft("demo_domain", domain_yaml, chain_json)
    assert passed["passed"] is True
    assert passed["metrics"]["subchain_count"] == 5
    assert passed["metrics"]["mapping_coverage_pct"] == 100.0

    blocked = validate_domain_draft("demo_domain", domain_yaml, json.dumps({"chain_id": "demo_domain", "layers": []}))
    assert blocked["passed"] is False
    assert any(issue["code"] == "ROOT_COUNT_INVALID" for issue in blocked["issues"])

    empty_chain = validate_domain_draft("demo_domain", domain_yaml, "{}")
    assert empty_chain["passed"] is False
    assert [issue["code"] for issue in empty_chain["issues"]] == ["CHAIN_JSON_EMPTY"]


def test_creation_requires_explicit_object_role():
    from app.domains.configuration import validate_domain_draft

    domain_yaml, chain_json = _draft()
    chain = json.loads(chain_json)
    identity = chain['layers'][0]['nodes'][0]['object_identity']
    identity.pop('role', None)
    result = validate_domain_draft('demo_domain', domain_yaml, json.dumps(chain))
    assert not result['passed']
    assert any(issue['code'] == 'OBJECT_IDENTITY_INPUT_INVALID' for issue in result['issues'])


def test_supply_coverage_requires_finite_numbers_not_booleans():
    from app.domains.configuration import _has_supply_data

    for invalid in (True, False, float('nan'), float('inf'), -float('inf'), '10'):
        assert not _has_supply_data({'supply_data': {
            'supply_gap_pct': invalid, 'expansion_cycle_months': 12, 'price_change_6m': 0}})
    assert _has_supply_data({'supply_data': {
        'supply_gap_pct': -10, 'expansion_cycle_months': 0, 'price_change_6m': 0.0}})


def test_generated_supply_estimates_cannot_pass_as_unsourced_facts():
    from app.domains.configuration import validate_domain_draft

    domain_yaml, chain_json = _draft()
    chain = json.loads(chain_json)
    node = chain['layers'][2]['nodes'][0]
    node.pop('evidence_status')
    result = validate_domain_draft('demo_domain', domain_yaml, json.dumps(chain))
    assert not result['passed']
    assert any(issue['code'] == 'SUPPLY_DATA_PROXY_LABEL_MISSING' for issue in result['issues'])
    node['evidence_status'] = 'proxy'
    assert validate_domain_draft('demo_domain', domain_yaml, json.dumps(chain))['passed']


def test_domain_config_preview_normalizes_object_and_inline_stock_mappings():
    from app.domains.configuration import validate_domain_draft

    domain_yaml, chain_json = _draft()
    chain = json.loads(chain_json)
    details = chain["layers"][2]["nodes"]
    details[0]["stocks"] = {
        "a_share": [{"stock_code": "010101.SZ", "stock_name": "示范公司1-1"}],
        "overseas": [],
    }
    details[0]["a_share_tickers"] = []
    details[1]["stocks"] = {"a_share": ["010201 示范公司1-2"], "overseas": []}
    details[1]["a_share_tickers"] = []

    result = validate_domain_draft("demo_domain", domain_yaml, json.dumps(chain, ensure_ascii=False))

    assert result["passed"] is True
    normalized = json.loads(result["normalized_chain_json"])
    assert normalized["layers"][2]["nodes"][0]["a_share_tickers"] == ["010101"]
    assert normalized["layers"][2]["nodes"][0]["stocks"]["a_share"] == ["示范公司1-1"]
    assert normalized["layers"][2]["nodes"][1]["a_share_tickers"] == ["010201"]
    assert normalized["layers"][2]["nodes"][1]["stocks"]["a_share"] == ["示范公司1-2"]


def test_domain_config_preview_accepts_reference_only_detail_node():
    from app.domains.configuration import validate_domain_draft

    domain_yaml, chain_json = _draft()
    chain = json.loads(chain_json)
    reference = chain["layers"][2]["nodes"][0]
    reference["mapping_scope"] = "overseas_reference"
    reference["a_share_tickers"] = []
    reference["stocks"] = {"a_share": [], "overseas": ["Example Global"]}
    reference["international_mapping"] = {"Example Global": "reference evidence"}
    chain["stock_profiles"] = chain["stock_profiles"][1:]

    result = validate_domain_draft("demo_domain", domain_yaml, json.dumps(chain, ensure_ascii=False))

    assert result["passed"] is True
    assert result["metrics"]["mapping_required_detail_node_count"] == 24
    assert result["metrics"]["reference_only_detail_node_count"] == 1
    assert result["metrics"]["mapping_coverage_pct"] == 100.0


def test_domain_config_preview_rejects_dangling_catalyst_node_reference():
    from app.domains.configuration import validate_domain_draft

    domain_yaml, chain_json = _draft()
    config = yaml.safe_load(domain_yaml)
    config["catalyst_calendar"] = [{"name": "示例事件", "related_nodes": ["missing_node"]}]

    result = validate_domain_draft(
        "demo_domain",
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
        chain_json,
    )

    assert result["passed"] is False
    assert any(issue["code"] == "CATALYST_NODE_REFERENCE_INVALID" for issue in result["issues"])


def test_new_domain_requires_complete_v2_scoring_overrides():
    from app.domains.configuration import validate_domain_draft

    domain_yaml, chain_json = _draft()
    config = yaml.safe_load(domain_yaml)
    config["scoring_overrides_v2"] = {
        "theme_mainline_v2": {
            "bottleneck_strength": 1.0,
        },
    }
    blocked = validate_domain_draft(
        "demo_domain",
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
        chain_json,
        creation_context={"origin": {"type": "direct_creation"}},
    )

    codes = {issue["code"] for issue in blocked["issues"]}
    assert "SCORING_OVERRIDES_V2_SECTION_INVALID" in codes
    assert "SCORING_OVERRIDES_V2_SECTION_INVALID" not in {
        issue["code"] for issue in validate_domain_draft("demo_domain", domain_yaml, chain_json)["issues"]
    }


def test_domain_config_save_is_explicit_and_idempotent(tmp_path, monkeypatch):
    from app.domains import configuration

    monkeypatch.setattr(configuration, "get_project_root", lambda: tmp_path)
    domain_yaml, chain_json = _draft()

    saved = configuration.save_domain_draft("demo_domain", domain_yaml, chain_json)
    assert saved["saved"] is True
    assert (tmp_path / "config" / "domains" / "demo_domain.yaml").exists()
    assert (tmp_path / "config" / "chains" / "demo_domain.json").exists()

    duplicate = configuration.save_domain_draft("demo_domain", domain_yaml, chain_json)
    assert duplicate["saved"] is False
    assert any(issue["code"] == "DOMAIN_ALREADY_EXISTS" for issue in duplicate["issues"])

    overwritten = configuration.save_domain_draft("demo_domain", domain_yaml, chain_json, overwrite=True)
    assert overwritten["saved"] is True


def test_domain_wizard_chat_keeps_context_and_extracts_drafts(monkeypatch):
    from app.domains import wizard

    captured = {}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["task"] = kwargs

    class FakeRouter:
        def run_task(self, task):
            return {
                "status": "success",
                "content": "assistant response",
                "key_slot": "agnes_primary",
                "model": "fake-model",
                "selection_reason": "preferred_slot",
            }

    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: FakeRouter(), lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [
                {"role": "system", "content": "system"},
                *conversation_history,
                {"role": "user", "content": user_message},
            ],
            lambda content: '{"chain_id": "demo_domain", "layers": []}',
            lambda content: ("domain:\n  id: demo_domain", "说明"),
        ),
    )

    result = wizard.run_domain_wizard_chat(
        "重点关注供给和政策",
        [{"role": "user", "content": "我想研究小金属"}, {"role": "assistant", "content": "请补充研究重点"}],
    )

    assert result["ok"] is True
    assert result["data"]["detected_domain_id"] == "demo_domain"
    assert result["data"]["domain_yaml"] == "domain:\n  id: demo_domain"
    assert result["data"]["chain_json"] is None
    assert result["data"]["chain_draft_status"] == "invalid_structure"
    assert captured["task"]["task_type"] == "L0a_domain_wizard"
    assert captured["task"]["messages"][-2]["content"] == "请补充研究重点"


def test_domain_wizard_chat_discards_noncanonical_chain_draft(monkeypatch):
    from app.domains import wizard

    class FakeTask:
        def __init__(self, **kwargs):
            pass

    class FakeRouter:
        def run_task(self, task):
            return {"status": "success", "content": "配置如下"}

    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: FakeRouter(), lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [],
            lambda content: '{"chain_id": "", "nodes": []}',
            lambda content: ("domain:\n  id: demo_domain", ""),
        ),
    )

    result = wizard.run_domain_wizard_chat("继续", [])

    assert result["ok"] is True
    assert result["data"]["chain_json"] is None
    assert result["data"]["chain_draft_status"] == "invalid_structure"
    assert "chain_id" in result["data"]["chain_draft_error"]


def test_domain_wizard_chat_generates_chain_in_second_stage(monkeypatch):
    from app.domains import wizard

    captured = {"calls": []}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["calls"].append(kwargs)

    class FakeRouter:
        def __init__(self):
            self.calls = 0

        def run_task(self, task):
            self.calls += 1
            if self.calls == 1:
                return {
                    "status": "success",
                    "content": "```yaml\ndomain:\n  id: demo_domain\n```",
                    "key_slot": "agnes_primary",
                    "model": "fake-model",
                }
            return {
                "status": "success",
                "content": '```json\n{"chain_id":"demo_domain","layers":[]}\n```',
                "key_slot": "agnes_primary",
                "model": "fake-model",
            }

    router = FakeRouter()
    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: router, lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [{"role": "user", "content": user_message}],
            lambda content: '{"chain_id":"demo_domain","layers":[]}' if 'chain_id' in content else "",
            lambda content: ("domain:\n  id: demo_domain", ""),
        ),
    )

    result = wizard.run_domain_wizard_chat("请生成完整配置草稿", [])

    assert result["ok"] is True
    assert result["data"]["chain_generation_stage_used"] is True
    assert result["data"]["chain_json"] is None
    assert result["data"]["chain_draft_status"] == "invalid_structure"
    assert len(captured["calls"]) == 3


def test_domain_wizard_repairs_flat_layers_into_canonical_grouped_layers(monkeypatch):
    from app.domains import wizard
    from app.shared.llm.prompts.domain_wizard import extract_json_from_response, extract_yaml_from_response

    domain_yaml, valid_chain_json = _draft()
    valid_chain = json.loads(valid_chain_json)
    flat_chain = {
        "chain_id": "demo_domain",
        "chain_name": "示范产业链",
        "layers": [
            {"id": "demo_root", "name": "示范根节点", "layer": 0, "parent": None},
            {"id": "demo_sub", "name": "示范子链", "layer": 1, "parent": "demo_root"},
        ],
    }
    captured = {"tasks": []}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["tasks"].append(kwargs)

    class FakeRouter:
        def __init__(self):
            self.calls = 0

        def run_task(self, task):
            self.calls += 1
            if self.calls == 1:
                return {"status": "success", "content": f"```yaml\n{domain_yaml}```"}
            if self.calls == 2:
                return {"status": "success", "content": f"```json\n{json.dumps(flat_chain, ensure_ascii=False)}\n```"}
            return {"status": "success", "content": f"```json\n{valid_chain_json}\n```"}

    router = FakeRouter()
    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: router, lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [{"role": "user", "content": user_message}],
            extract_json_from_response,
            extract_yaml_from_response,
        ),
    )

    result = wizard.run_domain_wizard_chat("请生成完整配置草稿", [])

    assert result["ok"] is True
    assert json.loads(result["data"]["chain_json"]) == valid_chain
    assert result["data"]["chain_draft_error"] is None
    assert len(captured["tasks"]) == 3
    chain_prompt = captured["tasks"][1]["messages"][-1]["content"]
    assert "禁止把节点直接放进 layers" in chain_prompt
    repair_prompt = captured["tasks"][2]["messages"][-1]["content"]
    assert "禁止把节点直接放进 layers" in repair_prompt
    assert captured["tasks"][2]["metadata"]["stage"] == "chain_quality_repair"


def test_domain_wizard_retries_when_model_keeps_all_nodes_at_layer_one(monkeypatch):
    from app.domains import wizard
    from app.shared.llm.prompts.domain_wizard import extract_json_from_response, extract_yaml_from_response

    domain_yaml, valid_chain_json = _draft()
    valid_chain = json.loads(valid_chain_json)
    collapsed_chain = json.loads(valid_chain_json)
    collapsed_chain["layers"] = [
        {"layer": 0, "name": "全局主线", "nodes": valid_chain["layers"][0]["nodes"]},
        {
            "layer": 1,
            "name": "一级子产业链",
            "nodes": valid_chain["layers"][1]["nodes"] + valid_chain["layers"][2]["nodes"],
        },
    ]
    outputs = [
        f"```yaml\n{domain_yaml}```",
        f"```json\n{json.dumps(collapsed_chain, ensure_ascii=False)}\n```",
        f"```json\n{json.dumps(collapsed_chain, ensure_ascii=False)}\n```",
        f"```json\n{valid_chain_json}\n```",
    ]
    captured = {"tasks": []}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["tasks"].append(kwargs)

    class FakeRouter:
        def __init__(self):
            self.calls = 0

        def run_task(self, task):
            content = outputs[min(self.calls, len(outputs) - 1)]
            self.calls += 1
            return {"status": "success", "content": content}

    router = FakeRouter()
    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: router, lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [{"role": "user", "content": user_message}],
            extract_json_from_response,
            extract_yaml_from_response,
        ),
    )

    result = wizard.run_domain_wizard_chat("请生成完整配置草稿", [])

    assert result["ok"] is True
    assert json.loads(result["data"]["chain_json"]) == valid_chain
    assert result["data"]["chain_draft_error"] is None
    assert len(captured["tasks"]) == 4
    assert captured["tasks"][3]["metadata"]["stage"] == "chain_quality_repair_retry"
    assert "当前领域 YAML" in captured["tasks"][2]["messages"][-1]["content"]


def test_domain_wizard_ignores_tool_call_dict_and_uses_json_chain_stage(monkeypatch):
    from app.domains import wizard
    from app.shared.llm.prompts.domain_wizard import extract_json_from_response, extract_yaml_from_response

    captured = {"tasks": []}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["tasks"].append(kwargs)

    class FakeRouter:
        def __init__(self):
            self.calls = 0

        def run_task(self, task):
            self.calls += 1
            if self.calls == 1:
                return {
                    "status": "success",
                    "content": """```yaml
domain:
  id: demo_domain
  name: 示范领域
```
<tool_call>layers = {\"layer_0\": 1, \"layer_1\": 5}</tool_call>""",
                }
            return {
                "status": "success",
                "content": '```json\n{"chain_id":"demo_domain","layers":[]}\n```',
            }

    router = FakeRouter()
    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: router, lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history, creation_context=None: [],
            extract_json_from_response,
            extract_yaml_from_response,
        ),
    )

    result = wizard.run_domain_wizard_chat(
        "已确认偏好并生成配置草稿",
        [],
        requested_domain_id="demo_domain",
        creation_context={
            "mode": "reverse_discovery",
            "origin": {"type": "reverse_discovery", "candidate_id": "candidate-1"},
            "research_preferences": {},
            "source_facts": {},
        },
    )

    assert result["ok"] is True
    assert result["data"]["chain_json"] is None
    assert result["data"]["chain_draft_status"] == "invalid_structure"
    assert result["data"]["chain_generation_stage_used"] is True
    assert captured["tasks"][1]["metadata"]["response_format"] == {"type": "json_object"}
    assert captured["tasks"][1]["max_tokens"] == 32768


def test_domain_wizard_repairs_chain_quality_before_auto_fill(monkeypatch):
    from app.domains import wizard
    from app.shared.llm.prompts.domain_wizard import extract_json_from_response, extract_yaml_from_response

    domain_yaml, valid_chain_json = _draft()
    invalid_chain = json.loads(valid_chain_json)
    detail_nodes = invalid_chain["layers"][2]["nodes"]
    for node in detail_nodes[:10]:
        node.pop("supply_data", None)
    for node in detail_nodes[:2]:
        node["mapping_scope"] = "non_a_share_reference"
        node["a_share_tickers"] = []
        node["stocks"] = {"a_share": [], "overseas": []}
        node.pop("key_suppliers", None)
    invalid_chain_json = json.dumps(invalid_chain, ensure_ascii=False)
    captured = {"tasks": []}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["tasks"].append(kwargs)

    class FakeRouter:
        def __init__(self):
            self.calls = 0

        def run_task(self, task):
            self.calls += 1
            if self.calls == 1:
                return {"status": "success", "content": f"```yaml\n{domain_yaml}```"}
            if self.calls == 2:
                return {"status": "success", "content": f"```json\n{invalid_chain_json}\n```"}
            return {"status": "success", "content": f"```json\n{valid_chain_json}\n```"}

    router = FakeRouter()
    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: router, lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [{"role": "user", "content": user_message}],
            extract_json_from_response,
            extract_yaml_from_response,
        ),
    )

    result = wizard.run_domain_wizard_chat("请生成完整配置草稿", [])

    assert result["ok"] is True
    assert json.loads(result["data"]["chain_json"]) == json.loads(valid_chain_json)
    assert result["data"]["chain_draft_error"] is None
    assert len(captured["tasks"]) == 3
    repair_prompt = captured["tasks"][2]["messages"][-1]["content"]
    assert "SUPPLY_DATA_COVERAGE_LOW" in repair_prompt
    assert "MAPPING_SCOPE_INVALID" in repair_prompt
    assert captured["tasks"][2]["metadata"]["stage"] == "chain_quality_repair"


def test_domain_wizard_manual_repair_receives_editor_draft(monkeypatch):
    from app.domains import wizard
    from app.shared.llm.prompts.domain_wizard import extract_json_from_response, extract_yaml_from_response

    domain_yaml, valid_chain_json = _draft()
    invalid_chain = json.loads(valid_chain_json)
    for node in invalid_chain["layers"][2]["nodes"][:10]:
        node.pop("supply_data", None)
    invalid_chain_json = json.dumps(invalid_chain, ensure_ascii=False)
    captured = {"tasks": []}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["tasks"].append(kwargs)

    class FakeRouter:
        def __init__(self):
            self.calls = 0

        def run_task(self, task):
            self.calls += 1
            if self.calls == 1:
                return {"status": "success", "content": "收到，正在按当前草稿修订。"}
            return {"status": "success", "content": f"```json\n{valid_chain_json}\n```"}

    router = FakeRouter()
    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: router, lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [{"role": "user", "content": user_message}],
            extract_json_from_response,
            extract_yaml_from_response,
        ),
    )

    result = wizard.run_domain_wizard_chat(
        "重新生成标准产业链 JSON",
        [],
        requested_domain_id="demo_domain",
        draft_domain_yaml=domain_yaml,
        draft_chain_json=invalid_chain_json,
    )

    assert result["ok"] is True
    assert json.loads(result["data"]["chain_json"]) == json.loads(valid_chain_json)
    assert len(captured["tasks"]) == 2
    assert invalid_chain_json in captured["tasks"][0]["messages"][-1]["content"]
    assert captured["tasks"][1]["metadata"]["stage"] == "chain_quality_repair"


def test_domain_wizard_chat_uses_form_domain_id_when_yaml_id_is_empty(monkeypatch):
    from app.domains import wizard

    captured = {"messages": []}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["messages"].append(kwargs.get("messages"))

    class FakeRouter:
        def __init__(self):
            self.calls = 0

        def run_task(self, task):
            self.calls += 1
            if self.calls == 1:
                return {"status": "success", "content": "```yaml\ndomain:\n  name: 示范领域\n```"}
            return {"status": "success", "content": '```json\n{"chain_id":"agriculture_full_chain","layers":[]}\n```'}

    router = FakeRouter()
    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: router, lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [{"role": "user", "content": user_message}],
            lambda content: '{"chain_id":"agriculture_full_chain","layers":[]}' if 'chain_id' in content else "",
            lambda content: ("domain:\n  name: 示范领域", ""),
        ),
    )

    result = wizard.run_domain_wizard_chat(
        "请生成完整配置草稿",
        [],
        requested_domain_id="agriculture_full_chain",
    )

    assert result["ok"] is True
    assert result["data"]["chain_json"] is None
    assert result["data"]["chain_draft_status"] == "invalid_structure"
    assert "agriculture_full_chain" in captured["messages"][0][-1]["content"]


def test_domain_wizard_chat_turns_empty_success_into_visible_error(monkeypatch):
    from app.domains import wizard

    class FakeTask:
        def __init__(self, **kwargs):
            pass

    class FakeRouter:
        def run_task(self, task):
            return {"status": "success", "content": "   "}

    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: FakeRouter(), lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [],
            lambda content: "",
            lambda content: ("", ""),
        ),
    )

    result = wizard.run_domain_wizard_chat("请继续", [])

    assert result["ok"] is False
    assert result["data"]["error_category"] == "empty_response"
    assert "空内容" in result["error"]


def test_domain_wizard_chat_accepts_a_complete_generated_draft_in_history(monkeypatch):
    from app.domains import wizard

    captured = {}

    class FakeTask:
        def __init__(self, **kwargs):
            captured["task"] = kwargs

    class FakeRouter:
        def run_task(self, task):
            return {"status": "success", "content": "继续回答一个问题。"}

    monkeypatch.setattr(
        wizard,
        "load_shared_router",
        lambda: (FakeTask, lambda: FakeRouter(), lambda category: category),
    )
    monkeypatch.setattr(
        wizard,
        "_load_prompt_helpers",
        lambda: (
            lambda user_message, conversation_history: [
                {"role": "system", "content": "system"},
                *conversation_history,
                {"role": "user", "content": user_message},
            ],
            lambda content: "",
            lambda content: ("", ""),
        ),
    )

    long_draft = "x" * 8000
    result = wizard.run_domain_wizard_chat(
        "请继续补充产业链",
        [{"role": "assistant", "content": long_draft}],
    )

    assert result["ok"] is True
    assert captured["task"]["messages"][-2]["content"] == long_draft

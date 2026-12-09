from pathlib import Path

import yaml


PROJECT_ROOT = Path(__file__).resolve().parents[3]
CONFIG_PATH = PROJECT_ROOT / "config" / "llm_routing.yaml"


def test_impact_mechanism_v1_has_an_agnes_first_route_and_eligible_slots():
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))

    rules = config["routing"]
    assert all("impact_mechanism_v1" in rule["tasks"] for rule in rules)

    runtime = config["llm_runtime"]
    slots = {slot["slot_id"]: slot for slot in runtime["key_slots"]}
    assert "impact_mechanism_v1" in slots["agnes_primary"]["task_types"]
    assert "impact_mechanism_v1" in slots["deepseek_chat"]["task_types"]
    assert "impact_mechanism_v1" in slots["glm_batch"]["task_types"]
    assert runtime["task_preferences"]["impact_mechanism_v1"]["preferred_slots"] == [
        "agnes_primary",
        "deepseek_chat",
        "glm_batch",
    ]


def test_research_synthesis_has_the_same_existing_three_model_route():
    config = yaml.safe_load(CONFIG_PATH.read_text(encoding="utf-8"))

    assert all("research_synthesis_v1" in rule["tasks"] for rule in config["routing"])
    slots = {slot["slot_id"]: slot for slot in config["llm_runtime"]["key_slots"]}
    for slot_id in ("agnes_primary", "deepseek_chat", "glm_batch"):
        assert "research_synthesis_v1" in slots[slot_id]["task_types"]
    assert config["llm_runtime"]["task_preferences"]["research_synthesis_v1"]["preferred_slots"] == [
        "agnes_primary",
        "deepseek_chat",
        "glm_batch",
    ]

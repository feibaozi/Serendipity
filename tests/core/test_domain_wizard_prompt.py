def test_domain_wizard_prompt_uses_one_exact_id_contract():
    from core.llm.prompts.domain_wizard import SYSTEM_PROMPT

    prompt = " ".join(SYSTEM_PROMPT.split())
    assert "chains: []" not in SYSTEM_PROMPT
    assert "chains/{domain_id}.json" in prompt
    assert "domain.id" in prompt
    assert "chain_id" in prompt
    assert "agriculture_planting.json" in prompt
    assert "Never use the legacy top-level `nodes` schema" in prompt
    assert "layer-group objects" in prompt
    assert "reference-only nodes are not part of this denominator" in prompt
    assert "本轮采用分步生成" in prompt
    assert "at least 5 nodes at layer 1" in prompt
    assert "at least 20 nodes at layer 2" in prompt
    assert "silently check the ID/path pair" in prompt
    assert "never emit XML tool calls" in prompt
    assert 'never emit a literal key named' in prompt
    assert "at least one `evidence` or `source` field" in prompt
    assert prompt.rfind("New-domain creation gate") > prompt.rfind("For a new-domain final draft")


def test_domain_wizard_prompt_requires_complete_staged_chain_repair():
    from core.domain.domain_wizard import SYSTEM_PROMPT

    assert "只返回一份从头完整生成的 `json` 代码块" in SYSTEM_PROMPT
    assert "不要照抄其中的链路 ID" in SYSTEM_PROMPT

"""Current DeepSeek configuration and routing references, without live requests."""
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[2]


def config():
    return yaml.safe_load((ROOT / 'config/llm_routing.yaml').read_text(encoding='utf-8'))


def test_flash_is_single_deepseek_model_and_uses_environment_key():
    models = config()['available_models']
    assert {mid for mid in models if mid.startswith('deepseek')} == {'deepseek-flash'}
    model = models['deepseek-flash']
    assert model['api_key_env'] == 'DEEPSEEK_API_KEY'
    assert model['api_endpoint'] == 'https://api.deepseek.com/v1'
    assert model['supports_json_mode'] is True
    assert model['supports_reasoning'] is True
    assert model['extra_params'] == {'thinking': {'type': 'enabled'}}
    assert 'min_temperature' not in model


def test_routing_chains_have_valid_unique_model_names():
    data = config()
    for rule in data['routing']:
        chains = [rule['llm_chain'], *(item['llm_chain'] for item in rule.get('overrides', {}).values()
                                      if 'llm_chain' in item)]
        for chain in chains:
            names = [item['model'] for item in chain]
            assert len(names) == len(set(names))
            assert set(names) <= set(data['available_models'])


def test_slot_preferences_reference_current_slots_and_tasks():
    data = config()
    router = data['llm_runtime']
    slots = {s['slot_id']: s for s in router['key_slots']}
    assert 'deepseek_chat' not in slots
    assert 'deepseek_reasoning' not in slots
    assert slots['deepseek_flash']['model'] == 'deepseek-flash'
    assert 'L9_earnings_call' in slots['deepseek_flash']['task_types']
    for task, preferences in router['task_preferences'].items():
        for slot_id in preferences['preferred_slots']:
            assert slot_id in slots
            assert task in slots[slot_id]['task_types']

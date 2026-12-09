"""Current S4 handoff verification: explicit workspace files only; no services or D reads."""
import hashlib
import json
from pathlib import Path
import re

import yaml

BASE = Path(__file__).resolve().parent
PROJECT = BASE.parents[3]
AUDIT = PROJECT / 'v2/docs/audits/2026-12-01-s5-akshare-trial'


def load(path):
    return json.loads(path.read_text(encoding='utf-8'))


mapping = load(BASE / 'directory-map.json')
assert mapping['target_root'] == 'D:/个人知识库'
assert mapping['zones'] == load(BASE / 'vault/vault.json')['zones']
assert all(mapping[key] is False for key in ('delivery_enabled', 'chart_enabled', 'schedule_enabled'))
assert mapping['private_exclusion']['root_recursive_scan'] is False
assert mapping['review']['protected_reviewer'] == 'user'
assert load(BASE / 'config/environment.disabled.json') == {
    'SERENDIPITY_PERSONAL_VAULT_ROOT': None, 'SERENDIPITY_PERSONAL_VAULT_SYNTHETIC': None}
script = (BASE / 'config/disable-delivery.ps1').read_text(encoding='utf-8')
assert all('Env:' + name in script for name in load(BASE / 'config/environment.disabled.json'))
focus = load(BASE / 'vault/selection-focus.json')
assert focus['source_scope'] == {'news': 'enabled', 'research': 'disabled_until_separately_decided'}
assert focus['news_retention_days'] == 14
zone = mapping['zones'][0]
assert zone['input'] == '入口区/Serendipity' and zone['content'] == '分区/Serendipity'
assert len(zone['pages']) == 4
for relative in zone['pages']:
    page = BASE / 'vault' / zone['content'] / relative
    text = page.read_text(encoding='utf-8')
    metadata = yaml.safe_load(text.split('---', 2)[1])
    assert metadata['更新需审核'] is True
    assert text.count('<!-- maintained:start -->') == text.count('<!-- maintained:end -->') == 1
skills = [BASE / 'vault' / zone['content'] / p for p in zone['skills']]
skills.append(BASE / 'vault/维护规范/skills/create-core-material/SKILL.md')
assert len(skills) == 6
names = [yaml.safe_load(p.read_text(encoding='utf-8').split('---', 2)[1])['name'] for p in skills]
assert len(set(names)) == 6
live = load(PROJECT / 'v2/docs/audits/2026-12-01-akshare-live/entry-receipt.json')
agent = load(PROJECT / 'v2/docs/audits/2026-12-01-akshare-live/maintainer-receipt.json')
assert not live['provider_mocked'] and not live['prefer_history']
assert live['source_status'] == 'ready' and live['received'] == 15
assert agent['inventory']['deliver'] == 2 and agent['inventory']['skip'] == 13
assert agent['maintenance']['knowledge_adopted'] == 0
relay = load(PROJECT / 'v2/docs/audits/2026-12-01-relay-live/run-receipt.json')
assert relay['status'] == 'local_error_classification_fixed_live_source_blocked'

closed = load(AUDIT / 'trial-state.json')
assert closed['phase'] == 'closed' and closed['enabled'] is False
formal = load(AUDIT / 'formal-verification.json')
assert formal['knowledge_adopted'] == 0 and formal['four_pages_byte_identical']

current = ['README.md', 'operations.md', 'capabilities.md', 'decisions.md',
           'user-review.md', 'formal-readiness.md', 'verification.md']
links = 0
for relative in current:
    path = BASE / relative
    for target in re.findall(r'\]\(([^)]+)\)', path.read_text(encoding='utf-8')):
        if target.startswith(('http:', 'https:', '#')):
            continue
        destination = (path.parent / target.split('#', 1)[0]).resolve()
        assert destination.is_relative_to(PROJECT), target
        assert destination.exists(), (relative, target)
        links += 1
manifest = load(BASE / 'implementation.json')
for group in ('code', 'evidence'):
    for relative, expected in manifest[group].items():
        path = (PROJECT / relative).resolve()
        assert path.is_relative_to(PROJECT)
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, relative
output = dict(date='2026-12-01', stage='limited_S5_completed_and_closed', status='passed_package_handoff_only',
              checks=['explicit directory mapping', 'news transport and scheduler disabled',
                      'four protected pages', 'six distinct skills', 'current document links',
                      'live AKShare and independent Agent evidence', 'Relay blocker retained',
                      'code and evidence hashes'], local_links_checked=links,
              D_vault_read=False, private_read=False, network_used=False,
              services_started=False, business_tests_repeated=False,
              formal_delivery_enabled=False, limited_s5_executed=True, trial_active=False)
AUDIT.mkdir(exist_ok=True)
(AUDIT / 'package-verification.json').write_text(
    json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(output, ensure_ascii=False))

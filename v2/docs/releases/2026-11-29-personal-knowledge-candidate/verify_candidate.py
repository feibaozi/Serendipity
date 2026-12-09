"""Read-only package validation using explicit file lists, excluding private."""
import hashlib
import json
from pathlib import Path
import re
import sys

import yaml


BASE = Path(__file__).resolve().parent
PROJECT = BASE.parents[3]
PAYLOAD = BASE / 'vault'
MODE = sys.argv[1] if len(sys.argv) > 1 else 'preinstall'
if MODE not in {'preinstall', 'installed'}:
    raise SystemExit('usage: verify_candidate.py [preinstall|installed]')


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def public_path(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('path_outside_declared_root')
    parts = [part.casefold() for part in path.relative_to(root.resolve()).parts]
    if parts[:2] == ['分区', 'private']:
        raise ValueError('private_is_excluded')
    return path


payload_files = json.loads((BASE / 'payload-files.json').read_text(encoding='utf-8'))
mapping = json.loads((BASE / 'directory-map.json').read_text(encoding='utf-8'))
config = json.loads((PAYLOAD / 'vault.json').read_text(encoding='utf-8'))
assert mapping['target_root'] == 'D:/个人知识库'
assert mapping['zones'] == config['zones']
assert len(config['zones']) == 1 and config['zones'][0]['name'] == 'Serendipity'
focus_config = json.loads((PAYLOAD / 'selection-focus.json').read_text(encoding='utf-8'))
assert focus_config['source_scope'] == {'news': 'enabled', 'research': 'disabled_until_separately_decided'}
assert focus_config['news_retention_days'] == 14
focus_ids = {item['id'] for item in focus_config['focus']}
assert focus_ids == {'market-environment', 'gold', 'international-crude-oil', 'ascend-industry-chain'}
assert set(config['zones'][0]['pages']) == {
    '长期页/市场/市场环境.md', '长期页/资产/黄金.md',
    '长期页/资产/国际原油.md', '长期页/产业链/昇腾产业链.md'
}
assert not any(mapping[key] for key in ('delivery_enabled','chart_enabled','schedule_enabled'))
assert mapping['review']['protected_reviewer'] == 'user'
assert mapping['private_exclusion']['root_recursive_scan'] is False
paths = [public_path(PAYLOAD, relative) for relative in payload_files]
assert len(paths) == len(set(paths))
assert not any(relative.startswith(('入口区/','state/')) for relative in payload_files)
skill_paths = [path for path in paths if path.name == 'SKILL.md']
names = []
for path in skill_paths:
    metadata = yaml.safe_load(path.read_text(encoding='utf-8').split('---')[1])
    assert metadata['name'] and metadata['description']
    names.append(metadata['name'])
assert len(names) == len(set(names)) == 6
for relative in config['zones'][0]['skills']:
    assert public_path(PAYLOAD, '分区/Serendipity/' + relative).is_file()
for relative in config['zones'][0]['pages']:
    page = public_path(PAYLOAD, '分区/Serendipity/' + relative)
    assert page.is_file()
    page_text = page.read_text(encoding='utf-8')
    assert '<!-- maintained:start -->' in page_text and '<!-- maintained:end -->' in page_text
    assert 'status: baseline-draft' in page_text, relative
    assert '信息截止：2026-11-30' in page_text, relative
    assert '原文与版本' in page_text or '来源与判断历史' in page_text, relative
    assert '尚无真实' not in page_text and '空白核心资料骨架' not in page_text, relative
    sources = re.findall(r'\[[^\]]+\]\((https?://[^)]+)\)', page_text)
    assert len(sources) >= 3, (relative, sources)
    assert '用户手写观察' in page_text
links = 0
errors = []
documents = [path for path in paths if path.suffix == '.md']
documents += [BASE / name for name in ('README.md','operations.md','decisions.md','verification.md')]
documents.append(BASE / 'capabilities.md')
implementation = json.loads((BASE / 'implementation.json').read_text(encoding='utf-8'))
evidence_paths = {(PROJECT / name).resolve() for name in implementation['evidence']}
for path in documents:
    text = re.sub(r'```.*?```', '', path.read_text(encoding='utf-8'), flags=re.S)
    for target in re.findall(r'\]\(([^)]+)\)', text):
        if '://' in target or target.startswith('#'):
            continue
        destination = (path.parent / target.split('#')[0]).resolve()
        assert destination.is_relative_to(BASE) or destination in evidence_paths
        if destination.is_relative_to(PAYLOAD):
            public_path(PAYLOAD, str(destination.relative_to(PAYLOAD)))
        links += 1
        if not destination.exists():
            errors.append([str(path.relative_to(BASE)), target])
assert not errors, errors
baseline = json.loads((BASE / 'live-baseline.json').read_text(encoding='utf-8'))
live = Path(mapping['target_root'])
if MODE == 'preinstall':
    actual = {relative:digest(public_path(live, relative)) for relative in baseline['files']}
    assert actual == baseline['files'], 'D drive public baseline changed since package creation'
else:
    receipt = json.loads((BASE / 'installation-receipt.json').read_text(encoding='utf-8'))
    assert receipt['preinstall_baseline_matched'] is True
    assert receipt['payload_hashes_match'] is True
    assert receipt['private_read'] is False
    assert not any(receipt[key] for key in ('delivery_enabled', 'chart_enabled', 'schedule_enabled', 'formal_s5_entered'))
    for relative in json.loads((BASE / 'installation-plan.json').read_text(encoding='utf-8'))['write_files']:
        assert digest(public_path(live, relative)) == digest(public_path(PAYLOAD, relative)), relative
    for relative in json.loads((BASE / 'installation-plan.json').read_text(encoding='utf-8'))['remove_on_approved_install']:
        assert not public_path(live, relative).exists(), relative
    supplement = json.loads((BASE / 'installation-supplement-2026-11-30-core-baselines.json').read_text(encoding='utf-8'))
    assert supplement['status'] == 's4_public_core_baseline_increment_applied'
    assert supplement['private_read'] is False and supplement['private_enumerated'] is False
    assert not any(supplement[key] for key in ('delivery_enabled', 'charts_enabled', 'schedule_enabled', 'formal_s5_entered'))
    for item in supplement['files']:
        target = (live / item['target']).resolve()
        assert target.is_relative_to(live.resolve())
        assert not any(part.casefold() == 'private' for part in target.relative_to(live.resolve()).parts)
        payload = (BASE / item['payload']).resolve()
        assert payload.is_relative_to(PAYLOAD.resolve())
        assert not any(part.casefold() == 'private' for part in payload.relative_to(PAYLOAD.resolve()).parts)
        assert digest(target) == digest(payload) == item['sha256_after'], item['target']
implementation = json.loads((BASE / 'implementation.json').read_text(encoding='utf-8'))
for name, expected in {**implementation['code'], **implementation['evidence']}.items():
    assert digest(PROJECT / name) == expected, name
manifest = json.loads((BASE / 'manifest.json').read_text(encoding='utf-8'))
manifest_files = manifest['files']
actual_package_files = {
    path.relative_to(BASE).as_posix():path
    for path in BASE.rglob('*')
    if path.is_file() and path.name != 'manifest.json'
}
assert set(manifest_files) == set(actual_package_files), 'candidate manifest file set changed'
for relative, expected in manifest_files.items():
    assert digest(actual_package_files[relative]) == expected, relative
disabled = json.loads((BASE / 'config/environment.disabled.json').read_text(encoding='utf-8'))
assert set(disabled) == {'SERENDIPITY_PERSONAL_VAULT_ROOT','SERENDIPITY_PERSONAL_VAULT_SYNTHETIC'}
assert all(value is None for value in disabled.values())
chart = json.loads((BASE / 'config/chart-candidate.json').read_text(encoding='utf-8'))
assert chart['status'] == 'not_enabled' and chart['database'] is None and not chart['source_bindings']
assert chart['user_approved_indicator_candidates']['default_windows'] == ['1y', '5y']
assert chart['user_approved_indicator_candidates']['ascend-industry-chain']['series'] == []
incremental_files = (len(supplement['files']) if MODE == 'installed' else 0)
report = dict(mode=MODE, payload_files=len(paths), skills=names, focus_ids=sorted(focus_ids),
              core_pages=len(config['zones'][0]['pages']), links=links, link_errors=errors,
              sourced_baseline_pages=4, external_source_links_present=True,
              initial_install_public_baseline_files=(len(actual) if MODE == 'preinstall' else receipt['live_public_baseline_files_checked']),
              live_unchanged=(MODE == 'preinstall'),
              private_contents_read=False,
              live_files_written=incremental_files,
              configured_delivery=False, configured_charts=False, configured_schedule=False,
              implementation_and_evidence_hashes_verified=True, candidate_manifest_verified=True)
print(json.dumps(report, ensure_ascii=False, indent=2))

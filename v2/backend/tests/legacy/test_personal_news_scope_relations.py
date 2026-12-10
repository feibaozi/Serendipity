import json
import shutil
import uuid
from pathlib import Path

import pytest

from app.news_policy import personal_knowledge as personal_knowledge
from scripts.obsidian_market import selection, selection_queue, vault


@pytest.fixture
def library():
    project = Path(__file__).resolve().parents[3]
    root = project / '_tmp' / ('personal-news-scope-' + uuid.uuid4().hex)
    root.mkdir()
    focus = [{'id': 'gold', 'kind': 'asset', 'scope': '合成黄金关注'}]
    (root / 'vault.json').write_text(json.dumps({'zones': [{
        'name': 'Serendipity', 'input': '入口区/Serendipity',
        'content': '分区/Serendipity', 'pages': [], 'skills': []}]}), encoding='utf-8')
    (root / 'selection-focus.json').write_text(json.dumps({
        'source_scope': {'news': 'enabled',
                         'research': 'disabled_until_separately_decided'},
        'focus': focus,
    }), encoding='utf-8')
    yield root
    if root.resolve().is_relative_to((project / '_tmp').resolve()):
        shutil.rmtree(root)


def material(identity, version, body, *, kind='news'):
    return {
        'id': identity, 'version': version, 'kind': kind, 'zone': 'market',
        'title': identity, 'time': '2026-11-30T10:00:00+08:00',
        'body': body, 'references': [], 'status': 'succeeded', 'synthetic': True,
        'metadata': {'source_id': 'synthetic/source', 'text_kind': 'full'},
    }


def packet(root, current, target=None, relation_type='correction'):
    focus = json.loads((root / 'selection-focus.json').read_text(encoding='utf-8'))['focus']
    body = current['body']
    quote = '更正此前关于旧版报道的结论。'
    start = body.index(quote)
    judgment = {
        'status': 'valuable', 'focus_ids': ['gold'], 'value_kind': 'correction',
        'reason': '合成更正改变已保存来源的有效状态。',
        'evidence': [{'start': start, 'end': start + len(quote), 'quote': quote}],
    }
    if target is not None:
        judgment['source_relation'] = {
            'type': relation_type,
            'target': {'id': target['id'], 'version': target['version']},
            'evidence': {'start': start, 'end': start + len(quote), 'quote': quote},
        }
    return {'policy_version': selection.POLICY_VERSION, 'material': current,
            'source_materials': [], 'focus': focus, 'judgment': judgment}


def test_research_source_is_excluded_before_payload_access(library, monkeypatch):
    monkeypatch.setenv('SERENDIPITY_PERSONAL_VAULT_SYNTHETIC', '1')

    class UnreadableResearch:
        def __getitem__(self, key):
            raise AssertionError('research payload must not be read')

    result = personal_knowledge.deliver_research(
        UnreadableResearch(), root=library, synthetic=True)

    assert result == {'status': 'skip', 'reason': 'source_scope_disabled'}
    assert selection_queue.pending(library) == []


def test_direct_queue_and_screen_cannot_bypass_disabled_research(library):
    research = {'kind': 'research'}
    with pytest.raises(ValueError, match='source_scope_disabled'):
        selection_queue.enqueue(library, research)
    result = selection.screen(library, {
        'policy_version': selection.POLICY_VERSION,
        'material': research,
        'source_materials': [{'unreadable': object()}],
    })
    assert result['outcome'] == 'skip'
    assert result['reason'] == 'source_scope_disabled'
    assert selection_queue.pending(library) == []


@pytest.mark.parametrize('relation_type', ['correction', 'withdrawal'])
def test_news_correction_records_exact_additive_relation(library, relation_type):
    old = material('news_old', 'version_1', '原始新闻，之后被更正。')
    original_receipt = vault.publish(library, old)
    original_bytes = vault.safe_path(library, original_receipt['path']).read_bytes()
    current = material('news_correction', 'version_2',
                       '更正此前关于旧版报道的结论。')

    result = selection.screen(library, packet(library, current, old, relation_type))

    assert result['outcome'] == 'deliver'
    relation = result['source_relations'][0]
    saved = vault.load(library, relation['path'])
    assert saved['source'] == {'id': current['id'], 'version': current['version']}
    assert saved['target'] == {'id': old['id'], 'version': old['version']}
    assert saved['type'] == relation_type
    assert vault.safe_path(library, original_receipt['path']).read_bytes() == original_bytes
    assert vault.parse(vault.safe_path(library, result['deliveries'][0]['path']).read_text(
        encoding='utf-8'))['body'] == current['body']
    revised_judgment = packet(library, current, old, relation_type)
    revised_judgment['judgment']['reason'] += ' 重试时理由补充。'
    retried = selection.screen(library, revised_judgment)
    assert retried['source_relations'][0]['relation_id'] == relation['relation_id']
    assert len(list((library / 'state/selection-source-relations').glob('*.json'))) == 1


@pytest.mark.parametrize('target_exists', [False, True])
def test_correction_without_exact_news_target_is_held(library, target_exists):
    target = material('news_old', 'version_1', '旧版新闻。')
    if target_exists:
        target['kind'] = 'research'
        vault.publish(library, target)
    current = material('news_correction', 'version_2',
                       '更正此前关于旧版报道的结论。')

    result = selection.screen(library, packet(library, current, target))

    assert result['outcome'] == 'hold'
    assert result['reason'] in {'related_source_version_missing',
                                'related_source_kind_invalid'}
    assert not vault.safe_path(library,
        '入口区/Serendipity/news_correction--version_2.md').exists()


def test_correction_without_agent_selected_target_is_held(library):
    current = material('news_correction', 'version_2',
                       '更正此前关于旧版报道的结论。')

    result = selection.screen(library, packet(library, current))

    assert result['outcome'] == 'hold'
    assert result['reason'] == 'changed_source_version_required'
    assert not vault.safe_path(library,
        '入口区/Serendipity/news_correction--version_2.md').exists()


def test_normal_news_entry_queues_news_under_enabled_scope(library, monkeypatch):
    monkeypatch.setenv('SERENDIPITY_PERSONAL_VAULT_ROOT', str(library))
    monkeypatch.setenv('SERENDIPITY_PERSONAL_VAULT_SYNTHETIC', '1')
    snapshot = {
        'material_id': 'normal-news-entry', 'source': 'synthetic/source',
        'published_at': '2026-11-30T10:00:00+08:00', 'body_field': 'content',
        'fields': {'title': '正常新闻入口', 'content': '原文报道。', 'summary': '摘要'},
    }

    result = personal_knowledge.queue_news(snapshot, {
        'targeted': {'status': 'complete', 'navigation': {}},
        'shared': {'status': 'complete'},
    })

    assert result['status'] == 'queued'
    rows = selection_queue.pending(library)
    assert len(rows) == 1
    assert rows[0]['packet']['material']['kind'] == 'news'
    assert rows[0]['packet']['material']['metadata']['text_kind'] == 'full'

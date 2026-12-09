import json
import shutil
import sqlite3
from pathlib import Path
from uuid import uuid4

import pytest

from app.news_policy import personal_knowledge as pk


@pytest.fixture
def library(request):
    project = Path(__file__).resolve().parents[3]
    root = project / '_tmp' / ('personal-delivery-' + uuid4().hex)
    root.mkdir()
    (root / 'vault.json').write_text(json.dumps({'zones': [{'name': 'Serendipity',
        'input': '入口区/Serendipity', 'content': '分区/Serendipity', 'pages': [], 'skills': []}]}), encoding='utf-8')
    (root / 'selection-focus.json').write_text(json.dumps({'source_scope': {
        'news': 'enabled', 'research': 'disabled_until_separately_decided'}, 'focus':[
        {'id':'chip','kind':'topic','scope':'合成半导体项目与传导条件'}]}),encoding='utf-8')
    request.addfinalizer(lambda: shutil.rmtree(root) if root.exists() and
                         root.resolve().is_relative_to((project / '_tmp').resolve()) else None)
    return root


@pytest.fixture
def news():
    return {'news_id': 'fixture-1', 'title': '合成项目投产', 'source_id': 'synthetic',
            'published_at': '2026-11-29T10:00:00+08:00', 'content': '合成原文。', 'summary': '合成摘要'}


def test_seen_version_collects_once_across_records_and_keeps_old_version(library, news):
    conn = sqlite3.connect(':memory:')
    conn.row_factory = sqlite3.Row
    conn.execute('CREATE TABLE news_policy_raw_v2(news_id,title,source_id,published_at,content,summary)')
    conn.execute('CREATE TABLE news_screening_run_v2(run_key,news_id)')
    conn.execute('INSERT INTO news_policy_raw_v2 VALUES(?,?,?,?,?,?)', tuple(news.values()))
    conn.executemany('INSERT INTO news_screening_run_v2 VALUES(?,?)', [('one','fixture-1'), ('two','fixture-1')])
    first = pk.collect(conn, 'one', pk.source_version(news), root=library, synthetic=True)
    assert first['status'] == 'delivered'
    assert pk.collect(conn, 'two', pk.source_version(news), root=library, synthetic=True)['receipt']['duplicate']
    conn.execute("UPDATE news_policy_raw_v2 SET content='合成更正版。'")
    with pytest.raises(ValueError, match='source_version_changed'):
        pk.collect(conn, 'one', pk.source_version(news), root=library, synthetic=True)
    changed = {**news, 'content': '合成更正版。'}
    pk.collect(conn, 'one', pk.source_version(changed), root=library, synthetic=True)
    assert len(list((library / '入口区/Serendipity').glob('*.md'))) == 2
    assert '合成原文。' in (library / first['receipt']['path']).read_text(encoding='utf-8')


def test_failed_publish_retries_frozen_original(library, news, monkeypatch):
    material = pk.news_material(news['news_id'], news, synthetic=True)
    tools = pk._tools()
    def fail(*args):
        raise OSError('synthetic interruption')
    monkeypatch.setattr(pk, '_tools', lambda: (*tools[:3], fail))
    failed = pk.deliver(library, material)
    assert failed['status'] == 'delivery_failed' and failed['collected']
    monkeypatch.setattr(pk, '_tools', lambda: tools)
    done = pk.retry(library, failed['id'], failed['version'])
    assert done['status'] == 'delivered'
    from scripts.obsidian_market.vault import parse
    restored = parse((library / done['receipt']['path']).read_text(encoding='utf-8'))
    assert restored['body'] == news['content'] and restored['metadata']['retention'] == 'permanent'


def test_research_input_is_excluded_without_reading_payload(library):
    class UnreadableResearch:
        def __getitem__(self, key):
            raise AssertionError('research payload must not be read')

    result = pk.deliver_research(UnreadableResearch(), root=library, synthetic=True)

    assert result == {'status': 'skip', 'reason': 'source_scope_disabled'}
    assert not (library / '入口区/Serendipity').exists()


def test_summary_cannot_be_collected(news):
    with pytest.raises(ValueError, match='full_text_required'):
        pk.news_material(news['news_id'], {**news, 'content': ''}, synthetic=True)

"""Only synthetic isolated workflow events may queue automatic selection."""
from app.news_policy import personal_knowledge as pk
from app.news_policy.event_profile import make_material


def source(text='原始正文。', summary='原始摘要。'):
    return make_material(dict(news_id='synthetic-news',title='合成新闻',
        source_id='synthetic/source',published_at='2026-11-29T10:00:00+08:00',
        content=text,summary=summary))


def test_default_off_even_with_formal_root(monkeypatch):
    monkeypatch.setenv('SERENDIPITY_PERSONAL_VAULT_ROOT','D:/个人知识库')
    monkeypatch.delenv('SERENDIPITY_PERSONAL_VAULT_SYNTHETIC',raising=False)
    monkeypatch.setattr(pk,'_tools',lambda: (_ for _ in ()).throw(AssertionError('tools called')))
    assert pk.queue_news(source(),{}) is None
    assert pk.deliver_research({'status':'succeeded'}) is None


def test_summary_revision_and_full_text_identity():
    first=pk.selection_news_material(source('', '摘要一。'))
    second=pk.selection_news_material(source('', '摘要二。'))
    assert first['version']!=second['version']
    assert first['metadata']['text_kind']=='summary'
    raw=dict(title='合成新闻',source_id='synthetic/source',
        published_at='2026-11-29T10:00:00+08:00',content='原始正文。')
    full=pk.selection_news_material(source())
    assert full['version']==pk.source_version(raw)
    assert 'collected' not in full['metadata']


def test_invalid_isolated_root_reports_hold_without_business_write(monkeypatch):
    monkeypatch.setenv('SERENDIPITY_PERSONAL_VAULT_ROOT','D:/个人知识库')
    monkeypatch.setenv('SERENDIPITY_PERSONAL_VAULT_SYNTHETIC','1')
    result=pk.queue_news(source(),{'targeted':{'status':'complete'},'shared':{'status':'complete'}})
    assert result['status']=='hold' and result['reason']=='selection_enqueue_failed'


def test_collection_after_automatic_admission_preserves_source(tmp_path):
    import hashlib
    import json
    from scripts.obsidian_market import vault
    snapshot=source()
    root=tmp_path/'library'
    root.mkdir()
    (root/'vault.json').write_text(json.dumps({'zones':[dict(name='Serendipity',
        input='入口区/Serendipity',content='分区/Serendipity',pages=[],skills=[])]}),encoding='utf-8')
    automatic=pk.selection_news_material(snapshot)
    receipt=vault.publish(root,automatic)
    before=hashlib.sha256(vault.safe_path(root,receipt['path']).read_bytes()).hexdigest()
    raw=dict(title='合成新闻',source_id='synthetic/source',
        published_at='2026-11-29T10:00:00+08:00',content='原始正文。')
    collected=pk.news_material(snapshot['material_id'],raw,synthetic=True)
    result=pk.deliver(root,collected)
    assert result['status']=='delivered' and result['receipt']['duplicate']
    assert hashlib.sha256(vault.safe_path(root,receipt['path']).read_bytes()).hexdigest()==before
    ledger=vault.load(root,'state/selection-collections/'+collected['id']+'--'+collected['version']+'.json')
    assert ledger['collected'] and ledger['retention']=='permanent'

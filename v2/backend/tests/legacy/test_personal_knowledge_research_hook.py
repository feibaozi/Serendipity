import json
import shutil
from pathlib import Path
from uuid import uuid4

import pytest

from test_navigation_research import ready, question, answer
from test_standard_news_daily import configured, executors
from test_matching_network import world, subject, Encoder
from app.news_policy.daily import run_daily_news


def test_saved_research_is_not_added_to_news_only_personal_library(ready, request, monkeypatch):
    from app.news_policy import personal_knowledge as pk
    project = Path(__file__).resolve().parents[3]
    root = project / '_tmp' / ('personal-research-hook-' + uuid4().hex)
    root.mkdir()
    request.addfinalizer(lambda: shutil.rmtree(root) if root.exists() and
                         root.resolve().is_relative_to((project / '_tmp').resolve()) else None)
    (root / 'vault.json').write_text(json.dumps({'zones':[{'name':'Serendipity',
        'input':'入口区/Serendipity','content':'分区/Serendipity','pages':[],'skills':[]}]}),encoding='utf-8')
    (root/'selection-focus.json').write_text(json.dumps({'source_scope': {
        'news': 'enabled', 'research': 'disabled_until_separately_decided'}, 'focus':[
        {'id':'chip','kind':'topic','scope':'合成项目与传导条件'}]}),encoding='utf-8')
    monkeypatch.setenv('SERENDIPITY_PERSONAL_VAULT_ROOT', str(root))
    monkeypatch.setenv('SERENDIPITY_PERSONAL_VAULT_SYNTHETIC','1')
    first = question(ready, transport=answer)
    assert first['status'] == 'succeeded'
    assert first['personal_delivery'] == {'status': 'skip', 'reason': 'source_scope_disabled'}
    assert not (root/'入口区/Serendipity').exists()
    again = question(ready, transport=lambda _:pytest.fail('cached research re-asked'))
    assert again['status'] == 'succeeded'
    assert again['personal_delivery'] == {'status': 'skip', 'reason': 'source_scope_disabled'}
    from scripts.obsidian_market import selection_queue
    rows=selection_queue.pending(root)
    assert rows == []

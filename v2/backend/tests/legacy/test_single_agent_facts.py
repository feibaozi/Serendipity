from app.research_lab.single_agent_facts import selected_metadata, render_plan


def test_june_existing_evidence_renders_date_without_research_execution():
    import json
    import sqlite3
    from app.research_lab.single_agent import ROOT
    from app.research_lab.single_agent_facts import plan_facts
    directory = ROOT / 'cmb-turnover-june-02'
    paths = [directory / 'plan.json', *directory.glob('execution-*.json'),
             *directory.glob('observations-*.json'), *directory.glob('review-*.json')]
    before = {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}
    plan = json.loads((directory / 'plan.json').read_text(encoding='utf-8'))
    index = directory / 'index/qdc_catalogue.sqlite'
    with sqlite3.connect(index.resolve().as_uri() + '?mode=ro', uri=True) as db:
        row = db.execute('SELECT item_json FROM catalogue_items WHERE candidate_id=?',
                         (plan['selection']['candidate_id'],)).fetchone()
    # In-memory offline fixture only; the old approved plan is left untouched.
    plan['source_metadata'] = selected_metadata(json.loads(row[0]), plan['selection'])
    html = render_plan(plan)
    assert 'trade_date' in html and 'DATE' in html and 'ts_code' in html
    assert '偶数个有效观测' in html and '未验证' in html
    assert '0.4738' not in str(plan_facts(plan))
    assert before == {path: (path.read_bytes(), path.stat().st_mtime_ns) for path in paths}


def test_only_selected_metadata_is_preserved_and_displayed():
    selection = dict(symbol_field='code', date_field='day', fields=['rate'],
                     symbols=['X'], start='2026-06-01', end='2026-06-30')
    item = dict(table_label='<source>', logical_key='daily', fields=[
        dict(name='code', declared_type='VARCHAR', description='对象'),
        dict(name='day', declared_type='DATE', description='日期'),
        dict(name='rate', declared_type='DOUBLE', description='换手率(%)'),
        dict(name='private', description='不应呈现')])
    snapshot = selected_metadata(item, selection)
    item['fields'][1]['declared_type'] = 'changed'
    assert snapshot['fields'][1]['declared_type'] == 'DATE'
    plan = dict(source_metadata=snapshot, selection=selection, unit='%',
                zero_is_valid=True, synthetic_trial=dict(
                    checks={'median': True}, cases={'zero': True, 'even_valid_count': False}))
    html = render_plan(plan)
    assert 'DATE' in html and 'changed' not in html and 'private' not in html
    assert '&lt;source&gt;' in html
    assert '未验证' in html and '偶数个有效观测' in html
    assert '分母或口径细节未知' in html

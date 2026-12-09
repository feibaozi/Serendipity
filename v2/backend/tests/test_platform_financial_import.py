from datetime import date
import json
import sqlite3

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.platform_data.financial_import import (
    SOURCE_DEFINITIONS, prepare_financial_import, publish_financial_import, read_financial_period,
)


def source_row(**changes):
    return dict(dict(SECUCODE='920306.BJ', SECURITY_CODE='920306', SECURITY_NAME_ABBR='Issuer',
        REPORT_DATE='2026-09-30 00:00:00', NOTICE_DATE='2026-10-21 00:00:00',
        UPDATE_DATE='2026-10-21 00:00:00', REPORT_TYPE='三季报', CURRENCY='CNY',
        XSMLL=26., XSJLL=10., ZCFZL=45., TOTALOPERATEREVETZ=28.,
        PARENTNETPROFITTZ=66., ROEJQ=7.5), **changes)


def write_rows(root, rows):
    path = root / 'cn_financial_indicator/full/2026-09.parquet'
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), path)


@pytest.fixture
def source(tmp_path):
    root = tmp_path / 'source'
    identity = root / 'cn_governance/listing_identity/full/all.parquet'
    identity.parent.mkdir(parents=True)
    pq.write_table(pa.Table.from_pylist([dict(symbol='920306.XBSE', code6='920306', name='Issuer',
        market='BJ', listing_date=date(2026, 10, 29))]), identity)
    dictionary = {'数据集': [{'文件夹': 'cn_financial_indicator', '表': [dict(子文件夹='full',
        字段=[dict(字段=k, 说明=v) for k, v in SOURCE_DEFINITIONS.items()])]}]}
    (root / '数据字典.json').write_text(json.dumps(dictionary), encoding='utf-8')
    write_rows(root, [source_row()])
    return root


def prepare(root):
    return prepare_financial_import(root, ['920306.BJ'], '2026-09-30')


def test_fixed_publication_current_identity_and_definitions(source, tmp_path):
    path = tmp_path / 'financial.sqlite'
    prepared = prepare(source)
    first = publish_financial_import(path, prepared)
    assert publish_financial_import(path, prepared) == dict(publication_id=first['publication_id'], reused=True, changed_facts=0)
    found = read_financial_period(path, first['publication_id'], '920306.BJ', '2026-09-30')
    assert found['instrument_id'] == '920306.XBSE'
    assert found['listing_date'] == '2026-10-29' and found['listed_at_report_date'] is False
    assert found['disclosure_date'] == '2026-10-21' and found['disclosure_precision'] == 'date'
    assert found['currency'] == 'CNY' and found['consolidation_scope'] == 'unknown'
    assert found['time_mode'] == 'current_source_revision'
    assert found['weighted_roe_pct'] == 7.5
    assert found['total_operating_revenue_yoy_pct'] == 28.
    assert 'roe' not in found and 'or_yoy' not in found
    assert found['definitions']['weighted_roe_pct'] == '净资产收益率(加权,%)'
    before = path.read_bytes()
    assert read_financial_period(path, first['publication_id'], '920306.XBSE', '2026-09-30') == found
    assert path.read_bytes() == before


def test_changes_null_and_old_version_are_fixed(source, tmp_path):
    path = tmp_path / 'financial.sqlite'
    first = publish_financial_import(path, prepare(source))
    write_rows(source, [source_row(XSJLL=None, UPDATE_DATE='2026-11-01 00:00:00')])
    second = publish_financial_import(path, prepare(source))
    assert second['publication_id'] != first['publication_id'] and second['changed_facts'] == 1
    assert read_financial_period(path, first['publication_id'], '920306.BJ', '2026-09-30')['sales_net_margin_pct'] == 10.
    assert read_financial_period(path, second['publication_id'], '920306.BJ', '2026-09-30')['sales_net_margin_pct'] is None


def test_duplicate_rows_not_conflicting_revisions(source, tmp_path):
    write_rows(source, [source_row(), source_row()])
    p = prepare(source)
    assert p['manifest']['duplicate_rows'] == 1 and len(p['records']) == 1
    write_rows(source, [source_row(), source_row(XSJLL=11.)])
    with pytest.raises(ValueError, match='Conflicting financial'):
        prepare(source)


@pytest.mark.parametrize('changes,message', [
    ({'SECURITY_NAME_ABBR': 'Other'}, 'name'),
    ({'SECURITY_CODE': '920309'}, 'code'),
    ({'XSMLL': float('nan')}, 'Nonfinite'),
    ({'NOTICE_DATE': 'not-a-date'}, 'date'),
])
def test_conflicts_rejected(source, changes, message):
    write_rows(source, [source_row(**changes)])
    with pytest.raises(ValueError, match=message):
        prepare(source)


def test_unmatched_not_admitted_and_missing_observation_not_carried(source, tmp_path):
    with pytest.raises(ValueError, match='Unknown financial identity'):
        prepare_financial_import(source, ['688845.SH'], '2026-09-30')
    write_rows(source, [source_row(SECUCODE='920309.BJ')])
    prepared = prepare(source)
    with pytest.raises(ValueError, match='Missing financial observations'):
        publish_financial_import(tmp_path / 'none.sqlite', prepared)


def test_currency_preserved_date_precision_unknown_and_scope(source, tmp_path):
    write_rows(source, [source_row(CURRENCY='USD', NOTICE_DATE=None, UPDATE_DATE=None)])
    path = tmp_path / 'usd.sqlite'
    first = publish_financial_import(path, prepare(source))
    found = read_financial_period(path, first['publication_id'], '920306.BJ', '2026-09-30')
    assert found['currency'] == 'USD'
    assert found['disclosure_date'] is None and found['disclosure_precision'] == 'unknown'
    with pytest.raises(ValueError, match='Outside published'):
        read_financial_period(path, first['publication_id'], '688845.SH', '2026-09-30')
    with pytest.raises(ValueError, match='Unknown financial publication'):
        read_financial_period(path, 999, '920306.BJ', '2026-09-30')
    with pytest.raises(ValueError, match='outside source root'):
        publish_financial_import(source / 'unsafe.sqlite', prepare(source))


def test_dictionary_change_is_not_silently_admitted(source):
    path = source / '数据字典.json'
    content = json.loads(path.read_text(encoding='utf-8'))
    content['数据集'][0]['表'][0]['字段'][-1]['说明'] = 'different definition'
    path.write_text(json.dumps(content), encoding='utf-8')
    with pytest.raises(ValueError, match='definitions changed'):
        prepare(source)


def test_business_values_are_typed_columns(source, tmp_path):
    path = tmp_path / 'typed.sqlite'
    publish_financial_import(path, prepare(source))
    with sqlite3.connect(path) as conn:
        columns = {row[1]: row[2] for row in conn.execute('PRAGMA table_info(financial_fact)')}
        assert columns['weighted_roe_pct'] == 'REAL'
        assert columns['sales_net_margin_pct'] == 'REAL'
        assert columns['currency'] == 'TEXT'
        assert 'data' not in columns
        assert conn.execute('SELECT weighted_roe_pct,currency FROM financial_fact').fetchone() == (7.5, 'CNY')


def test_source_dates_can_be_arrow_date_objects(source, tmp_path):
    write_rows(source, [source_row(REPORT_DATE=date(2026,9,30), NOTICE_DATE=date(2026,10,21),
                                   UPDATE_DATE=date(2026,10,21))])
    path = tmp_path / 'dates.sqlite'
    published = publish_financial_import(path, prepare(source))
    found = read_financial_period(path, published['publication_id'], '920306.BJ', '2026-09-30')
    assert found['source_metadata']['REPORT_DATE'] == '2026-09-30'
    assert found['source_metadata']['NOTICE_DATE'] == '2026-10-21'


def test_only_source_update_changes_observation_not_business_fact(source, tmp_path):
    path = tmp_path / 'metadata.sqlite'
    old = publish_financial_import(path, prepare(source))
    write_rows(source, [source_row(UPDATE_DATE='2026-11-01 00:00:00')])
    new = publish_financial_import(path, prepare(source))
    assert new['publication_id'] != old['publication_id'] and new['changed_facts'] == 0
    with sqlite3.connect(path) as conn:
        assert conn.execute('SELECT COUNT(*) FROM financial_fact').fetchone()[0] == 1
    assert read_financial_period(path, old['publication_id'], '920306.BJ', '2026-09-30')['source_update_date'] == '2026-10-21'
    found = read_financial_period(path, new['publication_id'], '920306.BJ', '2026-09-30')
    assert found['source_update_date'] == '2026-11-01'
    assert found['fact_publication_id'] == old['publication_id']

"""Current QDC metadata is indexed and searched without reading observation rows."""
import hashlib
import json

import pytest

from app.research_lab import library_metadata


def test_old_index_format_is_rebuilt_without_changing_source_identity(metadata):
    import sqlite3
    from contextlib import closing

    page = library_metadata.discover()
    candidate = page['items'][0]['candidate_id']
    path = library_metadata._index_path()
    with closing(sqlite3.connect(path)) as db, db:
        db.execute('PRAGMA user_version=0')
        db.execute("UPDATE catalogue_items SET item_json=json_remove(item_json,'$.aliases')")
        db.execute('DELETE FROM catalogue_fts')
    refreshed = library_metadata.discover(candidate)
    assert refreshed['catalogue_version'] == page['catalogue_version']
    assert 'aliases' in refreshed['item']
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('PRAGMA user_version').fetchone()[0] == library_metadata.INDEX_FORMAT_VERSION
        assert db.execute('SELECT count(*) FROM catalogue_fts').fetchone()[0] == page['page']['total']


@pytest.fixture
def metadata(tmp_path, monkeypatch):
    root = tmp_path / 'qdc'
    (root / '.qdc').mkdir(parents=True)
    (root / '.qdc' / 'marker.json').write_text(json.dumps({
        'root_id': 'fake-qdc-root', 'format': 'parquet', 'version': '1'}), encoding='utf-8')
    dictionary = {'生成时间': '2026-12-02T12:00:00+08:00', '字典日期': '2026-12-02',
        '说明': 'PRIVATE_ROOT C:/private', '数据集': [
        {'文件夹': 'alpha', '中文名': '甲目录', '分组': '合成', '系列': '股票日线', '周期': '日',
         '更新频率': '日更', '描述': '收盘价和成交量', '问答': [{'答': 'OLD_CASE_ANSWER'}],
         '表': [{'子文件夹': 'full', '中文': '甲表', '字段': [
             {'字段': 'symbol', '类型': 'VARCHAR', '说明': '标的代码'},
             {'字段': 'd', '类型': 'DATE', '说明': '日期'},
             {'字段': 'value', '类型': 'DOUBLE', '说明': 'C:/private/raw.csv'},
             {'字段': '经营活动现金流量', '类型': 'DOUBLE', '别名': ['经营现金流'], '说明': '权威字典字段名'}]}]},
        {'文件夹': 'beta', '中文名': '乙目录', '分组': '合成', '系列': '日频财务', '周期': '日',
         '表': [{'子文件夹': '(外部交付,目录说明)', '中文': '乙表', '字段': []}]}]}
    (root / '数据字典.json').write_text(json.dumps(dictionary, ensure_ascii=False), encoding='utf-8')
    for folder in ('alpha', 'beta'):
        data = root / folder / 'full' / 'part.parquet'
        data.parent.mkdir(parents=True)
        data.write_bytes(b'fixture-only-not-parquet')
        entry = dict(sha256=hashlib.sha256(data.read_bytes()).hexdigest(), bytes=data.stat().st_size,
            date_min='2026-02-01', date_max='2026-02-02')
        sku = {'sku': folder, 'lib_epoch': 4, 'updated_at': '2026-12-02T12:00:00+08:00',
            'parts': {'full/part.parquet': entry}}
        (root / folder / '.sku.json').write_text(json.dumps(sku), encoding='utf-8')
    monkeypatch.setattr(library_metadata, 'DEFAULT_SOURCE_ROOT', root)
    monkeypatch.setattr(library_metadata, 'INDEX_PATH', tmp_path / 'app-data' / 'qdc_catalogue.sqlite')
    return root


def test_dynamic_index_search_and_detail_are_metadata_only(metadata, monkeypatch):
    import pyarrow.parquet as pq
    def forbidden(*args, **kwargs):
        raise AssertionError('Metadata discovery cannot inspect Parquet')
    monkeypatch.setattr(pq, 'ParquetFile', forbidden)
    index = library_metadata.discover()
    assert index['page']['total'] == 2
    assert index['metadata_only'] and index['rows_read'] == 0
    assert index['observed_coverage_checked'] is False
    assert all(not item['registered'] for item in index['items'])
    assert all('fields' not in item for item in index['items'])
    first = next(item for item in index['items'] if item['logical_key'] == 'alpha')
    detail = library_metadata.discover(first['candidate_id'])
    assert detail['item']['fields'][1]['declared_type'] == 'DATE'
    assert detail['item']['fields'][1]['description'] == '日期'
    assert detail['item']['fields'][2]['description'] is None
    assert detail['item']['fields'][2]['description_redacted'] is True
    assert detail['item']['fields'][3]['name'] == '经营活动现金流量'
    assert detail['item']['fields'][3]['aliases'] == ['经营现金流']
    assert detail['item']['coverage']['state'] == 'manifest_declared'
    assert detail['item']['coverage_observed'] is False
    serialized = json.dumps([index, detail], ensure_ascii=False)
    assert all(text not in serialized for text in ['C:/private', 'PRIVATE_ROOT', 'OLD_CASE_ANSWER', str(metadata)])
    library_metadata.verify(detail)


def test_search_facets_pages_and_version_refresh(metadata):
    index = library_metadata.discover(query='经营活动现金流量', group='合成', limit=1)
    assert index['page'] == dict(total=1, limit=1, offset=0, has_more=False)
    assert index['items'][0]['logical_key'] == 'alpha'
    assert index['facets']['frequency'] == ['日']
    assert library_metadata.discover(series='股票日线')['items'][0]['logical_key']=='alpha'
    assert library_metadata.discover(query='经营现金流')['items'][0]['logical_key']=='alpha'
    assert library_metadata.discover(update_frequency='日更')['page']['total']==1
    beyond=library_metadata.discover(coverage_start='2026-02-03')
    assert beyond['page']['total']==1 and beyond['items'][0]['coverage']['date_min'] is None
    with pytest.raises(ValueError, match='candidate detail'):
        library_metadata.discover(index['items'][0]['candidate_id'], query='日期')

    dictionary_path = metadata / '数据字典.json'
    dictionary = json.loads(dictionary_path.read_text(encoding='utf-8'))
    dictionary['数据集'][0]['描述'] = '每日收盘字段'
    dictionary_path.write_text(json.dumps(dictionary, ensure_ascii=False), encoding='utf-8')
    refreshed = library_metadata.discover(query='每日收盘')
    assert refreshed['catalogue_version'] != index['catalogue_version']
    with pytest.raises(ValueError, match='candidate'):
        library_metadata.discover(index['items'][0]['candidate_id'])


def test_search_matches_chinese_fragments_and_table_labels(metadata):
    for query in ('收盘价', '甲表', 'symbol 成交量'):
        result = library_metadata.discover(query=query)
        assert [item['logical_key'] for item in result['items']] == ['alpha']
        assert result['rows_read'] == 0
    assert library_metadata.discover(query='symbol 乙表')['page']['total'] == 0


def test_changed_manifest_foreign_candidate_and_unsafe_keys_rejected(metadata):
    index = library_metadata.discover()
    with pytest.raises(ValueError, match='candidate'):
        library_metadata.discover('library_' + 'f' * 64)
    sku = metadata / 'alpha' / '.sku.json'
    value = json.loads(sku.read_text(encoding='utf-8'))
    value['parts']['full/part.parquet']['bytes'] += 1
    sku.write_text(json.dumps(value), encoding='utf-8')
    with pytest.raises(ValueError, match='size differs'):
        library_metadata.discover()
    with pytest.raises(ValueError, match='size differs'):
        library_metadata.verify(index)


def test_search_and_metadata_reject_paths_and_unbounded_requests(metadata):
    for kwargs in (dict(query='C:/private'), dict(query='x' * 161), dict(limit=21), dict(offset=10001)):
        with pytest.raises(ValueError):
            library_metadata.discover(**kwargs)

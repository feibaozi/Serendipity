"""Loopback chart reader for synthetic fixtures or Serendipity V2 SQLite."""
import argparse
import hashlib
import json
import sqlite3
import threading
from datetime import date, datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

from .vault import atomic_json, write
from . import qdc_charts
from . import market_charts
from . import ascend_charts


SYNTHETIC_SERIES = {
    'gold': ('COMEX 黄金（合成）', '美元/金衡盎司',
             "SELECT trade_date,close AS value,source_id,fetched_at,data_version,raw_hash "
             "FROM overseas_commodity_daily_v2 WHERE series_id='GC' AND source_id='synthetic/live-chart' ORDER BY trade_date"),
    'market': ('A 股上涨家数占比（合成）', '%',
               "SELECT trade_date,CASE WHEN total_stock_count>0 THEN 100.0*up_count/total_stock_count END AS value,"
               "source_id,fetched_at,data_version,raw_hash FROM market_breadth_daily_v2 "
               "WHERE source_id='synthetic/live-chart' ORDER BY trade_date"),
}


# These bindings intentionally name one source each. Source values are never
# merged across providers or silently substituted when a bound series is absent.
SERENDIPITY_SERIES = {
    'gold': {
        'title': 'COMEX 黄金（GC）', 'unit': 'source_native',
        'table': 'overseas_commodity_daily_v2',
        'source_id': 'akshare/futures_foreign_hist', 'series_id': 'GC',
        'query': "SELECT trade_date,close AS value,series_name,value_unit,source_id,fetched_at,"
                 "data_version,quality_status,raw_hash FROM overseas_commodity_daily_v2 "
                 "WHERE series_id='GC' AND source_id='akshare/futures_foreign_hist' ORDER BY trade_date",
        'value_field': 'close',
    },
    'crude': {
        'title': 'NYMEX 原油（CL）', 'unit': 'source_native',
        'table': 'overseas_commodity_daily_v2',
        'source_id': 'akshare/futures_foreign_hist', 'series_id': 'CL',
        'query': "SELECT trade_date,close AS value,series_name,value_unit,source_id,fetched_at,"
                 "data_version,quality_status,raw_hash FROM overseas_commodity_daily_v2 "
                 "WHERE series_id='CL' AND source_id='akshare/futures_foreign_hist' ORDER BY trade_date",
        'value_field': 'close',
    },
    'market': {
        'title': 'A 股上涨家数占比（已通过质量校验）', 'unit': '%',
        'table': 'market_breadth_daily_v2',
        'source_id': 'derived/stock_daily_v2+limit_list_d',
        'baseline_id': 'historical-real-backfill-v1',
        'formula': '100 × up_count / total_stock_count',
        'query': "SELECT trade_date,CASE WHEN total_stock_count>0 AND up_count IS NOT NULL "
                 "THEN 100.0*up_count/total_stock_count END AS value,source_id,fetched_at,"
                 "data_version,quality_status,raw_hash,baseline_id FROM market_breadth_daily_v2 "
                 "WHERE source_id='derived/stock_daily_v2+limit_list_d' "
                 "AND baseline_id='historical-real-backfill-v1' ORDER BY trade_date",
        'value_field': 'derived_up_share',
    },
    'csi300': {
        'title': '沪深 300（000300.SH 收盘）', 'unit': 'index points',
        'table': 'benchmark_daily_v2', 'source_id': 'datahubco/index_daily',
        'series_id': '000300.SH', 'value_field': 'close',
        'query': "SELECT trade_date,close AS value,source_id,fetched_at,data_version,"
                 "quality_status,raw_hash FROM benchmark_daily_v2 "
                 "WHERE benchmark_code='000300.SH' AND source_id='datahubco/index_daily' ORDER BY trade_date",
    },
    'us10y': {
        'title': '美国 10 年期国债收益率（DGS10）', 'unit': 'percent',
        'table': 'macro_series_daily_v2', 'source_id': 'fred/DGS10', 'series_id': 'DGS10',
        'value_field': 'value',
        'query': "SELECT trade_date,value,series_name,value_unit,source_id,fetched_at,"
                 "data_version,quality_status,raw_hash FROM macro_series_daily_v2 "
                 "WHERE series_id='DGS10' AND source_id='fred/DGS10' ORDER BY trade_date",
    },
}

GOOD_QUALITY = {'passed', 'verified'}
ARCHIVE_LOCK = threading.Lock()
PUBLISHED_DAILY_SERIES = {
    'stock_daily_volume': ('volume', '股'),
    'stock_daily_close': ('close', '来源原值'),
    'stock_daily_amount': ('amount_yuan', '元'),
}

_QDC_MARKET_COL_MAP = {
    'volume': ('volume_shares', ' 日成交量'),
    'volume_shares': ('volume_shares', ' 日成交量'),
    'close': ('close', ' 日收盘'),
    'amount': ('amount_yuan', ' 日成交额（元）'),
    'amount_yuan': ('amount_yuan', ' 日成交额（元）'),
}


def _resolve_qdc_instrument(conn: sqlite3.Connection, symbol: str) -> str | None:
    raw = (symbol or '').strip().upper()
    if not raw:
        return None
    row = conn.execute(
        'SELECT instrument_id FROM instrument_identity WHERE instrument_id=? ORDER BY publication_id DESC LIMIT 1',
        (raw,),
    ).fetchone()
    if row is not None:
        return str(row[0])
    if '.' in raw:
        code6, suffix = raw.split('.', 1)
        market_alias = {
            'XSHG': 'SH', 'SH': 'SH', 'SSE': 'SH',
            'XSHE': 'SZ', 'SZ': 'SZ', 'SZSE': 'SZ',
            'XBSE': 'BJ', 'BJ': 'BJ', 'BSE': 'BJ',
        }.get(suffix)
        if market_alias:
            row = conn.execute(
                'SELECT instrument_id FROM instrument_identity WHERE code6=? AND market=? ORDER BY publication_id DESC LIMIT 1',
                (code6, market_alias),
            ).fetchone()
            if row is not None:
                return str(row[0])
        return None
    rows = conn.execute(
        'SELECT DISTINCT instrument_id FROM instrument_identity WHERE code6=?',
        (raw,),
    ).fetchall()
    return str(rows[0][0]) if len(rows) == 1 else None


def _published_daily_from_qdc_market(database: Path, series: str, selection: dict, column: str, unit: str):
    publication = int(selection['publication_id'])
    start, end = selection['start'], selection['end']
    date.fromisoformat(start)
    date.fromisoformat(end)
    if start > end:
        raise ValueError('Chart selection dates must be ordered')
    db_col, title_suffix = _QDC_MARKET_COL_MAP[column]
    conn = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute('PRAGMA query_only=ON')
        pub = conn.execute(
            "SELECT id, domain, fingerprint, manifest_json, source_min_day, source_max_day, published_at "
            "FROM dataset_publication WHERE id=? AND domain='stock_daily'",
            (publication,),
        ).fetchone()
        if pub is None:
            raise ValueError('Unknown daily publication')
        agg = conn.execute(
            "SELECT MIN(source_min_day), MAX(source_max_day) FROM dataset_publication WHERE domain='stock_daily' AND id<=?",
            (publication,),
        ).fetchone()
        min_day = (agg[0] if agg and agg[0] else None) or pub['source_min_day']
        max_day = (agg[1] if agg and agg[1] else None) or pub['source_max_day']
        instrument = _resolve_qdc_instrument(conn, selection['symbol'])
        if instrument is None or not min_day or not max_day or not (min_day <= start <= end <= max_day):
            raise ValueError('Chart selection outside published security/date scope')
        rows = conn.execute(
            f'SELECT trade_day, {db_col} AS value FROM ('
            f'  SELECT trade_day, {db_col}, ROW_NUMBER() OVER (PARTITION BY instrument_id, trade_day ORDER BY publication_id DESC) AS rn '
            f'  FROM stock_daily WHERE instrument_id=? AND trade_day BETWEEN ? AND ? AND publication_id<=?'
            f') WHERE rn = 1 ORDER BY trade_day ASC',
            (instrument, start, end, publication),
        ).fetchall()
    finally:
        conn.close()
    points = [dict(trade_date=str(r['trade_day']), value=r['value']) for r in rows]
    if not points:
        raise ValueError('No published daily chart observations')
    return dict(
        series=series,
        title=instrument + title_suffix,
        unit=unit,
        timezone='Asia/Shanghai',
        frequency='daily',
        window='all',
        synthetic=False,
        source_mode='published_daily',
        mode_label='共享业务库已发布日线',
        source_binding=dict(
            source_id='qdc/qdc_market_daily',
            instrument_id=instrument,
            column=db_col,
            publication_id=publication,
            input_fingerprint=pub['fingerprint'],
            platform_updated_at=pub['published_at'],
        ),
        points=points,
        valid_point_count=sum(p['value'] is not None for p in points),
        excluded_points=[],
        excluded_count=0,
        excluded_latest_trade_date=None,
        limitations=['仅含已观测交易日行；停牌/休市不补行、缺失不填 0。'],
    )


def _published_daily_series(database, series, selection):
    if series not in PUBLISHED_DAILY_SERIES or not isinstance(selection, dict):
        raise ValueError('Select a published daily series and explicit publication scope')
    column, unit = PUBLISHED_DAILY_SERIES[series]
    req_col = selection.get('column')
    valid_req_cols = {column} | ({'volume_shares'} if column == 'volume' else {'amount'} if column == 'amount_yuan' else set())
    if req_col not in valid_req_cols:
        raise ValueError('Published column must match the chart series')
    database = Path(database).resolve()
    with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as conn:
        conn.execute('PRAGMA query_only=ON')
        is_qdc_market = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='dataset_publication'"
        ).fetchone() is not None
    if is_qdc_market:
        return _published_daily_from_qdc_market(database, series, selection, column, unit)

    from v2.backend.app.platform_data.daily_store import read_daily

    publication = selection['publication_id']
    with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as conn:
        row = conn.execute('SELECT input_manifest,input_fingerprint FROM daily_publication WHERE id=?',
                           (publication,)).fetchone()
    if row is None:
        raise ValueError('Unknown daily publication')
    metadata = json.loads(row[0])
    instrument = metadata['aliases'].get(selection['symbol'])
    start, end = selection['start'], selection['end']
    date.fromisoformat(start)
    date.fromisoformat(end)
    if instrument is None or not metadata['start'] <= start <= end <= metadata['end']:
        raise ValueError('Chart selection outside published security/date scope')
    points = [dict(trade_date=r['trade_day'], value=r[column]) for r in read_daily(database,
        instrument_id=instrument, start=start, end=end, publication_id=publication)]
    if not points:
        raise ValueError('No published daily chart observations')
    return dict(series=series, title=instrument + (' 日成交量' if column == 'volume' else ' 日收盘'),
        unit=unit, timezone='Asia/Shanghai', frequency='daily', window='all', synthetic=False,
        source_mode='published_daily', mode_label='共享业务库已发布日线',
        source_binding=dict(source_id='qdc/published_daily', instrument_id=instrument, column=column, publication_id=publication,
                            input_fingerprint=row[1], definition_version=metadata.get('mapping_version')),
        points=points, valid_point_count=sum(p['value'] is not None for p in points),
        excluded_points=[], excluded_count=0, excluded_latest_trade_date=None,
        limitations=metadata.get('limitations', []))


def _window_start(latest_date: str | None, window: str) -> str | None:
    if not latest_date or window == 'all':
        return None
    years = 1 if window == '1y' else 5
    latest = date.fromisoformat(latest_date)
    try:
        return latest.replace(year=latest.year - years).isoformat()
    except ValueError:  # February 29 in a non-leap target year.
        return latest.replace(year=latest.year - years, day=28).isoformat()


def _read_serendipity_rows(database: Path, series: str):
    binding = SERENDIPITY_SERIES[series]
    # mode=ro also prevents silently creating a new database on a mistyped path.
    connection = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)
    connection.row_factory = sqlite3.Row
    try:
        connection.execute('PRAGMA query_only=ON')
        raw_rows = [dict(row) for row in connection.execute(binding['query'])]
    finally:
        connection.close()
    raw_rows.sort(key=lambda row: row['trade_date'])
    included = [row for row in raw_rows if str(row.get('quality_status') or '').lower() in GOOD_QUALITY]
    excluded = [row for row in raw_rows if str(row.get('quality_status') or '').lower() not in GOOD_QUALITY]
    return binding, included, excluded


def _snapshot_note(data: dict, revision: str) -> str:
    frequency = ('月频，日期表示统计月份' if data['frequency'] == 'monthly' else '日频，来源交易日'
                 ) if qdc_charts.binding(data['series']) else '日频；Asia/Shanghai'
    if data['frequency'] == 'weekly':
        frequency = '周频，日期表示统计周'
    if data['series'] == 'mkt-economy':
        frequency = '月度指标，横轴为公布日'
    if data['series'] in ascend_charts.PANELS:
        frequency = {'report':'披露日','event':'事件日','daily':'交易日'}[data['frequency']]
    return '\n'.join([
        '# ' + data['title'] + ' · 固定数据版本', '',
        f"数据模式：{data['mode_label']}；范围：指标全部已存数据；单位：{data['unit']}；{frequency}。", '',
        '绑定：`' + json.dumps(data['source_binding'], ensure_ascii=False, sort_keys=True) + '`', '',
        f"版本指纹：`{revision}`；有效点数：{data['valid_point_count']}；日期槽数：{len(data['points'])}；质量过滤点数：{data['excluded_count']}。", '',
        f"数据范围：{data['points'][0]['trade_date'] if data['points'] else '无'} 至 {data['points'][-1]['trade_date'] if data['points'] else '无'}。", '',
        '显示窗口不改变此版本。完整逐点数值、来源、质量及原始指纹见JSON；被过滤的原值仅供追溯。', '',
        '[完整数据版本与逐点元数据](' + revision + '.json)', '',
    ])


def _data_revision(data: dict) -> str:
    # Fetch timestamps describe polling, not a change in the observations.
    payload = {key: value for key, value in data.items() if key != 'revision'}
    if payload.get('source_mode') == 'published_daily':
        payload['source_binding'] = {key: value for key, value in payload['source_binding'].items()
                                     if key not in ('publication_id', 'input_fingerprint', 'platform_updated_at')}
    for field in ('points', 'excluded_points'):
        payload[field] = [{key: value for key, value in row.items() if key != 'fetched_at'}
                          for row in payload[field]]
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, allow_nan=False)
    return hashlib.sha256(encoded.encode('utf-8')).hexdigest()


def _index_markdown(index: dict) -> str:
    lines = ['# 动态图数据版本索引', '',
             '<!-- generated-by: scripts/obsidian_market/live_chart.py -->', '',
             '由隔离图表服务维护。每个 Markdown/JSON 版本文件按内容指纹命名，历史数据文件不覆写。', '',
             '| 记录时间（UTC） | 序列 | 截止日 | 窗口 | 有效/过滤 | 来源 | 固定版本 |',
             '|---|---|---|---|---:|---|---|']
    for item in index['versions']:
        rev = item['revision']
        lines.append('| ' + ' | '.join([
            item.get('recorded_at', ''), item.get('title', item.get('series', '')),
            item.get('latest_trade_date') or '无', item.get('window', ''),
            f"{item.get('valid_points', 0)}/{item.get('excluded_points', 0)}",
            item.get('source_id') or item.get('source_mode', ''),
            f'[{rev[:12]}]({rev}.md)',
        ]) + ' |')
    lines.extend(['', '`dynamic-chart-index.json` 保存可机读版本索引；正文判断应记录所引用版本的完整指纹。', ''])
    return '\n'.join(lines)


def _record_snapshot_index(archive: Path, data: dict, revision: str):
    index_path = archive / 'dynamic-chart-index.json'
    index = {'managed_by': 'scripts/obsidian_market/live_chart.py',
             'schema_version': 2, 'versions': []}
    markdown_path = archive / '动态图数据索引.md'
    changed = True
    if index_path.exists():
        index = json.loads(index_path.read_text(encoding='utf-8'))
        if set(index) != {'managed_by', 'schema_version', 'versions'} or \
                index.get('managed_by') != 'scripts/obsidian_market/live_chart.py' or \
                index.get('schema_version') != 2 or not isinstance(index.get('versions'), list):
            raise ValueError('dynamic-chart-index.json is not owned by the chart service')
        allowed_entry_keys = {'revision', 'series', 'title', 'window', 'latest_trade_date',
                              'valid_points', 'excluded_points', 'source_id', 'source_mode', 'recorded_at'}
        for item in index['versions']:
            if set(item) != allowed_entry_keys or not (item.get('series') in SYNTHETIC_SERIES
                    or item.get('series') in SERENDIPITY_SERIES or item.get('series') in PUBLISHED_DAILY_SERIES
                    or item.get('series') in market_charts.PANELS
                    or item.get('series') in ascend_charts.PANELS or qdc_charts.binding(item.get('series'))):
                raise ValueError('dynamic-chart-index.json has an unexpected entry')
        old_markdown = _index_markdown(index)
        if markdown_path.exists() and markdown_path.read_text(encoding='utf-8') != old_markdown:
            raise ValueError('动态图数据索引.md contains a manual or conflicting edit')
        changed = not any(item.get('revision') == revision for item in index.get('versions', []))
    elif markdown_path.exists():
        raise ValueError('动态图数据索引.md exists without its chart-service index')
    if changed:
        points = data.get('points', [])
        index.setdefault('versions', []).append({
            'revision': revision,
            'series': data['series'],
            'title': data['title'],
            'window': data['window'],
            'latest_trade_date': data.get('valid_latest_trade_date') or (points[-1]['trade_date'] if points else None),
            'valid_points': data['valid_point_count'],
            'excluded_points': data['excluded_count'],
            'source_id': data['source_binding'].get('source_id'),
            'source_mode': data['mode_label'],
            'recorded_at': datetime.now(timezone.utc).isoformat(),
        })
    index['versions'].sort(key=lambda item: item.get('recorded_at', ''), reverse=True)
    if not changed and index_path.exists() and markdown_path.exists():
        return
    atomic_json(index_path, index)
    write(archive, '动态图数据索引.md', _index_markdown(index))


def snapshot(database, archive, series, source_mode='synthetic', window='5y', qdc_root=None,
             published_selection=None):
    if window not in ('1y', '5y', 'all'):
        raise ValueError('unknown chart window')
    if source_mode == 'published_daily':
        if qdc_root is not None:
            raise ValueError('Published daily charts use the explicit platform database selection')
        data = _published_daily_series(database, series, published_selection)
    elif qdc_root is not None and series in ascend_charts.PANELS:
        data = ascend_charts.read(qdc_root, series)
    elif qdc_root is not None and series in market_charts.PANELS:
        data = market_charts.read(qdc_root, series)
    elif qdc_root is not None and qdc_charts.binding(series):
        data = qdc_charts.read_series(qdc_root, series)
    elif source_mode == 'synthetic':
        if series not in SYNTHETIC_SERIES:
            raise ValueError(f'No synthetic series bound: {series}')
        title, unit, query = SYNTHETIC_SERIES[series]
        connection = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute('PRAGMA query_only=ON')
            points = [dict(row) for row in connection.execute(query)]
        finally:
            connection.close()
        data = dict(series=series, title=title, unit=unit, timezone='Asia/Shanghai',
                    frequency='daily', window='all', synthetic=True,
                    mode_label='合成隔离数据',
                    source_binding={'source_id': 'synthetic/live-chart'},
                    points=points, valid_point_count=len(points), excluded_points=[], excluded_count=0,
                    excluded_latest_trade_date=None)
    elif source_mode == 'serendipity-v2':
        if series not in SERENDIPITY_SERIES:
            raise ValueError(f'No Serendipity V2 series bound: {series}')
        binding, all_accepted, all_excluded = _read_serendipity_rows(database, series)
        raw_latest = max((str(row['trade_date']) for row in all_accepted + all_excluded), default=None)
        accepted, excluded = all_accepted, all_excluded
        excluded_points = [{key: row.get(key) for key in (
            'trade_date', 'value', 'source_id', 'fetched_at', 'data_version',
            'quality_status', 'raw_hash', 'baseline_id'
        ) if key in row} for row in excluded]
        excluded_gaps = [dict(row, value=None, quality_excluded=True) for row in excluded]
        points = sorted([*accepted, *excluded_gaps], key=lambda row: row['trade_date'])
        latest_point = accepted[-1] if accepted else None
        data = dict(
            series=series, title=binding['title'], unit=binding['unit'],
            timezone='Asia/Shanghai', frequency='daily', window='all',
            synthetic=False, mode_label='Serendipity V2 数据库只读',
            source_binding={key: value for key, value in binding.items()
                            if key not in ('query', 'title', 'unit')},
            points=points, valid_point_count=len(accepted), excluded_points=excluded_points,
            excluded_count=len(excluded),
            excluded_latest_trade_date=max((str(row['trade_date']) for row in excluded), default=None),
            source_latest_trade_date=raw_latest,
            valid_latest_trade_date=latest_point['trade_date'] if latest_point else None,
        )
    else:
        raise ValueError(f'Unknown source mode: {source_mode}')

    revision = _data_revision(data)
    data['revision'] = revision
    path = archive / (revision + '.json')
    note = archive / (revision + '.md')
    # A repeated poll never changes an existing historical version.
    with ARCHIVE_LOCK:
        if path.exists():
            stored = json.loads(path.read_text(encoding='utf-8'))
            if stored.get('revision') != revision or _data_revision(stored) != revision:
                raise ValueError('fixed chart snapshot was edited or has a fingerprint conflict')
            data = stored
        else:
            atomic_json(path, data)
        expected_note = _snapshot_note(data, revision)
        if note.exists() and note.read_text(encoding='utf-8') != expected_note:
            raise ValueError('fixed chart Markdown snapshot contains a manual edit')
        if not note.exists():
            write(archive, revision + '.md', expected_note)
        _record_snapshot_index(archive, data, revision)
    # Window and age belong to the live response, never to the immutable archive.
    data = dict(data)
    if source_mode == 'published_daily':
        data['requested_publication_id'] = published_selection['publication_id']
    latest = max((row['trade_date'] for row in data['points']), default=None)
    cutoff = _window_start(latest, window)
    data['window'] = window
    for field in ('points', 'excluded_points'):
        data[field] = [row for row in data[field] if cutoff is None or row['trade_date'] >= cutoff]
    accepted = [row for row in data['points'] if not row.get('quality_excluded') and row['value'] is not None]
    data['valid_point_count'] = len(accepted)
    data['excluded_count'] = len(data['excluded_points'])
    valid_latest = accepted[-1]['trade_date'] if accepted else None
    data['valid_latest_trade_date'] = valid_latest
    data['excluded_latest_trade_date'] = max((row['trade_date'] for row in data['excluded_points']), default=None)
    today = datetime.now(ZoneInfo('Asia/Shanghai')).date()
    data['freshness_days'] = (today - date.fromisoformat(valid_latest)).days if valid_latest else None
    return data


def serve(database, archive, library, port, source_mode='synthetic', qdc_root=None,
          published_selection=None, project_vault=None):
    if source_mode == 'published_daily' and qdc_root is not None:
        raise ValueError('Published daily charts use the explicit platform database selection')
    available_series = PUBLISHED_DAILY_SERIES if source_mode == 'published_daily' else (
        SYNTHETIC_SERIES if source_mode == 'synthetic' else SERENDIPITY_SERIES)
    if source_mode == 'qdc':
        if qdc_root is None:
            raise ValueError('QDC charts require the QDC data root')
        available_series = set()
    if source_mode == 'published_daily':
        req_col = (published_selection or {}).get('column')
        norm_col = {'volume_shares': 'volume', 'amount': 'amount_yuan'}.get(req_col, req_col)
        available_series = {key: value for key, value in available_series.items()
                            if value[0] == norm_col}
    if qdc_root is not None:
        available_series = set(available_series) | set(qdc_charts.SERIES) | set(market_charts.PANELS)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            try:
                if route == '/projects/compare' and project_vault is not None:
                    body = Path(__file__).with_name('project_compare.html').read_bytes()
                    mime = 'text/html; charset=utf-8'
                elif route == '/projects/catalog' and project_vault is not None:
                    from .project_compare import catalog
                    body = json.dumps(catalog(project_vault), ensure_ascii=False, allow_nan=False).encode('utf-8')
                    mime = 'application/json; charset=utf-8'
                elif route == '/echarts.js':
                    body, mime = library.read_bytes(), 'text/javascript'
                elif route.startswith('/chart/'):
                    series = route.rsplit('/', 1)[1]
                    if series not in available_series and not (
                        qdc_root and series in ('market', 'gold', 'crude', 'ascend')
                    ):
                        self.send_error(404)
                        return
                    template = 'market_chart.html' if qdc_root and series == 'market' else 'live_chart.html'
                    if series == 'ascend':
                        template = 'ascend_chart.html'
                    body = Path(__file__).with_name(template).read_bytes()
                    if template == 'market_chart.html':
                        body = body.replace(b'__PANELS__', json.dumps({k:v[0] for k,v in market_charts.PANELS.items()}).encode())
                    if template == 'ascend_chart.html':
                        body = body.replace(b'__PANELS__', json.dumps({k:v[0] for k,v in ascend_charts.PANELS.items()}).encode())
                    body = body.replace(b'__SOURCE_MODE__', source_mode.encode('ascii'))
                    body = body.replace(b'__HAS_QDC__', b'true' if qdc_root is not None else b'false')
                    catalog = {}
                    if qdc_root is not None and series in ('gold', 'crude'):
                        catalog = qdc_charts.contract_catalog(qdc_root, 'au' if series == 'gold' else 'sc')
                    body = body.replace(b'__CONTRACT_CATALOG__', json.dumps(catalog).encode('ascii'))
                    indicators = {}
                    if qdc_root is not None and series in ('gold','crude'):
                        prefixes = ('etf-', 'au-main-') if series == 'gold' else ('spot-', 'oil-')
                        indicators = {k:v[2] for k,v in qdc_charts.SERIES.items() if k.startswith(prefixes)}
                        if series == 'gold':
                            indicators.update({'iv-'+m:qdc_charts.binding('iv-'+m)[2]
                                               for m in qdc_charts.iv_months(qdc_root)})
                    body = body.replace(b'__INDICATORS__', json.dumps(indicators).encode('ascii'))
                    mime = 'text/html; charset=utf-8'
                elif route.startswith('/data/'):
                    series = route.rsplit('/', 1)[1]
                    if series not in available_series and not (qdc_root and (series in ascend_charts.PANELS or qdc_charts.binding(series))):
                        self.send_error(404)
                        return
                    window = parse_qs(urlsplit(self.path).query).get('window', ['5y'])[0]
                    data = snapshot(database, archive, series, source_mode, window, qdc_root,
                                    published_selection)
                    data['checked_at'] = datetime.now(timezone.utc).isoformat()
                    body = json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8')
                    mime = 'application/json; charset=utf-8'
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header('Content-Type', mime)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                return
            except (sqlite3.Error, OSError, ValueError):
                self.send_error(503, 'Isolated data unavailable')

    ThreadingHTTPServer(('127.0.0.1', port), Handler).serve_forever()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--library', type=Path, required=True)
    parser.add_argument('--port', type=int, default=8874)
    parser.add_argument('--source-mode', choices=('synthetic', 'serendipity-v2', 'published_daily'), default='synthetic')
    parser.add_argument('--published-selection', type=Path)
    args = parser.parse_args()
    selection = json.loads(args.published_selection.read_text(encoding='utf-8')) if args.published_selection else None
    serve(args.database, args.archive, args.library, args.port, args.source_mode,
          published_selection=selection)

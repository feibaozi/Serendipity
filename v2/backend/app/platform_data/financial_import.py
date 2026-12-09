"""Scoped current financial observations; immutable publications, no historical scoring."""
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
import sqlite3

import pyarrow.dataset as ds

from .daily_import import _read_partition


SOURCE_DEFINITIONS = {
    'XSMLL': '销售毛利率(%)', 'XSJLL': '销售净利率(%)', 'ZCFZL': '资产负债率(%)',
    'TOTALOPERATEREVETZ': '营业总收入同比增长(%)',
    'PARENTNETPROFITTZ': '归母净利润同比增长(%)', 'ROEJQ': '净资产收益率(加权,%)',
}
FIELDS = dict(zip(SOURCE_DEFINITIONS, (
    'sales_gross_margin_pct', 'sales_net_margin_pct', 'debt_to_assets_pct',
    'total_operating_revenue_yoy_pct', 'parent_netprofit_yoy_pct', 'weighted_roe_pct')))
FACT_COLUMNS = ('instrument_id', 'report_period', 'report_type', 'disclosure_date',
                'currency', *FIELDS.values())
SCHEMA = '''
CREATE TABLE IF NOT EXISTS financial_publication(
 id INTEGER PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, contract TEXT NOT NULL, manifest TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS financial_fact(
 publication_id INTEGER NOT NULL REFERENCES financial_publication(id),
 instrument_id TEXT NOT NULL, report_period TEXT NOT NULL, report_type TEXT,
 disclosure_date TEXT, currency TEXT NOT NULL,
 sales_gross_margin_pct REAL, sales_net_margin_pct REAL, debt_to_assets_pct REAL,
 total_operating_revenue_yoy_pct REAL, parent_netprofit_yoy_pct REAL, weighted_roe_pct REAL,
 PRIMARY KEY(instrument_id,report_period,publication_id));
'''


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False)


def _day(value):
    if value in (None, ''):
        return None
    if isinstance(value, date):
        return value.isoformat()[:10]
    return datetime.fromisoformat(value).date().isoformat()


def prepare_financial_import(source_root, symbols, report_period):
    """Read explicit issuer observations with current identity, not historical availability."""
    period = date.fromisoformat(report_period)
    if not symbols:
        raise ValueError('Require explicit financial identities')
    root = Path(source_root).resolve()
    files = []

    def checked_path(relative):
        path = root / relative
        if path.is_symlink() or not path.resolve().is_relative_to(root):
            raise ValueError('Financial file outside source root')
        return path

    def read(relative, columns, predicate=None):
        rows, info = _read_partition(checked_path(relative), columns, predicate)
        files.append(dict(path=relative, **info))
        return rows

    dictionary = checked_path('数据字典.json').read_bytes()
    content = json.loads(dictionary)
    dataset = next(x for x in content['数据集'] if x['文件夹'] == 'cn_financial_indicator')
    descriptions = {f['字段']: f['说明'] for t in dataset['表'] if t['子文件夹'] == 'full'
                    for f in t['字段']}
    if any(descriptions.get(k) != v for k, v in SOURCE_DEFINITIONS.items()):
        raise ValueError('Financial dictionary definitions changed')
    files.append(dict(path='数据字典.json', sha256=hashlib.sha256(dictionary).hexdigest(), bytes=len(dictionary)))
    requested = set(symbols)
    identity_rows = read('cn_governance/listing_identity/full/all.parquet',
        ['symbol', 'code6', 'name', 'market', 'listing_date'],
        ds.field('symbol').isin(sorted(requested)) | ds.field('code6').isin(sorted(s.split('.')[0] for s in requested)))
    identities, aliases = {}, {}
    for row in identity_rows:
        canonical, source = row['symbol'], f"{row['code6']}.{row['market']}"
        if not {canonical, source}.intersection(requested):
            continue
        suffix = {'SH': 'XSHG', 'SZ': 'XSHE', 'BJ': 'XBSE'}.get(row['market'])
        if suffix is None or canonical != f"{row['code6']}.{suffix}":
            raise ValueError('Conflicting financial identity code')
        if canonical in identities and identities[canonical] != row:
            raise ValueError('Conflicting financial identity')
        identities[canonical] = row
        for alias in (canonical, source):
            if alias in aliases and aliases[alias] != canonical:
                raise ValueError('Ambiguous financial identity')
            aliases[alias] = canonical
    if requested - aliases.keys():
        raise ValueError('Unknown financial identity')
    source_symbols = {f"{r['code6']}.{r['market']}": r['symbol'] for r in identities.values()}
    columns = ['SECUCODE', 'SECURITY_CODE', 'SECURITY_NAME_ABBR', 'REPORT_DATE',
               'NOTICE_DATE', 'UPDATE_DATE', 'REPORT_TYPE', 'CURRENCY', *FIELDS]
    source_rows = read(f'cn_financial_indicator/full/{period:%Y-%m}.parquet', columns,
                       ds.field('SECUCODE').isin(sorted(source_symbols)))
    records, observations, matched = {}, {}, 0
    for row in source_rows:
        if _day(row['REPORT_DATE']) != report_period:
            continue
        canonical = source_symbols[row['SECUCODE']]
        identity = identities[canonical]
        if row['SECURITY_CODE'] != identity['code6']:
            raise ValueError('Financial source code conflicts with identity')
        if not identity['name'] or row['SECURITY_NAME_ABBR'] != identity['name']:
            raise ValueError('Financial source name conflicts with identity')
        if not isinstance(row['CURRENCY'], str) or not row['CURRENCY'].strip():
            raise ValueError('Missing financial currency')
        notice, update = _day(row['NOTICE_DATE']), _day(row['UPDATE_DATE'])
        if notice and notice < report_period:
            raise ValueError('Financial disclosure date predates report period')
        if notice and update and update < notice:
            raise ValueError('Financial update date predates disclosure')
        values = {}
        for native, field in FIELDS.items():
            value = row[native]
            if value is not None and (type(value) not in (int, float) or not math.isfinite(value)):
                raise ValueError('Nonfinite financial value')
            values[field] = value
        fact = dict(instrument_id=canonical, report_period=report_period,
            report_type=row['REPORT_TYPE'], disclosure_date=notice, currency=row['CURRENCY'],
            **values)
        observation = dict(source_update_date=update,
            source_metadata={key: value.isoformat() if isinstance(value, date) else value
                             for key in ('REPORT_DATE','NOTICE_DATE','UPDATE_DATE') for value in [row[key]]})
        if canonical in records and (records[canonical] != fact or observations[canonical] != observation):
            raise ValueError('Conflicting financial key without authoritative revision order')
        records[canonical] = fact
        observations[canonical] = observation
        matched += 1
    for item in files:
        with checked_path(item['path']).open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != item['sha256']:
                raise ValueError('Financial source changed during selection')
    contract = dict(mapping_version='qdc-financial-current-v1', time_mode='current_source_revision',
        identity_relation='current_issuer_association', consolidation_scope='unknown',
        source_id='qdc/cn_financial_indicator', disclosure_precision_rule='date_when_present_else_unknown',
        definitions={FIELDS[k]: v for k,v in SOURCE_DEFINITIONS.items()}, units={v: 'percent' for v in FIELDS.values()},
        limitations=['Current issuer association only; report periods may predate exchange listing.',
                     'Disclosure precision is date only; current revisions do not prove historical availability.',
                     'Consolidation scope and complete original/revision chain are unverified.',
                     'Weighted ROE, total revenue growth and parent-profit growth retain their source definitions.'])
    manifest = dict(source_root=str(root), aliases=aliases, report_period=report_period, files=files,
                    observations=observations,
                    identities={k: dict(name=v['name'], market=v['market'], listing_date=_day(v['listing_date']),
                                        source_symbol=f"{v['code6']}.{v['market']}") for k,v in identities.items()},
                    missing_observations=sorted(set(identities)-records.keys()), duplicate_rows=matched-len(records))
    return dict(contract=contract, manifest=manifest, records=[records[k] for k in sorted(records)])


def publish_financial_import(path, prepared):
    """Publish a complete, fixed current-source selection to an explicitly chosen database."""
    if not prepared['records'] or prepared['manifest']['missing_observations']:
        raise ValueError('Missing financial observations; narrow scope explicitly')
    destination = Path(path).resolve()
    if destination.is_relative_to(Path(prepared['manifest']['source_root']).resolve()):
        raise ValueError('Financial destination must be outside source root')
    fingerprint = hashlib.sha256(_encode(prepared).encode()).hexdigest()
    with sqlite3.connect(destination) as conn:
        conn.execute('PRAGMA foreign_keys=ON')
        conn.executescript(SCHEMA)
        conn.execute('BEGIN IMMEDIATE')
        previous = conn.execute('SELECT id FROM financial_publication WHERE fingerprint=?', (fingerprint,)).fetchone()
        if previous:
            return dict(publication_id=previous[0], reused=True, changed_facts=0)
        publication = conn.execute('INSERT INTO financial_publication(fingerprint,contract,manifest) VALUES(?,?,?)',
            (fingerprint, _encode(prepared['contract']), _encode(prepared['manifest']))).lastrowid
        changed = 0
        for row in prepared['records']:
            values = tuple(row[key] for key in FACT_COLUMNS)
            old = conn.execute(f"SELECT {','.join(FACT_COLUMNS)} FROM financial_fact WHERE instrument_id=? AND report_period=? "
                               'ORDER BY publication_id DESC LIMIT 1', (row['instrument_id'],row['report_period'])).fetchone()
            if old != values:
                changed += 1
                conn.execute(f"INSERT INTO financial_fact VALUES({','.join('?' for _ in range(len(values)+1))})",
                             (publication,*values))
    return dict(publication_id=publication, reused=False, changed_facts=changed)


def read_financial_period(path, publication_id, symbol, report_period):
    """Read an explicit immutable publication; never route to historical scores or the network."""
    date.fromisoformat(report_period)
    with sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True) as conn:
        metadata = conn.execute('SELECT manifest,contract FROM financial_publication WHERE id=?', (publication_id,)).fetchone()
        if metadata is None:
            raise ValueError('Unknown financial publication')
        manifest, contract = map(json.loads, metadata)
        if symbol not in manifest['aliases'] or report_period != manifest['report_period']:
            raise ValueError('Outside published financial scope')
        row = conn.execute(f"SELECT publication_id,{','.join(FACT_COLUMNS)} FROM financial_fact "
                           'WHERE instrument_id=? AND report_period=? AND publication_id<=? ORDER BY publication_id DESC LIMIT 1',
                           (manifest['aliases'][symbol],report_period,publication_id)).fetchone()
    if row is None:
        raise ValueError('Missing fixed financial fact')
    fact = dict(zip(FACT_COLUMNS, row[1:]))
    identity = manifest['identities'][fact['instrument_id']]
    listed = identity['listing_date']
    return dict(fact, **identity, **manifest['observations'][fact['instrument_id']],
                fact_publication_id=row[0], listed_at_report_date=report_period >= listed if listed else None,
                disclosure_precision='date' if fact['disclosure_date'] else 'unknown',
                publication_id=publication_id, status='observed',
                source_files=manifest['files'], **contract)

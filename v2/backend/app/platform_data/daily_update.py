"""Explicit QDC daily shadow updates invoked by the existing pipeline runner."""
from pathlib import Path
from contextlib import closing
import json
import shutil
import sqlite3
from time import perf_counter
from typing import Literal
from uuid import uuid4

import pyarrow as pa

from pydantic import BaseModel, ConfigDict, Field

from .daily_import import prepare_daily_import, publish_daily_import
from .daily_store import initialize


def _refresh_calendars(store, source, prepared):
    from .daily_products import product_exchanges
    from .reference_import import prepare_reference_import, publish_reference_import
    manifest = prepared['manifest']
    requested = set(product_exchanges(manifest).values())
    targets = {}
    with closing(sqlite3.connect(store)) as conn:
        for reference_path, definition in conn.execute('SELECT reference_path,definition FROM daily_product WHERE reference_path IS NOT NULL'):
            selection = json.loads(definition)
            if (requested & set(product_exchanges(selection).values()) and
                    selection['start'] <= manifest['end'] and manifest['start'] <= selection['end']):
                targets[reference_path] = Path(reference_path).resolve()
    publications, outcomes = {}, []
    for reference_path, target in targets.items():
        # Existing product configuration selects the destination, never an Agent input.
        if not target.is_relative_to(store.parent) or target.is_relative_to(source):
            outcomes.append(dict(reference_path=reference_path, status='not_updated', reason='Reference target must be within platform store parent and outside source root'))
            continue
        try:
            reference = prepare_reference_import(source, manifest['symbols'], manifest['start'], manifest['end'], components=['calendar'])
            if reference['manifest']['missing_files'] or not reference['data']['calendar']:
                outcomes.append(dict(reference_path=reference_path, status='not_updated', reason='Requested calendar unavailable', missing_files=reference['manifest']['missing_files']))
                continue
            published = publish_reference_import(target, reference)
            publications[reference_path] = published['publication_id']
            outcomes.append(dict(reference_path=reference_path, status='published', **published))
        except (ValueError, TypeError, KeyError, OSError, sqlite3.Error, pa.ArrowException) as error:
            incident = store.parent / 'reference-update-incidents' / uuid4().hex
            incident.mkdir(parents=True)
            evidence = incident / 'evidence.json'
            detail = dict(reference_path=reference_path, status='not_updated', reason=str(error), error_type=type(error).__name__,
                          source_root=str(source), symbols=manifest['symbols'], start=manifest['start'], end=manifest['end'], price_publication_blocked=False)
            detail['captured_after_error'] = []
            detail['capture_errors'] = []
            for relative in ('cn_governance/listing_identity/full/all.parquet', 'trade_calendar/full/all.parquet'):
                original = source / relative
                if original.is_file() and original.resolve().is_relative_to(source):
                    try:
                        copied = incident / relative
                        copied.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(original, copied)
                        detail['captured_after_error'].append(relative)
                    except OSError as capture_error:
                        detail['capture_errors'].append(str(capture_error))
            evidence.write_text(json.dumps(detail, ensure_ascii=False, indent=2), encoding='utf-8')
            outcomes.append(dict(**detail, evidence_path=str(evidence)))
    return publications, outcomes


class DailyUpdateSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_root: Path
    store_path: Path
    volume_unit: Literal['shares', 'lots']
    amount_unit: Literal['yuan', 'ten_thousand_yuan', 'unconfirmed'] = 'unconfirmed'
    unit_evidence: str = Field(min_length=1)


def run_daily_update(config):
    """Write only the caller's explicit platform scope; never fetch missing data."""
    settings = DailyUpdateSettings.model_validate(config['qdc_daily'])
    source = settings.source_root.resolve()
    store = settings.store_path.resolve()
    if store.is_relative_to(source):
        raise ValueError('Platform store must be outside the read-only QDC source root')
    if not store.parent.is_dir():
        raise ValueError('Platform store parent must already exist')
    started = perf_counter()
    prepared = prepare_daily_import(source, config['symbols'], config['start_date'],
        config['end_date'], volume_unit=settings.volume_unit, amount_unit=settings.amount_unit,
        unit_evidence=settings.unit_evidence)
    manifest = prepared['manifest']
    if manifest['missing_months'] or not prepared['records']:
        return dict(status='blocked', error_code='qdc_daily_scope_incomplete',
            missing_months=manifest['missing_months'], observed_keys=manifest['distinct_keys'],
            previous_publication_preserved=True, elapsed_seconds=perf_counter()-started)
    initialize(store)
    references, reference_updates = _refresh_calendars(store, source, prepared)
    result = publish_daily_import(store, prepared, reference_publications=references)
    return dict(status='succeeded', publication_id=result['id'], reused=result['reused'],
        inserted=result['inserted'], revised=result['revised'], unchanged=result['unchanged'],
        observed_keys=manifest['distinct_keys'], duplicate_rows=manifest['duplicate_rows'],
        source_bytes=sum(item['bytes'] for item in manifest['files']),
        elapsed_seconds=perf_counter()-started, limitations=manifest['limitations'], reference_updates=reference_updates)

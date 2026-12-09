"""Local research tools independent of team assignments."""
from . import library_metadata


def coverage(candidate_id, symbol_field, date_field, symbols, start, end, timestamp_transform=None):
    import pyarrow.dataset as ds
    import pyarrow.parquet as pq
    from . import single_agent_dataset as inputs
    spec = inputs.Selection.model_validate(dict(candidate_id=candidate_id,
        symbol_field=symbol_field, date_field=date_field, symbols=symbols,
        start=start, end=end, columns={date_field: date_field}, timestamp_transform=timestamp_transform))
    source, items = library_metadata._build_catalogue()
    item = next((i for i in items if i['candidate_id'] == candidate_id), None)
    if item is None:
        raise ValueError('Candidate changed; discover its current metadata')
    matching = 0
    for path, identity in inputs._files(item, spec):
        schema = pq.read_schema(path)
        inputs._columns(schema, spec)
        scanner = ds.dataset(path, format='parquet').scanner(columns=[symbol_field, date_field],
            filter=inputs.selection_filter(schema, spec), batch_size=65536, use_threads=False)
        for batch in scanner.to_batches():
            matching += batch.num_rows
        after = path.stat()
        if (identity['size'], identity['modified_ns']) != (after.st_size, after.st_mtime_ns):
            raise ValueError('Source changed during read; coverage is unverified')
    return dict(candidate_id=candidate_id, source_version=source['version'],
        matching_rows=matching, scan_complete=True,
        scope=dict(symbols=symbols, start=start, end=end),
        metadata_only=False, answer_computed=False,
        basis='actual selected object and date keys; metric values not read',
        trading_calendar_verified=False)


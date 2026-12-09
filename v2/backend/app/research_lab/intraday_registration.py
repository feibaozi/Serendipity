"""Register a genuine directory artifact, not a substitute daily-price snapshot."""
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from . import intraday_catalogue, intraday_selection
from .planning import canonical, digest, seal


def create_review(flow, question, partitions, *, confirmed_dates):
    selections = sorted(set(partitions))
    if len(selections) != len(partitions) or not 1 <= len(selections) <= 8 or not confirmed_dates:
        raise ValueError("invalid local directory selection or missing calendar")
    directory = [intraday_catalogue.preview(table, part) for table, part in selections]
    if any(item["missing"] for item in directory):
        raise ValueError("incomplete selected directory")
    dates = [d.isoformat() for d in sorted(set(confirmed_dates))]
    manifest = seal([directory, dates])
    relative = f"intraday-directory-{manifest}.parquet"
    path = Path(flow.ws.root) / relative
    with path.open("xb") as out:
        pq.write_table(pa.Table.from_pylist([
            {"table_id": row["table"], "partition": row["partition"], "footer": canonical(row)}
            for row in directory]), out)
    flow.register_dataset(dict(dataset_id=manifest, snapshot=relative, sha256=digest(path),
        symbols=sorted({row["table"] for row in directory}), calendar=dates, research_allowed=True,
        external_allowed=False, available_time="unknown", volume_unit="unknown", adjustment="unknown",
        availability_basis="Intraday directory manifest only; identifiers are table IDs, not securities. "
                           "No daily method capability and no authority to send raw rows."))
    project = flow.create(question, manifest)
    chosen = intraday_selection.select(flow.ws.root, project, selections)
    expected = seal(dict(scope="frozen_footer_only", research_rows_included=False, execution_authorized=False,
                         partitions=directory))
    if chosen != expected:
        raise ValueError("directory changed during registration")
    return dict(project=project, dataset_id=manifest, directory_hash=chosen)

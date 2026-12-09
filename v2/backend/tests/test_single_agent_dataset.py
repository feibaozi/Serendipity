from datetime import date, datetime
import pytest
import pyarrow as pa
import pyarrow.parquet as pq
from app.research_lab import single_agent_dataset as data


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path / "source"
    root.mkdir()
    pq.write_table(pa.table({"code": [123, 456], "day": [date(2026, 1, 2)]*2,
                            "metric": [-2.0, 3.0]}), root / "sample.parquet")
    item = dict(candidate_id="library_"+"a"*64, dataset_folder=".", table_label="sample",
                fields=[], partitions=[dict(partition="sample.parquet", bytes=(root/"sample.parquet").stat().st_size,
                date_range_known=True, date_min="2026-01-01", date_max="2026-01-31")])
    monkeypatch.setattr(data.library_metadata, "_source_root", lambda: root)
    monkeypatch.setattr(data.library_metadata, "_build_catalogue", lambda: ({"version":"current"}, [item]))
    return root, item


def selection(item, symbol="123"):
    return dict(candidate_id=item["candidate_id"], symbol_field="code", date_field="day",
                symbols=[symbol], start="2026-01-01", end="2026-01-31",
                columns={"object":"code", "date":"day", "value":"metric"})


def test_prepare_multiple_inputs_does_not_read_values_or_compute(tmp_path, source, monkeypatch):
    monkeypatch.setattr(data.ds, "dataset", lambda *a,**k: pytest.fail("prepare must not scan observations"))
    result = data.prepare(tmp_path/"session", {"left":selection(source[1]), "right":selection(source[1],"456")})
    assert result["status"] == "prepared"
    assert result["answer_computed"] is False
    assert set(result["schemas"]) == {"left", "right"}
    assert [x['dtype'] for x in result['schemas']['left']] == ['date32[day]', 'int64', 'double']
    assert str(source[0]) not in str(result)


def test_materialize_public_data_keeps_aliases(tmp_path, source):
    directory=tmp_path/"session"
    result=data.prepare(directory, {"left":selection(source[1]),"right":selection(source[1],"456")})
    tables=data.materialize(directory,result["dataset_handle"])
    assert data.ds.dataset(tables['left'], format='parquet').to_table().to_pylist() == [dict(object=123,date=date(2026,1,2),value=-2.0)]
    assert data.ds.dataset(tables['right'], format='parquet').to_table()['value'].to_pylist() == [3.0]


def test_unknown_column_is_rejected_before_any_scan(tmp_path, source):
    picked=selection(source[1]);picked["columns"]["value"]="missing"
    with pytest.raises(ValueError,match="column"):
        data.prepare(tmp_path/"session", {"source":picked})


def test_changed_source_rejects_before_execution(tmp_path, source):
    directory=tmp_path/"session"
    result=data.prepare(directory,{"source":selection(source[1])})
    with (source[0]/"sample.parquet").open("ab") as f:f.write(b"changed")
    with pytest.raises(ValueError,match="changed"):
        data.materialize(directory,result["dataset_handle"])


@pytest.mark.parametrize("epoch", [False, True])
def test_intraday_time_is_not_collapsed_to_date(tmp_path, source, epoch):
    root,item=source
    times=[datetime(2026,1,2,9,30),datetime(2026,1,2,9,31)]
    if epoch:
        from zoneinfo import ZoneInfo
        times=[int(t.replace(tzinfo=ZoneInfo("Asia/Shanghai")).timestamp()*1000) for t in times]
    pq.write_table(pa.table({"code":[123,123],"day":times,"metric":[1.0,-1.0]}),root/"sample.parquet")
    item["partitions"][0]["bytes"]=(root/"sample.parquet").stat().st_size
    picked=selection(item)
    if epoch:picked["timestamp_transform"]={"unit":"milliseconds","timezone":"Asia/Shanghai"}
    ready=data.prepare(tmp_path/"session",{"source":picked})
    folder=data.materialize(tmp_path/"session",ready["dataset_handle"])['source']
    rows=data.ds.dataset(folder, format='parquet').to_table().to_pylist()
    assert len(rows)==2
    if epoch: assert [row['date'] for row in rows] == times
    else: assert [row['date'] for row in rows] == times


def test_execution_limit_does_not_publish_partial_input(tmp_path, source, monkeypatch):
    ready=data.prepare(tmp_path/"session",{"source":selection(source[1])})
    with pytest.raises(ValueError,match='budget'):
        data.materialize(tmp_path/"session",ready["dataset_handle"], budget_bytes=1)



def test_dataset_handle_changes_with_actual_selection(tmp_path,source):
    first=data.prepare(tmp_path/"session",{"source":selection(source[1],"123")})
    second=data.prepare(tmp_path/"session",{"source":selection(source[1],"456")})
    assert first["dataset_handle"]!=second["dataset_handle"]
    changed=selection(source[1],"123");changed["start"]="2026-01-02"
    third=data.prepare(tmp_path/"session",{"source":changed})
    assert first["dataset_handle"]!=third["dataset_handle"]


def test_unrelated_catalogue_change_does_not_invalidate_prepared_input(tmp_path, source, monkeypatch):
    directory = tmp_path / 'session'
    prepared = data.prepare(directory, {'source': selection(source[1])})
    def unavailable_catalogue():
        pytest.fail('Materialize must not rebuild the global catalogue')
    monkeypatch.setattr(data.library_metadata, '_build_catalogue', unavailable_catalogue)
    copies = data.materialize(directory, prepared['dataset_handle'])
    assert pq.read_table(copies['source'] / '0.parquet')['value'].to_pylist() == [-2.0]


def test_completed_copy_survives_source_removal_but_detects_tampering(tmp_path, source):
    directory = tmp_path / 'session'
    prepared = data.prepare(directory, {'source': selection(source[1])})
    copies = data.materialize(directory, prepared['dataset_handle'])
    (source[0] / 'sample.parquet').unlink()
    assert data.materialize(directory, prepared['dataset_handle']) == copies
    (copies['source'] / '0.parquet').write_bytes(b'changed')
    with pytest.raises(ValueError, match='copy changed'):
        data.materialize(directory, prepared['dataset_handle'])


def test_definition_and_selected_mapping_are_frozen(tmp_path, source):
    source[1]['logical_key'] = 'sample/full'
    source[1]['fields'] = [{'name': 'metric', 'description': 'original unit'}]
    directory = tmp_path / 'session'
    prepared = data.prepare(directory, {'source': selection(source[1])})
    source[1]['fields'][0]['description'] = 'new unit'
    definition = data.read(directory, prepared['dataset_handle'])['inputs']['source']['definition']
    assert definition['fields'][0]['description'] == 'original unit'
    assert definition['mapping']['value'] == 'metric'
    assert data.materialize(directory, prepared['dataset_handle'])['source'].is_dir()


def test_old_prepared_without_source_evidence_is_explicitly_rejected(tmp_path, source):
    from app.research_lab.planning import seal
    from app.research_lab.execution import write_json
    directory = tmp_path / 'session'
    prepared = data.prepare(directory, {'source': selection(source[1])})
    original = data.read(directory, prepared['dataset_handle'])
    original['inputs']['source'].pop('definition')
    handle = seal(original)
    write_json(directory / 'datasets' / (handle + '.json'), original)
    with pytest.raises(ValueError, match='frozen source definition'):
        data.materialize(directory, handle)

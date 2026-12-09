import pyarrow as pa
import pyarrow.parquet as pq

from app.research_lab import intraday_catalogue, intraday_identifiers


def test_identifier_lookup_is_exact_and_does_not_choose_an_ambiguous_match(tmp_path, monkeypatch):
    monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / "cn_sw_index/index_info/full"
    folder.mkdir(parents=True)
    pq.write_table(pa.table(dict(index_code=["801001", "801002.SI", "801003.SI"],
        index_name=["Example", "Example", "Example Hardware"], index_type=["L1", "L2", "L2"],
        private=["private"] * 3)), folder / "all.parquet")
    lookup = intraday_identifiers.lookup_industry_index
    ambiguous = lookup("  example ")
    assert ambiguous["status"] == "ambiguous"
    assert [r["code"] for r in ambiguous["matches"]] == ["801001", "801002.SI"]
    assert lookup("801001")["matches"] == [dict(code="801001", name="Example", kind="L1")]
    assert lookup("801002.si")["matches"] == [dict(code="801002.SI", name="Example", kind="L2")]
    assert lookup("Hardware")["status"] == "not_found"
    assert "private" not in str(ambiguous) and str(tmp_path) not in str(ambiguous)

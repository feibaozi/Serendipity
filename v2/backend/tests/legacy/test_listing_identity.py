from datetime import date

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from app.api import research_team_tools
from app.research_lab import intraday_catalogue, listing_identity


def test_listing_lookup_disambiguates_by_date_but_does_not_infer_from_code(tmp_path, monkeypatch):
    monkeypatch.setattr(intraday_catalogue, "SOURCE_ROOT", tmp_path)
    folder = tmp_path / "cn_governance/listing_identity/full"
    folder.mkdir(parents=True)
    pq.write_table(pa.table(dict(code6=["000001", "000001", "000002", "000003"],
        symbol=["000001.SZ", "000001.SH", "000002.SZ", "000003.SZ"], market=["SZ", "SH", "SZ", "SZ"],
        listing_date=[date(2020,1,1), date(2026,2,1), None, date(2010,1,1)],
        relation_date=[None, None, None, date(2026,2,1)], source_url=["private"]*4)), folder / "all.parquet")
    d = date(2026,1,5)
    result = listing_identity.corroborate("000001", d)
    assert result["candidate"]["quote_symbol"] == "000001.XSHE"
    assert not result["proves_tradability"] and not result["proves_trade_exchange"]
    assert "private" not in str(result)
    assert listing_identity.corroborate("000001", date(2026,2,2))["status"] == "ambiguous"
    assert listing_identity.corroborate("000002", d)["status"] == "unresolved"
    assert listing_identity.corroborate("000003", d)["status"] == "unresolved"
    assert listing_identity.corroborate("000004", d)["status"] == "not_found"
    query = dict(purpose="Check registered identity", intent=dict(op="listing_lookup", day=str(d), code="000001"))
    directory = [intraday_catalogue.preview("listing_identity", "all")]
    assert research_team_tools._perform(None, {}, "data", query, [], {})["status"] == "not_selected"
    with pytest.raises(ValueError, match="registered calendar"):
        research_team_tools._perform(None, {}, "data", query, directory, {})
    bound = research_team_tools._perform(None, {}, "data", query, directory, {}, calendar=[str(d)])
    assert bound == result | {"operation": "listing_lookup"}
    research_team_tools.require_current_result(None, {}, bound)
    pq.write_table(pa.table(dict(code6=["000001"], symbol=["000001.SH"], market=["SH"],
        listing_date=[d], relation_date=pa.array([None], type=pa.date32()))), folder / "all.parquet")
    with pytest.raises(ValueError, match="directory changed"):
        research_team_tools.require_current_result(None, {}, bound)

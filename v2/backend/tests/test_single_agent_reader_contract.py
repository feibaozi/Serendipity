import json
import sqlite3
import pyarrow as pa
from app.research_lab import single_agent as agent


def test_field_search_uses_all_terms_like_table_search():
    item=dict(candidate_id="chosen",fields=[dict(name="price",description="daily close",aliases=[]),
        dict(name="volume",description="daily volume",aliases=[])])
    result=agent.catalogue_detail(item,"price daily")
    assert [f["name"] for f in result["fields"]]==["price"]
    assert result["page"]["match_mode"]=="all_terms"


def test_arrow_reader_error_returns_to_agent_without_local_details(tmp_path,monkeypatch):
    root=tmp_path/"source";root.mkdir();(root/".qdc").mkdir()
    (root/".qdc/marker.json").write_text("{}")
    (root/"数据字典.json").write_text("{}",encoding="utf-8")
    directory=tmp_path/"session";(directory/"index").mkdir(parents=True)
    with sqlite3.connect(directory/"index/qdc_catalogue.sqlite") as db:
        db.execute("CREATE TABLE catalogue_items (candidate_id TEXT,item_json TEXT)")
        db.execute("INSERT INTO catalogue_items VALUES (?,?)",("chosen",json.dumps(dict(partitions=[]))))
    monkeypatch.setattr(agent.library_metadata,"_source_root",lambda:root)
    def fail(*args,**kwargs):raise pa.ArrowNotImplementedError("SECRET_LOCAL_PATH")
    monkeypatch.setattr(agent.single_agent_tools,"coverage",fail)
    tools={x.name:x for x in agent.research_tools(directory)}
    result=tools["check_coverage"].invoke(dict(candidate_id="chosen",symbol_field="symbol",date_field="day",
        symbols=["123"],start="2026-01-01",end="2026-01-31"))
    assert result["status"]=="platform_error"
    assert result["error_type"]=="ArrowNotImplementedError"
    assert "SECRET_LOCAL_PATH" not in str(result)

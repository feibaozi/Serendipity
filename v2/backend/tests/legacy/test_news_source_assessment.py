from app.news_policy import source_assessment


def test_source_assessment_compares_exact_cross_source_duplicates(monkeypatch):
    def fake_read_source(source_id, category, **kwargs):
        assert category == "news_policy"
        if source_id == "tushare_relay/news":
            records = [{"title": "同一新闻", "published_at": "2026-10-02 09:00:00", "summary": "甲"}]
        elif source_id == "datahubco/news":
            records = [{"title": "同一新闻", "published_at": "2026-10-02 09:00:00", "summary": "乙"}]
        else:
            records = []
        return {"ok": True, "data": {"records": records, "quality_flags": []}}

    monkeypatch.setattr(source_assessment, "read_source", fake_read_source)

    result = source_assessment.assess_candidate_text_sources(end_date="2026-10-02")

    relay = next(item for item in result["sources"] if item["source_id"] == "tushare_relay/news")
    datahubco = next(item for item in result["sources"] if item["source_id"] == "datahubco/news")
    assert result["write_performed"] is False
    assert relay["cross_source_duplicate_count"] == 1
    assert datahubco["cross_source_duplicate_count"] == 1

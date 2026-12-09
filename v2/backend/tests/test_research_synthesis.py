"""Common output validation; standard-input workflow lives in test_standard_research_synthesis."""
from app.knowledge.research_synthesis import normalize_research_synthesis


def test_research_synthesis_requires_cited_claims():
    try:
        normalize_research_synthesis(
            {
                "title": "测试",
                "summary": "测试",
                "claims": [
                    {
                        "text": "无引用结论",
                        "relation_ids": [],
                        "evidence_ids": [],
                        "confidence": 0.5,
                        "uncertainty": "未知",
                    }
                ],
                "unknowns": [],
                "follow_up_questions": [],
                "target_links": [],
            },
            relation_ids={"rel-domain"},
            evidence_ids={"ev-1"},
        )
    except ValueError as exc:
        assert "complete cited claim" in str(exc)
    else:
        raise AssertionError("uncited claim must be rejected")


def test_research_synthesis_discards_incomplete_extra_claims():
    result = normalize_research_synthesis(
        {
            "title": "测试",
            "summary": "测试",
            "claims": [
                {
                    "text": "完整主张",
                    "relation_ids": ["rel-domain"],
                    "evidence_ids": ["ev-1"],
                    "confidence": 0.8,
                    "uncertainty": "仍需观察。",
                },
                {
                    "text": "没有置信度的附加主张",
                    "relation_ids": ["rel-domain"],
                    "evidence_ids": ["ev-1"],
                },
            ],
            "unknowns": [],
            "follow_up_questions": [],
            "target_links": [],
        },
        relation_ids={"rel-domain"},
        evidence_ids={"ev-1"},
    )
    assert [claim["text"] for claim in result["claims"]] == ["完整主张"]


def test_research_synthesis_treats_malformed_auxiliary_lists_as_empty():
    result = normalize_research_synthesis(
        {
            "title": "测试",
            "summary": "测试",
            "claims": [{
                "text": "完整主张",
                "relation_ids": ["rel-domain"],
                "evidence_ids": ["ev-1"],
                "confidence": 0.8,
                "uncertainty": "仍需观察。",
            }],
            "unknowns": None,
            "follow_up_questions": "不是数组",
            "target_links": {},
        },
        relation_ids={"rel-domain"},
        evidence_ids={"ev-1"},
    )
    assert result["unknowns"] == []
    assert result["follow_up_questions"] == []
    assert result["target_links"] == []

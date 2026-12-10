import json

from app.market_universe.code_continuity import build_choice_continuity_memberships


def test_choice_continuity_requires_source_unmatched_code_and_effective_date():
    observations = [
        {
            "sector_type": "industry",
            "sector_code": code,
            "as_of_date": "2025-02-14",
            "source_status": "ok",
            "is_accounted": 1,
            "unmatched_codes_json": '["300114"]',
        }
        for code in ("004009", "004009001", "004009001006")
    ]
    rows = build_choice_continuity_memberships(
        observation_rows=observations,
        code_changes=[
            {
                "old_stock_code": "300114",
                "new_stock_code": "302132",
                "entity_id": "stock:302132.SZ",
                "effective_date": "2025-02-17",
                "source_id": "reviewed/security_code_change",
                "source_url": "https://example.test/code-change.pdf",
            }
        ],
        requested_start="2025-02-01",
        requested_end="2025-02-20",
    )

    assert len(rows) == 3
    assert {row["stock_code"] for row in rows} == {"302132"}
    assert {row["sector_code"] for row in rows} == {
        "004009",
        "004009001",
        "004009001006",
    }
    evidence = json.loads(rows[0]["raw_json"])
    assert evidence["choice_code"] == "300114"
    assert evidence["identity_resolution"]["effective_date"] == "2025-02-17"


def test_choice_continuity_does_not_use_post_change_observation():
    rows = build_choice_continuity_memberships(
        observation_rows=[
            {
                "sector_type": "industry",
                "sector_code": "004009",
                "as_of_date": "2025-02-17",
                "source_status": "ok",
                "is_accounted": 1,
                "unmatched_codes_json": '["300114"]',
            }
        ],
        code_changes=[
            {
                "old_stock_code": "300114",
                "new_stock_code": "302132",
                "entity_id": "stock:302132.SZ",
                "effective_date": "2025-02-17",
                "source_id": "reviewed/security_code_change",
                "source_url": "https://example.test/code-change.pdf",
            }
        ],
        requested_start="2025-02-17",
        requested_end="2025-02-17",
    )

    assert rows == []

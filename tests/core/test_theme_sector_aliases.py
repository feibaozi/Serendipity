from core.theme.sector_aliases import (
    get_theme_sector_aliases,
    load_theme_sector_alias_map,
    load_theme_sector_alias_records,
)


def test_load_theme_sector_alias_records_filters_invalid_entries(tmp_path):
    alias_file = tmp_path / "aliases.yaml"
    alias_file.write_text(
        """
aliases:
  - domain_id: demo
    theme_name: \u7b97\u529b\u66ff\u4ee3
    sector_aliases:
      - \u4eba\u5de5\u667a\u80fd
      - \u4e1c\u6570\u897f\u7b97
    confidence: 0.9
    source: test
  - domain_id: demo
    theme_name: \u7535\u529b\u8bbe\u5907
    sector_aliases: \u667a\u80fd\u7535\u7f51
  - domain_id: demo
    theme_name: \u65e0\u6548\u9898\u6750
    sector_aliases: []
  - bad-entry
""",
        encoding="utf-8",
    )

    records = load_theme_sector_alias_records(alias_file)
    mapping = load_theme_sector_alias_map(alias_file)

    assert len(records) == 2
    assert mapping["demo"]["\u7b97\u529b\u66ff\u4ee3"] == ["\u4eba\u5de5\u667a\u80fd", "\u4e1c\u6570\u897f\u7b97"]
    assert get_theme_sector_aliases("demo", "\u7535\u529b\u8bbe\u5907", path=alias_file) == ["\u667a\u80fd\u7535\u7f51"]


def test_load_theme_sector_alias_map_deduplicates_aliases(tmp_path):
    alias_file = tmp_path / "aliases.yaml"
    alias_file.write_text(
        """
aliases:
  - domain_id: demo
    theme_name: TOPCon
    sector_aliases:
      - \u5149\u4f0f\u8bbe\u5907
  - domain_id: demo
    theme_name: TOPCon
    sector_aliases:
      - \u5149\u4f0f\u8bbe\u5907
      - \u7535\u6c60\u7247
""",
        encoding="utf-8",
    )

    assert load_theme_sector_alias_map(alias_file)["demo"]["TOPCon"] == ["\u5149\u4f0f\u8bbe\u5907", "\u7535\u6c60\u7247"]


def test_upsert_theme_sector_alias_records_merges_records(tmp_path):
    from core.theme.sector_aliases import load_theme_sector_alias_records, upsert_theme_sector_alias_records

    alias_file = tmp_path / "aliases.yaml"
    changed = upsert_theme_sector_alias_records([
        {"domain_id": "demo", "theme_name": "TOPCon", "sector_aliases": ["\u5149\u4f0f\u8bbe\u5907"], "confidence": 0.8},
        {"domain_id": "demo", "theme_name": "TOPCon", "sector_aliases": ["\u5149\u4f0f\u6982\u5ff5"], "confidence": 0.7},
    ], path=alias_file)

    records = load_theme_sector_alias_records(alias_file)

    assert changed == 2
    assert len(records) == 1
    assert records[0]["sector_aliases"] == ["\u5149\u4f0f\u8bbe\u5907", "\u5149\u4f0f\u6982\u5ff5"]


def test_suggest_sector_aliases_scores_keyword_matches():
    from core.theme.sector_aliases import suggest_sector_aliases

    suggestions = suggest_sector_aliases("TOPCon\u7535\u6c60", ["\u5149\u4f0f\u8bbe\u5907", "TOPCon\u7535\u6c60\u6982\u5ff5", "CPO\u6982\u5ff5"], limit=2)

    assert suggestions[0]["sector_alias"] == "TOPCon\u7535\u6c60\u6982\u5ff5"
    assert suggestions[0]["quality_tier"] == "high"
    assert len(suggestions) == 1


def test_sector_alias_quality_tier_classifies_confidence():
    from core.theme.sector_aliases import sector_alias_quality_tier

    assert sector_alias_quality_tier(0.8, "char_overlap") == "high"
    assert sector_alias_quality_tier(0.5, "keyword:\u82af\u7247") == "medium"
    assert sector_alias_quality_tier(0.2, "char_overlap") == "low"
    assert sector_alias_quality_tier(0, "no_candidate") == "none"

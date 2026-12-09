from __future__ import annotations

from app.knowledge.obsidian_impact_summary import (
    build_obsidian_impact_summary_preview,
    export_obsidian_impact_summary,
)


def _summary():
    return {
        "summary_version": "text_impact_summary_v1",
        "read_only": True,
        "score_input_status": "preview_only",
        "formal_score_impact": False,
        "status": "ready",
        "target_type": "domain",
        "target_id": "solar_pv",
        "as_of": "2026-09-29",
        "headline": {
            "target_type": "domain",
            "target_id": "solar_pv",
            "as_of": "2026-09-29",
            "score": 51.0,
            "positive_pressure": 0.4,
            "negative_pressure": 0.2,
            "gross_pressure": 0.6,
            "net_pressure": 0.2,
            "conflict_ratio": 0.66,
            "directional_state": "balanced_conflict",
            "relation_count": 2,
            "snapshot_count": 2,
            "evidence_count": 2,
            "unresolved_direction_count": 0,
        },
        "supporting_evidence": [
            {
                "relation_id": "rel-positive",
                "snapshot_id": "snap-positive",
                "evidence_id": "ev-positive",
                "evidence_ids": ["ev-positive"],
                "event_date": "2026-09-28",
                "anchor_as_of": "2026-09-28",
                "direction": "positive",
                "transmission_stage": "demand",
                "time_horizon": "short",
                "impact_scope": "domain",
                "time_decay": 1.0,
                "contribution": 0.4,
                "mechanisms": [],
                "unknowns_and_risks": [],
            }
        ],
        "constraining_evidence": [
            {
                "relation_id": "rel-negative",
                "snapshot_id": "snap-negative",
                "evidence_id": "ev-negative",
                "evidence_ids": ["ev-negative"],
                "event_date": "2026-09-29",
                "anchor_as_of": "2026-09-29",
                "direction": "negative",
                "transmission_stage": "supply",
                "time_horizon": "short",
                "impact_scope": "domain",
                "time_decay": 1.0,
                "contribution": -0.2,
                "mechanisms": [],
                "unknowns_and_risks": [],
            }
        ],
        "unresolved_evidence": [],
        "unknowns_and_risks": [],
        "mechanism_distribution": {},
        "horizon_distribution": {},
        "filters": {},
    }


def test_object_summary_preview_is_derived_and_does_not_copy_source(monkeypatch):
    monkeypatch.setattr(
        "app.knowledge.obsidian_impact_summary.build_text_impact_summary",
        lambda **_: _summary(),
    )

    preview = build_obsidian_impact_summary_preview(
        target_type="domain",
        target_id="solar_pv",
        as_of="2026-09-29",
    )

    assert preview["preview_only"] is True
    assert preview["write_performed"] is False
    assert preview["relative_path"] == "02_Knowledge/ImpactSummaries/Domains/solar_pv.md"
    assert preview["frontmatter"]["relation_ids"] == ["rel-negative", "rel-positive"]
    assert "ev-positive" in preview["markdown"]
    assert "原文正文" not in preview["markdown"]
    assert "formal_score_impact: false" in preview["markdown"]


def test_object_summary_export_is_idempotent_and_protects_manual_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "app.knowledge.obsidian_impact_summary.build_text_impact_summary",
        lambda **_: _summary(),
    )
    vault = tmp_path / "vault"
    vault.mkdir()

    first = export_obsidian_impact_summary(
        target_type="domain",
        target_id="solar_pv",
        as_of="2026-09-29",
        vault_path=str(vault),
    )
    second = export_obsidian_impact_summary(
        target_type="domain",
        target_id="solar_pv",
        as_of="2026-09-29",
        vault_path=str(vault),
    )

    target = vault / first["relative_path"]
    assert first["export_status"] == "created"
    assert second["export_status"] == "unchanged"
    assert first["frontmatter"]["sync_status"] == "exported"
    assert 'sync_status: "exported"' in target.read_text(encoding="utf-8")

    target.write_text("人工修改", encoding="utf-8")
    try:
        export_obsidian_impact_summary(
            target_type="domain",
            target_id="solar_pv",
            as_of="2026-09-29",
            vault_path=str(vault),
        )
    except ValueError as exc:
        assert "different content" in str(exc)
    else:
        raise AssertionError("manual changes must not be overwritten without explicit overwrite")

    updated = export_obsidian_impact_summary(
        target_type="domain",
        target_id="solar_pv",
        as_of="2026-09-29",
        vault_path=str(vault),
        overwrite=True,
    )
    assert updated["export_status"] == "updated"
    assert "ev-negative" in target.read_text(encoding="utf-8")

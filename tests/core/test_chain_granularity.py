def test_assess_chain_granularity_flags_coarse_global_chain():
    from core.graph.granularity import assess_chain_granularity

    chain_data = {
        "chain_id": "coarse_demo",
        "chain_name": "Coarse Demo Chain",
        "nodes": [
            {"id": "upstream", "name": "Upstream"},
            {"id": "midstream", "name": "Midstream", "parent": "upstream"},
            {"id": "downstream", "name": "Downstream", "parent": "midstream"},
        ],
    }

    result = assess_chain_granularity(chain_data, domain_id="coarse_demo")

    assert result["metrics"]["node_count"] == 3
    assert result["metrics"]["max_depth"] == 2
    assert any(issue.severity == "ERROR" for issue in result["issues"])


def test_domain_validator_reports_chain_granularity(monkeypatch, tmp_path):
    import core.chain.chain_loader as chain_loader_module
    from core.domain.domain_validator import DomainValidator

    domains_dir = tmp_path / "domains"
    chains_dir = tmp_path / "chains"
    domains_dir.mkdir()
    chains_dir.mkdir()

    (domains_dir / "coarse_demo.yaml").write_text(
        """
domain:
  id: coarse_demo
  name: Coarse Demo
keywords:
  high: ["demo"]
chains:
  - chains/coarse_demo.json
""".strip(),
        encoding="utf-8",
    )
    (chains_dir / "coarse_demo.json").write_text(
        """
{
  "chain_id": "coarse_demo",
  "chain_name": "Coarse Demo Chain",
  "nodes": [
    {"id": "upstream", "name": "Upstream"},
    {"id": "midstream", "name": "Midstream", "parent": "upstream"},
    {"id": "downstream", "name": "Downstream", "parent": "midstream"}
  ]
}
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setattr(chain_loader_module, "_loader", chain_loader_module.ChainLoader(str(chains_dir)))
    validator = DomainValidator(domains_dir=str(domains_dir), include_data=False)
    report = validator.validate_domain("coarse_demo")

    assert any(issue.severity == "ERROR" and issue.category == "chains" for issue in report.issues)
    assert report.metrics["chain_granularity_issue_count"] >= 1

from core.domain.domain_validator import DomainValidationIssue, DomainValidationReport


def test_build_domain_graph_audit_rows_and_summary():
    from core.domain.domain_audit import (
        build_domain_graph_audit_rows,
        build_domain_graph_issue_rows,
        summarize_domain_graph_audit,
        summarize_report_graph_issue_codes,
    )

    field_domain = '领域'
    field_status = '状态'
    field_primary = '主要问题'
    field_issue_type = '问题类型'
    field_issue_code = '编码'

    ok_report = DomainValidationReport(domain_id="alpha", display_name="Alpha")
    ok_report.metrics.update({
        "chain_node_count": 18,
        "chain_max_depth": 3,
        "chain_max_top_level_branch_count": 4,
        "chain_granularity_profile": "default_domain_graph_v2",
        "chain_supplier_count": 6,
    })

    warn_report = DomainValidationReport(domain_id="beta", display_name="Beta")
    warn_report.metrics.update({
        "chain_node_count": 9,
        "chain_max_depth": 2,
        "chain_max_top_level_branch_count": 2,
        "chain_granularity_profile": "default_domain_graph_v2",
        "chain_supplier_count": 0,
    })
    warn_report.issues.append(DomainValidationIssue("WARNING", "chains", "graph warning", code="TOO_FEW_TOP_LEVEL_SUBCHAINS"))
    warn_report.issues.append(DomainValidationIssue("WARNING", "chains", "depth warning", code="SHALLOW_DEPTH"))

    rows = build_domain_graph_audit_rows({"alpha": ok_report, "beta": warn_report})
    issue_rows = build_domain_graph_issue_rows({"alpha": ok_report, "beta": warn_report})
    summary = summarize_domain_graph_audit({"alpha": ok_report, "beta": warn_report})
    issue_counts = summarize_report_graph_issue_codes(warn_report)

    assert len(rows) == 2
    assert rows[0][field_domain] == "alpha"
    assert rows[1][field_status] == '待优化'
    assert rows[1][field_primary] in {'一级子链偏少', '层级偏浅'}
    assert issue_rows[0][field_issue_code] == 'TOO_FEW_TOP_LEVEL_SUBCHAINS'
    assert issue_rows[0][field_issue_type] == '一级子链偏少'
    assert issue_counts['TOO_FEW_TOP_LEVEL_SUBCHAINS'] == 1
    assert summary["total"] == 2
    assert summary["ok"] == 1
    assert summary["warning"] == 1
    assert summary["graph_issue_count"] == 2
    assert summary["top_graph_issue_label"] in {'一级子链偏少', '层级偏浅'}


def test_serialize_validation_report_includes_issue_codes():
    from core.domain.domain_audit import serialize_validation_report

    report = DomainValidationReport(domain_id="demo", display_name="Demo")
    report.issues.append(DomainValidationIssue("WARNING", "chains", "graph warning", "detail", "SHALLOW_DEPTH"))

    payload = serialize_validation_report(report)

    assert payload['issues'][0]['code'] == 'SHALLOW_DEPTH'

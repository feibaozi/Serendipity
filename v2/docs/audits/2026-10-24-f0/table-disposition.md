# F0逐表处置清单（只读提案）

实际表121；当前Schema声明135。
全部 destructive_action_authorized=false。分类不是删除许可，mixed/unclassified/审计/Vault边界项需逐行复核。

| 表 | 当前行数 | 建议分类 | 外键指向 | 代码引用处数 |
| --- | ---: | --- | --- | ---: |
| backtest_analytics_v2 | 11 | rebuild_development | backtest_run_v2 | 6 |
| backtest_daily_bulk_job_v2 | 8 | audit_stop_resume |  | 8 |
| backtest_equity_curve_v2 | 2,008 | rebuild_development | backtest_run_v2 | 4 |
| backtest_order_fact_coverage_v2 | 0 | rebuild_development | backtest_run_v2 | 4 |
| backtest_order_fact_v2 | 0 | rebuild_development | backtest_run_v2 | 5 |
| backtest_position_v2 | 123,433 | rebuild_development | backtest_run_v2 | 5 |
| backtest_run_v2 | 24 | rebuild_development |  | 14 |
| benchmark_daily_v2 | 488 | preserve_facts |  | 12 |
| candidate_governance_event_v2 | 7 | rebuild_development |  | 5 |
| capital_event_v2 | 39,336 | preserve_facts |  | 5 |
| capital_flow_fact_coverage_v2 | 1,473 | mixed_protect_review |  | 4 |
| catalyst_event_v2 | 2,324 | rebuild_development |  | 41 |
| chain_opportunity_snapshot_v2 | 6,209 | rebuild_development |  | 52 |
| choice_sector_membership_v2 | 35,753,140 | preserve_facts |  | 41 |
| choice_sector_observation_v2 | 438,463 | preserve_facts |  | 24 |
| choice_sector_registry_v2 | 893 | preserve_facts |  | 28 |
| corporate_action_fact_coverage_v2 | 538 | mixed_protect_review |  | 3 |
| coverage_gap_job_v2 | 49 | audit_stop_resume |  | 11 |
| daily_brief_comment_v2 | 3 | rebuild_development |  | 6 |
| data_exception_case_v2 | 6 | mixed_protect_review |  | 21 |
| data_source_audit_item | 831 | audit_stop_resume | data_source_audit_run | 9 |
| data_source_audit_job | 9 | audit_stop_resume | data_source_audit_run | 9 |
| data_source_audit_run | 84 | audit_stop_resume |  | 9 |
| data_source_baseline_v2 | 4 | mixed_protect_review |  | 6 |
| domain_node_binding_v2 | 0 | rebuild_development | standard_object_v2 | 17 |
| evidence_relation_relevance_v2 | 113 | rebuild_development | evidence_relation_v2 | 14 |
| evidence_relation_review_event_v2 | 179 | rebuild_development | evidence_relation_v2 | 13 |
| evidence_relation_v2 | 409 | rebuild_development | llm_task_run_v2, raw_evidence_v2 | 48 |
| financial_period_calendar_v2 | 36 | preserve_facts |  | 10 |
| formal_action_candidate_snapshot_v1 | 10 | rebuild_development |  | 13 |
| formal_action_reader_release_v1 | 17 | rebuild_development |  | 12 |
| historical_data_job_v2 | 10 | audit_stop_resume |  | 11 |
| historical_formal_action_materialization_v1 | 5 | rebuild_development |  | 12 |
| historical_signal_replay_v2 | 0 | rebuild_development |  | 7 |
| knowledge_change_operation_v2 | 73 | vault_boundary_protect | knowledge_change_set_v2 | 11 |
| knowledge_change_rollback_v2 | 3 | vault_boundary_protect | knowledge_change_set_v2 | 5 |
| knowledge_change_scope_v2 | 12 | vault_boundary_protect | knowledge_change_set_v2 | 3 |
| knowledge_change_set_v2 | 14 | vault_boundary_protect |  | 17 |
| knowledge_change_snapshot_v2 | 34 | vault_boundary_protect | knowledge_change_operation_v2 | 4 |
| knowledge_summary_proposal_v2 | 10 | vault_boundary_protect |  | 7 |
| llm_task_run_v2 | 276 | audit_stop_resume |  | 15 |
| macro_series_daily_v2 | 48 | preserve_facts |  | 8 |
| market_breadth_daily_v2 | 974 | mixed_protect_review |  | 44 |
| market_context_quality_job_v2 | 2 | audit_stop_resume |  | 11 |
| market_context_repair_job_v2 | 7 | audit_stop_resume |  | 10 |
| market_context_source_probe_job_v2 | 10 | audit_stop_resume |  | 12 |
| market_discovery_candidate_message_v2 | 2 | rebuild_development |  | 5 |
| market_discovery_candidate_revision_v2 | 2 | rebuild_development |  | 8 |
| market_discovery_candidate_v2 | 5 | rebuild_development |  | 9 |
| market_environment_snapshot_v2 | 490 | rebuild_development |  | 34 |
| market_moneyflow_daily_v2 | 477 | preserve_facts |  | 22 |
| market_snapshot_daily_v2 | 492 | rebuild_development |  | 24 |
| market_universe_backfill_job_v2 | 6 | audit_stop_resume |  | 8 |
| market_universe_daily_quality_scan_job_v2 | 52 | audit_stop_resume |  | 11 |
| market_universe_daily_update_job_v2 | 144 | audit_stop_resume |  | 15 |
| market_universe_member_v2 | 6,383,438 | mixed_protect_review |  | 31 |
| market_universe_rule_v2 | 4 | mixed_protect_review |  | 5 |
| market_universe_snapshot_v2 | 1,221 | mixed_protect_review |  | 19 |
| market_universe_state_backfill_job_v2 | 163 | audit_stop_resume |  | 8 |
| news_archive_index_v2 | 1,131 | mixed_protect_review | news_policy_raw_v2 | 12 |
| news_intake_state_v2 | 2,836 | mixed_protect_review |  | 24 |
| news_match_scope_v2 | 3 | rebuild_development |  | 3 |
| news_object_match_v2 | 107 | rebuild_development | evidence_relation_v2 | 28 |
| news_object_reading_v2 | 0 | rebuild_development | news_policy_raw_v2 | 6 |
| news_policy_raw_v2 | 1,475 | preserve_facts |  | 83 |
| news_source_checkpoint_v2 | 2 | preserve_facts |  | 5 |
| news_source_observation_v2 | 446 | preserve_facts | news_policy_raw_v2 | 8 |
| object_identity_resolution_v2 | 0 | rebuild_development | standard_object_v2 | 10 |
| overseas_commodity_daily_v2 | 196 | preserve_facts |  | 10 |
| overseas_fact_context_link_v2 | 20 | mixed_protect_review |  | 12 |
| overseas_fact_coverage_v2 | 265 | mixed_protect_review |  | 5 |
| overseas_fact_derived_daily_v2 | 54 | mixed_protect_review |  | 7 |
| pipeline_run_v2 | 156 | audit_stop_resume |  | 11 |
| raw_evidence_v2 | 44,798 | mixed_protect_review |  | 40 |
| research_basket_return_v2 | 216 | rebuild_development | research_event_v2 | 21 |
| research_basket_v2 | 87 | rebuild_development | research_event_v2 | 16 |
| research_event_ai_report_feedback_v2 | 0 | rebuild_development | research_event_ai_report_v2, research_event_v2 | 5 |
| research_event_ai_report_v2 | 3 | rebuild_development | research_event_v2 | 9 |
| research_event_v2 | 38 | rebuild_development |  | 33 |
| research_synthesis_proposal_v2 | 2 | rebuild_development |  | 10 |
| scheduler_runtime_v2 | 1 | audit_stop_resume |  | 5 |
| score_evidence_link_v2 | 75,387 | rebuild_development | raw_evidence_v2 | 13 |
| sector_alias_v2 | 0 | preserve_facts |  | 11 |
| sector_anomaly_snapshot_v2 | 1,995 | rebuild_development |  | 12 |
| sector_daily_canonical_v2 | 401,903 | preserve_facts |  | 36 |
| sector_daily_v2 | 0 | preserve_facts |  | 54 |
| sector_membership_bulk_item_v2 | 0 | audit_stop_resume | sector_membership_bulk_job_v2 | 16 |
| sector_membership_bulk_job_v2 | 0 | audit_stop_resume |  | 19 |
| sector_membership_import_job_v2 | 0 | audit_stop_resume |  | 9 |
| sector_membership_import_page_v2 | 0 | audit_stop_resume | sector_membership_import_job_v2 | 4 |
| sector_membership_interval_v2 | 430,307 | preserve_facts |  | 31 |
| sector_membership_v2 | 8,563 | preserve_facts |  | 22 |
| sector_registry_v2 | 0 | preserve_facts |  | 26 |
| sector_source_audit_v2 | 7 | mixed_protect_review |  | 10 |
| sector_taxonomy_crosswalk_v2 | 0 | preserve_facts |  | 7 |
| sqlite_sequence | 3 | sqlite_internal |  | 0 |
| standard_object_v2 | 0 | rebuild_development |  | 25 |
| stock_adjustment_factor_daily_v2 | 2,680,154 | preserve_facts |  | 6 |
| stock_basic_v2 | 11,820 | preserve_facts |  | 52 |
| stock_code_change_v2 | 1 | preserve_facts |  | 5 |
| stock_connect_calendar_v2 | 491 | preserve_facts |  | 5 |
| stock_corporate_action_v2 | 1,259 | preserve_facts |  | 5 |
| stock_daily_v2 | 2,666,225 | preserve_facts |  | 94 |
| stock_financial_v2 | 154,128 | preserve_facts |  | 49 |
| stock_limit_event_v2 | 60,371 | preserve_facts |  | 10 |
| stock_limit_fact_coverage_v2 | 490 | mixed_protect_review |  | 5 |
| stock_master_history_v2 | 2,755,217 | preserve_facts |  | 25 |
| stock_master_v2 | 5,910 | preserve_facts |  | 23 |
| stock_moneyflow_daily_v2 | 2,536,855 | preserve_facts |  | 13 |
| stock_score_snapshot_v2 | 9,259 | rebuild_development |  | 26 |
| stock_valuation_daily_v2 | 2,667,300 | preserve_facts |  | 9 |
| stock_valuation_fact_coverage_v2 | 491 | mixed_protect_review |  | 3 |
| text_evidence_score_snapshot_v1 | 19 | rebuild_development |  | 5 |
| text_factor_quality_review_v1 | 5 | rebuild_development | evidence_relation_v2 | 2 |
| text_interpretation_snapshot_v2 | 49 | rebuild_development | evidence_relation_v2, llm_task_run_v2, raw_evidence_v2 | 22 |
| theme_score_snapshot_v2 | 9,850 | rebuild_development |  | 58 |
| theme_stage_snapshot_v2 | 5,868 | rebuild_development |  | 43 |
| trade_calendar_v2 | 953 | preserve_facts |  | 37 |
| trade_signal_review_v2 | 27 | rebuild_development |  | 16 |
| trade_signal_snapshot_v2 | 18,259 | rebuild_development |  | 45 |
| universe_market_metric_daily_v2 | 0 | mixed_protect_review | market_universe_snapshot_v2 | 7 |

分类含义：preserve_facts保留源事实；rebuild_development退出旧开发产物；mixed_protect_review混合数据保护待分流；audit_stop_resume历史审计与缓存/恢复控制分开；vault_boundary_protect知识文件关联保护；sqlite_internal内部表不直接操作。

缺失新表、字段/索引、逐文件行号引用、状态分布及日期边界详见inventory.json，不在表中复制原始业务内容。

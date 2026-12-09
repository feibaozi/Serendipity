"""Domain management panel for the System Management page."""

from pathlib import Path
import time

import pandas as pd
import streamlit as st

from components.copy_helpers import empty_state
from components.domain_governance_panel import render_governance_panel
from components.data_quality_panel import render_theme_sector_alias_governance_panel
from core.domain.domain_loader import get_domain_loader
from core.domain.domain_validator import summarize_domain_readiness, validate_all_domains, validate_domain
from core.domain.domain_wizard import DomainWizard
from core.llm.prompts.domain_wizard import build_domain_wizard_messages, extract_json_from_response, extract_yaml_from_response
from components.domain_management_helpers import (
    _acceptance_report_matches,
    _build_post_create_acceptance_report,
    _render_bootstrap_actions,
    _render_bootstrap_status,
    _render_domain_creation_steps,
    _render_post_create_acceptance_report,
    _render_readiness_banner,
    _run_config_normalization,
    _summarize_last_saved_result,
)
from core.domain.governance_labels import DEFAULT_FOCUS_SECTION, SECTION_LABELS_WITH_REPORTS, get_status_label
from utils.governance_feedback import FeedbackSurface, feedback_key, render_feedback, result_details, set_feedback


def render_domain_management_panel() -> None:
    st.subheader("🏷️ 领域管理")
    # Init session state
    if "dw_messages" not in st.session_state:
        st.session_state.dw_messages = []
    if "dw_yaml_generated" not in st.session_state:
        st.session_state.dw_yaml_generated = None
    if "dw_chain_json" not in st.session_state:
        st.session_state.dw_chain_json = None
    if "dw_domain_id" not in st.session_state:
        st.session_state.dw_domain_id = ""
    if "dw_generation_complete" not in st.session_state:
        st.session_state.dw_generation_complete = False
    if "dw_last_saved_summary" not in st.session_state:
        st.session_state.dw_last_saved_summary = None
    if "dw_acceptance_report" not in st.session_state:
        st.session_state.dw_acceptance_report = None
    if "dw_admin_view" not in st.session_state:
        st.session_state.dw_admin_view = "🤖 领域设计向导"
    if "dw_focus_domain_id" not in st.session_state:
        st.session_state.dw_focus_domain_id = ""
    if "dw_bootstrap_feedback" not in st.session_state:
        st.session_state.dw_bootstrap_feedback = None
    config_feedback_key = feedback_key(FeedbackSurface.DOMAIN_MANAGEMENT)
    if config_feedback_key not in st.session_state:
        st.session_state[config_feedback_key] = None
    if "dw_governance_focus" not in st.session_state:
        st.session_state.dw_governance_focus = ""
    pending_admin_view = st.session_state.get("dw_pending_admin_view")
    if pending_admin_view:
        st.session_state.dw_admin_view = pending_admin_view
        st.session_state.dw_pending_admin_view = None

    wizard = DomainWizard()
    selected_view = st.radio(
        "管理视图",
        ["🤖 领域设计向导", "📋 已加载领域"],
        key="dw_admin_view",
        horizontal=True,
        label_visibility="collapsed",
    )

    render_theme_sector_alias_governance_panel(key_prefix="domain_management_theme_sector_alias")
    st.divider()

    bootstrap_feedback = st.session_state.get("dw_bootstrap_feedback") or {}
    render_feedback("dw_bootstrap_feedback")
    render_feedback(config_feedback_key)

    def _run_wizard_turn(user_input: str) -> None:
        st.session_state.dw_messages.append({"role": "user", "content": user_input})

        with st.spinner("🤔 AI思考中..."):
            try:
                from core.llm.task_router import LLMTask, get_task_router
                messages = build_domain_wizard_messages(
                    user_message=user_input,
                    conversation_history=st.session_state.dw_messages[:-1]
                )
                result = get_task_router().run_task(
                    LLMTask(
                        task_type="L0a_domain_wizard",
                        domain_id="__system__",
                        messages=messages,
                        max_tokens=8000,
                        metadata={"surface": "system_management_domain_wizard"},
                    )
                )
                if result.get("status") != "success":
                    raise RuntimeError(result.get("error_text") or "领域配置生成失败")
                response = str(result.get("content") or "")
                st.session_state.dw_messages.append({"role": "assistant", "content": response})

                yaml_content, explanation = extract_yaml_from_response(response)
                if yaml_content:
                    st.session_state.dw_yaml_generated = yaml_content
                    st.session_state.dw_generation_complete = True
                    try:
                        import yaml as yl
                        parsed = yl.safe_load(yaml_content)
                        if parsed and "domain" in parsed:
                            st.session_state.dw_domain_id = parsed["domain"].get("id", "")
                    except Exception:
                        pass

                chain_json = extract_json_from_response(response)
                if chain_json:
                    st.session_state.dw_chain_json = chain_json
                    st.session_state.dw_generation_complete = True

            except Exception as e:
                st.session_state.dw_messages.append({
                    "role": "assistant",
                    "content": "⚠️ 领域设计向导暂时不可用: " + str(e)
                })

        st.rerun()

    def _recover_generated_artifacts_from_history() -> None:
        if not st.session_state.get("dw_chain_json"):
            for msg in reversed(st.session_state.get("dw_messages", [])):
                if msg.get("role") != "assistant":
                    continue
                chain_json = extract_json_from_response(str(msg.get("content") or ""))
                if chain_json:
                    st.session_state.dw_chain_json = chain_json
                    st.session_state.dw_generation_complete = True
                    break
        if not st.session_state.get("dw_yaml_generated"):
            for msg in reversed(st.session_state.get("dw_messages", [])):
                if msg.get("role") != "assistant":
                    continue
                yaml_content, _ = extract_yaml_from_response(str(msg.get("content") or ""))
                if yaml_content:
                    st.session_state.dw_yaml_generated = yaml_content
                    st.session_state.dw_generation_complete = True
                    try:
                        import yaml as yl
                        parsed = yl.safe_load(yaml_content)
                        if parsed and "domain" in parsed:
                            st.session_state.dw_domain_id = parsed["domain"].get("id", "")
                    except Exception:
                        pass
                    break

    if selected_view == "🤖 领域设计向导":
        st.caption("通过 AI 对话梳理你的研究需求，自动生成领域 YAML 配置和产业链 JSON。")

        for msg in st.session_state.dw_messages:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        last_saved_summary = st.session_state.get("dw_last_saved_summary") or {}
        if last_saved_summary:
            validation_summary = last_saved_summary.get("validation_summary") or {}
            validation_issues = last_saved_summary.get("validation_issues") or []
            bootstrap_actions = last_saved_summary.get("bootstrap_actions") or []
            status_meta = _summarize_last_saved_result(last_saved_summary)
            with st.expander("✅ 最近一次创建结果", expanded=True):
                st.write(
                    f"领域 `{validation_summary.get('display_name') or last_saved_summary.get('domain_id', '-')}` "
                    f"已保存，当前状态：{status_meta.get('status_text', '未知')}"
                )
                tone = status_meta.get("tone")
                message = status_meta.get("message", "")
                if tone == "success":
                    st.success(message)
                elif tone == "warning":
                    st.warning(message)
                elif tone == "info":
                    st.info(message)
                elif tone == "error":
                    st.error(message)
                _render_readiness_banner(validation_summary.get("readiness"))
                saved_col1, saved_col2, saved_col3, saved_col4 = st.columns(4)
                saved_col1.metric("阻断错误", validation_summary.get("error_count", 0))
                saved_col2.metric("待修复项", validation_summary.get("warning_count", 0))
                saved_col3.metric("题材行数", (validation_summary.get("metrics") or {}).get("theme_hot_score_rows", 0))
                saved_col4.metric("个股行数", (validation_summary.get("metrics") or {}).get("stock_five_dim_score_rows", 0))
                if bootstrap_actions:
                    action_rows = [{
                        "动作": item.get("action", "-"),
                        "状态": item.get("status", "-"),
                        "结果": item.get("message", ""),
                    } for item in bootstrap_actions]
                    st.caption("最近初始化结果")
                    st.dataframe(pd.DataFrame(action_rows), width="stretch", hide_index=True)
                    governance_action = next((item for item in bootstrap_actions if item.get("action") == "governance_refresh"), None)
                    artifact_summary = (governance_action or {}).get("artifact_summary") or {}
                    if artifact_summary:
                        st.caption("初始化后的治理摘要")
                        official = artifact_summary.get("official") or {}
                        candidate = artifact_summary.get("candidate") or {}
                        followups = artifact_summary.get("followups") or {}
                        g1, g2, g3, g4 = st.columns(4)
                        g1.metric("正式题材", int(official.get("themes", 0) or 0))
                        g2.metric("候选题材", int(candidate.get("themes", 0) or 0))
                        g3.metric("待审链/股", f"{int(candidate.get('chain_nodes', 0) or 0)}/{int(candidate.get('stocks', 0) or 0)}")
                        g4.metric("待回填任务", int(followups.get("pending", 0) or 0))
                _render_bootstrap_status(last_saved_summary.get("domain_id", ""), validation_summary, compact=True)
                if last_saved_summary.get("domain_id"):
                    saved_domain_id = last_saved_summary.get("domain_id", "")
                    _render_bootstrap_actions(saved_domain_id, validation_summary, key_scope="last_saved")
                    if st.button(
                        "🧾 生成新领域创建后验收报告",
                        key=f"dw_acceptance_last_saved_{saved_domain_id}",
                        width="stretch",
                    ):
                        st.session_state.dw_acceptance_report = _build_post_create_acceptance_report(saved_domain_id, validation_summary)
                    if _acceptance_report_matches(st.session_state.get("dw_acceptance_report"), saved_domain_id):
                        _render_post_create_acceptance_report(st.session_state.dw_acceptance_report)
                if validation_issues and status_meta.get("show_validation_issues", True):
                    issue_rows = [{
                        "级别": issue.get("severity", "-"),
                        "类别": issue.get("category", "-"),
                        "问题": issue.get("message", "-"),
                        "详情": issue.get("detail", ""),
                    } for issue in validation_issues]
                    st.dataframe(pd.DataFrame(issue_rows), width="stretch", hide_index=True)

        if st.session_state.dw_yaml_generated and st.session_state.dw_generation_complete:
            generated_payload = {
                "domain_yaml": st.session_state.dw_yaml_generated,
                "chain_json": st.session_state.dw_chain_json,
                "explanation": "",
            }
            preview_domain_id = st.session_state.dw_domain_id or "draft_domain"
            preview = None
            preview_error = ""
            try:
                preview = wizard.inspect_generated_domain(generated_payload, preview_domain_id)
            except Exception as exc:
                preview_error = str(exc)

            col_yaml, col_chain = st.columns(2)
            with col_yaml:
                with st.expander("📄 生成的领域YAML配置", expanded=True):
                    st.code(st.session_state.dw_yaml_generated, language="yaml")
            with col_chain:
                if st.session_state.dw_chain_json:
                    with st.expander("🔗 生成的产业链JSON", expanded=True):
                        st.code(st.session_state.dw_chain_json, language="json")

            if preview_error:
                st.error("保存前校验失败：" + preview_error)
            elif preview:
                readiness = preview.get("save_readiness") or {}
                action_recommendation = preview.get("action_recommendation") or {}
                domain_preview = preview.get("domain_preview") or {}
                chain_granularity = preview.get("chain_granularity") or {}

                preview_col1, preview_col2, preview_col3, preview_col4 = st.columns(4)
                preview_col1.metric("链引用", domain_preview.get("chain_refs", 0))
                preview_col2.metric("高优先词", domain_preview.get("keyword_high_count", 0))
                preview_col3.metric("国际信号", domain_preview.get("international_signal_count", 0))
                preview_col4.metric("链节点", (chain_granularity.get("metrics") or {}).get("node_count", 0))

                if readiness.get("status") == "blocked":
                    st.error(readiness.get("message", "当前生成结果未达到保存门槛。"))
                elif readiness.get("status") == "needs_attention":
                    st.warning(readiness.get("message", "当前生成结果可保存，但建议先检查。"))
                else:
                    st.success(readiness.get("message", "当前生成结果可直接保存。"))

                quality_gate_issues = preview.get("quality_gate_issues") or []
                if quality_gate_issues:
                    issue_rows = [{
                        "级别": issue.get("severity", "-"),
                        "问题": issue.get("message", "-"),
                        "详情": issue.get("detail", ""),
                    } for issue in quality_gate_issues]
                    st.caption("创建质量闸门")
                    st.dataframe(pd.DataFrame(issue_rows), width="stretch", hide_index=True)

                focus_points = action_recommendation.get("focus_points") or []
                if focus_points:
                    st.caption("建议先处理这些点，再决定是否保存")
                    for point in focus_points:
                        st.write("- " + str(point))

            if not st.session_state.dw_chain_json:
                st.info("这次只生成了领域 YAML，尚未生成产业链 JSON。你可以继续让 AI 在当前上下文里补出链路草稿，再决定是否保存。")
                missing_chain_prompt = (
                    "请基于当前已确认的领域 YAML，继续补充一份完整的产业链 JSON 草稿。"
                    "要求：1. 与当前领域保持一致；2. 至少覆盖总链、子产业链、关键节点三级；"
                    "3. 直接返回 ```json``` 代码块。"
                )
                recommendation = (preview or {}).get("action_recommendation") or {}
                refine_prompt = recommendation.get("refinement_prompt") or missing_chain_prompt
                action_col1, action_col2 = st.columns(2)
                with action_col1:
                    if st.button("🧩 继续生成产业链 JSON", key="dw_generate_chain_json", type="primary", width="stretch"):
                        _run_wizard_turn(missing_chain_prompt)
                with action_col2:
                    if st.button("🛠️ 按校对建议继续细化", key="dw_refine_generated_draft", width="stretch"):
                        _run_wizard_turn(refine_prompt)

            st.divider()
            st.caption("💾 保存领域配置")
            save_col1, save_col2 = st.columns([2, 1])
            with save_col1:
                domain_id_input = st.text_input(
                    "领域ID", value=st.session_state.dw_domain_id,
                    help="英文ID，如 solar_pv"
                )
            with save_col2:
                save_disabled = bool(preview_error) or bool(
                    preview and not (preview.get("action_recommendation") or {}).get("allow_save", True)
                )
                if st.button("💾 保存配置", type="primary", width="stretch", disabled=save_disabled):
                    if domain_id_input:
                        try:
                            results = wizard.create_domain_files(generated_payload, domain_id_input)
                            st.session_state.dw_last_saved_summary = {
                                "domain_id": domain_id_input,
                                "validation_summary": results.get("validation_summary") or {},
                                "validation_issues": results.get("validation_issues") or [],
                                "bootstrap_actions": results.get("bootstrap_actions") or [],
                            }
                            st.session_state.dw_messages = []
                            st.session_state.dw_yaml_generated = None
                            st.session_state.dw_chain_json = None
                            st.session_state.dw_domain_id = ""
                            st.session_state.dw_generation_complete = False
                            st.session_state.dw_pending_admin_view = "📋 已加载领域"
                            st.session_state.dw_focus_domain_id = domain_id_input
                            st.session_state.dw_loaded_domain_filter = domain_id_input
                            summary_parts = []
                            if results.get("domain_yaml"):
                                summary_parts.append("YAML已保存")
                            if results.get("chain_json"):
                                summary_parts.append("产业链JSON已保存")
                            if results.get("global_graph"):
                                summary_parts.append("全局图谱已生成")
                            st.success("领域 " + "'" + domain_id_input + "'" + " 已保存，" + " | ".join(summary_parts))
                            time.sleep(1)
                            st.rerun()
                        except Exception as e:
                            st.error("保存失败: " + str(e))
                    else:
                        st.error("请输入领域 ID")

        if st.session_state.dw_messages and not st.session_state.dw_yaml_generated:
            st.info("当前还没有识别到可保存的领域 YAML 草稿。通常是因为 AI 还在追问，或者上一轮回复没有按代码块输出配置。")
            draft_prompt = (
                "基于当前对话，信息已经足够。请直接输出最终领域 YAML 草稿；"
                "如果可以，请同时输出产业链 JSON 草稿。"
                "请务必把 YAML 放在 ```yaml``` 代码块里，把 JSON 放在 ```json``` 代码块里。"
            )
            if st.button("🧾 基于当前对话直接生成草稿", type="primary", width="stretch"):
                _run_wizard_turn(draft_prompt)

        if st.button("🆕 开始新领域设计", width="stretch"):
            st.session_state.dw_messages = []
            st.session_state.dw_yaml_generated = None
            st.session_state.dw_chain_json = None
            st.session_state.dw_domain_id = ""
            st.session_state.dw_generation_complete = False
            st.rerun()

        chat_placeholder = (
            "继续补充你的要求，或直接让 AI 调整刚才的 YAML / 产业链草稿..."
            if st.session_state.dw_generation_complete
            else "描述你想研究的领域，如：我想研究光伏产业链，侧重中游制造..."
        )
        user_input = st.chat_input(chat_placeholder)
        if user_input:
            _run_wizard_turn(user_input)

    else:
        loader = get_domain_loader()
        configs = loader.load_all()
        load_errors = loader.get_load_errors()

        focus_domain_id = st.session_state.get("dw_focus_domain_id", "")
        if configs:
            options = ["__all__"] + list(configs.keys())
            if "dw_loaded_domain_filter" not in st.session_state:
                st.session_state.dw_loaded_domain_filter = focus_domain_id if focus_domain_id in configs else "__all__"
            if focus_domain_id in configs and st.session_state.dw_loaded_domain_filter == "__all__":
                st.session_state.dw_loaded_domain_filter = focus_domain_id
            if st.session_state.dw_loaded_domain_filter not in options:
                st.session_state.dw_loaded_domain_filter = "__all__"

            selected_domain_filter = st.selectbox(
                "筛选领域",
                options,
                format_func=lambda value: "全部领域" if value == "__all__" else f"{configs[value].icon} {configs[value].name} ({value})",
                key="dw_loaded_domain_filter",
            )
            normalize_col1, normalize_col2 = st.columns(2)
            with normalize_col1:
                if st.button("🧹 规范化全部领域配置", width="stretch"):
                    _run_config_normalization(None)
            with normalize_col2:
                scoped_disabled = selected_domain_filter == "__all__"
                if st.button("🧼 规范化当前领域配置", width="stretch", disabled=scoped_disabled):
                    _run_config_normalization([selected_domain_filter])
        else:
            selected_domain_filter = "__all__"

        if load_errors:
            with st.expander("⚠️ " + str(len(load_errors)) + " 个领域文件解析失败（点击查看详情）", expanded=True):
                for dom_id, err_msg in load_errors.items():
                    st.error("**" + dom_id + "**: " + str(err_msg))

        if focus_domain_id and focus_domain_id in configs:
            focus_report = validate_domain(focus_domain_id, include_data=True)
            focus_readiness = summarize_domain_readiness(focus_report)
            focus_name = focus_report.display_name or focus_domain_id
            banner_col1, banner_col2 = st.columns([3, 1])
            with banner_col1:
                st.info(f"当前聚焦在新创建领域：`{focus_name}`。建议先完成这一项的初始化，再返回全部领域。")
            with banner_col2:
                if selected_domain_filter == focus_domain_id:
                    if st.button("查看全部领域", key="dw_show_all_domains", width="stretch"):
                        st.session_state.dw_loaded_domain_filter = "__all__"
                        st.rerun()
                else:
                    if st.button("只看当前领域", key="dw_focus_created_domain", width="stretch"):
                        st.session_state.dw_loaded_domain_filter = focus_domain_id
                        st.rerun()
            with st.expander("🎯 新创建领域的初始化状态", expanded=True):
                st.write(f"当前聚焦领域：`{focus_name}`")
                _render_readiness_banner(focus_readiness)
                _render_bootstrap_status(
                    focus_domain_id,
                    {
                        "is_valid": focus_report.is_valid,
                        "metrics": focus_report.metrics,
                    },
                )
                focus_validation_summary = {
                    "is_valid": focus_report.is_valid,
                    "display_name": focus_report.display_name or focus_domain_id,
                    "metrics": focus_report.metrics,
                }
                _render_bootstrap_actions(
                    focus_domain_id,
                    focus_validation_summary,
                    key_scope="focus",
                )
                if st.button(
                    "🧾 生成新领域创建后验收报告",
                    key=f"dw_acceptance_focus_{focus_domain_id}",
                    width="stretch",
                ):
                    st.session_state.dw_acceptance_report = _build_post_create_acceptance_report(focus_domain_id, focus_validation_summary)
                if _acceptance_report_matches(st.session_state.get("dw_acceptance_report"), focus_domain_id):
                    _render_post_create_acceptance_report(st.session_state.dw_acceptance_report)

        if configs:
            visible_domain_ids = list(configs.keys()) if selected_domain_filter == "__all__" else [selected_domain_filter]
            st.caption("已成功加载 " + str(len(configs)) + " 个领域模板")
            for domain_id in visible_domain_ids:
                cfg = configs[domain_id]
                expanded = domain_id == focus_domain_id
                with st.expander(cfg.icon + " " + cfg.name + " (" + domain_id + ")", expanded=expanded):
                    domain_report = validate_domain(domain_id, include_data=True)
                    readiness = summarize_domain_readiness(domain_report)
                    financial_coverage_pct = (domain_report.metrics or {}).get("financial_coverage_pct", 0)
                    financial_covered = (domain_report.metrics or {}).get("financial_covered_ticker_count", 0)
                    financial_missing = (domain_report.metrics or {}).get("financial_missing_ticker_count", 0)
                    stock_score_coverage_pct = (domain_report.metrics or {}).get("stock_score_coverage_pct", 0)

                    c1, c2, c3, c4, c5 = st.columns(5)
                    c1.metric("瓶颈维度", len(cfg.bottleneck_dimensions))
                    c2.metric("国际信号", len(cfg.international_signals))
                    c3.metric("关键词(高)", len(cfg.keywords_high))
                    c4.metric("财务覆盖", f"{financial_coverage_pct}%")
                    if cfg.bottleneck_dimensions:
                        dim_rows = [{"维度": d.name, "权重": "{:.2f}".format(d.weight)} for d in cfg.bottleneck_dimensions]
                        st.caption("瓶颈维度 & 权重")
                        st.dataframe(pd.DataFrame(dim_rows), width="stretch", hide_index=True)
                    if cfg.theme_hot_weights:
                        thw = cfg.theme_hot_weights
                        hot_rows = [
                            {"权重": "连板动量", "值": thw.weight_limit_up},
                            {"权重": "资金流向", "值": thw.weight_capital},
                            {"权重": "催化事件", "值": thw.weight_catalyst},
                            {"权重": "趋势连续性", "值": thw.weight_continuity},
                        ]
                        st.caption("题材热度权重")
                        st.dataframe(pd.DataFrame(hot_rows), width="stretch", hide_index=True)
                    if cfg.keywords_high:
                        st.caption("高优先级关键词 (" + str(len(cfg.keywords_high)) + ")")
                        st.text(", ".join(cfg.keywords_high[:20]))
                    if cfg.catalyst_calendar:
                        cal_rows = [{"事件": c.get("event", ""), "日期": c.get("date", ""), "影响": c.get("impact", "")} for c in cfg.catalyst_calendar[:10]]
                        st.caption("催化日历")
                        st.dataframe(pd.DataFrame(cal_rows), width="stretch", hide_index=True)

                    _render_readiness_banner(readiness)
                    _render_bootstrap_status(
                        domain_id,
                        {
                            "is_valid": domain_report.is_valid,
                            "metrics": domain_report.metrics,
                        },
                        compact=True,
                    )
                    domain_validation_summary = {
                        "is_valid": domain_report.is_valid,
                        "display_name": domain_report.display_name or domain_id,
                        "metrics": domain_report.metrics,
                    }
                    _render_bootstrap_actions(
                        domain_id,
                        domain_validation_summary,
                        key_scope="loaded",
                    )
                    if st.button(
                        "🧾 生成验收报告",
                        key=f"dw_acceptance_loaded_{domain_id}",
                        width="stretch",
                    ):
                        st.session_state.dw_acceptance_report = _build_post_create_acceptance_report(domain_id, domain_validation_summary)
                    if _acceptance_report_matches(st.session_state.get("dw_acceptance_report"), domain_id):
                        _render_post_create_acceptance_report(st.session_state.dw_acceptance_report)
                    st.caption(
                        f"\u8d22\u52a1\u8986\u76d6\uff1a{financial_covered} / {financial_covered + financial_missing} \u53ea\u94fe\u4e0a A \u80a1\uff08{financial_coverage_pct}%\uff09"
                    )
                    st.divider()
                    render_governance_panel(domain_id)

        st.divider()
        if st.button("🔍 校验所有领域配置"):
            reports = validate_all_domains(include_data=True)
            if not reports:
                st.info("`config/domains/` 目录中还没有领域配置。")
            else:
                summary_rows = []
                for domain_id, report in reports.items():
                    status_icon = "通过" if report.is_valid else "需修复"
                    summary_rows.append({
                        "领域": domain_id,
                        "名称": report.display_name or domain_id,
                        "状态": status_icon,
                        "阻断错误": report.error_count,
                        "待修复项": report.warning_count,
                        "题材行数": report.metrics.get("theme_hot_score_rows", 0),
                        "个股行数": report.metrics.get("stock_five_dim_score_rows", 0),
                        "链条节点": report.metrics.get("chain_node_count", 0),
                        "标的数": report.metrics.get("chain_supplier_count", 0),
                        "链上A股数": report.metrics.get("chain_ticker_count", 0),
                        "财务已覆盖": report.metrics.get("financial_covered_ticker_count", 0),
                        "财务覆盖率": report.metrics.get("financial_coverage_pct", 0),
                    })
                st.dataframe(pd.DataFrame(summary_rows), width="stretch", hide_index=True)
                for domain_id, report in reports.items():
                    icon = "OK" if report.is_valid and report.warning_count == 0 else ("WARN" if report.is_valid else "ERR")
                    title = icon + " " + domain_id + " | " + (report.display_name or domain_id) + " | 阻断错误 " + str(report.error_count) + " / 待修复项 " + str(report.warning_count)
                    with st.expander(title, expanded=not report.is_valid):
                        if report.issues:
                            issue_rows = [{
                                "级别": issue.severity,
                                "类别": issue.category,
                                "问题": issue.message,
                                "详情": issue.detail,
                            } for issue in report.issues]
                            st.dataframe(pd.DataFrame(issue_rows), width="stretch", hide_index=True)
                        metric_rows = [{"指标": k, "值": v} for k, v in sorted(report.metrics.items())]
                        if metric_rows:
                            st.caption("覆盖率与配置指标")
                            st.dataframe(pd.DataFrame(metric_rows), width="stretch", hide_index=True)
                        if report.is_valid:
                            st.success("没有阻断性错误。如果存在待修复项，建议尽快处理，但不会阻止领域加载。")
                        else:
                            st.error("存在阻断性错误，建议先修复再运行调度或回填。")

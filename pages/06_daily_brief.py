"""\u6bcf\u65e5\u901f\u62a5\u9875\u9762\uff0c\u652f\u6301\u57fa\u4e8e\u5f53\u65e5\u770b\u677f\u6570\u636e\u751f\u6210 LLM \u901f\u62a5\u3002"""

import streamlit as st

from utils.navigation import render_app_sidebar

from components.copy_helpers import join_summary, temporary_unavailable
from core.domain.domain_loader import get_domain_loader
from core.pipeline import get_pipeline

st.set_page_config(page_title="\u6bcf\u65e5\u901f\u62a5", page_icon="\U0001f4cb", layout="wide")
render_app_sidebar()
st.title("\U0001f4cb \u6bcf\u65e5\u901f\u62a5")
st.caption("\u81ea\u52a8\u751f\u6210 \xb7 LLM \u589e\u5f3a \xb7 \u76d8\u524d\u63a8\u9001")

loader = get_domain_loader()
available = loader.load_all()
domain_names = {did: f"{cfg.icon} {cfg.name}" for did, cfg in available.items()} or {"ai_hardware": "AI\u786c\u4ef6"}
domain = st.selectbox(
    "\u9009\u62e9\u9886\u57df",
    list(domain_names.keys()),
    format_func=lambda x: domain_names.get(x, x),
    key="daily_brief_domain",
)

pipeline = get_pipeline()
data = pipeline.get_dashboard_data(domain)
if data.get("data_status") == "empty":
    st.warning("\u5f53\u524d\u9886\u57df\u6682\u65e0\u53ef\u7528\u4e8e\u751f\u6210\u901f\u62a5\u7684\u6570\u636e\uff0c\u8bf7\u5148\u5b8c\u6210\u9886\u57df\u521d\u59cb\u5316\u6216\u7b49\u5f85\u5f53\u65e5\u8c03\u5ea6\u3002")
    st.caption("\u901f\u62a5\u4f9d\u8d56\u4eea\u8868\u76d8\u6570\u636e\u7ba1\u7ebf\uff0c\u53ea\u6709\u5f53\u9898\u6750\u3001\u4fe1\u53f7\u548c\u4e8b\u4ef6\u6570\u636e\u53ef\u7528\u65f6\u624d\u4f1a\u751f\u6210\u5b8c\u6574\u5185\u5bb9\u3002")

col1, col2 = st.columns([3, 1])
with col1:
    st.caption(
        f"\u65e5\u671f: {data['date']} \xb7 \u9886\u57df: {data.get('domain', domain)} \xb7 \u6570\u636e\u72b6\u6001: {data.get('data_status', 'empty')}"
    )
with col2:
    generate = st.button(
        "\u751f\u6210\u901f\u62a5",
        type="primary",
        width="stretch",
        disabled=data.get("data_status") == "empty",
    )


def _format_result_caption(result: dict) -> str:
    if result.get("cache_hit") and result.get("cache_source_slot"):
        slot_text = f"router_cache -> {result.get('cache_source_slot')}"
    else:
        slot_text = str(result.get("key_slot") or "unknown")
    return join_summary(
        [
            f"LLM \u6765\u6e90\uff1a{slot_text}",
            f"\u6a21\u578b\uff1a{result.get('model') or '--'}",
            f"\u547d\u4e2d\u7b56\u7565\uff1a{result.get('selection_reason') or '--'}",
        ]
    )


if generate:
    with st.spinner("LLM \u6b63\u5728\u751f\u6210\u901f\u62a5..."):
        try:
            from core.llm.prompts.daily_brief import build_daily_brief_prompt
            from core.llm.task_router import LLMTask, get_task_router, llm_error_label

            prompt = build_daily_brief_prompt(
                data["hot_themes"][:8],
                data["anomaly_alerts"][:5],
                data["international_signals"][:5],
                data["catalyst_today"],
                [],
            )
            result = get_task_router().run_task(
                LLMTask(
                    task_type="L5_daily_brief",
                    domain_id=domain,
                    messages=[{"role": "user", "content": prompt}],
                    metadata={"surface": "daily_brief_page"},
                )
            )
            if result.get("status") != "success":
                category = str(result.get("error_category") or "provider_error")
                st.error(temporary_unavailable("LLM \u901f\u62a5\u751f\u6210", f"\u5931\u8d25\u7c7b\u578b\uff1a{llm_error_label(category)}"))
            else:
                st.caption(_format_result_caption(result))
                st.markdown(str(result.get("content") or ""))
        except Exception:
            st.error(temporary_unavailable("LLM \u901f\u62a5\u751f\u6210", "\u5f53\u524d\u6a21\u578b\u6682\u65f6\u4e0d\u53ef\u7528\uff0c\u8bf7\u7a0d\u540e\u91cd\u8bd5\u3002"))
            st.info("\u8bf7\u68c0\u67e5 config/llm_routing.yaml \u4e0e API Key \u914d\u7f6e\u662f\u5426\u53ef\u7528\u3002")
else:
    themes = data["hot_themes"][:5]
    if themes:
        st.subheader("\U0001f525 \u4eca\u65e5\u6700\u5f3a\u9898\u6750")
        for theme in themes:
            stage_icon = {
                "budding": "\U0001f331",
                "surging": "\U0001f680",
                "diffusing": "\U0001f324\ufe0f",
                "receding": "\U0001f319",
            }.get(theme.get("lifecycle_stage", ""), "")
            st.text(
                f"{stage_icon} {theme['theme_name']}: \u70ed\u5ea6 {theme['total_score']:.0f} ({theme['lifecycle_stage']})"
            )

    alerts = data["anomaly_alerts"][:3]
    if alerts:
        st.subheader("\u26a0\ufe0f \u5f02\u52a8\u9884\u8b66")
        for alert in alerts:
            st.text(f"[{alert['severity']}] {alert.get('description', '')[:80]}")

    intl = data["international_signals"][:3]
    if intl:
        st.subheader("\U0001f30d \u56fd\u9645\u4fe1\u53f7")
        for signal in intl:
            direction = "+" if (signal.get("change_pct") or 0) > 0 else "-"
            st.text(f"{signal['source_ticker']} {direction}{abs(signal.get('change_pct', 0)):.1f}%")

st.caption("\u7cfb\u7edf\u4f1a\u5728\u6bcf\u65e5 08:30 \u7ed3\u5408\u5f53\u65e5\u770b\u677f\u6570\u636e\u751f\u6210\u76d8\u524d\u901f\u62a5\uff0c\u5f53\u524d\u9875\u9762\u652f\u6301\u624b\u52a8\u89e6\u53d1 LLM \u9884\u89c8\u3002")

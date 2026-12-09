"""兼容入口：跳转到研究工作台。"""

from __future__ import annotations

import streamlit as st

from utils.navigation import resolve_target_page, switch_page_safe

st.set_page_config(page_title="兼容入口", page_icon="🔗", layout="wide")
st.title("🔗 兼容入口")
st.info("产业链工作台已并入“研究工作台”。这是兼容入口，正在为你跳转。")


def _page_path(prefix: str) -> str:
    return resolve_target_page(__file__, prefix)


def _switch_page(prefix: str) -> None:
    switch_page_safe(_page_path(prefix), raise_on_failure=False)


_switch_page("03_")

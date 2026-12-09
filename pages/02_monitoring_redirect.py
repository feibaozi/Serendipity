"""兼容入口：跳转到领域监控台。"""

import streamlit as st

from utils.navigation import resolve_target_page, switch_page_safe


st.set_page_config(page_title="兼容入口", page_icon="🎨", layout="wide")


def _page_path(prefix: str) -> str:
    return resolve_target_page(__file__, prefix)


def _switch_page(prefix: str) -> None:
    switch_page_safe(_page_path(prefix), raise_on_failure=False)


st.info("题材发现池已并入“领域监控台”。这是兼容入口，正在为你跳转。")
_switch_page("01_")

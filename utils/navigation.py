
from __future__ import annotations

from pathlib import Path

import streamlit as st
from streamlit.errors import StreamlitAPIException


PAGES_DIR = Path(__file__).resolve().parents[1] / "pages"
SIDEBAR_ITEMS = [
    ("01_", "📊", "领域监控台"),
    ("03_", "🔬", "研究工作台"),
    ("05_", "🎯", "个股研报台"),
    ("06_", "📋", "每日速报"),
    ("08_", "📈", "策略回测"),
    ("09_", "🕰️", "历史回溯"),
    ("07_", "⚙️", "系统管理"),
]


def resolve_target_page(current_file: str, prefix: str) -> str:
    pages_dir = Path(current_file).resolve().parent
    match = next((p.name for p in pages_dir.iterdir() if p.name.startswith(prefix)), None)
    return f"pages/{match}" if match else "app.py"


def _resolve_sidebar_page(prefix: str) -> str:
    match = next((p.name for p in PAGES_DIR.iterdir() if p.name.startswith(prefix)), None)
    return f"pages/{match}" if match else "app.py"


def switch_page_safe(target: str, *, raise_on_failure: bool = True) -> bool:
    candidates: list[str] = []
    if target.startswith("pages/"):
        candidates.extend([target, target.split("/", 1)[1]])
    else:
        candidates.extend([target, f"pages/{target}"])

    last_error: StreamlitAPIException | None = None
    for candidate in dict.fromkeys(candidates):
        try:
            st.switch_page(candidate)
            return True
        except StreamlitAPIException as exc:
            last_error = exc

    if raise_on_failure and last_error is not None:
        raise last_error
    return False


def _render_sidebar_link(prefix: str, icon: str, label: str) -> None:
    target = _resolve_sidebar_page(prefix)
    try:
        st.sidebar.page_link(target, label=label, icon=icon)
        return
    except Exception:
        pass

    if st.sidebar.button(f"{icon} {label}", key=f"sidebar_nav_{prefix}", use_container_width=True):
        switch_page_safe(target, raise_on_failure=False)


def render_app_sidebar() -> None:
    st.set_option("client.showSidebarNavigation", False)
    st.sidebar.title("🔭 Serendipity")
    st.sidebar.caption("全领域个人投研工作台")

    st.sidebar.divider()
    st.sidebar.subheader("📊 模块一：领域监控")
    _render_sidebar_link("01_", "📊", "领域监控台")

    st.sidebar.divider()
    st.sidebar.subheader("🔬 模块二：研究推进")
    _render_sidebar_link("03_", "🔬", "研究工作台")

    st.sidebar.divider()
    st.sidebar.subheader("🎯 模块三：个股研究")
    _render_sidebar_link("05_", "🎯", "个股研报台")

    st.sidebar.divider()
    st.sidebar.subheader("📋 报告与验证")
    _render_sidebar_link("06_", "📋", "每日速报")
    _render_sidebar_link("08_", "📈", "策略回测")
    _render_sidebar_link("09_", "🕰️", "历史回溯")

    st.sidebar.divider()
    _render_sidebar_link("07_", "⚙️", "系统管理")

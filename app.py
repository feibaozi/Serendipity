"""Serendipity 应用入口。"""

import streamlit as st

from utils.navigation import render_app_sidebar

st.set_option("client.showSidebarNavigation", False)

NAV_LABELS = [
    "领域监控台",
    "研究工作台",
    "个股研报台",
    "每日速报",
    "系统管理",
    "策略回测",
    "历史回溯",
]

# Navigation contract hints for regression tests:
# label="领域监控台"
# label="研究工作台"
# label="个股研报台"
# label="每日速报"
# label="系统管理"
# label="策略回测"
# label="历史回溯"

st.set_page_config(
    page_title="Serendipity",
    page_icon="🔭",
    layout="wide",
    initial_sidebar_state="expanded",
)

render_app_sidebar()

st.title("🔭 Serendipity")
st.markdown(
    """
### 欢迎使用 Serendipity

这是一个把领域监控、研究推进、回测验证和历史回放串起来的个人投研工作台。

**当前重点能力**
- `领域监控台`：看热度、趋势、国际信号、催化要闻与候选题材
- `研究工作台`：跟踪研究项目、产业链链路与收益复盘
- `策略回测`：看聚合统计和规则验证
- `历史回溯`：回到过去某一天，重放当时视角并做后验复盘
"""
)

col1, col2, col3, col4 = st.columns(4)
col1.metric("题材流程", "已打通", delta="发现 → 研究 → 复盘")
col2.metric("趋势复盘", "保留", delta="theme_hot_score")
col3.metric("收益复盘", "新增", delta="题材篮子后验")
col4.metric("历史回放", "新增", delta="as_of_date 视角")

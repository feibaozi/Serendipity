"""跨页面状态与研究动作的轻量总线。"""

from __future__ import annotations

from datetime import date
from typing import Dict, List, Optional

import streamlit as st

from core.graph.project_chain_generator import generate_and_persist_project_chain
from core.pipeline import resolve_domain_id
from core.research_hub import (
    archive_research_project,
    get_latest_theme_action_map,
    get_research_project,
    get_research_projects,
    record_theme_action,
    upsert_research_project,
    compute_theme_basket_replay,
    sync_basket_replay_to_project,
)


def _normalize_domain(domain_id: Optional[str] = None) -> str:
    return resolve_domain_id(domain_id, fallback="ai_hardware")


def init_session():
    defaults = {
        "research_themes": [],
        "active_research_id": None,
        "active_research_domain": None,
        "active_chain_id": None,
        "active_subchain_id": None,
        "active_project_chain_id": None,
        "theme_pool_actions": {},
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def _sync_research_session(themes: List[dict]) -> None:
    st.session_state.research_themes = [
        {
            "theme_name": item.get("theme_name"),
            "domain_id": item.get("domain_id") or _normalize_domain(None),
            "added_date": item.get("added_date") or item.get("created_date") or date.today().isoformat(),
            "status": item.get("status", "active"),
        }
        for item in themes
    ]


def get_research_themes() -> List[dict]:
    init_session()
    try:
        themes = get_research_projects(include_archived=True)
        if themes:
            _sync_research_session(themes)
            return themes
    except Exception:
        pass
    return st.session_state.research_themes


def _promotion_step(result: dict, label: str, func):
    try:
        value = func()
        result["steps"].append(f"{label}: 成功")
        return value
    except Exception as exc:
        result["errors"].append(f"{label}: {type(exc).__name__}: {exc}")
        result["steps"].append(f"{label}: 失败")
        return None


def promote_theme_to_module2(theme_name: str, domain_id: Optional[str] = None) -> dict:
    init_session()
    domain_id = _normalize_domain(domain_id)
    result = {
        "ok": True,
        "domain_id": domain_id,
        "theme_name": theme_name,
        "steps": [],
        "errors": [],
        "project_chain_id": None,
        "subchain_id": None,
    }
    existing = [
        item
        for item in st.session_state.research_themes
        if item["theme_name"] == theme_name and (item.get("domain_id") or _normalize_domain(None)) == domain_id
    ]
    if not existing:
        st.session_state.research_themes.append(
            {
                "theme_name": theme_name,
                "domain_id": domain_id,
                "added_date": date.today().isoformat(),
                "status": "active",
            }
        )
    st.session_state.theme_pool_actions[f"{domain_id}:{theme_name}"] = "promote_to_module2"
    st.session_state.active_research_id = theme_name
    st.session_state.active_research_domain = domain_id
    st.session_state.active_research_selector = f"{domain_id}::{theme_name}"

    _promotion_step(
        result,
        "创建或更新研究项目",
        lambda: upsert_research_project(theme_name, domain_id, source="from_pool", status="active"),
    )
    _promotion_step(
        result,
        "记录题材动作",
        lambda: record_theme_action(theme_name, domain_id, "promote_to_module2"),
    )
    graph_result = _promotion_step(
        result,
        "生成项目产业链",
        lambda: generate_and_persist_project_chain(theme_name, domain_id),
    )
    if isinstance(graph_result, dict):
        result["project_chain_id"] = graph_result.get("project_chain_id")
        result["subchain_id"] = graph_result.get("subchain_id")
        st.session_state.active_subchain_id = graph_result.get("subchain_id")
        st.session_state.active_project_chain_id = graph_result.get("project_chain_id")

    replay = _promotion_step(
        result,
        "计算题材篮子收益复盘",
        lambda: compute_theme_basket_replay(theme_name, domain_id, date.today(), holding_days=20),
    )
    if isinstance(replay, dict):
        _promotion_step(result, "同步篮子复盘到研究项目", lambda: sync_basket_replay_to_project(replay))

    result["ok"] = not result["errors"]
    return result

def watch_theme(theme_name: str, domain_id: Optional[str] = None):
    init_session()
    domain_id = _normalize_domain(domain_id)
    st.session_state.theme_pool_actions[f"{domain_id}:{theme_name}"] = "watch"
    try:
        record_theme_action(theme_name, domain_id, "watch")
    except Exception:
        pass


def ignore_theme(theme_name: str, domain_id: Optional[str] = None):
    init_session()
    domain_id = _normalize_domain(domain_id)
    st.session_state.theme_pool_actions[f"{domain_id}:{theme_name}"] = "ignore"
    try:
        record_theme_action(theme_name, domain_id, "ignore")
    except Exception:
        pass


def archive_research(theme_name: str, domain_id: Optional[str] = None):
    init_session()
    for item in st.session_state.research_themes:
        same_theme = item["theme_name"] == theme_name
        same_domain = domain_id is None or (item.get("domain_id") or _normalize_domain(None)) == domain_id
        if same_theme and same_domain:
            item["status"] = "archived"
    try:
        archive_research_project(theme_name, domain_id)
    except Exception:
        pass


def get_promoted_themes(domain_id: Optional[str] = None) -> set:
    init_session()
    try:
        themes = get_research_projects(domain_id=domain_id, include_archived=False)
        promoted = {item["theme_name"] for item in themes if item.get("status") != "archived"}
        if promoted:
            return promoted
    except Exception:
        pass

    themes = st.session_state.research_themes
    if domain_id:
        themes = [item for item in themes if (item.get("domain_id") or _normalize_domain(None)) == domain_id]
    return {item["theme_name"] for item in themes if item.get("status") != "archived"}


def get_theme_action_state(domain_id: Optional[str] = None) -> Dict[str, str]:
    init_session()
    state = {}
    try:
        state.update(get_latest_theme_action_map(domain_id=domain_id))
    except Exception:
        pass
    state.update(st.session_state.theme_pool_actions)
    return state


def set_active_research(theme_name: str, domain_id: Optional[str] = None, *, sync_selector: bool = True):
    init_session()
    normalized_domain = _normalize_domain(domain_id)
    st.session_state.active_research_id = theme_name
    st.session_state.active_research_domain = normalized_domain
    if sync_selector:
        st.session_state.active_research_selector = f"{normalized_domain}::{theme_name}"
    try:
        project = get_research_project(theme_name, domain_id=normalized_domain, include_archived=False)
        if not project and domain_id is None:
            project = get_research_project(theme_name, include_archived=False)
        if project:
            st.session_state.active_subchain_id = project.get("subchain_id")
            st.session_state.active_project_chain_id = project.get("project_chain_id")
    except Exception:
        pass

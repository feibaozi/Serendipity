from types import SimpleNamespace


class FakeSessionState(dict):
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError as exc:
            raise AttributeError(name) from exc

    def __setattr__(self, name, value):
        self[name] = value


def test_promote_theme_uses_resolved_domain_when_missing(monkeypatch):
    from core import event_bus

    fake_state = FakeSessionState()
    monkeypatch.setattr(event_bus, "st", SimpleNamespace(session_state=fake_state))
    monkeypatch.setattr(event_bus, "resolve_domain_id", lambda domain_id=None, fallback="ai_hardware": "solar_pv")
    monkeypatch.setattr(event_bus, "upsert_research_project", lambda *args, **kwargs: None)
    monkeypatch.setattr(event_bus, "record_theme_action", lambda *args, **kwargs: None)
    monkeypatch.setattr(
        event_bus,
        "generate_and_persist_project_chain",
        lambda *args, **kwargs: {"subchain_id": "cell_chain", "project_chain_id": "proj-1"},
    )
    monkeypatch.setattr(event_bus, "compute_theme_basket_replay", lambda *args, **kwargs: {})
    monkeypatch.setattr(event_bus, "sync_basket_replay_to_project", lambda *args, **kwargs: None)

    event_bus.promote_theme_to_module2("HJT")

    assert fake_state["research_themes"][0]["domain_id"] == "solar_pv"
    assert fake_state["theme_pool_actions"]["solar_pv:HJT"] == "promote_to_module2"
    assert fake_state["active_research_domain"] == "solar_pv"
    assert fake_state["active_research_selector"] == "solar_pv::HJT"


def test_get_promoted_themes_filters_with_resolved_domain(monkeypatch):
    from core import event_bus

    fake_state = FakeSessionState({
        "research_themes": [
            {"theme_name": "TOPCon", "domain_id": None, "status": "active"},
            {"theme_name": "CPO", "domain_id": "ai_hardware", "status": "active"},
        ],
        "active_research_id": None,
        "active_research_domain": None,
        "active_chain_id": None,
        "active_subchain_id": None,
        "active_project_chain_id": None,
        "theme_pool_actions": {},
    })
    monkeypatch.setattr(event_bus, "st", SimpleNamespace(session_state=fake_state))
    monkeypatch.setattr(event_bus, "resolve_domain_id", lambda domain_id=None, fallback="ai_hardware": "solar_pv")
    monkeypatch.setattr(event_bus, "get_research_projects", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("skip db")))

    promoted = event_bus.get_promoted_themes("solar_pv")

    assert promoted == {"TOPCon"}


def test_set_active_research_syncs_selector_and_project_context(monkeypatch):
    from core import event_bus

    fake_state = FakeSessionState()
    monkeypatch.setattr(event_bus, "st", SimpleNamespace(session_state=fake_state))
    monkeypatch.setattr(event_bus, "resolve_domain_id", lambda domain_id=None, fallback="ai_hardware": domain_id or "solar_pv")
    monkeypatch.setattr(
        event_bus,
        "get_research_project",
        lambda *args, **kwargs: {"subchain_id": "cell_chain", "project_chain_id": "proj-1"},
    )

    event_bus.set_active_research("HJT", "solar_pv")

    assert fake_state["active_research_id"] == "HJT"
    assert fake_state["active_research_domain"] == "solar_pv"
    assert fake_state["active_research_selector"] == "solar_pv::HJT"
    assert fake_state["active_subchain_id"] == "cell_chain"
    assert fake_state["active_project_chain_id"] == "proj-1"


def test_set_active_research_can_skip_selector_sync(monkeypatch):
    from core import event_bus

    fake_state = FakeSessionState({"active_research_selector": "solar_pv::OLD"})
    monkeypatch.setattr(event_bus, "st", SimpleNamespace(session_state=fake_state))
    monkeypatch.setattr(event_bus, "resolve_domain_id", lambda domain_id=None, fallback="ai_hardware": domain_id or "solar_pv")
    monkeypatch.setattr(
        event_bus,
        "get_research_project",
        lambda *args, **kwargs: {"subchain_id": "cell_chain", "project_chain_id": "proj-1"},
    )

    event_bus.set_active_research("HJT", "solar_pv", sync_selector=False)

    assert fake_state["active_research_id"] == "HJT"
    assert fake_state["active_research_domain"] == "solar_pv"
    assert fake_state["active_research_selector"] == "solar_pv::OLD"
    assert fake_state["active_subchain_id"] == "cell_chain"
    assert fake_state["active_project_chain_id"] == "proj-1"

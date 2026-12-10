from __future__ import annotations

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        item.add_marker(pytest.mark.sealed_multi_agent)


@pytest.fixture(autouse=True)
def _enable_sealed_compat_env(monkeypatch):
    monkeypatch.setenv("SERENDIPITY_ENABLE_SEALED_MULTI_AGENT", "1")
    monkeypatch.setenv("SERENDIPITY_INCLUDE_LEGACY_SCHEMA", "1")

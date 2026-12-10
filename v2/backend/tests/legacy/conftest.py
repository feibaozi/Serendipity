from __future__ import annotations

import pytest


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        item.add_marker(pytest.mark.legacy)


@pytest.fixture(autouse=True)
def _enable_legacy_schema(monkeypatch):
    monkeypatch.setenv("SERENDIPITY_INCLUDE_LEGACY_SCHEMA", "1")

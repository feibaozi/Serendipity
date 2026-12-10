from __future__ import annotations

import pytest

pytestmark = pytest.mark.usefixtures('creation_stock_registry')

from app.domains import configuration
from test_domain_configuration import _draft


@pytest.mark.parametrize("overwrite", [False, True])
def test_second_file_failure_restores_original_pair(tmp_path, monkeypatch, overwrite):
    monkeypatch.setattr(configuration, "get_project_root", lambda: tmp_path)
    yaml_text, chain_text = _draft()
    config = tmp_path / "config/domains/demo_domain.yaml"
    chain = tmp_path / "config/chains/demo_domain.json"
    if overwrite:
        config.parent.mkdir(parents=True)
        chain.parent.mkdir(parents=True)
        config.write_bytes(b"original-yaml\r\n")
        chain.write_bytes(b"original-json\r\n")
    replace = configuration.os.replace

    def fail_second(source, target):
        if target == chain and source.name == "new-1":
            raise PermissionError("fixture second file denied")
        return replace(source, target)

    monkeypatch.setattr(configuration.os, "replace", fail_second)
    result = configuration.save_domain_draft("demo_domain", yaml_text, chain_text, overwrite=overwrite)
    assert result["saved"] is False
    assert result["issues"][-1]["code"] == "DOMAIN_FILES_WRITE_FAILED"
    if overwrite:
        assert config.read_bytes() == b"original-yaml\r\n"
        assert chain.read_bytes() == b"original-json\r\n"
    else:
        assert not config.exists()
        assert not chain.exists()
    assert not list((tmp_path / "_tmp/domain-save").iterdir())


def test_duplicate_save_does_not_replace_either_file(tmp_path, monkeypatch):
    monkeypatch.setattr(configuration, "get_project_root", lambda: tmp_path)
    yaml_text, chain_text = _draft()
    assert configuration.save_domain_draft("demo_domain", yaml_text, chain_text)["saved"]
    originals = {p: p.read_bytes() for p in (tmp_path / "config").rglob("*") if p.is_file()}
    result = configuration.save_domain_draft("demo_domain", yaml_text, chain_text)
    assert not result["saved"]
    assert {p: p.read_bytes() for p in originals} == originals


def test_failed_rollback_keeps_original_bytes_for_recovery(tmp_path, monkeypatch):
    monkeypatch.setattr(configuration, "get_project_root", lambda: tmp_path)
    yaml_text, chain_text = _draft()
    assert configuration.save_domain_draft("demo_domain", yaml_text, chain_text)["saved"]
    config = tmp_path / "config/domains/demo_domain.yaml"
    original = config.read_bytes()
    replace = configuration.os.replace

    def fail_second_and_rollback(source, target):
        if source.name in {"new-1", "old-0"}:
            raise PermissionError("fixture unavailable filesystem")
        return replace(source, target)

    monkeypatch.setattr(configuration.os, "replace", fail_second_and_rollback)
    result = configuration.save_domain_draft("demo_domain", yaml_text, chain_text, overwrite=True)
    assert not result["saved"]
    assert "domain_pair_rollback_failed" in str(result["issues"])
    backups = list((tmp_path / "_tmp/domain-save").glob("pair-*/old-0"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == original

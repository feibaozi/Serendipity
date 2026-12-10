"""Synthetic filesystem tests only; neither extraction nor the research workspace is used."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Event

import pytest

from app.research_lab.final_export import publication as pub
from app.research_lab.planning import seal


BINDING = dict(project_id="a"*32, epoch=0, receipt_hash="1"*64, manifest_hash="2"*64,
               format="html", template_version="research_project_final_html_v1")
REPORT = b"<!doctype html><title>Frozen QA report</title>"


def never_render():
    pytest.fail("invalid, busy or already published keys must not render")


def key(binding=BINDING):
    return seal({k: v for k, v in binding.items() if k != "manifest_hash"})


def slot(root):
    return pub._slot(root, key())


def snapshot(directory):
    return {p.relative_to(directory): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None
            for p in directory.rglob("*")}


def test_missing_read_and_duplicate_publish(tmp_path):
    root = tmp_path/"exports"
    assert pub.read_published(root, BINDING) is None
    assert not root.exists()
    receipt, data = pub.publish(root, BINDING, lambda: REPORT)
    assert data == REPORT
    assert {f: receipt[f] for f in BINDING} == BINDING
    assert receipt["export_key"] == key()
    assert receipt["report_sha256"] == hashlib.sha256(REPORT).hexdigest()
    assert receipt["byte_count"] == len(REPORT)
    assert datetime.fromisoformat(receipt["published_at"]).tzinfo is not None
    assert receipt["export_receipt_hash"] == seal({k: v for k, v in receipt.items() if k != "export_receipt_hash"})
    before = snapshot(slot(root))
    assert pub.read_published(root, BINDING) == (receipt, REPORT)
    assert pub.publish(root, BINDING, never_render) == (receipt, REPORT)
    assert pub.publish(root, BINDING, never_render, recover=True) == (receipt, REPORT)
    assert snapshot(slot(root)) == before
    other = dict(BINDING, template_version="research_project_final_html_v2")
    alternate, _ = pub.publish(root, other, lambda: REPORT + b" v2")
    assert alternate["export_key"] == key(other) != key()
    assert snapshot(slot(root)) == before


def test_concurrent_generate_and_recover_share_one_publication(tmp_path):
    root = tmp_path/"exports"
    entered, release, second_started = Event(), Event(), Event()
    calls = []

    def render():
        calls.append("render")
        entered.set()
        assert release.wait(10)
        return REPORT

    def competing():
        second_started.set()
        return pub.publish(root, BINDING, render, recover=True)

    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(pub.publish, root, BINDING, render)
        try:
            assert entered.wait(10)
            assert pub.read_published(root, BINDING) is None
            second = pool.submit(competing)
            assert second_started.wait(10)
        finally:
            release.set()
        assert first.result(timeout=10) == second.result(timeout=10)
    assert calls == ["render"]
    assert not list(slot(root).glob("stage-*"))


def test_partial_stage_is_neither_download_nor_implicit_recovery(tmp_path, monkeypatch):
    root = tmp_path/"exports"
    original = pub._write

    def interrupt(path, data):
        if path.name == "receipt.json":
            raise OSError("interrupted before receipt")
        original(path, data)

    with monkeypatch.context() as m:
        m.setattr(pub, "_write", interrupt)
        with pytest.raises(OSError, match="interrupted"):
            pub.publish(root, BINDING, lambda: REPORT)
    stale, = slot(root).glob("stage-*")
    before = snapshot(stale)
    assert before and pub.read_published(root, BINDING) is None
    with pytest.raises(ValueError, match="explicit recovery"):
        pub.publish(root, BINDING, never_render)
    with pytest.raises(ValueError, match="binding conflict"):
        pub.publish(root, dict(BINDING, manifest_hash="3"*64), never_render, recover=True)
    receipt, report = pub.publish(root, BINDING, lambda: REPORT, recover=True)
    assert report == REPORT and pub.read_published(root, BINDING) == (receipt, REPORT)
    assert snapshot(stale) == before


def test_process_exit_releases_lock_but_not_recovery_gate(tmp_path):
    root = tmp_path/"exports"
    script = """import json, os, sys
from app.research_lab.final_export.publication import publish
publish(sys.argv[1], json.loads(sys.argv[2]), lambda: os._exit(41))
"""
    child = subprocess.run([sys.executable, "-B", "-c", script, str(root), json.dumps(BINDING)],
                           cwd=Path(pub.__file__).resolve().parents[3], timeout=30)
    assert child.returncode == 41
    stale, = slot(root).glob("stage-*")
    assert pub.read_published(root, BINDING) is None
    with pytest.raises(ValueError, match="explicit recovery"):
        pub.publish(root, BINDING, never_render)
    assert pub.publish(root, BINDING, lambda: REPORT, recover=True)[1] == REPORT
    assert stale.is_dir()


def test_response_lost_after_rename_reuses_original(tmp_path, monkeypatch):
    root = tmp_path/"exports"
    sync = pub._sync_dir

    def interrupt(path):
        if (path/"published").is_dir():
            raise OSError("response lost")
        sync(path)

    with monkeypatch.context() as m:
        m.setattr(pub, "_sync_dir", interrupt)
        with pytest.raises(OSError, match="response lost"):
            pub.publish(root, BINDING, lambda: REPORT)
    found = pub.read_published(root, BINDING)
    assert found and found[1] == REPORT
    before = snapshot(slot(root))
    assert pub.publish(root, BINDING, never_render, recover=True) == found
    assert snapshot(slot(root)) == before


@pytest.mark.parametrize("fault", ["report", "receipt", "missing_report", "missing_receipt",
                                   "extra_file", "binding"])
def test_conflict_never_repaired_or_overwritten(tmp_path, fault):
    root = tmp_path/"exports"
    pub.publish(root, BINDING, lambda: REPORT)
    final = slot(root)/"published"
    binding = BINDING
    if fault == "report":
        (final/"report.html").write_bytes(REPORT.swapcase())
    elif fault == "receipt":
        path = final/"receipt.json"
        receipt = json.loads(path.read_bytes())
        receipt["published_at"] = "2025-01-01T00:00:00+00:00"
        path.write_text(json.dumps(receipt), encoding="utf-8")
    elif fault.startswith("missing"):
        (final/("receipt.json" if fault == "missing_receipt" else "report.html")).unlink()
    elif fault == "extra_file":
        (final/"unexpected").touch()
    else:
        binding = dict(BINDING, manifest_hash="3"*64)
        assert key(binding) == key()
    before = snapshot(slot(root))
    with pytest.raises(ValueError):
        pub.read_published(root, binding)
    for recover in (False, True):
        with pytest.raises(ValueError):
            pub.publish(root, binding, never_render, recover=recover)
    assert snapshot(slot(root)) == before


def directory_link(link, target):
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
    else:
        link.symlink_to(target, target_is_directory=True)


@pytest.mark.parametrize("where", ["ancestor", "slot", "final", "stage"])
def test_reject_redirected_directories(tmp_path, where):
    outside = tmp_path/"untouched"
    outside.mkdir()
    (outside/"sentinel").write_bytes(b"unchanged")
    root = tmp_path/"exports"
    if where == "ancestor":
        directory_link(root, outside)
        root = root/"nested"
    elif where == "slot":
        root.mkdir()
        directory_link(root/key(), outside)
    else:
        slot(root).mkdir(parents=True)
        directory_link(slot(root)/("published" if where == "final" else "stage-foreign"), outside)
    before = snapshot(outside)
    if where != "stage":
        with pytest.raises(ValueError):
            pub.read_published(root, BINDING)
    with pytest.raises(ValueError):
        pub.publish(root, BINDING, never_render, recover=True)
    assert snapshot(outside) == before


@pytest.mark.parametrize("name", ["writer.sqlite", "writer.sqlite-journal", "writer.sqlite-wal", "writer.sqlite-shm"])
def test_linked_lock_or_sidecar_not_opened(tmp_path, name):
    root = tmp_path/"exports"
    slot(root).mkdir(parents=True)
    source = tmp_path/"outside"
    source.write_bytes(b"do not open as a database")
    os.link(source, slot(root)/name)
    with pytest.raises(ValueError, match="unsafe"):
        pub.publish(root, BINDING, never_render)
    assert source.read_bytes() == b"do not open as a database"

import json

import pytest

from app.research_lab import qdc_review
from app.research_lab.data_registration import prepare_registration
from app.research_lab.planning import canonical, digest, seal
from test_research_lab_controlled_registration import c, hashes, start
from test_research_lab_data_registration import e, snapshot, spec


@pytest.fixture
def qdc(e, monkeypatch):
    source = e.tmp / "source"
    stage = e.ws.root / "qdc_read_review"
    stage.mkdir()
    reads = []
    for name, cols in qdc_review.FILES.items():
        path = source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
        reads.append(dict(path=name, columns=cols, bytes=path.stat().st_size, rows=30, sha256=digest(path)))
    s = spec(symbols=list(qdc_review.SYMBOLS.values()))
    m = dict(reads=reads, symbols=qdc_review.SYMBOLS, timezone="Asia/Shanghai",
             start=s["calendar"][0], end=s["calendar"][-1],
             budget=dict(max_input_file_bytes=32*1024**2, max_input_file_rows=1_500_000,
                         max_snapshot_rows=750, max_snapshot_bytes=1024**2, threads=1,
                         execution_time_budget_seconds=120, model_calls=0))
    m["manifest_sha256"] = seal(m)
    s["calendar_basis"] = m["manifest_sha256"]
    data = snapshot(stage / "three-stocks-2026.parquet", [
        dict(stock_code=symbol, trade_date=day, volume=100., close=10., adj_factor=1.)
        for symbol in s["symbols"] for day in s["calendar"]])
    receipt = dict(read_manifest_sha256=m["manifest_sha256"], source_hashes_unchanged=True,
                   snapshot_sha256=digest(data), snapshot_bytes=data.stat().st_size,
                   registration_fixture_preview=prepare_registration(data, s))
    (stage / "read-preview.json").write_text(canonical(m), encoding="utf-8")
    (stage / "admission-receipt.json").write_text(canonical(receipt), encoding="utf-8")
    monkeypatch.setattr(qdc_review, "SOURCE_ROOT", source)
    return source, stage


def review(c):
    r = c("GET", "qdc-read-review")
    assert r.status_code == 200, r.text
    return r.json()["preview"]


def confirm(c, view, **fields):
    return c("POST", "qdc-read-review/confirm",
             dict(review_hash=view["review_hash"], confirm_handoff=True, **fields))


def test_empty_review_does_not_create_materials(e, c):
    before = hashes(e.ws.root)
    assert review(c) is None
    assert hashes(e.ws.root) == before


def test_review_then_repeat_handoff_without_registration(e, c, qdc):
    before = hashes(e.ws.root)
    db = digest(e.ws.db_path)
    view = review(c)
    assert len(view["reads"]) == 13 and view["snapshot_rows"] == 90
    assert "source_root" not in view and str(qdc[0]) not in json.dumps(view)
    assert hashes(e.ws.root) == before
    assert c("GET", "registration-materials").json()["items"] == []
    assert c("POST", "qdc-read-review/confirm", dict(review_hash=view["review_hash"])).status_code == 422
    assert confirm(c, view, path=str(qdc[0])).status_code == 422
    response = confirm(c, view)
    assert response.status_code == 200, response.text
    material_id = response.json()["material_id"]
    assert response.json() == dict(material_id=material_id, review_hash=view["review_hash"],
                                  registered=False, approved=False, research_started=False)
    after = hashes(e.ws.root)
    assert confirm(c, view).json() == response.json()
    assert hashes(e.ws.root) == after
    materials = c("GET", "registration-materials").json()["items"]
    assert [item["material_id"] for item in materials] == [material_id]
    pending = start(c, materials[0], {**spec()["semantics"], "confirmed": False,
                                      "research_allowed": False})
    assert pending.status_code == 200 and not pending.json()["can_confirm"]
    assert digest(e.ws.db_path) == db


@pytest.mark.parametrize("target", ["source", "snapshot", "receipt", "review_hash"])
def test_stale_review_never_publishes(e, c, qdc, target):
    source, stage = qdc
    view = review(c)
    if target == "source":
        path = source / next(iter(qdc_review.FILES))
        path.write_bytes(b"x" * path.stat().st_size)
    elif target == "snapshot":
        path = stage / "three-stocks-2026.parquet"
        path.write_bytes(b"x" * path.stat().st_size)
    elif target == "receipt":
        path = stage / "admission-receipt.json"
        val = json.loads(path.read_bytes())
        val["registration_fixture_preview"]["spec"]["calendar_basis"] = "changed"
        path.write_text(canonical(val), encoding="utf-8")
    else:
        view["review_hash"] = "0" * 64
    before = hashes(e.ws.root)
    assert confirm(c, view).status_code == 409
    assert hashes(e.ws.root) == before
    assert c("GET", "registration-materials").json()["items"] == []

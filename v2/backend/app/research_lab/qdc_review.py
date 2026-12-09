"""Review one operator-staged QDC projection, without registering it."""
import hashlib
import json
from pathlib import Path
import re
import tempfile

from .assets import _file
from .controlled_registration import _locked, _material, Material
from .data_registration import inspect_snapshot
from .planning import canonical, digest, seal


SOURCE_ROOT = Path("D:/\u6570\u636e/QDCData")
PURPOSE = "本地事后研究：日频量比描述与放量后复权收益关联；不用于严格历史时点或外发"
FILES = {
    "trade_calendar/full/all.parquet": ["exchange", "cal_date", "is_open", "confirmed"],
    "cn_adj_factor/full/all.parquet": ["symbol", "d", "hfq_factor"],
    **{f"cn_daily_full/full/2026-{month:02d}.parquet": ["symbol", "ts", "volume", "close"]
       for month in range(1, 12)},
}
SYMBOLS = {"000001.XSHE": "000001", "600519.XSHG": "600519", "300750.XSHE": "300750"}


def _json(root, name):
    path = _file(root, name)
    if path.stat().st_size > 256 * 1024:
        raise ValueError("review metadata too large")
    return json.loads(path.read_bytes())


def _review(root):
    staging = root / "qdc_read_review"
    if not staging.exists() and not staging.is_symlink():
        return None
    manifest = _json(staging, "read-preview.json")
    receipt = _json(staging, "admission-receipt.json")
    manifest_hash = manifest["manifest_sha256"]
    if manifest_hash != seal({k: v for k, v in manifest.items() if k != "manifest_sha256"}):
        raise ValueError("read manifest changed")
    if receipt["read_manifest_sha256"] != manifest_hash or not receipt["source_hashes_unchanged"]:
        raise ValueError("snapshot receipt not bound to manifest")
    reads = manifest["reads"]
    if (len(reads) != len(FILES) or {x["path"]: x["columns"] for x in reads} != FILES
            or manifest["symbols"] != SYMBOLS or manifest["timezone"] != "Asia/Shanghai"
            or any(not re.fullmatch("[a-f0-9]{64}", x["sha256"]) or x["bytes"] <= 0 or x["rows"] <= 0 for x in reads)):
        raise ValueError("outside supported QDC read scope")
    nbytes = sum(x["bytes"] for x in reads)
    nrows = sum(x["rows"] for x in reads)
    b = manifest["budget"]
    if (not nbytes <= b["max_input_file_bytes"] <= 32 * 1024**2
            or not nrows <= b["max_input_file_rows"] <= 1_500_000
            or not 0 < b["max_snapshot_bytes"] <= 1024**2
            or not 0 < b["max_snapshot_rows"] <= 750
            or b["model_calls"] != 0 or b["threads"] != 1):
        raise ValueError("QDC read budget exceeded")
    fixture = receipt["registration_fixture_preview"]
    if fixture["preview_hash"] != seal({k: v for k, v in fixture.items() if k != "preview_hash"}):
        raise ValueError("registration receipt changed")
    spec = fixture["spec"]
    p = fixture["program"]
    if (spec["symbols"] != list(SYMBOLS.values()) or spec["calendar"][0] != manifest["start"]
            or spec["calendar"][-1] != manifest["end"] or manifest_hash not in spec["calendar_basis"]
            or receipt["snapshot_sha256"] != p["sha256"] or not p["quality_ready"]
            or not 0 < p["bytes"] == receipt["snapshot_bytes"] <= b["max_snapshot_bytes"]
            or not 0 < p["rows"] <= b["max_snapshot_rows"]):
        raise ValueError("QDC projection binding changed")
    material = dict(label="QDC 三股日频 · 本地事后研究", sha256=p["sha256"], bytes=p["bytes"],
                    **{k: spec[k] for k in ("symbols", "calendar", "calendar_basis")})
    material = Material.model_validate(dict(material, material_id="material_" + seal(material))).model_dump()
    view = dict(purpose=PURPOSE, symbols=material["symbols"], start=manifest["start"], end=manifest["end"],
                sessions=len(spec["calendar"]), reads=[{k: x[k] for k in ("path", "columns", "bytes", "rows", "sha256")} for x in reads],
                source_bytes=nbytes, source_rows=nrows, budget=b, read_manifest_sha256=manifest_hash,
                snapshot_sha256=p["sha256"], snapshot_rows=p["rows"], snapshot_bytes=p["bytes"],
                material_id=material["material_id"])
    return dict(view, review_hash=seal(view)), material, spec


def read(root):
    result = _review(root)
    return {"preview": result[0] if result else None}


def confirm(root, source_root, expected_review_hash):
    with _locked(root):
        result = _review(root)
        if result is None or result[0]["review_hash"] != expected_review_hash:
            raise ValueError("QDC review changed")
        view, material, spec = result
        for entry in view["reads"]:
            path = _file(source_root, entry["path"])
            if path.stat().st_size != entry["bytes"] or digest(path) != entry["sha256"]:
                raise ValueError("QDC source fingerprint changed")
        path = _file(root / "qdc_read_review", "three-stocks-2026.parquet")
        if path.stat().st_size != material["bytes"]:
            raise ValueError("QDC projection size changed")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != material["sha256"]:
            raise ValueError("QDC projection fingerprint changed")
        parent = root / "materials"
        if parent.is_symlink():
            raise ValueError("linked material directory")
        target = parent / material["material_id"]
        if target.exists():
            existing, stored = _material(root, material["material_id"])
            if existing != material or digest(stored) != material["sha256"]:
                raise ValueError("existing QDC material changed")
        else:
            parent.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=root) as tmp:
                staged = Path(tmp) / "material"
                staged.mkdir()
                snapshot = staged / "data.parquet"
                snapshot.write_bytes(data)
                actual = inspect_snapshot(snapshot, spec)
                if not actual["quality_ready"] or actual["rows"] != view["snapshot_rows"]:
                    raise ValueError("QDC projection diagnostics failed")
                (staged / "material.json").write_text(canonical(material), encoding="utf-8")
                staged.rename(target)
        return {"material_id": material["material_id"], "review_hash": expected_review_hash,
                "registered": False, "approved": False, "research_started": False}

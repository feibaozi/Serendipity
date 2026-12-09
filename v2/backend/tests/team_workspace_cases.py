"""Offline P5 inputs. No real user confirmed either synthetic brief."""
import hashlib
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]
_PINS = {
    "t04": {
        "reserved.json": "04697dd30e06b18610a6cb1d8174e8525405e59925d1dd2df58a21d6937b2d68",
        "raw.json": "b1c19eaa4fd078414b8d634a13ff30f1c6064877c1ae79bb6403d694f693a866",
    },
    "t05": {
        "reserved.json": "17dbe4383d2b9fbb9fc1fd103cf8aad5d1d9a4e6b78ff1ba8785a94d0bd376c7",
        "raw.json": "8d537657501c33e59815e49d8b7ac64d0e697990dd9242ff5df90749ab5938af",
    },
}


def load_case(case: str) -> dict:
    """Load one pinned case; project is a fixture ID, never a live project ID.

    sources maps material keys to verbatim text; item refs use those keys.
    item_origins identifies the verbatim field within the decoded wire/content
    JSON. role_goals are fixture assignments, not quotes from the model.
    """
    pins = _PINS[case]
    directory = Path("_tmp") / f"{case}-summary"
    receipts = {}
    for name, digest in pins.items():
        path = directory / name
        data = (_ROOT / path).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Frozen receipt SHA-256 mismatch: {path}")
        receipts[name] = json.loads(data)

    request = json.loads(receipts["reserved.json"]["wire"][1]["content"])
    reply = json.loads(receipts["raw.json"]["content"])
    task = request["task"]
    sources = task["materials"]
    if task["question_version"] != case or task["question"] != sources["brief"]:
        raise ValueError(f"Frozen question binding mismatch: {case}")
    method = reply["dispositions"]["method"]
    limit = request["opinions"]["data"]["limits"][0]
    items = {
        "scope": dict(kind="confirmed", text=task["question"], refs=["brief"]),
        "method": dict(kind="finding", text=method["contribution"], refs=method["refs"]),
        "data": dict(kind="open", text=limit["text"], refs=limit["refs"]),
    }
    for item in items.values():
        if not item["refs"] or not set(item["refs"]).issubset(sources):
            raise ValueError(f"Unbound material reference: {case}")
    return {
        "project": f"synthetic-{case}",
        "question_version": task["question_version"],
        "question": task["question"],
        "sources": sources,
        "items": items,
        "confirmation_origin": "synthetic_frozen_brief",
        "role_goals": {
            "data": limit["recheck"],
            "method": {
                "t04": "区分合并漏字率与逐段等权平均，说明分母、权重及看板总量的限制，不计算。",
                "t05": "区分周累计与最长连续中断，说明周表恒等式的条件与还原连续段所需明细，不计算。",
            }[case],
        },
        "receipt_sha256": {(directory / name).as_posix(): pin for name, pin in pins.items()},
        "item_origins": {
            "scope": "reserved.json:wire[1].content -> task.question",
            "method": "raw.json:content -> dispositions.method.contribution",
            "data": "reserved.json:wire[1].content -> opinions.data.limits[0].text",
        },
    }

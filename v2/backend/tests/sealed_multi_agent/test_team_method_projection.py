import json
from pathlib import Path

from app.api.research_team_round import context, lead_request
from app.research_lab.admission import ASSOCIATION, DESCRIPTION
from test_research_lab_data_registration import commit, e, spec


def test_roles_receive_structural_admission_without_observations(e):
    dataset = commit(e)["dataset_id"]
    project = e.f.create("比较放量和其他日的后五日收益。", dataset)
    question, materials, version, _ = context(e.ws.root, project)
    packet = lead_request(question, materials, version)
    assert set(packet["materials"]) == {"dataset"}
    directory = json.loads(packet["materials"]["dataset"])
    assert set(directory) == {"dataset_id", "sha256", "available_time", "research_allowed",
                             "volume_unit", "adjustment", "method_admission"}
    methods = {m["method_id"]: m for m in directory["method_admission"]}
    assert set(methods) == {ASSOCIATION, DESCRIPTION}
    assert methods[ASSOCIATION]["fixed_parameters"] == {"lookback": 20, "threshold": 2, "horizon": 5}
    association = methods[ASSOCIATION]["metric_semantics"]
    assert association["supported_signal"]["exclude_current"] is True
    assert association["supported_outcome"]["anchor"] == "signal_close"
    assert association["supported_outcome"]["price_basis"] == "adjusted_close"
    assert association["supported_outcome"]["horizon_sessions"] == 5
    assert all(m["ready"] and m["valid_observations"] is None and not m["execution_authorized"]
               for m in methods.values())
    assert context(e.ws.root, project)[2] == version
    registration = Path(e.ws.root) / "registrations" / (dataset + ".json")
    registration.unlink()
    _, materials, changed, _ = context(e.ws.root, project)
    assert changed != version and "method_admission" not in json.loads(materials["dataset"])


def test_registered_data_is_not_always_ready_for_association(e):
    from test_research_lab_data_registration import snapshot
    shortened = spec()
    shortened["calendar"] = shortened["calendar"][:23]
    snapshot(e.path, [dict(stock_code="000001", trade_date=d, volume=100., close=10., adj_factor=1.)
                      for d in shortened["calendar"]])
    dataset = commit(e, shortened)["dataset_id"]
    project = e.f.create("描述量比。", dataset)
    methods = {m["method_id"]: m for m in json.loads(context(e.ws.root, project)[1]["dataset"])["method_admission"]}
    assert methods[DESCRIPTION]["ready"] and not methods[ASSOCIATION]["ready"]
    assert "insufficient_or_invalid_calendar" in methods[ASSOCIATION]["blockers"]

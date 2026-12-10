import json

import pytest

from app.research_lab.admission import ASSOCIATION, DESCRIPTION
from app.research_lab.data_catalogue import read_method_admission
from app.research_lab.dialogue import read_plan
from app.research_lab.manual_description import ORIGINS, prepare
from app.research_lab.planning import canonical, seal
from test_research_lab_data_registration import commit, e


@pytest.mark.parametrize("method", [DESCRIPTION, ASSOCIATION])
def test_local_fixed_method_prepares_current_plan_without_model_or_approval(e, method):
    source = commit(e)
    dataset = source["dataset_id"]
    admission = read_method_admission(e.ws.root, dataset, method)
    refs = dict(expected_source_hash=seal(e.f._source(dataset).model_dump()),
                expected_registration_ref=admission["registration_ref"])
    old = e.f.create("Existing project", dataset)
    old_session = e.f.read(old)
    with pytest.raises(ValueError, match="source changed"):
        prepare(e.f, dataset, "Prepare a separate volume-ratio description.",
                **{**refs, "expected_registration_ref": "0"*64}, method=method)
    with e.ws.connection(readonly=True) as conn:
        assert conn.execute("SELECT count(*) FROM flow_sessions").fetchone()[0] == 1
    args = (e.f, dataset, f"Prepare a separate retrospective {method} plan.")
    plan = prepare(*args, **refs, method=method)
    assert prepare(*args, **refs, method=method) == plan
    project = plan["project_id"]
    assert project != old and e.f.read(old) == old_session
    view = read_plan(e.ws.root, project)
    assert view == dict(plan=plan, current=True, approval=None, reasons=[])
    assert e.f._current_plan(project)[1] == plan
    assert plan["method_binding"] == method and plan["method_admission"] == admission
    assert plan["understanding_provenance"]["origin"] == ORIGINS[method]
    if method == ASSOCIATION:
        assert plan["execution_spec"]["threshold"] == 2 and plan["execution_spec"]["horizon"] == 5
        assert plan["execution_spec"]["sample_policy"] == "ratio_return_intersection"
    assert plan["execution_budget"]["model_calls_allowed"] == 0
    assert not plan["approved"] and not plan["execution_started"]
    with e.ws.connection() as conn:
        for table in ("flow_grants", "model_grants", "model_receipts", "flow_v2_approvals", "flow_v2_starts"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
        row = conn.execute("SELECT document FROM flow_proposals WHERE proposal_id=?", (plan["proposal_id"],)).fetchone()
        doc = json.loads(row["document"])
        doc["local_selection"]["registration_ref"] = "0"*64
        conn.execute("UPDATE flow_proposals SET document=? WHERE proposal_id=?",
                     (canonical(doc), plan["proposal_id"]))
    assert read_plan(e.ws.root, project)["reasons"] == ["local_description_selection_changed"]
    with pytest.raises(ValueError, match="selection changed"):
        e.f._current_plan(project)

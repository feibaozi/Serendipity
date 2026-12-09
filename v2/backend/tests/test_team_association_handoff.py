from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from app.api import research_team_round as review
from app.research_lab import team_dispatch as dispatch, team_dispatch_summary as summary
from app.research_lab.admission import ASSOCIATION
from app.research_lab.planning import seal
from app.research_lab.understanding_v2 import method_contract
from app.research_lab import team_association_handoff as handoff
from test_research_lab_data_registration import commit, e
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.fixture
def topic(e):
    dataset = commit(e)["dataset_id"]
    contract = method_contract(ASSOCIATION)
    form = dict(method_id=ASSOCIATION, purpose="association", mode="retrospective", unit="stock_trading_day",
                symbols=["000001"], signal=contract["supported_signal"], outcome=contract["supported_outcome"],
                decision_time=contract["decision_time"], minimum_delivery="event_minus_control_mean_return_percentage_points")
    return dataset, form


def confirmed(root, project, form):
    h = handoff.draft(root, project, form)["draft_hash"]
    args = dict(expected_draft=h, confirm_selection=True)
    r = handoff.confirm(root, project, form, **args)
    assert handoff.confirm(root, project, form, **args) == r
    return r["selection_hash"]


def fixed_review(root, project, *, step="prepare_plan", hide_from_method=False, change_delivery=False, mutate=None,
                 design=None):
    question, materials, version, path = review.context(root, project)
    with closing(sqlite3.connect(path)) as db, db:
        dispatch.start(db, version, question=question, materials=materials, first_reply=dict(
            initial_answer="Check registered scope.", minimum_delivery="Replace the delivery." if change_delivery else question, assignments=[
                dict(task_id=r, task_ref=r, role=r, goal="Check scope.", completion_criteria="Cite the checked scope.",
                     assignment="Check scope.", refs=["_question"] if hide_from_method and r=="method"
                     else list(materials), depends_on=["data"] if r == "method" and not hide_from_method else [])
                for r in ("data","method")]))
        for role in ("data","method"):
            req = dispatch.dispatch(db, version, role)
            raw = sample_reply(role, "dataset")
            if role == "data":
                raw.update(observed="Registered fields support structural admission; valid count not computed.",
                           refs=["dataset"])
            if role == "method":
                raw.update(disposition="design", method_id=ASSOCIATION,
                           pilot=dict(uncertainty="Missing pairs",unit="Stock day",stop="No pairs"))
                if design is not None:
                    raw.update(disposition="design", method_id=None, pilot=None, research_design=design)
            dispatch.collect(db, version, role, binding=req["binding"], reply=raw)
        packet = summary.preview(db, version)
        reply = answer(packet, step)
        if mutate:
            mutate(reply)
        saved = summary.submit(db, version, binding=packet["binding"], reply=reply)
    return dict(expected_version=version, expected_summary=saved["receipt"])


@pytest.mark.parametrize('mode',['supported','description','unsupported','changed_parameters','foreign_evidence'])
def test_role_design_handoff_without_preselected_method(e,topic,mode,monkeypatch):
    from types import SimpleNamespace
    from app.api import research_team_worker as worker
    from app.research_lab.chain_budget import ResearchChain, TEAM_OBSERVATION_LIMITS
    from app.research_lab.dialogue import read_plan

    dataset,form=topic
    question=('Describe the distribution of volume ratios in the registered sample.' if mode=='description'
              else 'Compare the registered cohorts retrospectively.')
    project=e.f.create(question,dataset)
    chain=ResearchChain(e.ws).create(project,dict(TEAM_OBSERVATION_LIMITS,compute_attempts=1),
        confirmed_by=e.f.owner,ttl_seconds=600,mode='live',team_authorization='f'*64,role_design=True)
    design=dict(evidence_refs=['dataset'],steps=['Compare event and control observations.'],
        output='Difference in percentage points.',stop='Stop on insufficient comparisons.',
        execution={k:form[k] for k in ('method_id','symbols','signal','outcome','decision_time')} if mode!='unsupported' else None)
    if mode=='description':
        from app.research_lab.admission import DESCRIPTION
        design.update(steps=['Describe the recorded volume ratios.'],output='Volume ratio distributions.',
            execution=dict(method_id=DESCRIPTION,symbols=form['symbols'],metric=method_contract(DESCRIPTION)['supported_metric']))
    if mode=='changed_parameters':
        design['execution']['signal']=dict(design['execution']['signal'],threshold=7)
    def ready(reply):
        for item in reply['items']:
            item['plan_readiness']='blocked' if mode=='unsupported' else 'ready'

    if mode=='foreign_evidence':
        design['evidence_refs']=['unseen_material']
        with pytest.raises(ValueError,match='outside current delivery or evidence scope'):
            fixed_review(e.ws.root,project,design=design,mutate=ready)
        assert e.f.read(project)['plan'] is None
        return
    refs=fixed_review(e.ws.root,project,design=design,mutate=ready)
    monkeypatch.setattr(worker,'configured_route',lambda:e.f.access.route)
    worker.enqueue(e.ws.root,project,refs['expected_version'],lambda **_:SimpleNamespace(chain=chain))
    assert worker.consume_one(e.ws.root)
    job,=worker.jobs(e.ws.root,project)
    assert job.state=='completed' and job.plan['summary_receipt']==refs['expected_summary']
    plan=job.plan
    if mode in ('supported','description'):
        assert plan.get('status')=='ready_for_confirmation',plan
        assert plan['understanding_provenance']['design']==design
        assert plan['method_binding']==design['execution']['method_id']
        assert not plan['approved'] and not plan['execution_started']
        assert read_plan(e.ws.root,project)['current']
        _,_,_,journal=review.context(e.ws.root,project)
        journal.rename(journal.with_suffix('.detached'))
        assert not read_plan(e.ws.root,project)['current']
        with pytest.raises(ValueError):
            e.f.confirm_plan(project,plan['plan_hash'],expected_epoch=0)
    else:
        assert plan['kind']=='role_design_preview'
        assert plan['preview']['design']==design
        assert not plan['preview']['execution_authorized']
        assert e.f.read(project)['plan'] is None
        if mode=='changed_parameters':
            assert 'parameters_outside_method_contract' in plan['preview']['blockers']


@pytest.mark.parametrize("state", ["missing", "blocked", "unknown", "delivery_conflict"])
def test_plan_preparation_does_not_infer_or_override_readiness(e, topic, state):
    dataset, form = topic
    root = e.ws.root
    project = e.f.create("Compare the two recorded groups.", dataset)
    confirmed(root, project, form)
    def mutate(reply):
        item = reply["items"][0]
        if state == "missing":
            del item["plan_readiness"]
        elif state == "delivery_conflict":
            item["delivery"]["status"] = "blocked"
        else:
            item["plan_readiness"] = state
    with pytest.raises(ValueError, match="selected data and method need ready assessments"):
        fixed_review(root, project, mutate=mutate)
    with e.ws.connection(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM flow_v2_plans").fetchone()[0] == 0


def test_same_project_replay_and_paraphrase(e, topic, monkeypatch):
    dataset, form = topic
    root = e.ws.root
    results = []
    for text in ("Compare the two recorded groups.", "Report their retrospective mean difference."):
        project = e.f.create(text, dataset)
        selection = confirmed(root, project, form)
        args = fixed_review(root, project)
        plan = handoff.prepare_from_round(e.f, project, **args)
        assert plan == handoff.prepare_from_round(e.f, project, **args)
        assert plan["project_id"] == project and plan["understanding_provenance"]["selection_hash"] == selection
        compiled = plan
        assert compiled["status"] == "ready_for_confirmation" and not compiled["approved"] and not compiled["execution_started"]
        results.append((project, args, plan))
    p1, a1, v1 = results[0]
    p2, a2, v2 = results[1]
    assert v1["plan_hash"] != v2["plan_hash"] and v1["execution_spec"] == v2["execution_spec"]
    for key in a2:
        with pytest.raises(ValueError):
            handoff.prepare_from_round(e.f, p2, **dict(a2, **{key:a1[key]}))
    e.f.answer(p1, "Changed population.", expected_epoch=0, targets=["population"])
    with pytest.raises(ValueError):
        handoff.prepare_from_round(e.f, p1, **a1)
    with e.ws.connection(readonly=True) as db:
        assert db.execute("SELECT count(*) FROM flow_v2_plans").fetchone()[0] == 2
        for table in ("flow_v2_approvals","flow_v2_starts","model_receipts"):
            assert db.execute("SELECT count(*) FROM "+table).fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM projects").fetchone()[0] == 2


def test_no_model_or_implicit_confirmation(e, topic):
    dataset, form = topic
    project = e.f.create("No parameters supplied in this text.", dataset)
    root = e.ws.root
    for value in (False,1,"true"):
        with pytest.raises(ValueError):
            handoff.confirm(root, project, form, expected_draft=handoff.draft(root,project,form)["draft_hash"],
                            confirm_selection=value)
    assert handoff.projection(root,project,0) is None
    with pytest.raises(ValueError,match="draft changed"):
        handoff.confirm(root,project,form,expected_draft="0"*64,confirm_selection=True)
    for change in ({"signal":{}},{"outcome":dict(form["outcome"],horizon_sessions=4)},
                   {"symbols":["foreign"]},{"approved":True},{"confirmed_by":"model"}):
        with pytest.raises(ValueError):
            handoff.draft(root,project,dict(deepcopy(form),**change))
    args = fixed_review(root,project)
    confirmed(root,project,form)
    with pytest.raises(ValueError,match="changed team review"):
        handoff.prepare_from_round(e.f, project, **args)


@pytest.mark.parametrize("defect", ["wrong_step","hidden","registration","changed_delivery"])
def test_no_handoff_on_mismatched_review_or_registration(e, topic, monkeypatch, defect):
    dataset, form = topic
    root = e.ws.root
    project = e.f.create("Review an association.",dataset)
    confirmed(root,project,form)
    if defect == "hidden":
        with pytest.raises(ValueError, match="visible"):
            fixed_review(root, project, hide_from_method=True)
        assert e.f.read(project)["plan"] is None
        return
    args = fixed_review(root, project, step="stop_round" if defect=="wrong_step" else "prepare_plan",
                        hide_from_method=defect=="hidden", change_delivery=defect=="changed_delivery")
    if defect=="registration":
        (root/"registrations"/(dataset+".json")).unlink()
    with pytest.raises(ValueError):
        handoff.prepare_from_round(e.f,project,**args)

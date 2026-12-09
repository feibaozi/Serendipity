"""One shared per-role choice for recovery, repair and ordinary work."""
from app.api.research_team_round import _busy_roles, _select_role_work


def state():
    return dict(tasks={
        "old": dict(role="data"),
        "helper": dict(role="data"),
        "independent": dict(role="custodian"),
        "method": dict(role="method"),
    }, task_order=["helper", "method", "old", "independent"])


def test_queue_order_uses_persistent_arrival_not_modified_priority_or_category():
    candidates = dict(helper=("repair", {}), old=("ready", None), independent=("ready", None))
    selected = _select_role_work(state(), candidates, busy_roles=set(), limit=4)
    assert [(task, kind) for task, kind, _ in selected] == [
        ("old", "ready"), ("independent", "ready")]


def test_waiting_head_can_be_skipped_and_reawakened_head_does_not_preempt():
    pending = dict(helper=("ready", None), independent=("ready", None))
    assert [x[0] for x in _select_role_work(state(), pending, busy_roles=set(), limit=4)] == [
        "helper", "independent"]
    pending["old"] = ("ready", None)
    assert [x[0] for x in _select_role_work(state(), pending, busy_roles={"data"}, limit=4)] == ["independent"]
    assert _select_role_work(state(), pending, busy_roles=set(), limit=1)[0][0] == "old"


def test_all_active_role_execution_kinds_share_the_same_occupancy():
    jobs = {
        "normal": ("role", dict(role="data")),
        "sdk": ("role", dict(role="method")),
        "repair": ("repair_role", dict(evidence=dict(role="custodian"))),
        "sdk_repair": ("repair_role_sdk", dict(evidence=dict(role="observer"))),
        "owner": ("owner_work", dict(owner_work_id="owner")),
    }
    assert _busy_roles(jobs) == {"data", "method", "custodian", "observer"}
    candidates = {task: ("ready", None) for task in state()["tasks"]}
    assert _select_role_work(state(), candidates, busy_roles=_busy_roles(jobs), limit=4) == []


def test_repair_keeps_its_original_arrival_and_late_ordinary_work_cannot_jump_it():
    candidates = dict(old=("repair", dict(status="claimed")), helper=("ready", None),
                      independent=("ready", None), method=("ready", None))
    selected = _select_role_work(state(), candidates, busy_roles=set(), limit=4)
    assert [(task, kind) for task, kind, _ in selected] == [
        ("old", "repair"), ("independent", "ready"), ("method", "ready")]


import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.api import research_team_round as rounds
from app.api.research_metadata_jobs import compile_jobs
from test_research_lab_dialogue_u2 import env


def decision():
    return dict(delivery_ref="_question", assignments=[
        dict(role="data", checks=["field_semantics"], refs=["dataset"], depends_on=[]),
        dict(role="method", checks=["comparison_basis"], refs=["dataset"], depends_on=["data"])])


@pytest.mark.parametrize("question", ["逐地区分别比较两个口径，不合并地区。", "仅比较全市场，不做分组。",
                                      "逐月分别看总体，并补充按类别的结果。", "比较覆盖；观察单位还未确定。"])
def test_canonical_delivery_and_bounded_jobs(question):
    first = compile_jobs(question, decision())
    assert first["minimum_delivery"] == question
    assert all("不读取数据行、不执行计算" in a["assignment"] for a in first["assignments"])
    assert first["assignments"][1]["depends_on"] == ["data"]


@pytest.mark.parametrize("bad", ["original", "delivery", "free_text", "read_rows", "calculate", "wrong_role"])
def test_refused_before_specialist_dispatch(env, bad):
    project = env.f.create("逐地区分别比较两个口径，不合并地区。", env.d["dataset_id"])
    root = env.ws.root
    _, _, version, path = rounds.context(root, project)
    raw = decision()
    if bad == "original":
        saved = json.loads((Path(__file__).parent/"fixtures/team_lead_49_23.json").read_bytes())
        raw = json.loads(saved["content"])
    elif bad == "delivery":
        raw["delivery_ref"] = "pooled_population"
    elif bad == "free_text":
        raw["assignments"][0]["assignment"] = "Read and aggregate rows"
    else:
        raw["assignments"][0]["checks"] = [{"read_rows":"read_rows","calculate":"compute_statistic",
                                             "wrong_role":"method_fit"}[bad]]
    provider = SimpleNamespace(lead=lambda packet:raw, role=lambda *args:pytest.fail("specialist dispatched"))
    with pytest.raises(ValueError):
        rounds.begin(root, project, version, provider)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        assert not db.execute("SELECT 1 FROM sqlite_master WHERE name='specialist_rounds'").fetchone()

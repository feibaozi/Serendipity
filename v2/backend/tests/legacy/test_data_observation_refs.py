import json

import pytest
from jsonschema import Draft202012Validator

from app.research_lab import specialist_pilot as pilot, specialist_skills as skills


@pytest.mark.parametrize("observed,refs,limits,valid", [
    ("字典记录单位为股。", ["dictionary"], False, True),
    ("题面要求该单位。", ["_question"], False, False),
    ("字典记录单位为股。", ["dictionary", "_question"], False, False),
    ("记录齐全。", ["unknown"], False, False),
    ("记录齐全。", [], False, False),
    (None, [], True, True),
    (None, ["dictionary"], True, False),
    (None, [], False, False),
])
def test_visible_schema_agrees_with_receipt(observed, refs, limits, valid):
    p = pilot.packet("data", dict(question_version="v1", question="研究什么？",
        minimum_delivery="说明可用资料", materials={"dictionary":"单位：股", "_question":"研究什么？"}))
    wire = skills.prepare_skill_messages(p)
    schema = json.loads(wire["messages"][0]["content"].split("JSON 对象：")[1])
    raw = dict(observed=observed, refs=refs, limits=[dict(kind="missing",
        refs=["dictionary"], text="只提供字典，未提供明细。", recheck=None)] if limits else [])
    assert Draft202012Validator(schema).is_valid(raw) == valid
    def receive():
        return skills.read_skill_reply(p, (), reserved_binding=wire["binding"],
                    sent_messages=wire["messages"], raw=raw)
    if valid:
        receive()
    else:
        with pytest.raises(ValueError):
            receive()

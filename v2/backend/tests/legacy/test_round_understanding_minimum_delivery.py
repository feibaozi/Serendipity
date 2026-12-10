"""Fixed intent replies expose a suggested deliverable without confirming it."""
from copy import deepcopy
import json

import pytest

from app.research_lab.understanding_v2 import PROPOSAL_SCHEMA, compile_proposal, parse_proposal
from app.research_lab.understanding_v2_channel import PROTOCOL, messages
from test_research_lab_understanding_v2 import fixture
from test_research_lab_description_plan import proposal as description_proposal


@pytest.mark.parametrize("kind", ["association", "description"])
@pytest.mark.parametrize("suggestion", [None, "给出所问对象的统计结果、有效样本及一个可核对的例子。"])
def test_fixed_reply_retains_optional_suggestion_for_display(kind, suggestion):
    p, context, _ = fixture()
    if kind == "description":
        p = description_proposal(p["original_text"])
    p["minimum_delivery"] = suggestion
    original = deepcopy(p)
    packet = dict(protocol_version="understanding_v2", original_text=p["original_text"],
                  data_catalog=None, capability_ref=None, context=context,
                  previous_understanding=None)
    parsed = PROTOCOL.parse_response(json.dumps(p), packet)
    assert parsed["minimum_delivery"] == suggestion
    assert p == original
    assert not {"approved", "execution_started", "confirmed", "task_id"} & parsed.keys()
    schema = PROPOSAL_SCHEMA.json_schema()
    assert "minimum_delivery" in schema["$defs"]["ProposalV2"]["properties"]
    assert "minimum_delivery" in schema["$defs"]["DescriptionProposal"]["properties"]
    assert "用户编辑并显式确认" in messages(packet)[0]["content"]


def test_unknown_suggestion_stays_unknown_and_cannot_claim_confirmation():
    p, _, _ = fixture()
    assert parse_proposal(p).minimum_delivery is None
    p["minimum_delivery"] = None
    p["minimum_delivery_confirmed"] = True
    with pytest.raises(ValueError):
        parse_proposal(p)


def test_suggested_delivery_does_not_change_execution_or_approval():
    p, context, facts = fixture()
    before = compile_proposal(p, context, facts)
    p["minimum_delivery"] = "生成可核对的统计表，并列明适用范围。"
    after = compile_proposal(p, context, facts)
    assert after["execution_spec"] == before["execution_spec"]
    assert not after["approved"] and not after["execution_started"]
    assert not {"assignments", "tasks", "approval_id", "run_id"} & after.keys()


@pytest.mark.parametrize("suggestion", ["", "x" * 2001])
def test_invalid_deliverable_text_is_rejected(suggestion):
    p, _, _ = fixture()
    p["minimum_delivery"] = suggestion
    with pytest.raises(ValueError):
        parse_proposal(p)


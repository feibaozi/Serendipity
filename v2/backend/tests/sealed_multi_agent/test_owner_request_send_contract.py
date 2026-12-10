"""New summary sends require the current explicit user-request contract."""
import pytest

from app.api.research_role_transport import _Provider
from app.research_lab import team_consultation, team_dispatch, team_dispatch_summary
from app.research_lab.team_execution_errors import PlatformExecutionBlocked


def test_new_summary_send_rejects_old_contract_without_changing_historical_packets():
    packet = dict(progress_protocol=team_dispatch.TASK_PROGRESS_PROTOCOL,
        peer_request_protocol=team_consultation.PEER_PROTOCOL,
        summary_binding_protocol=team_dispatch_summary.SUMMARY_BINDING_PROTOCOL,
        stage_origin=dict(stage='summary'), materials={}, current_business_request={})
    provider = object.__new__(_Provider)
    with pytest.raises(PlatformExecutionBlocked, match='owner_step_binding_invalid'):
        provider._require_current_writer('owner_work', packet)
    assert packet['current_business_request'] == {}
    packet['current_business_request']['user_request_protocol'] = team_dispatch_summary.USER_REQUEST_PROTOCOL
    provider._require_current_writer('owner_work', packet)

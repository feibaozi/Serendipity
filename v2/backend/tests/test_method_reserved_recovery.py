"""A terminal local worker may recover only a still-reserved SDK attempt."""
import pytest

from app.research_lab import method_transport_recovery as recovery


def evidence():
    return dict(kind='engineering_sdk_reserved_worker_exit_v1', before_send_called=False,
        upstream_send_called=False, consumer_terminal=True, consumer_session_id=9840,
        consumer_exit_code=1, artifact_sha256='a'*64, diagnosis='Terminal worker before transport.')


def result():
    return dict(status='unknown', mode='live', transport_phase='reserved')


def test_reserved_result_requires_terminal_worker_evidence():
    recovery._require_local_source(result(), evidence())
    for change in [dict(consumer_terminal=False), dict(before_send_called=True),
                   dict(upstream_send_called=True), dict(consumer_exit_code=None),
                   dict(consumer_session_id=None), dict(artifact_sha256='invalid')]:
        with pytest.raises(ValueError):
            recovery._require_local_source(result(), dict(evidence(), **change))


@pytest.mark.parametrize('change', [
    dict(transport_phase='pre_send_check'), dict(transport_phase='transport_authorized'),
    dict(transport_phase=None), dict(status='returned'), dict(http_status=200),
    dict(request_id='supplier-request'), dict(content='returned'), dict(usage={}),
])
def test_later_or_ambiguous_transport_never_uses_reserved_exit_proof(change):
    with pytest.raises(ValueError):
        recovery._require_local_source(dict(result(), **change), evidence())


def test_unattested_reservation_stays_unknown_and_old_local_proof_still_works():
    with pytest.raises(ValueError):
        recovery._require_local_source(result(), {})
    recovery._require_local_source(dict(status='unknown', mode='live',
        transport_phase='local_pre_send_rejected'), {})

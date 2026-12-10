"""The final reviewer receives the verified study question, never a caller substitute."""
from types import SimpleNamespace

import pytest

from app.api.research_result_transport import ResultTransport
from app.research_lab import result_review_handoff


@pytest.mark.parametrize('changed', [False, True])
def test_summary_projects_only_the_verified_question(tmp_path, monkeypatch, changed):
    provider = ResultTransport.__new__(ResultTransport)
    provider.flow = SimpleNamespace(ws=SimpleNamespace(root=tmp_path))
    provider.project, provider.approval = 'project', 'approval'
    provider.identity = dict(attempt_id='attempt')
    monkeypatch.setattr(result_review_handoff, 'trusted_result', lambda *a: dict(question='Original study question'))
    sent = []
    provider._send = lambda slot, payload, instruction, schema: sent.append(payload) or payload
    packet = dict(question='Changed question' if changed else 'Original study question',
        choices=dict(answered={}, unresolved={}, limitations={}), required={})
    if changed:
        with pytest.raises(ValueError, match='question differs'):
            provider.summary(packet)
        assert not sent
    else:
        assert provider.summary(packet)['question'] == 'Original study question'

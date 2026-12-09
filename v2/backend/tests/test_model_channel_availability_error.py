"""Configured account prechecks remain distinct from authorization or wire errors."""
from contextlib import contextmanager
import sys
from types import SimpleNamespace

import pytest

from app.news_policy import model_transport
from app.research_lab import model_channel
from test_research_lab_model_access import PACKET, ROUTE


@pytest.mark.parametrize('account_count', [1, 3])
def test_all_failed_availability_checks_have_exact_safe_error_type(monkeypatch, account_count):
    route = dict(ROUTE, key_env='DEEPSEEK_API_KEY', max_output=1000)
    keys = ['PRIVATE_FIXED_ACCOUNT_' + str(index) for index in range(account_count)]
    config = {('DEEPSEEK_API_KEY' if index == 0 else 'DEEPSEEK_API_KEY_' + str(index + 1)): key
              for index, key in enumerate(keys)}
    checked, authorizations, sdk_calls = [], [], []

    @contextmanager
    def lease(*, timeout, excluded):
        yield str(next(index for index in range(account_count) if str(index) not in excluded))

    def sdk(**kwargs):
        sdk_calls.append('constructed')
        pytest.fail('No account was verified, so the SDK must not be constructed')

    monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(OpenAI=sdk))
    monkeypatch.setattr(model_channel, 'configured_route', lambda: route)
    monkeypatch.setattr(model_transport, 'settings', lambda: config)
    monkeypatch.setattr(model_transport, 'account_pool', lambda *_: SimpleNamespace(lease=lease))
    monkeypatch.setattr(model_channel, 'available_account', lambda key: checked.append(key) or False)

    with pytest.raises(ValueError) as caught:
        model_channel.send_once(route, PACKET, 1000, before_send=lambda: authorizations.append('authorized'))

    assert checked == keys
    assert authorizations == [] and sdk_calls == []
    assert type(caught.value).__name__ == 'NoVerifiedAvailableAccount'
    assert str(caught.value) == 'no verified available DeepSeek account'
    assert 'PRIVATE_' not in str(caught.value)


def test_account_precheck_type_reaches_receipt_without_network_or_retry(tmp_path, monkeypatch):
    from app.research_lab.model_access import ModelAccess
    from app.research_lab.planning import ResearchWorkspace

    route = dict(ROUTE, key_env='DEEPSEEK_API_KEY', max_output=1000)

    @contextmanager
    def lease(**kwargs):
        yield '0'

    checked = []
    monkeypatch.setitem(sys.modules, 'openai', SimpleNamespace(
        OpenAI=lambda **kwargs: pytest.fail('No verified account may construct the SDK')))
    monkeypatch.setattr(model_channel, 'configured_route', lambda: route)
    monkeypatch.setattr(model_transport, 'settings', lambda: {'DEEPSEEK_API_KEY': 'PRIVATE_FIXED_ACCOUNT'})
    monkeypatch.setattr(model_transport, 'account_pool', lambda *_: SimpleNamespace(lease=lease))
    monkeypatch.setattr(model_channel, 'available_account', lambda key: checked.append('checked') or False)
    workspace = ResearchWorkspace(tmp_path / 'workspace')
    project = workspace.create_project()
    access = ModelAccess(workspace, route, live_enabled=True)
    grant = access.authorize(project, PACKET, approved_by='fixed-engineering-fixture', max_calls=1,
        max_tokens=100000, max_cost_micros=1000000, output_tokens=1000,
        live_authorized=True, external_allowed=True)
    receipt = access.invoke(grant, PACKET, 'original-account-precheck')
    assert receipt['status'] == 'unknown'
    assert receipt['transport_phase'] == 'local_pre_send_rejected'
    assert receipt['error_type'] == 'NoVerifiedAvailableAccount'
    assert receipt['http_status'] is None and receipt['elapsed_ms'] is None
    assert 'PRIVATE_' not in str(receipt)
    assert access.invoke(grant, PACKET, 'original-account-precheck') == receipt
    assert checked == ['checked']

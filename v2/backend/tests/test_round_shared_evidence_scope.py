"""Selected work shares exact submitted evidence, including derived tool sources."""
from copy import deepcopy

import pytest

from app.research_lab.team_dispatch_summary import _shared_source


@pytest.mark.parametrize('difference', [None, 'value', 'version', 'missing'])
def test_shared_source_uses_exact_submission_scope(difference):
    ref = 'tool:' + 'a' * 64
    scope = dict(materials={ref: 'verified adoption'}, source_versions={ref: 'b' * 64})
    data = dict(refs=['_question'], reply=dict(refs=[ref]), material_scope=deepcopy(scope))
    method = dict(refs=['_question'], material_scope=deepcopy(scope))
    if difference == 'value':
        method['material_scope']['materials'][ref] = 'different adoption'
    if difference == 'version':
        method['material_scope']['source_versions'][ref] = 'c' * 64
    if difference == 'missing':
        del method['material_scope']['materials'][ref]
    assert _shared_source({}, data, method) is (difference is None)

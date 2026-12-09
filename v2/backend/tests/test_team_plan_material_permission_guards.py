"""Small negative checks for intake concurrency and exact stored consent types."""
import pytest

from app.research_lab import team_supplement as supplements
from app.research_lab import team_plan_material_supplement as plan


@pytest.mark.parametrize('protocol', ['team_synthetic_supplement_v1', 'team_plan_material_supplement_v1'])
def test_existing_permission_claims_only_its_summary_branch(monkeypatch, protocol):
    monkeypatch.setattr(supplements, 'permissions', lambda *args: ['permit'])
    monkeypatch.setattr(supplements, 'require_permission', lambda *args: dict(event=dict(document=dict(
        protocol=protocol, scope=dict(previous_summary='summary', branch='branch')))))
    with pytest.raises(ValueError, match='already accepted'):
        supplements.require_unclaimed_branch(None, 'project', 'review', 'summary', 'branch')
    supplements.require_unclaimed_branch(None, 'project', 'review', 'summary', 'independent')
    supplements.require_unclaimed_branch(None, 'project', 'review', 'new-summary', 'branch')


@pytest.mark.parametrize('field,value', [('confirm_synthetic_projection', 1),
    ('confirm_official_model', 1), ('authorized_to_execute', 0)])
def test_plan_permission_rejects_numeric_consent_before_historical_proof(field, value):
    raw = dict(confirm_synthetic_projection=True, confirm_official_model=True, authorized_to_execute=False)
    raw[field] = value
    with pytest.raises(ValueError, match='exact plan supplement permission booleans'):
        plan.require_document(None, 'project', 'review', raw)

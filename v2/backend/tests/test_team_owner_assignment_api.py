"""Independent owner assignment under a new explicit policy, without changing old packets."""
from app.research_lab import chain_budget
from app.api.research_metadata_jobs import RESEARCH_CONTINUATION_POLICY
from test_research_lab_data_registration import e
from test_team_design_readiness_api import test_current_entry_exposes_checks_and_never_approves_or_starts as run_readiness


def test_owner_assigns_method_validation_without_new_user_input(e, monkeypatch):
    assert chain_budget.TRIAL_DISPATCH_POLICY == RESEARCH_CONTINUATION_POLICY
    run_readiness(e,monkeypatch,True,True,assign_validation=True)

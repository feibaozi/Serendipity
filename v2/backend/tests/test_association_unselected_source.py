"""Optional fixed-template UI must support a topic with no user-selected source."""
import pytest

from app.research_lab import team_association_handoff as handoff
from app.research_lab.admission import ASSOCIATION
from app.research_lab.understanding_v2 import method_contract
from test_research_lab_dialogue_u2 import env


def test_status_without_selected_source_is_readable_and_unavailable(env):
    project = env.f.create('Choose sources as a research team.')
    response = env.client.get('/projects/' + project + '/team-review/association-selection')
    assert response.status_code == 200, response.text
    assert response.json() == dict(project_id=project, epoch=0, fields=None,
                                  selection_hash=None, available=False, reason='no_source_selected')


def test_fixed_template_draft_without_selected_source_is_explicitly_rejected(env):
    project = env.f.create('Choose sources as a research team.')
    contract = method_contract(ASSOCIATION)
    fields = dict(method_id=ASSOCIATION, purpose='association', mode='retrospective',
                  unit='stock_trading_day', symbols=['X'], signal=contract['supported_signal'],
                  outcome=contract['supported_outcome'], decision_time=contract['decision_time'],
                  minimum_delivery='event_minus_control_mean_return_percentage_points')
    with pytest.raises(ValueError, match='no user-selected source for fixed association'):
        handoff.draft(env.ws.root, project, fields)

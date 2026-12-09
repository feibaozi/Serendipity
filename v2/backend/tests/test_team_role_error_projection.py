"""Typed author errors retain safe field diagnostics without forwarding exception text."""
import pytest
from pydantic import ValidationError
from app.research_lab import team_rejection as rejection
from app.research_lab.specialist_pilot import DataReply
from app.research_lab.specialist_advice import ChallengeCitationRejected
from app.research_lab.team_execution_errors import RoleContractRejected
from app.research_lab.planning import canonical


@pytest.mark.parametrize('kind',['schema','citation','unknown'])
def test_known_wrapped_role_error_retains_only_safe_original_rule_and_paths(kind):
    raw=dict(observed=None,refs=[],limits=[])
    base=dict(schema=DataReply.model_json_schema(),materials={'dataset':'Approved synthetic metadata.'},kind='primary',role='data')
    if kind=='schema':
        with pytest.raises(ValidationError) as caught:
            DataReply.model_validate(dict(SECRET_UNAPPROVED_FIELD='SECRET_UNAPPROVED_RAW_VALUE'))
        original=caught.value
    elif kind=='citation':
        original=ChallengeCitationRejected('SECRET_UNAPPROVED_EXCEPTION_TEXT','basis','quote')
    else:
        original=ValueError('SECRET_UNAPPROVED_EXCEPTION_TEXT')
    wrapped=RoleContractRejected('Role response rejected.');wrapped.__cause__=original
    projected=rejection.safe_primary_errors(base,raw,wrapped)
    if kind=='schema':
        assert dict(path=['observed'],rule='schema_validation') in projected['issues']
    elif kind=='citation':
        assert dict(path=['basis','quote'],rule='challenge_citation') in projected['issues']
    else:
        assert projected['issues']==[dict(path=[],rule='contract_rule')]
    assert 'SECRET_UNAPPROVED' not in canonical(projected)
    assert isinstance(wrapped,RoleContractRejected)

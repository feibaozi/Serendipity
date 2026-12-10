"""Direct owner requests keep frozen contracts and never grant execution."""
from contextlib import closing
from copy import deepcopy
import sqlite3
import pytest
from app.api import research_team_round as api
from app.research_lab import team_owner_work as owner,team_summary_work as adapter
from test_team_summary_owner_work import opened,paid,progress


def test_frozen_owner_business_survives_new_summary_schema(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work,selected,packet=opened(db)
        owner.receive(db,'p',work,step_binding=packet['binding'],raw=progress(),producer=paid(packet))
        frozen=deepcopy(packet)
        original=api.summary_request
        def upgraded(evidence):
            value=deepcopy(original(evidence))
            value['schema']['properties']['new_user_request']={'type':'string'}
            value['instruction']+=' Future explicit user request contract.'
            return value
        monkeypatch.setattr(api,'summary_request',upgraded)
        assert owner.require_step(db,'p',packet,current=False)==frozen
        assert adapter.require_business_request(db,'p',packet['stage_origin'],packet['current_business_request'],current=False)==packet['current_business_request']
        assert packet==frozen
        following=owner.prepare(db,'p',work)
        assert following['current_business_request']['schema']!=frozen['current_business_request']['schema']
        assert following['contract_update']['previous_step_binding']==frozen['binding']
        forged=deepcopy(frozen['current_business_request'])
        forged['instruction']+=' Unissued caller instruction.'
        from app.research_lab.planning import seal
        forged['binding']=seal({k:v for k,v in forged.items() if k!='binding'})
        with pytest.raises(ValueError):
            adapter.require_business_request(db,'p',packet['stage_origin'],forged,current=False)


def test_direct_owner_request_is_an_explicit_new_question_not_reason_text():
    from app.research_lab import team_confirmed_intent as confirmed
    packet=dict(items=[],materials={'_question':'Original scope.'})
    request=dict(kind='permission',question='May the team inspect the local candidate namespace?',
        reason='Current registered evidence is insufficient.',refs=['_question'],impact='Decide whether qualification can proceed.',scope='qdc.local metadata and local qualification only')
    summary=dict(items=[],next_step='ask_user',reason='A genuine permission decision is necessary.',user_request=request)
    confirmed.require_new_question(packet,summary,answered=[])
    with pytest.raises(confirmed.ConfirmedIntentRejected):
        confirmed.require_new_question(packet,dict(summary,user_request=None),answered=[])


def test_request_contract_requires_safe_specific_scope_and_current_refs():
    from app.research_lab.team_dispatch_summary import UserRequest
    value=dict(kind='material',question='Can another local source be provided?',reason='No current coverage.',
        refs=['_question'],impact='Determine the next research action.',scope='Existing local qualified namespace')
    assert UserRequest.model_validate(value).kind=='material'
    for changed in (dict(scope=None),dict(question=' '),dict(scope=r'C:\\private\\data'),dict(refs=[])):
        with pytest.raises(ValueError):UserRequest.model_validate(value|changed)


def test_confirmed_owner_request_cannot_be_asked_again_or_forged():
    from app.research_lab import team_confirmed_intent as confirmed
    request=dict(kind='material',question='Can another qualified local source be provided?',reason='Current coverage is absent.',
        refs=['_question'],impact='Decide whether to continue.',scope='Existing local candidates')
    packet=dict(items=[],materials={'_question':'Original question.'},user_clarifications=[dict(
        binding='confirmed',question=request['question'],answer='No new material.',request_kind='material',request_scope=request['scope'])])
    scope=dict(binding='confirmed',owner_work_id='owner',owner_step_binding='step',request_id='request',
        question=request['question'],request_kind='material',request_scope=request['scope'])
    raw=dict(items=[],next_step='ask_user',reason='User decision.',user_request=request)
    with pytest.raises(confirmed.ConfirmedIntentRejected):confirmed.require_new_question(packet,raw,answered=[scope])
    with pytest.raises(ValueError):confirmed.require_new_question(packet,raw,answered=[dict(scope,question='Forged question?')])
    with pytest.raises(ValueError):confirmed.require_new_question(packet,raw,answered=[])
    with pytest.raises(ValueError):confirmed.require_new_question(dict(packet,user_clarifications=[]),
        dict(raw,user_request=dict(request,refs=['foreign'])),answered=[])


@pytest.mark.parametrize('kind',['intent','material','permission'])
def test_case_delegate_is_only_research_intent(kind):
    from app.research_lab import team_user_clarification as intake
    from app.research_lab.planning import canonical
    from hashlib import sha256
    scope=dict(project='p',job_id='1'*64,chain_id='chain',review_version='2'*64,
        previous_summary_receipt='3'*64,owner_work_id='4'*64,owner_step_binding='5'*64,request_id='6'*64,
        question='Does this boundary match your intention?',request_kind=kind,
        request_scope=None if kind=='intent' else 'Private external namespace')
    doc=intake.OwnerAnswer(kind='user_research_clarification',source_kind='case_delegate_answer',source_message_id='message',
        owner='local-owner',scope=scope,answer='Only the intended scope.',confirmed_projection='same_review_research_intent',authorized_to_execute=False)
    text=canonical(doc.model_dump());hash=sha256(text.encode()).hexdigest()
    if kind=='intent':assert intake._parse_source(text,hash).authorized_to_execute is False
    else:
        with pytest.raises(ValueError):intake._parse_source(text,hash)


def test_capability_manifest_ignores_documentation_but_records_structural_change(monkeypatch):
    from app.api import research_internal_check as checks
    original=checks.CatalogueDiscover.model_json_schema
    before=adapter.platform_capabilities()
    def documented():
        value=deepcopy(original());value['title']='Reworded display label';value['description']='Only documentation.'
        value['properties']['op']['description']='Another description.'
        return value
    monkeypatch.setattr(checks.CatalogueDiscover,'model_json_schema',staticmethod(documented))
    assert adapter.platform_capabilities()==before
    def changed():
        value=documented();value['properties']['new_scope']={'type':'string'};return value
    monkeypatch.setattr(checks.CatalogueDiscover,'model_json_schema',staticmethod(changed))
    current=adapter.platform_capabilities()
    assert current!=before
    assert adapter.platform_capability_change({'platform_capabilities':before},current)['authorized_to_execute'] is False
    assert adapter.platform_capability_change({},current) is None

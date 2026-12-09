import json
from pathlib import Path
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from app.research_lab.single_agent_context import CurrentWork


def test_catalogue_is_readable_on_disk_not_repeated_in_context(tmp_path):
    work=CurrentWork(tmp_path);work.receive('Analyze current results')
    work.value['facts']['catalogue']={'tables': {'source': {'fields': {'large': {'description': 'field text '*3000}}}}, 'queries': {}}
    work.save()
    selected=work.select([SystemMessage(content='rules'),HumanMessage(content='Analyze current results')])
    facts=json.loads(selected[1].content)['current_results']['catalogue']
    assert 'path' in facts
    assert 'field text' not in selected[1].content
    saved=tmp_path/'context'/facts['path'].removeprefix('/context/')
    assert 'field text' in saved.read_text(encoding='utf-8')


def test_old_tool_body_is_readable_while_current_body_and_reasoning_remain(tmp_path):
    work=CurrentWork(tmp_path);work.receive('Read saved result')
    body='known result: '+ '1234567890'*1500
    ai=AIMessage(content='',tool_calls=[{'id':'first','name':'execute','args':{'command':'read existing output'}}],additional_kwargs={'reasoning_content':'original reasoning'})
    history=[SystemMessage(content='rules'),HumanMessage(content='Read saved result'),ai,ToolMessage(content=body,tool_call_id='first',name='execute')]
    first=work.select(history)
    assert first[-1].content==body
    history += [AIMessage(content='',tool_calls=[{'id':'second','name':'read_file','args':{'file_path':'/results/small.csv'}}],additional_kwargs={'reasoning_content':'second reasoning'}),ToolMessage(content='current full result',tool_call_id='second',name='read_file')]
    second=work.select(history)
    old=next(m for m in second if m.type=='tool' and m.tool_call_id=='first')
    info=json.loads(old.content)
    assert len(old.content)<500 and info['status']=='saved'
    assert (tmp_path/'context'/info['path'].removeprefix('/context/')).read_text(encoding='utf-8')==body
    assert second[-1].content=='current full result'
    assert next(m for m in second if m.type=='ai').additional_kwargs['reasoning_content']=='original reasoning'
    assert next(m for m in second if m.type=='ai').tool_calls==ai.tool_calls


def test_note_change_does_not_replace_stable_context(tmp_path):
    work=CurrentWork(tmp_path);work.receive('Current question')
    (tmp_path/'note.json').write_text(json.dumps({'note':'first observation'}),encoding='utf-8')
    history=[SystemMessage(content='rules'),HumanMessage(content='Current question')]
    first=work.select(history)
    (tmp_path/'note.json').write_text(json.dumps({'note':'updated observation'}),encoding='utf-8')
    second=work.select(history)
    assert first[1].content==second[1].content
    assert 'updated observation' in str(second)
    assert 'first observation' not in str(second)

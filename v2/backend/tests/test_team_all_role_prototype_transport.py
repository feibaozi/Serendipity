"""A registered advice role can use prototype tools under its real assigned task."""
from contextlib import closing
import sqlite3

from app.api import research_role_transport as transport, research_team_tools as tools
from app.research_lab import team_dispatch as dispatch
from test_research_lab_dialogue_u2 import env
from test_team_primary_repair_transport import scenario as primary_scenario
from test_team_stalled_transport import stalled as stalled_parent
from test_team_task_successor_transport import successor


def test_observer_actual_prototype_tool_uses_advice_reply_contract(env,successor):
    s=successor(role='observer')
    s['successor_tool']=True
    packet=s['successor_packet']
    intent=s['provider'].role('observer',packet)
    assert intent==dict(tool_request=dict(op='prototype_capabilities'))
    result=tools.accept(s['root'],s['project'],s['version'],s['successor_id'],packet['binding'],s['chain'],1,intent,turn=0)
    raw=s['provider'].tool_turn('observer',packet,0,result)
    producer=transport.confirm_tool_completion(s['root'],s['project'],s['version'],s['chain'],packet,0,raw)
    assert producer['slot']=='tool_observer' and producer['source_scope']
    with closing(sqlite3.connect(s['path'])) as db,db:
        state=dispatch.collect(db,s['version'],s['successor_id'],binding=packet['binding'],reply=raw,producer=producer)
        assert state['tasks'][s['successor_id']]['state']=='returned'
    assert s['calls'][-2:]==['observer','tool_observer']

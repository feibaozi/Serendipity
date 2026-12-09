"""A single snapshot verifies each actual owner ancestor once; fresh calls verify again."""
from collections import Counter
from contextlib import closing
from copy import deepcopy
import sqlite3

import pytest

from test_team_owner_work import activated,owner,paid,progress


def chain(db,count=7):
    _,origin,activation,_=activated(db)
    work_id=owner().ensure(db,'v','fixture',origin,activation)
    packets=[]
    for index in range(count):
        packet=owner().prepare(db,'v',work_id)
        raw=deepcopy(progress())
        # Fixed log samples for validation cost; wording is not research-progress evidence.
        raw['task_progress']['summary']=f'工程验证样本{index}，用于测量已存工作链。'
        result=owner().receive(db,'v',work_id,step_binding=packet['binding'],raw=raw,producer=paid(packet))
        assert result['state']=='ready'
        packets.append(packet)
    return work_id,packets


@pytest.mark.parametrize('entry',['scope','step'])
def test_each_actual_step_is_reconstructed_once_inside_one_scope_validation(tmp_path,monkeypatch,entry):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,packets=chain(db)
        actual=owner()._input_parts
        rebuilt=Counter()
        def counted(*args,**kwargs):
            rebuilt[kwargs['before']]+=1
            return actual(*args,**kwargs)
        monkeypatch.setattr(owner(),'_input_parts',counted)
        if entry=='scope':
            scope=owner().require_input_scope(db,'v',packets[-1])
            assert scope=={key:packets[-1][key] for key in ('materials','source_versions','input_origins')}
        else:
            assert owner().require_step(db,'v',packets[-1],current=False)==packets[-1]
        assert sum(rebuilt.values())==len(packets)
        assert rebuilt==Counter({packet['binding']:1 for packet in packets})


def test_prepare_shares_one_success_map_for_all_real_ancestors(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,packets=chain(db)
        actual=owner()._input_parts
        rebuilt=Counter()
        def counted(*args,**kwargs):
            rebuilt[kwargs.get('before')]+=1
            return actual(*args,**kwargs)
        monkeypatch.setattr(owner(),'_input_parts',counted)
        following=owner().prepare(db,'v',work_id)
        assert following['parent_step_binding']==owner().require_result(db,'v',work_id,packets[-1]['binding'])['result_binding']
        assert rebuilt==Counter({None:1,**{packet['binding']:1 for packet in packets}})


def test_new_public_entry_revalidates_instead_of_sharing_a_persistent_map(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,packets=chain(db,3)
        actual=owner()._input_parts
        calls=[]
        def counted(*args,**kwargs):
            calls.append(kwargs['before'])
            return actual(*args,**kwargs)
        monkeypatch.setattr(owner(),'_input_parts',counted)
        owner().require_input_scope(db,'v',packets[-1])
        owner().require_input_scope(db,'v',packets[-1])
        assert Counter(calls)==Counter({packet['binding']:2 for packet in packets})


def test_private_success_hit_rejects_changed_packet_and_caller_mutation(tmp_path):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,packets=chain(db,3)
        packet=packets[-1]
        memo={}
        first=owner()._require_input_scope(db,'v',packet,memo=memo,visiting=frozenset())
        first['materials']['catalog']='caller mutation'
        first['input_origins'].append(dict(kind='caller_mutation'))
        again=owner()._require_input_scope(db,'v',packet,memo=memo,visiting=frozenset())
        assert again=={key:packet[key] for key in ('materials','source_versions','input_origins')}
        changed=deepcopy(packet)
        changed['question']='caller changed body while keeping original binding'
        with pytest.raises(ValueError):
            owner()._require_input_scope(db,'v',changed,memo=memo,visiting=frozenset())
        with pytest.raises(ValueError,match='cyclic'):
            owner()._require_input_scope(db,'v',packet,memo=memo,
                visiting=frozenset({('v',packet['owner_work_id'],packet['binding'])}))


def test_failed_validation_is_not_memoized_as_a_success(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,packets=chain(db,3)
        packet=packets[-1]
        actual=owner()._input_parts
        failed=False
        def one_failure(*args,**kwargs):
            nonlocal failed
            result=actual(*args,**kwargs)
            if kwargs.get('before')==packet['binding'] and not failed:
                failed=True
                result['materials']['catalog']='isolated invalid reconstruction'
            return result
        monkeypatch.setattr(owner(),'_input_parts',one_failure)
        memo={}
        with pytest.raises(ValueError):
            owner()._require_input_scope(db,'v',packet,memo=memo,visiting=frozenset())
        assert ('v',packet['owner_work_id'],packet['binding']) not in memo
        actual_scope=owner()._require_input_scope(db,'v',packet,memo=memo,visiting=frozenset())
        assert actual_scope=={key:packet[key] for key in ('materials','source_versions','input_origins')}


def test_public_scope_owns_only_its_new_read_snapshot(tmp_path,monkeypatch):
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db:
        _,packets=chain(db,2)
        db.commit()
        actual=owner()._input_parts
        def in_snapshot(*args,**kwargs):
            assert db.in_transaction
            return actual(*args,**kwargs)
        monkeypatch.setattr(owner(),'_input_parts',in_snapshot)
        assert not db.in_transaction
        owner().require_input_scope(db,'v',packets[-1])
        assert not db.in_transaction
        db.execute('BEGIN')
        owner().require_input_scope(db,'v',packets[-1])
        assert db.in_transaction  # The caller still owns this transaction.
        db.rollback()


def test_current_admission_is_rechecked_even_when_the_private_scope_is_already_proved(tmp_path,monkeypatch):
    from app.research_lab import team_coordination as coordination
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        work_id,_=chain(db,2)
        packet=owner().prepare(db,'v',work_id)
        actual=coordination.require_owner_business_request
        checked=[]
        def counted(*args,**kwargs):
            if kwargs.get('current'):
                checked.append(args[3]['binding'])
            return actual(*args,**kwargs)
        monkeypatch.setattr(coordination,'require_owner_business_request',counted)
        memo={}
        for _ in range(2):
            owner()._require_step(db,'v',packet,current=True,scope_memo=memo,visiting=frozenset())
        assert checked==[packet['business_request_binding']]*2


def test_changed_source_is_rejected_by_the_next_fresh_public_validation(tmp_path):
    from app.research_lab import team_workspace as workspace,team_dispatch as dispatch
    with closing(sqlite3.connect(tmp_path/'journal.sqlite')) as db,db:
        _,packets=chain(db,2)
        packet=packets[-1]
        owner().require_input_scope(db,'v',packet)
        notebook=workspace.view(db,dispatch.status(db,'v')['notebook'])
        workspace.correct_source(db,notebook['project'],parent=notebook['head'],ref='catalog',
            value='isolated changed source for a denial assertion',reason='Engineering source-version boundary')
        with pytest.raises(ValueError):
            owner().require_input_scope(db,'v',packet)

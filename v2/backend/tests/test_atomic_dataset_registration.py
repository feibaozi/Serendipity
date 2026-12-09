"""Role-created source/facts never overwrite an administrator's concurrent state."""
from contextlib import contextmanager
from threading import Event, Thread, current_thread
import sqlite3

import pytest

from test_research_lab_dialogue_u2 import env


def inputs(e):
    source=e.f._source(e.d['dataset_id']).model_copy(update={'dataset_id':'atomic_dataset'})
    facts=e.f._dataset_facts(e.d['dataset_id']).model_copy(update={'dataset_id':source.dataset_id})
    return source,facts


def test_atomic_registration_is_readonly_when_exact_existing_pair_is_current(env,monkeypatch):
    source,facts=inputs(env)
    env.f.create_dataset_with_facts(source,facts)
    with env.ws.connection(readonly=True) as db:
        before=[tuple(db.execute('SELECT * FROM '+name+' WHERE dataset_id=?',(source.dataset_id,)).fetchone())
            for name in ('flow_sources','flow_v2_facts')]
    env.f.create_dataset_with_facts(source,facts)
    with env.ws.connection(readonly=True) as db:
        assert before==[tuple(db.execute('SELECT * FROM '+name+' WHERE dataset_id=?',(source.dataset_id,)).fetchone())
            for name in ('flow_sources','flow_v2_facts')]


def test_source_and_facts_first_creation_rolls_back_together_on_actual_insert_failure(env):
    source,facts=inputs(env)
    with env.ws.connection() as db:
        db.execute("CREATE TRIGGER reject_atomic_facts BEFORE INSERT ON flow_v2_facts "
            "WHEN NEW.dataset_id='atomic_dataset' BEGIN SELECT RAISE(ABORT,'fixed facts storage failure'); END")
    with pytest.raises(sqlite3.IntegrityError,match='fixed facts storage failure'):
        env.f.create_dataset_with_facts(source,facts)
    with env.ws.connection(readonly=True) as db:
        for name in ('flow_sources','flow_v2_facts'):
            assert db.execute('SELECT count(*) FROM '+name+' WHERE dataset_id=?',(source.dataset_id,)).fetchone()[0]==0
    with env.f._write():
        pass


def test_normal_administrator_writer_first_cannot_be_overwritten_by_role_creation(env,monkeypatch):
    source,facts=inputs(env)
    written,release=Event(),Event()
    original=env.ws.connection
    errors=[]
    @contextmanager
    def connection(readonly=False):
        with original(readonly=readonly) as db:
            yield db
            if current_thread().name=='administrator' and not readonly:
                written.set()
                assert release.wait(10),'release normal administrator transaction'
    monkeypatch.setattr(env.ws,'connection',connection)
    def administrator():
        try:
            env.f.register_dataset(source.model_copy(update={'research_allowed':False}))
        except BaseException as error:
            errors.append(error)
    thread=Thread(target=administrator,name='administrator')
    thread.start()
    try:
        assert written.wait(10),'normal administrator wrote but has not committed'
        with pytest.raises(FileExistsError):
            env.f.create_dataset_with_facts(source,facts)
    finally:
        release.set()
        thread.join(10)
    assert not thread.is_alive() and errors==[]
    with pytest.raises(ValueError,match='registration changed'):
        env.f.create_dataset_with_facts(source,facts)
    assert env.f._source(source.dataset_id).research_allowed is False
    with env.ws.connection(readonly=True) as db:
        assert db.execute('SELECT count(*) FROM flow_v2_facts WHERE dataset_id=?',(source.dataset_id,)).fetchone()[0]==0

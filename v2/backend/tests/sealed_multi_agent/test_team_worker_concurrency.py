"""Independent job coordinators advance through the real model receipt boundary."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
from threading import Event, Thread
from types import SimpleNamespace

import pytest

from app.api import research_lab, research_role_transport as transport, research_team_worker as worker
from app.research_lab.chain_budget import TEAM_OBSERVATION_LIMITS, TeamObservationLimits
from app.research_lab.planning import seal
from test_research_lab_dialogue_u2 import env, ROUTE
from test_team_dispatch import sample_reply
from test_team_dispatch_summary import answer


@pytest.fixture
def coordinator(env, monkeypatch):
    source = env.f._source(env.d['dataset_id']).model_copy(update={'external_allowed': False})
    env.f.register_dataset(source)
    monkeypatch.setattr(transport.model_channel, 'configured_route', lambda: ROUTE)
    monkeypatch.setattr(worker, 'configured_route', lambda: ROUTE)
    entered, release, independent = Event(), Event(), Event()
    calls = []

    def create(label):
        project = env.f.create('银行与科技联动：先核目录条件，' + label, source.dataset_id)
        scope = worker.chain_budget.project_status(env.ws.root, project)
        research_lab.create_chain(project, research_lab.ChainCreate(
            scope_hash=scope['scope_hash'], limits=TeamObservationLimits(**TEAM_OBSERVATION_LIMITS),
            ttl_seconds=600, confirm_limits=True))
        version = worker.review.context(env.ws.root, project)[2]
        return worker.enqueue(env.ws.root, project, version,
                              lambda **kwargs: transport.team_provider(env.ws.root, project, **kwargs))

    def send(route, messages, output, *, before_send, build_messages):
        before_send()
        slot = build_messages.__self__.purpose.split(':')[1]
        body = json.loads(messages[1]['content'])
        calls.append(slot)
        stage = body['stage_origin']['stage'] if slot == 'owner_work' else None
        if stage == 'lead':
            raw = dict(business_decision=dict(initial_answer='核查目录边界', minimum_delivery='交付资料边界与未知项。',
                assignments=[dict(task_ref='source', role='data', goal=body['question'],
                    completion_criteria='给出来源及未知。', refs=sorted(body['materials']), depends_on=[],
                    method_delivery=None)]))
        elif stage == 'summary':
            raw = dict(business_decision=answer(body['current_business_request']['evidence']))
        elif slot == 'data':
            goal = json.loads(json.loads(body['minimum_delivery'])['assignment'])['goal']
            if goal.endswith('长任务'):
                entered.set()
                assert release.wait(12), 'the controlled long task was not released'
            else:
                independent.set()
            raw = sample_reply('data', 'dataset')
        else:
            raise AssertionError(f'unexpected fixed call {slot}/{stage}')
        return dict(content=json.dumps(raw), finish_reason='stop', usage=dict(prompt_tokens=10, completion_tokens=20))

    monkeypatch.setattr(transport.model_channel, 'send_once', send)
    return SimpleNamespace(env=env, create=create, entered=entered, release=release,
                           independent=independent, calls=calls)


def test_resident_worker_finishes_independent_job_before_long_job_returns(coordinator):
    c = coordinator
    c.create('长任务')
    stop = Event()
    thread = Thread(target=worker.run_team_worker, args=(c.env.ws.root, SimpleNamespace(), stop))
    thread.start()
    try:
        assert c.entered.wait(6)
        other = c.create('独立任务')
        assert c.independent.wait(4), 'resident worker serialized two independent project jobs'
        for _ in range(80):
            current, = worker.jobs(c.env.ws.root, other.project_id)
            if current.state == 'completed':
                break
            stop.wait(.025)
        assert current.state == 'completed' and not c.release.is_set()
    finally:
        c.release.set()
        stop.set()
        thread.join(10)
    assert not thread.is_alive()


def test_two_consumers_do_not_coordinate_the_same_job_twice(coordinator):
    c = coordinator
    job = c.create('长任务')
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(worker.consume_one, c.env.ws.root)
        assert c.entered.wait(6)
        second = pool.submit(worker.consume_one, c.env.ws.root)
        try:
            assert second.result(3) is False
            assert c.calls == ['owner_work', 'data']
        finally:
            c.release.set()
        assert first.result(6)
    current, = worker.jobs(c.env.ws.root, job.project_id)
    assert current.state == 'completed' and c.calls == ['owner_work', 'data', 'owner_work']


def test_local_maintenance_wait_does_not_hold_a_job_execution_slot(coordinator, monkeypatch):
    from app.api import research_team_alignment

    c = coordinator
    entered, release, stop = Event(), Event(), Event()

    def waiting_local_review(*args, **kwargs):
        entered.set()
        assert release.wait(10)
        return False

    monkeypatch.setattr(research_team_alignment, 'consume_one', waiting_local_review)
    thread = Thread(target=worker.run_team_worker, args=(c.env.ws.root, SimpleNamespace(), stop))
    thread.start()
    try:
        assert entered.wait(5)
        other = c.create('独立任务')
        assert c.independent.wait(4)
        for _ in range(80):
            current, = worker.jobs(c.env.ws.root, other.project_id)
            if current.state == 'completed':
                break
            stop.wait(.025)
        assert current.state == 'completed' and not release.is_set()
    finally:
        release.set()
        stop.set()
        thread.join(10)
    assert not thread.is_alive()


def test_jobs_owned_elsewhere_do_not_starve_a_later_unoccupied_job(coordinator):
    c = coordinator
    occupied = [c.create('其他协调者占用' + str(index)) for index in range(4)]
    other = c.create('独立任务')
    stop = Event()
    with ExitStack() as held:
        for job in occupied:
            assert held.enter_context(worker._consumer_lock(c.env.ws.root,
                'team-worker-job-' + seal(job.job_id) + '.sqlite'))
        thread = Thread(target=worker.run_team_worker, args=(c.env.ws.root, SimpleNamespace(), stop))
        thread.start()
        try:
            assert c.independent.wait(5)
            for _ in range(80):
                current, = worker.jobs(c.env.ws.root, other.project_id)
                if current.state == 'completed':
                    break
                stop.wait(.025)
            assert current.state == 'completed'
            assert c.calls == ['owner_work', 'data', 'owner_work']
            for job in occupied:
                current, = worker.jobs(c.env.ws.root, job.project_id)
                assert current.state == 'queued'
        finally:
            stop.set()
            thread.join(10)
        assert not thread.is_alive()


def test_job_lock_dies_with_process_but_unknown_send_stays_on_original_ticket(coordinator):
    c = coordinator
    job = c.create('独立任务')
    script = '''
import getpass, os, sys
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / 'tests'))
from test_research_lab_dialogue_u2 import ROUTE
from app.api import research_team_worker as worker, research_role_transport as transport
getpass.getuser = lambda: 'fixture-owner'
transport.model_channel.configured_route = lambda: ROUTE
worker.configured_route = lambda: ROUTE
def send(*args, before_send, **kwargs):
    before_send()
    os._exit(37)
transport.model_channel.send_once = send
worker.consume_one(sys.argv[1])
'''
    child = subprocess.run([sys.executable, '-B', '-c', script, str(c.env.ws.root)],
        cwd=Path(__file__).resolve().parents[1], timeout=30)
    assert child.returncode == 37
    before, = worker.jobs(c.env.ws.root, job.project_id)
    assert before.state == 'running'
    assert worker.consume_one(c.env.ws.root)
    current, = worker.jobs(c.env.ws.root, job.project_id)
    assert current.state == 'needs_reconciliation' and not c.calls
    assert not worker.consume_one(c.env.ws.root)
    with c.env.ws.connection(readonly=True) as db:
        rows = db.execute('SELECT result FROM model_receipts').fetchall()
        assert len(rows) == 1 and json.loads(rows[0]['result'])['status'] == 'unknown'

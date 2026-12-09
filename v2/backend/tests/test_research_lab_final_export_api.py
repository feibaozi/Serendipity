import hashlib
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from app.research_lab import final_export
from app.research_lab.final_export import publication
from app.research_lab.final_export.report import FORMAT, TEMPLATE
from app.research_lab.planning import canonical
from test_research_lab_closure_manifest import tree
from test_research_lab_dialogue_u2 import env
import test_research_lab_final_export_report as fixed
from test_research_lab_live_result import published


@pytest.fixture
def export_project(published):
    e=published
    e.monkeypatch.setattr(fixed,'PROJECT',e.project)
    locked=fixed.freeze([fixed.saved_run(e.ws.root)])
    # Install a fixed closure receipt and pinned artifacts, not a fresh study.
    with e.ws.connection() as db:
        db.execute('CREATE TABLE project_closures (project_id TEXT PRIMARY KEY, manifest TEXT, receipt TEXT)')
        db.execute('INSERT INTO project_closures VALUES (?,?,?)',
                   (e.project,canonical(locked['manifest']),canonical(locked['receipt'])))
    e.locked=locked
    e.url=f'/projects/{e.project}/final-export'
    e.hash=locked['receipt']['receipt_hash']
    e.status_url=f'{e.url}/{e.hash}'
    e.report_url=e.status_url+'/report'
    e.original=f'/projects/{e.project}/runs/{e.aid}/artifacts/report.html'
    e.body=dict(receipt_hash=e.hash,format=FORMAT,template_version=TEMPLATE,
                operation='generate',confirm_export=True)
    return e


def readonly(e,url):
    before=tree(e.ws.root)
    r=e.client.get(url)
    assert tree(e.ws.root)==before
    return r


def test_readonly_and_reuse_original_export(export_project):
    e=export_project
    original=readonly(e,e.original)
    assert original.status_code==200
    status=readonly(e,e.status_url)
    assert status.json()['state']=='unpublished' and status.json()['receipt'] is None
    assert readonly(e,e.report_url).status_code==404
    assert not (e.ws.root/'final_exports').exists()
    first=e.client.post(e.url,json=e.body)
    assert first.status_code==200,first.text
    receipt=first.json()
    fetched=readonly(e,e.report_url)
    assert fetched.status_code==200 and b'result.json#/statistics' in fetched.content
    assert fetched.headers['content-security-policy'].startswith('sandbox;')
    assert hashlib.sha256(fetched.content).hexdigest()==receipt['receipt']['report_sha256']
    before=tree(e.ws.root)
    for operation in ('generate','recover'):
        repeat=e.client.post(e.url,json=dict(e.body,operation=operation))
        assert repeat.json()==receipt
    assert tree(e.ws.root)==before
    assert readonly(e,e.status_url).json()==receipt
    assert readonly(e,e.original).content==original.content
    assert readonly(e,f'/projects/{e.project}/closure-status').json()==e.locked


def test_failure_is_not_publication_and_requires_explicit_recovery(export_project):
    e=export_project
    write=publication._write
    def broken(path,data):
        if path.name=='receipt.json':
            raise OSError('fixed interruption')
        write(path,data)
    with e.monkeypatch.context() as patch:
        patch.setattr(publication,'_write',broken)
        r=e.client.post(e.url,json=e.body)
    assert r.status_code==503 and r.json()['detail']=='export_requires_status_check'
    recovery=readonly(e,e.status_url).json()
    assert recovery['state']=='pending_verification' and recovery['receipt'] is None
    assert readonly(e,e.report_url).status_code==404
    assert e.client.post(e.url,json=e.body).status_code==409
    artifact=e.ws.root/'runs'/('c'*32)/'published'/'observations.parquet'
    original=artifact.read_bytes()
    artifact.write_bytes(b'changed')
    rejected=e.client.post(e.url,json=dict(e.body,operation='check_recovery'))
    assert rejected.status_code==409 and rejected.json()['detail']=='export_evidence_conflict'
    assert readonly(e,e.report_url).status_code==404
    artifact.write_bytes(original)
    before=tree(e.ws.root)
    check=e.client.post(e.url,json=dict(e.body,operation='check_recovery'))
    assert check.status_code==200,check.text
    assert check.json()['state']=='recovery_ready' and tree(e.ws.root)==before
    result=e.client.post(e.url,json=dict(e.body,operation='recover'))
    assert result.status_code==200 and result.json()['state']=='published'
    assert readonly(e,e.status_url).json()==result.json()
    assert readonly(e,e.original).status_code==200


def test_active_stage_cannot_be_mistaken_for_recoverable(export_project):
    e=export_project
    entered,release=Event(),Event()
    original=final_export.render
    def pause(report):
        entered.set()
        assert release.wait(10)
        return original(report)
    e.monkeypatch.setattr(final_export,'render',pause)
    with ThreadPoolExecutor(1) as pool:
        pending=pool.submit(e.client.post,e.url,json=e.body)
        try:
            assert entered.wait(10)
            assert readonly(e,e.status_url).json()['state']=='pending_verification'
            busy=e.client.post(e.url,json=dict(e.body,operation='check_recovery'))
            assert busy.status_code==409 and busy.json()['detail']=='export_recovery_busy'
        finally:
            release.set()
        assert pending.result(timeout=10).json()['state']=='published'


def test_missing_writer_lock_cannot_be_recreated_to_resume(export_project):
    e=export_project
    def broken(path,data):
        raise OSError('fixed interruption')
    with e.monkeypatch.context() as patch:
        patch.setattr(publication,'_write',broken)
        assert e.client.post(e.url,json=e.body).status_code==503
    [lock]=(e.ws.root/'final_exports').glob('*/writer.sqlite')
    lock.unlink()
    assert readonly(e,e.status_url).json()['state']=='pending_verification'
    before=tree(e.ws.root)
    for operation in ('check_recovery','recover','generate'):
        assert e.client.post(e.url,json=dict(e.body,operation=operation)).status_code==409
        assert tree(e.ws.root)==before
        assert not lock.exists()
    assert readonly(e,e.report_url).status_code==404


@pytest.mark.parametrize('change,code', [
    ({'confirm_export':False},422), ({'confirm_export':1},422), ({'receipt_hash':'0'*64},409),
    ({'operation':'recover'},409), ({'template_version':'other'},422), ({'output_path':'x'},422),
])
def test_wrong_binding_or_unconfirmed_cannot_publish(export_project,change,code):
    e=export_project
    before=tree(e.ws.root)
    assert e.client.post(e.url,json=dict(e.body,**change)).status_code==code
    assert tree(e.ws.root)==before
    assert not (e.ws.root/'final_exports').exists()

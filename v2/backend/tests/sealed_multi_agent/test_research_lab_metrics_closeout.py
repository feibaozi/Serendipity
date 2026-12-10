"""M5: reuse frozen synthetic receipts, never calculate or contact a model."""
import hashlib
import json
from pathlib import Path
import shutil

import pandas as pd
import pytest

from app.research_lab import execution,run_results,dialogue
from app.research_lab.understanding_v2_channel import PROTOCOL

ROOT=Path(__file__).resolve().parents[3]
ARCHIVE=ROOT/'v2/docs/audits/2026-11-17-research-lab-metrics-m4'


def hashes(root):
    return {p.relative_to(root).as_posix():execution.digest(p) for p in root.rglob('*') if p.is_file()}


@pytest.fixture
def frozen(tmp_path,monkeypatch):
    # The archive is a synthetic acceptance asset, not a production research store.
    source=ARCHIVE/'synthetic-handoff/workspace'
    workspace=tmp_path/'workspace';shutil.copytree(source,workspace)
    browser=json.loads((ARCHIVE/'browser.json').read_bytes())
    project=browser['project_id'];approval=browser['approval']['approval_id']
    def forbidden(*a,**k):pytest.fail('M5 must not compute, send, initialize or repair')
    monkeypatch.setattr(execution,'execute',forbidden)
    monkeypatch.setattr(PROTOCOL,'send',forbidden)
    monkeypatch.setattr(pd,'read_parquet',forbidden)
    monkeypatch.setattr('app.research_lab.planning.ResearchWorkspace.__init__',forbidden)
    return workspace,project,approval


def test_archived_chain_is_readonly_and_original_report_is_reused(frozen):
    root,project,approval=frozen;before=hashes(root)
    detail=run_results.read_result(root,project,approval)
    assert detail['result']['observation_count']==1
    assert detail['bundle']['conclusion_type']=='descriptive_result'
    attempt=detail['provenance']['attempt_id']
    report,mime=run_results.artifact_bytes(root,project,approval,'report.html')
    assert hashlib.sha256(report).hexdigest()==detail['provenance']['artifacts']['report.html']
    assert report==(root/'runs'/attempt/'published/report.html').read_bytes()
    with dialogue.connection(root) as c:
        source=json.loads(c.execute('SELECT document FROM flow_sources').fetchone()[0])
    assert source['external_allowed'] is False
    assert hashes(root)==before


@pytest.mark.parametrize('field',['plan_hash','approval_id','source_hash','admission_hash','budget_hash'])
def test_self_consistent_outer_hashes_do_not_authorize_wrong_binding(frozen,field):
    root,project,approval=frozen
    detail=run_results.read_result(root,project,approval)
    directory=root/'runs'/detail['provenance']['attempt_id']
    resolved=json.loads((directory/'resolved.json').read_bytes())
    resolved['plan_binding'][field]='0'*(32 if field=='approval_id' else 64)
    execution.write_json(directory/'resolved.json',resolved)
    attempt=json.loads((directory/'attempt.json').read_bytes())
    attempt['inputs']['resolved.json']=execution.digest(directory/'resolved.json')
    attempt['fingerprint']=hashlib.sha256(json.dumps(resolved,sort_keys=True,allow_nan=False).encode()).hexdigest()
    execution.write_json(directory/'attempt.json',attempt)
    # Only the isolated adversarial copy is modified; keep outer integrity valid
    # so rejection must come from the frozen plan/admission/budget binding.
    import sqlite3
    with sqlite3.connect(root/'metadata.sqlite') as c:
        record=json.loads(c.execute('SELECT document FROM flow_v2_starts WHERE approval_id=?',(approval,)).fetchone()[0])
        record['run_receipt']=attempt
        c.execute('UPDATE flow_v2_starts SET document=? WHERE approval_id=?',(json.dumps(record),approval))
    assert execution.read_attempt(directory)==attempt
    before=hashes(root)
    with pytest.raises(ValueError,match='description plan binding mismatch'):
        run_results.read_result(root,project,approval)
    assert hashes(root)==before

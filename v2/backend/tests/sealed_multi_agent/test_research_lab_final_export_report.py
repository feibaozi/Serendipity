from datetime import date, timedelta

import pytest

from app.research_lab.admission import DESCRIPTION, definition_refs
from app.research_lab.description import STATS
from app.research_lab.description_reporting import build_bundle
from app.research_lab.execution import digest
from app.research_lab.final_export import create_export, read_export
from app.research_lab.final_export.report import FORMAT, TEMPLATE, collect, render
from app.research_lab.planning import canonical, seal


PROJECT = 'a' * 32


def freeze(runs, exclusions=None):
    manifest = dict(project_id=PROJECT, epoch=0, original_question='<script>alert(1)</script>',
                    blockers=[], run_count=len(runs), runs=runs)
    manifest['manifest_hash'] = seal(manifest)
    receipt = dict(project_id=PROJECT, manifest_hash=manifest['manifest_hash'], exclusions=exclusions or [])
    receipt['preview_hash'] = seal(receipt)
    receipt.update(epoch=0, at='2026-01-01T00:00:00+00:00')
    receipt['receipt_hash'] = seal(receipt)
    return dict(project_id=PROJECT, closed=True, manifest=manifest, receipt=receipt)


def saved_run(root, aid='b'*32, attempt='c'*32):
    ds = dict(symbols=['synthetic'], calendar=[(date(2026,1,1)+timedelta(days=i)).isoformat() for i in range(21)])
    source = dict(snapshot_sha256='1'*64, execution_code_ref='2'*64, availability='synthetic')
    result = dict(schema_version='daily_metric_description_result_v1', method=DESCRIPTION,
                  execution_status='succeeded', validation_status='exploratory', definition_ref=definition_refs(DESCRIPTION)[0],
                  scope=ds, scope_ref=seal(ds), source_ref=source, sample_policy='ratio_only', unit='multiple',
                  quantile_interpolation='linear', observation_count=0, limitations=['仅描述样本'],
                  coverage=[dict(stock_code='synthetic', candidate_count=21, valid_count=0,
                                 excluded=dict(insufficient_history=20, invalid_volume_window=1))],
                  statistics=[dict(stock_code='synthetic', n=0, **dict.fromkeys(STATS))])
    folder = root/'runs'/attempt/'published'
    folder.mkdir(parents=True)
    (folder/'result.json').write_bytes(canonical(result).encode())
    (folder/'bundle.json').write_bytes(canonical(build_bundle(result)).encode())
    (folder/'report.html').write_bytes(b'<script>DO_NOT_INLINE_ORIGINAL</script>')
    (folder/'observations.parquet').write_bytes(b'DO_NOT_INLINE_ROWS')
    artifacts = {f.name:digest(f) for f in folder.iterdir()}
    return dict(approval_id=aid, attempt_id=attempt, status='succeeded', disposition='include', reason='verified_result',
                blockers=[], question_version=dict(version_key='original:test',question='test question'),
                unresolved_questions=[], research_problem_solved=False, decision_card=dict(round_stop_preview=True),
                limitations=result['limitations'], plan_hash='3'*64, evidence=artifacts,
                dataset=dict(symbols=ds['symbols'], start=ds['calendar'][0], end=ds['calendar'][-1],
                             definition_ref=result['definition_ref'], method=DESCRIPTION, lookback=20),
                provenance=dict(project_id=PROJECT, approval_id=aid, attempt_id=attempt, plan_hash='3'*64, artifacts=artifacts,
                                snapshot_sha256=source['snapshot_sha256'], source_hash='4'*64))


def prepared(root, locked):
    return collect(root, locked, PROJECT, locked['receipt']['receipt_hash'])


def test_frozen_description_only_safe_local_html(tmp_path):
    report = prepared(tmp_path, freeze([saved_run(tmp_path)]))
    html = render(report).decode()
    assert '纳入 1；仅留历史 0；排除 0' in html
    assert '无有效观测' in html
    assert '未登记未决事项' in html and '未宣称研究问题已解决' in html and '本轮可停：是' in html
    assert 'result.json#/statistics' in html and 'observations.parquet SHA-256' in html
    assert '<script>' not in html and '&lt;script&gt;' in html
    assert 'DO_NOT_INLINE_ORIGINAL' not in html and 'DO_NOT_INLINE_ROWS' not in html
    assert render(report).decode() == html


def test_effective_exclusion_history_and_unknown(tmp_path):
    excluded = saved_run(tmp_path)
    excluded['unresolved_questions'] = ['仍缺数据']
    included = saved_run(tmp_path, 'd'*32, 'e'*32)
    included['unresolved_questions'] = None
    failed = dict(approval_id='f'*32, attempt_id=None, status='failed', disposition='history', blockers=[],
                  reason='worker failed', evidence=None)
    frozen = freeze([excluded, included, failed], [dict(approval_id=excluded['approval_id'], kind='duplicate',
                                                        reason='重复数据范围')])
    frozen['untrusted_live_draft'] = 'NOT_A_SOURCE'
    html = render(prepared(tmp_path, frozen)).decode()
    assert '纳入 1；仅留历史 1；排除 1' in html and '重复数据范围' in html and 'worker failed' in html
    assert '仍缺数据' in html and '未决事项状态未知' in html
    assert html.count('<table>') == 1 and 'NOT_A_SOURCE' not in html


def test_corrections_and_protection_are_attributed(tmp_path):
    run = saved_run(tmp_path)
    old = dict(record_hash='1'*64, evidence_refs=['original-evidence'])
    new = dict(record_hash='2'*64, evidence_refs=['new-evidence'], expected='期望', observed='更正后的发现',
               impact='限制', disposition='记录', recognition='待核实')
    run['observations'] = dict(entries=[old,new], effective_hashes=[new['record_hash']], protected_refs=['original-evidence'])
    html = render(prepared(tmp_path, freeze([run]))).decode()
    assert '已更正，保留历史引用' in html and '更正后的发现' in html and '保护引用' in html


@pytest.mark.parametrize('fault', ['wrong_project', 'wrong_hash', 'changed_receipt', 'artifact', 'foreign_exclusion'])
def test_rejects_broken_binding(tmp_path, fault):
    run = saved_run(tmp_path)
    if fault == 'wrong_project':
        run['provenance']['project_id'] = '0'*32
    lock = freeze([run], [dict(approval_id='9'*32,kind='duplicate',reason='foreign')] if fault=='foreign_exclusion' else [])
    if fault == 'wrong_hash':
        lock['manifest']['original_question'] = 'changed'
    if fault == 'changed_receipt':
        lock['receipt']['exclusions'] = [dict(approval_id=run['approval_id'], kind='duplicate', reason='changed')]
    if fault == 'artifact':
        (tmp_path/'runs'/run['attempt_id']/'published/observations.parquet').write_bytes(b'corrupt')
    with pytest.raises(ValueError):
        prepared(tmp_path, lock)


def test_internal_entry_binds_published_report_to_locked_project(tmp_path, monkeypatch):
    from app.research_lab.final_export import report as service
    locked = freeze([saved_run(tmp_path)])
    monkeypatch.setattr(service, 'status', lambda root, project: locked)
    args = tmp_path, PROJECT, locked['receipt']['receipt_hash'], FORMAT, TEMPLATE
    assert read_export(*args) is None
    assert not (tmp_path/'final_exports').exists()
    with pytest.raises(ValueError, match='closed export binding'):
        create_export(tmp_path, PROJECT, '0'*64, FORMAT, TEMPLATE)
    assert not (tmp_path/'final_exports').exists()
    receipt, report = create_export(*args)
    assert receipt['receipt_hash'] == locked['receipt']['receipt_hash']
    assert b'result.json#/statistics' in report
    assert create_export(*args) == read_export(*args) == (receipt, report)

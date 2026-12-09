"""Preparation and inert HTML for the frozen project report; no publication."""
from collections import Counter
from html import escape
import hashlib
import json
from pathlib import Path
import re
import stat

from ..admission import DESCRIPTION
from ..assets import _file
from ..description import STATS
from ..description_reporting import build_bundle
from ..execution import artifact_names, digest
from ..planning import seal
from ..project_closure import status

FORMAT = 'html'
TEMPLATE = 'research_project_final_html_v1'
_ID = re.compile('[0-9a-f]{32}')


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _unsigned(document, key):
    return {k: v for k, v in document.items() if k != key}


def _source(root, attempt, name):
    path = _file(Path(root), f'runs/{attempt}/published/{name}')
    for part in (path, path.parent, path.parent.parent, path.parent.parent.parent):
        info = part.lstat()
        _check(not part.is_symlink() and
               not getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT,
               'reparse point in evidence path')
    return path


def _materials(root, run):
    evidence = run['evidence']
    method = run['dataset']['method']
    _check(set(evidence) == artifact_names(method), 'unsupported evidence contract')
    parsed = {}
    for name, expected in evidence.items():
        path = _source(root, run['attempt_id'], name)
        if name in ('bundle.json', 'result.json'):
            data = path.read_bytes()
            actual = hashlib.sha256(data).hexdigest()
            _check(actual == expected, 'evidence digest mismatch: ' + name)
            parsed[name] = json.loads(data)
        else:
            _check(digest(path) == expected, 'evidence digest mismatch: ' + name)
    return parsed


def prepare(root, project, receipt_hash, format=FORMAT, template_version=TEMPLATE):
    locked, _ = resolve(root, project, receipt_hash, format, template_version)
    return collect(root, locked, project, receipt_hash)


def resolve(root, project, receipt_hash, format, template_version):
    _check((format, template_version) == (FORMAT, TEMPLATE), 'unsupported export format or template')
    locked = status(root, project)
    _check(locked['closed'] is True and locked['project_id'] == project and
           locked['receipt']['receipt_hash'] == receipt_hash, 'closed export binding required')
    _check('exit_review' not in locked['receipt'], 'pre-compute closure has no run report')
    return locked, _binding(locked['receipt'])


def _binding(receipt):
    ids = {k: receipt[k] for k in ('project_id', 'epoch', 'receipt_hash', 'manifest_hash')}
    return dict(ids, format=FORMAT, template_version=TEMPLATE)


def collect(root, locked, project, receipt_hash):
    """Resolve only the immutable receipt and owned, fingerprinted run files."""
    _check(locked['closed'] is True and locked['project_id'] == project, 'closed project required')
    m, r = locked['manifest'], locked['receipt']
    _check(r['project_id'] == m['project_id'] == project and r['epoch'] == m['epoch'] and
           r['manifest_hash'] == m['manifest_hash'] == seal(_unsigned(m, 'manifest_hash')) and
           r['preview_hash'] == seal({k: r[k] for k in ('project_id', 'manifest_hash', 'exclusions')}) and
           r['receipt_hash'] == receipt_hash == seal(_unsigned(r, 'receipt_hash')),
           'locked export binding mismatch')
    _check(not m['blockers'] and m['run_count'] == len(m['runs']), 'incomplete manifest')
    exclusions = {x['approval_id']: x for x in r['exclusions']}
    _check(len(exclusions) == len(r['exclusions']), 'duplicate exclusion')
    seen, attempts, rows = set(), set(), []
    for run in m['runs']:
        aid, attempt = run['approval_id'], run['attempt_id']
        _check(_ID.fullmatch(aid) and aid not in seen and not run['blockers'] and
               (attempt is None or (_ID.fullmatch(attempt) and attempt not in attempts)),
               'invalid run inventory')
        seen.add(aid)
        if attempt is not None:
            attempts.add(attempt)
        override = exclusions.get(aid)
        if run['disposition'] == 'history':
            _check(not override and run['status'] in ('failed', 'cancelled'), 'invalid historical run')
            rows.append(dict(run=run, disposition='history', reason=run['reason']))
            continue
        _check(run['disposition'] == 'include' and run['status'] == 'succeeded' and attempt,
               'invalid evidence run')
        p = run['provenance']
        _check((p['project_id'], p['approval_id'], p['attempt_id'], p['plan_hash'], p['artifacts']) ==
               (project, aid, attempt, run['plan_hash'], run['evidence']), 'foreign run evidence')
        materials = _materials(root, run)
        row = dict(run=run, disposition='exclude' if override else 'include',
                   reason=override['reason'] if override else run['reason'])
        if override:
            row['exclusion_kind'] = override['kind']
        else:
            _check(run['dataset']['method'] == DESCRIPTION, 'included method not supported by this template')
            result, bundle = materials['result.json'], materials['bundle.json']
            _check(bundle == build_bundle(result) and bundle['limitations'] == run['limitations'] and
                   sorted(bundle['scope']['symbols']) == sorted(run['dataset']['symbols']) and
                   bundle['scope']['calendar'][0] == run['dataset']['start'] and
                   bundle['scope']['calendar'][-1] == run['dataset']['end'] and
                   bundle['source_ref']['snapshot_sha256'] == p['snapshot_sha256'] and
                   bundle['definition_ref'] == run['dataset']['definition_ref'],
                   'published result and frozen scope mismatch')
            row['bundle'] = bundle
        rows.append(row)
    _check(exclusions.keys() <= seen, 'foreign exclusion')
    return dict(binding=_binding(r),
                question=m['original_question'], closed_at=r['at'], rows=rows)


def _text(value):
    return escape(str(value))


def _p(value):
    return '<p>' + _text(value) + '</p>'


def _list(values):
    return '<ul>' + ''.join('<li>' + _text(v) + '</li>' for v in values) + '</ul>'


def _review(run, *, effective_in_body):
    q = run.get('question_version')
    out = _p('问题版本：' + q['version_key'] + '；' + q['question'] if q else '问题版本未记录。')
    unresolved = run.get('unresolved_questions')
    if unresolved is None:
        out += _p('未决事项状态未知。')
    elif not unresolved:
        out += _p('未登记未决事项。')
    else:
        out += '<h4>已登记未决事项</h4>' + _list(unresolved)
    solved = run.get('research_problem_solved')
    out += _p({True: '已记录研究问题解决。', False: '未宣称研究问题已解决。'}.get(solved, '问题解决状态未知。'))
    stop = run.get('decision_card', {}).get('round_stop_preview')
    if stop is not None:
        out += _p('本轮可停：' + ('是' if stop else '否') + '。')
    out += _list(run.get('limitations', ()))
    observations = run.get('observations') or {}
    effective = set(observations.get('effective_hashes', ()))
    for entry in observations.get('entries', ()):
        key = entry['record_hash']
        if effective_in_body and key in effective:
            out += _p('有效记录：' + key) + _list(
                entry[field] for field in ('expected', 'observed', 'impact', 'disposition', 'recognition'))
        else:
            out += _p(('仅作过程引用：' if key in effective else '已更正，保留历史引用：') + key)
        out += _list(entry['evidence_refs'])
    if observations.get('protected_refs'):
        out += '<h4>保护引用</h4>' + _list(observations['protected_refs'])
    return out


def _result(bundle):
    headings = ('股票', '有效样本', '均值', '中位数', '最小', 'Q25', 'Q75', '最大')
    rows = ([s['stock_code'], s['n'], *(s[k] for k in STATS)] for s in bundle['statistics'])
    coverage = (f"{c['stock_code']}：有效 {c['valid_count']} / 候选 {c['candidate_count']}；"
                f"历史窗口不足 {c['excluded']['insufficient_history']}，窗口成交量无效 {c['excluded']['invalid_volume_window']}"
                for c in bundle['coverage'])
    return (_p(bundle['summary']) + _p(f"有效股票日：{bundle['observation_count']}；单位：倍数。")
            + _p('量比＝当日成交量／此前20个交易日的平均成交量，不含当日。')
            + _list(coverage) + _p('覆盖出处：result.json#/coverage。')
            + '<table><thead><tr>' + ''.join('<th>' + _text(c) + '</th>' for c in headings)
            + '</tr></thead><tbody>' + ''.join('<tr>' + ''.join('<td>' + _text(
                v if v is not None else '无有效观测') + '</td>' for v in row) + '</tr>' for row in rows)
            + '</tbody></table>' + _p('数表出处：result.json#/statistics。图表保留在原运行报告 report.html，本报告不重新绘制。'))


def render(report):
    binding = report['binding']
    counts = Counter(row['disposition'] for row in report['rows'])
    parts = ['<!doctype html><html lang="zh"><head><meta charset="utf-8">'
             '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">'
             '<title>课题结项报告</title><style>body{font:16px system-ui;max-width:960px;margin:24px auto;'
             'padding:16px;overflow-wrap:anywhere}td,th{padding:6px;border-bottom:1px solid #aaa}</style>'
             '</head><body><h1>课题结项报告</h1>', _p(report['question']), _p('锁版时间：' + report['closed_at']),
             _list(f'{k}: {v}' for k,v in binding.items()),
             _p(f"纳入 {counts['include']}；仅留历史 {counts['history']}；排除 {counts['exclude']}。")]
    labels = {'include':'纳入', 'history':'仅留历史', 'exclude':'排除'}
    for row in report['rows']:
        run = row['run']
        p = run.get('provenance') or {}
        disposition = row['disposition']
        parts += ['<section><h2>' + labels[disposition] + '｜批准 ' + _text(run['approval_id']) + '</h2>',
                  _p('运行：' + (run['attempt_id'] or '未取得编号') + '；状态：' + run['status']),
                  _p(row.get('exclusion_kind', disposition) + '：' + row['reason'])]
        if p:
            ds = run['dataset']
            parts.append(_p(f"{ds['method']}：{'、'.join(ds['symbols'])}；{ds['start']} 至 {ds['end']}；回看 {ds['lookback']} 日。"))
            parts.append(_list(f'{k}: {p[k]}' for k in ('plan_hash', 'source_hash', 'snapshot_sha256')))
        if disposition == 'include':
            parts.append(_result(row['bundle']))
        parts += [_review(run, effective_in_body=disposition == 'include'),
                  _list(f'{name} SHA-256 {h}' for name,h in sorted((run.get('evidence') or {}).items())),
                  '</section>']
    return (''.join(parts) + '</body></html>').encode('utf-8')

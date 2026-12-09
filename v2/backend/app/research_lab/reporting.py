"""Deterministic report contract; numerical estimates remain execution assets."""
import html
import json
import math


def build_bundle(result):
    groups = result['groups']
    if sum(g['n'] for g in groups) != result['sample_count']:
        raise ValueError('sample count inconsistent')
    pairs = {}
    for g in groups:
        if type(g['n']) is not int or g['n'] <= 0 or type(g['event']) is not bool or not math.isfinite(g['mean_pct']):
            raise ValueError('invalid group')
        key = (g['stock_code'], g['event'])
        if key in pairs:
            raise ValueError('duplicate group')
        pairs[key] = g['mean_pct']
    codes = sorted({g['stock_code'] for g in groups})
    complete = bool(codes) and all((c, True) in pairs and (c, False) in pairs for c in codes)
    expected = sum(pairs[c, True] - pairs[c, False] for c in codes) / len(codes) if complete else None
    effect, interval = result['difference_pct'], result['interval_pct']
    if (expected is None) != (effect is None) or (expected is not None and not math.isclose(expected, effect, abs_tol=1e-9)):
        raise ValueError('effect inconsistent with groups')
    if interval is not None and (len(interval) != 2 or not all(math.isfinite(v) for v in interval) or interval[0] > interval[1] or effect is None):
        raise ValueError('invalid interval')
    if effect is None or interval is None:
        conclusion = 'insufficient_conditions'
        text = '条件不足，无法形成稳定性判断；已计算的描述结果仍保留。'
    elif interval[0] > 0 or interval[1] < 0:
        conclusion = 'supporting_evidence'
        text = '本样本存在方向性探索证据，尚未经独立验证，不代表稳定或可交易规律。'
    else:
        conclusion = 'no_stable_pattern'
        text = '本次未发现足以认定稳定规律的证据；不等于效果为零。'
    return dict(schema_version='research_result_bundle_v1', execution_status='succeeded',
        conclusion_type=conclusion, validation_status='exploratory', summary=text,
        findings=[dict(metric_ref='result.json#/difference_pct', value=effect, unit='percentage_point', interval=interval)],
        sample_count=result['sample_count'], groups=groups,
        limitations=result.get('limitations', []) + ['No independent validation; direction does not establish causality'],
        charts=[dict(kind='group_counts', data_ref='result.json#/groups'),
                dict(kind='outcome_distribution', data_ref='samples.parquet'),
                dict(kind='effect_interval', data_ref='result.json#/interval_pct')])


def render_report(bundle, samples):
    """Render inert HTML with inline SVG from result assets, never executable JS."""
    esc = lambda x: html.escape(str(x))
    rows = ''.join('<tr><td>'+esc(g['stock_code'])+'</td><td>'+('放量' if g['event'] else '对照')+'</td><td>'+str(g['n'])+'</td><td>'+f"{g['mean_pct']:.4f}"+'</td></tr>' for g in bundle['groups'])
    distributions = []
    for event in (False, True):
        values = sorted(float(v) for v in samples.loc[samples.event == event, 'outcome'])
        if not values:
            continue
        # Empirical CDF shows every observation without bin-dependent claims.
        low = min(float(v) for v in samples.outcome); high = max(float(v) for v in samples.outcome)
        span = high - low or 1
        points = ' '.join(f'{40+480*(x-low)/span:.2f},{180-150*(i+1)/len(values):.2f}' for i,x in enumerate(values))
        color = '#b84640' if event else '#28796d'
        distributions.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2"/>')
    ticks = ''
    if len(samples):
        ticks = f'<text x="40" y="196" font-size="12">{float(samples.outcome.min()):.2f}%</text><text x="480" y="196" font-size="12">{float(samples.outcome.max()):.2f}%</text><text x="10" y="35" font-size="12">1.0</text><text x="10" y="180" font-size="12">0</text>'
    figure = '<svg role="img" aria-label="收益经验累积分布" viewBox="0 0 560 235"><rect width="560" height="235" fill="white"/><path d="M40 25V180H530" fill="none" stroke="#555"/>' + ''.join(distributions) + ticks + '<text x="40" y="225" font-size="13">收益%：绿=对照，红=放量；纵轴=累计比例</text></svg>'
    effect = bundle['findings'][0]
    interval = effect['interval']
    effect_chart = '<p>区间不可估计，未绘制。</p>'
    if interval is not None:
        lo, hi = min(interval[0], 0), max(interval[1], 0)
        span = hi-lo or 1
        pos = lambda x: 40+480*(x-lo)/span
        effect_chart = f'<svg role="img" aria-label="差异与探索区间" viewBox="0 0 560 100"><path d="M{pos(0)} 10V65" stroke="#aaa"/><path d="M{pos(interval[0])} 40H{pos(interval[1])}" stroke="#28796d" stroke-width="4"/><circle cx="{pos(effect["value"])}" cy="40" r="5" fill="#b84640"/><text x="20" y="90" font-size="13">区间[{interval[0]:.4f}, {interval[1]:.4f}]；差异={effect["value"]:.4f}个百分点</text></svg>'
    return '<!doctype html><html lang="zh"><meta charset="utf-8"><title>日频关联研究</title><style>body{font:16px system-ui;max-width:960px;margin:32px auto;padding:16px}td,th{padding:8px;border-bottom:1px solid #ddd}svg{width:100%;max-width:640px;display:block}</style><h1>日频成交量关联：事后探索</h1><p>' + esc(bundle['summary']) + '</p><p>计算成功；验证状态：exploratory。非因果、非净交易收益。</p><h2>样本与组别</h2><table><tr><th>股票</th><th>放量事件</th><th>数量</th><th>5日平均收益%</th></tr>' + rows + '</table><h2>收益分布</h2>' + figure + '<h2>等权差异与95%探索区间</h2>' + effect_chart + '<h2>限制</h2><ul>' + ''.join('<li>'+esc(x)+'</li>' for x in bundle['limitations']) + '</ul><details><summary>结构化结果与引用</summary><pre>' + esc(json.dumps(bundle, ensure_ascii=False, indent=2)) + '</pre></details></html>'

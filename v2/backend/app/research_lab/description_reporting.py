"""Inert, deterministic description report with no association-shaped placeholders."""
import html
import json

from .description import STATS,validate_result


def build_bundle(result):
    validate_result(result)
    valid=result['observation_count']>0
    return dict(schema_version='research_description_bundle_v1',method=result['method'],
        execution_status='succeeded',validation_status='exploratory',
        conclusion_type='descriptive_result' if valid else 'insufficient_conditions',
        summary='已完成所选范围的量比分布描述，不作收益或稳定规律判断。' if valid else '所选范围没有有效量比观测，统计量保留为空。',
        **{k:result[k] for k in ['definition_ref','scope','scope_ref','source_ref','sample_policy','unit',
            'quantile_interpolation','observation_count','coverage','statistics','limitations']},
        charts=[dict(kind='coverage_counts',data_ref='result.json#/coverage'),
            dict(kind='quantile_overview',data_ref='result.json#/statistics')])


def render_report(bundle):
    esc=lambda value:html.escape(str(value))
    fmt=lambda value:'无有效观测' if value is None else f'{value:.6g}'
    rows=''.join('<tr><td>'+esc(s['stock_code'])+'</td><td>'+str(s['n'])+'</td>'+''.join(
        '<td>'+fmt(s[k])+'</td>' for k in STATS)+'</tr>' for s in bundle['statistics'])
    height=60+len(bundle['coverage'])*38
    bars=[];quantiles=[]
    maximum=max(c['candidate_count'] for c in bundle['coverage'])
    high=max((s['max'] for s in bundle['statistics'] if s['n']),default=1.)
    for i,(c,s) in enumerate(zip(bundle['coverage'],bundle['statistics'])):
        y=28+i*38;offset=140
        bars.append(f'<text x="8" y="{y+13}">{esc(c["stock_code"])}</text>')
        for number,color in [(c['valid_count'],'#277b72'),(c['excluded']['insufficient_history'],'#a4adb5'),
                (c['excluded']['invalid_volume_window'],'#b85c50')]:
            width=430*number/maximum
            bars.append(f'<rect x="{offset:.3f}" y="{y}" width="{width:.3f}" height="18" fill="{color}"/>')
            offset+=width
        bars.append(f'<text x="585" y="{y+13}">有效 {c["valid_count"]} / {c["candidate_count"]}</text>')
        quantiles.append(f'<text x="8" y="{y+13}">{esc(s["stock_code"])}</text>')
        if s['n']:
            pos=lambda value:140+430*(value/high)
            quantiles.append(f'<path d="M{pos(s["min"]):.3f} {y+10}H{pos(s["max"]):.3f}" stroke="#7c8792"/>')
            quantiles.append(f'<path d="M{pos(s["q25"]):.3f} {y+10}H{pos(s["q75"]):.3f}" stroke="#277b72" stroke-width="8"/>')
            quantiles.append(f'<circle cx="{pos(s["median"]):.3f}" cy="{y+10}" r="4" fill="#b85c50"/>')
            quantiles.append(f'<text x="585" y="{y+13}">{fmt(s["min"])} — {fmt(s["max"])} 倍</text>')
        else:quantiles.append(f'<text x="140" y="{y+13}">无有效观测，不绘制分位值</text>')
    coverage=f'<svg id="coverage-counts" role="img" aria-label="有效与排除数量" viewBox="0 0 760 {height}">'+''.join(bars)+'</svg>'
    quantile=f'<svg id="quantile-overview" role="img" aria-label="量比分位概览" viewBox="0 0 760 {height}">'+''.join(quantiles)+'</svg>'
    source=bundle['source_ref'];scope=bundle['scope']
    excluded=''.join('<tr><td>'+esc(c['stock_code'])+'</td><td>'+str(c['candidate_count'])+'</td><td>'+str(c['valid_count'])+
        '</td><td>'+str(c['excluded']['insufficient_history'])+'</td><td>'+str(c['excluded']['invalid_volume_window'])+'</td></tr>' for c in bundle['coverage'])
    return ('<!doctype html><html lang="zh"><meta charset="utf-8"><title>量比分布描述</title><style>body{font:16px system-ui;max-width:1000px;margin:24px auto;padding:16px;overflow-wrap:anywhere}table{border-collapse:collapse}td,th{padding:8px;border-bottom:1px solid #ddd}svg{width:100%;display:block;font-size:12px}.table-wrap{overflow:auto}pre{white-space:pre-wrap}</style>'+
        '<h1>日频量比分布：事后描述</h1><p>'+esc(bundle['summary'])+'</p><h2>问题、范围与定义</h2><p>研究问题：所选股票在冻结区间的量比分布如何？</p><p>'+esc('、'.join(scope['symbols']))+' · '+esc(scope['calendar'][0])+' — '+esc(scope['calendar'][-1])+f' · {len(scope["calendar"])}日</p>'+
        '<p>当日成交量 / 此前20个交易日平均成交量（不含当日）。单位：倍数，2表示2倍，不是2%。仅在当日成交量最终形成后可观察。</p>'+
        '<h2>覆盖与排除</h2><p>绿：有效；灰：历史不足；红：成交量窗口无效。各项互斥，合计为候选日期数。</p>'+coverage+
        '<div class="table-wrap"><table><tr><th>股票</th><th>候选</th><th>有效</th><th>历史不足</th><th>无效量窗口</th></tr>'+excluded+'</table></div>'+
        '<h2>逐股统计（倍数）</h2><div class="table-wrap"><table><tr><th>股票</th><th>n</th><th>均值</th><th>中位数</th><th>最小</th><th>Q25</th><th>Q75</th><th>最大</th></tr>'+rows+'</table></div>'+
        '<h2>分位概览</h2><p>细线：最小至最大；粗线：Q25至Q75；点：中位数。线性插值，仅描述样本，不是置信区间。</p>'+quantile+
        '<h2>来源与时点</h2><p>快照SHA-256：'+esc(source['snapshot_sha256'])+'</p><p>执行代码指纹：'+esc(source['execution_code_ref'])+'</p><p>范围指纹：'+esc(bundle['scope_ref'])+'</p><p>可得时间声明：'+esc(source['availability'])+'</p>'+
        '<h2>限制</h2><ul>'+''.join('<li>'+esc(v)+'</li>' for v in bundle['limitations'])+'</ul><details><summary>结构化结果与引用</summary><pre>'+esc(json.dumps(bundle,ensure_ascii=False,indent=2))+'</pre></details></html>')

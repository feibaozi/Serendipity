"""Selected factual metadata and its local presentation."""
from html import escape


def selected_metadata(item, selection):
    names = {selection['symbol_field'], selection['date_field'], *selection['fields']}
    return dict(
        table_label=item.get('table_label', '未知'),
        logical_key=item.get('logical_key', '未知'),
        fields=[{key: field[key] for key in ('name', 'description', 'declared_type')
                 if key in field}
                for field in item.get('fields', []) if field.get('name') in names])


def plan_facts(plan):
    return dict(method=dict(files=list(plan['method']['files']), entrypoint='method.py:run(inputs, output_dir)'), outputs=plan['outputs'],
        resource_budgets=plan['resource_budgets'],
        inputs={alias:dict(selection=entry['selection'], columns=entry['columns'])
                for alias,entry in plan['dataset']['inputs'].items()},
        research_purpose=plan['research_purpose'], limitations=plan['limitations'])


def render_plan(plan):
    import base64
    import json
    facts=plan_facts(plan)
    trial=plan['synthetic_trial']
    code = ''.join('<h4>'+escape(name)+'</h4><pre>'+escape(base64.b64decode(value['data']).decode('utf-8', errors='replace'))+'</pre>'
                   for name, value in plan['method']['files'].items())
    return ('<h2>可执行研究计划</h2><p>'+escape(plan['research_purpose'])+'</p>'
        +'<h3>输入、实际程序与输出</h3><pre>'+escape(json.dumps(facts,ensure_ascii=False,indent=2))+'</pre>'
        +code+'<p>合成样例：'+escape(trial['status'])+'；执行自拟断言：'+escape(str(trial.get('assertions_run')))
        +'。仅证明本次样例；不等于完整研究或数据质量已验证。</p>'
        +'<p>研究数据与成果只读，Agent可读取分析。正式计算需要明确批准启动；当前会话不结项。</p>')


def render_result(directory, result):
    from urllib.parse import quote
    import pyarrow.parquet as pq
    sections = ['<h2>本地计算结果</h2>']
    root = directory / 'outputs' / result['plan_id']
    for artifact in result['artifacts']:
        path = root / artifact['path']
        if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink():
            raise ValueError('Invalid local result path')
        link = '/research/' + quote(directory.name, safe='') + '/artifacts/' + quote(artifact['path'], safe='')
        sections.append('<h3>'+escape(artifact['path'])+'</h3><a href="'+link+'">下载完整成果</a>')
        if path.suffix.lower() == '.parquet':
            reader = pq.ParquetFile(path)
            batch = next(reader.iter_batches(batch_size=1000), None)
            names = reader.schema_arrow.names
            sections.append('<table><tr>'+''.join('<th>'+escape(name)+'</th>' for name in names)+'</tr>')
            if batch is not None:
                sections.extend('<tr>'+''.join('<td>'+escape(str(row[name]))+'</td>' for name in names)+'</tr>' for row in batch.to_pylist())
            sections.append('</table><p>'+str(reader.metadata.num_rows)+'行；最多预览1000行。</p>')
        elif path.suffix.lower() in {'.txt', '.md', '.json', '.csv', '.tsv'}:
            sections.append('<pre>'+escape(path.read_text(encoding='utf-8', errors='replace')[:100000])+'</pre>')
    return ''.join(sections)+'<p>Agent可读取实际结果。执行成功不证明交易日历、因果关系或研究结论；当前会话保持开放。</p>'

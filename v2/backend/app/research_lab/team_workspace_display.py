"""Inspect a local team notebook. Run from v2/backend, for example:

python -m app.research_lab.team_workspace_display isolated.sqlite synthetic-t04
python -m app.research_lab.team_workspace_display isolated.sqlite synthetic-t04 --work WORK_ID
"""
import argparse
from contextlib import closing
from pathlib import Path
import sqlite3

from . import team_workspace as workspace, team_workspace_lead as lead


def display(path, project, *, work_id=None):
    uri = Path(path).resolve().as_uri() + '?mode=ro'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.execute('PRAGMA query_only=ON')
        db.execute('BEGIN')
        record = lead.reading(db, project)
        if record['head'] is None:
            raise ValueError('未找到该课题的公共记录')
        if work_id is not None and not any(e['work_id'] == work_id for e in record['entries']):
            raise ValueError('该课题没有此工作回执')
        detail = workspace.view(db, project) if work_id is not None else None

    lines = [f"课题：{project}　问题版本：{record['version']}", f"公共记录版本：{record['head']}",
             f"原题：{record['question']}", "公共事项："]
    for key, item in record['items'].items():
        pending = ' · 待复核' if item.get('needs_review') else ''
        kind = {'confirmed': '已确认范围', 'finding': '发现', 'open': '待核'}[item['kind']]
        lines.append(f"  {key} [{kind}{pending}] {item['text']}　来源：{', '.join(item['refs'])}")
    lines.append('工作回执：' if record['entries'] else '工作回执：暂无')
    for e in record['entries']:
        d = e['decision']
        outcome = f"{d['outcome']}：{d['reason']}" if d else '待负责人处置'
        lines.append(f"  {e['work_id']}  {e['role']} → {e['target']} [{e['status']}]  {outcome}")
        if d and d.get('delivery_decision'):
            label = {'keep_original':'保留原口径', 'side_by_side':'并列比较',
                     'ask_user':'待用户选择（未发送）'}[d['delivery_decision']]
            lines.append(f"    交付处置：{label}")
        if e['work_id'] != work_id:
            continue
        packet = detail['work'][work_id]['packet']
        review = workspace.delivery_review(detail['work'][work_id])
        if review:
            contract, change = review['delivery_contract'], review['delivery_change']
            origin = {'user_confirmed':'用户已确认', 'lead_proposed':'负责人建议'}[contract['source']]
            lines.extend([f"    派工时主交付（{origin}）：{contract['text']}",
                          f"    方法专员声明：{change['type']}；{change['reason']}"])
        lines.extend([f"    派工：{packet['assignment']}", f"    派工时：{packet['item']['text']}",
                      f"    角色建议：{e['proposal']}", f"    回执引用：{', '.join(e['refs'])}"])
        if d and d['outcome'] == 'adopt':
            lines.append(f"    当时采纳文本：{d['text']}")
        lines.append(f"    当前公共文本：{record['items'][e['target']]['text']}")
        for ref, text in packet['materials'].items():
            version = packet['material_versions'][ref]
            lines.append(f"    派工来源 {ref} [{version}]：{text}")
            if detail['source_versions'][ref] != version:
                lines.append(f"    当前来源 {ref} [{detail['source_versions'][ref]}]：{detail['sources'][ref]}")
    return '\n'.join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description='只读查看指定课题的隔离工作记录',
                                     epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('database', type=Path, help='已有隔离 SQLite 文件')
    parser.add_argument('project', help='课题 ID')
    parser.add_argument('--work', metavar='WORK_ID', help='展开一条回执，复查派工与当前记录')
    args = parser.parse_args(argv)
    try:
        print(display(args.database, args.project, work_id=args.work))
    except (ValueError, sqlite3.Error, OSError) as exc:
        parser.exit(1, f'无法读取：{exc}\n')


if __name__ == '__main__':
    main()

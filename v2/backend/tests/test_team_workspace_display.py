from contextlib import closing
import sqlite3

import pytest

from app.research_lab import team_workspace as ws, team_workspace_display as cli


def test_cli_summary_and_historical_diff(tmp_path, capsys):
    path = tmp_path / 'isolated #1.sqlite'
    with closing(sqlite3.connect(path)) as db, db:
        ws.initialize(db)
        item = dict(kind='open', text='initial gap', refs=['manual'])
        for project in ('example', 'other'):
            ws.seed(db, project, 'q1', 'question for ' + project,
                    {'manual': 'first edition'}, {'gap': item})
        task = ws.task(db, 'example', 'data', 'gap', ['manual'], 'check edition')
        receipt = ws.submit(db, task, {}, refs=['manual'], proposal='role wording')
        wid = receipt['id']
        head = ws.decide(db, 'example', parent=ws.view(db, 'example')['head'], work_id=wid,
                         outcome='adopt', reason='checked evidence', text='accepted wording', kind='finding')
        ws.correct_source(db, 'example', parent=head, ref='manual', value='second edition', reason='revision')
        task = ws.task(db, 'example', 'method', 'gap', ['manual'], 'recheck')
        ws.submit(db, task, {}, refs=['manual'], proposal='not yet reviewed')
    before = path.read_bytes()
    cli.main([str(path), 'example'])
    summary = capsys.readouterr().out
    for text in ('q1', 'question for example', 'manual', '待复核', '待负责人处置', wid,
                 'accepted wording', 'checked evidence', 'data', 'method'):
        assert text in summary
    assert 'role wording' not in summary and 'question for other' not in summary
    cli.main([str(path), 'example', '--work', wid])
    detail = capsys.readouterr().out
    for text in ('initial gap', 'role wording', '当时采纳文本：accepted wording',
                 'first edition', 'second edition', 'check edition'):
        assert text in detail
    with pytest.raises(ValueError, match='工作回执'):
        cli.display(path, 'other', work_id=wid)
    with pytest.raises(ValueError, match='未找到'):
        cli.display(path, 'missing')
    assert path.read_bytes() == before and list(tmp_path.iterdir()) == [path]


def test_no_creation_or_initialization(tmp_path):
    path = tmp_path / 'empty.sqlite'
    with pytest.raises(sqlite3.OperationalError):
        cli.display(path, 'p')
    assert not path.exists()
    path.touch()
    with pytest.raises(sqlite3.OperationalError):
        cli.display(path, 'p')
    assert path.read_bytes() == b'' and list(tmp_path.iterdir()) == [path]

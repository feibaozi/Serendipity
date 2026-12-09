"""An atomic temporary name must fit when its final Windows path fits."""
import json
import os

import pytest

from app.research_lab import execution


@pytest.mark.skipif(os.name != 'nt', reason='Windows path-length regression')
def test_atomic_json_does_not_append_a_uuid_to_a_long_final_name(tmp_path):
    name = 'd' * (230 - len(str(tmp_path)) - len('/value.json') - 1)
    destination = tmp_path / name / 'value.json'
    destination.parent.mkdir()
    assert len(str(destination)) == 230
    execution.write_json(destination, dict(result='complete'))
    assert json.loads(destination.read_text(encoding='utf8')) == dict(result='complete')
    assert list(destination.parent.iterdir()) == [destination]


def test_failed_atomic_replace_preserves_the_original_and_removes_the_temporary(tmp_path, monkeypatch):
    destination = tmp_path / 'value.json'
    execution.write_json(destination, dict(version=1))
    def denied(*args):
        raise OSError('Fixed replace failure')
    monkeypatch.setattr(execution.os, 'replace', denied)
    with pytest.raises(OSError, match='Fixed replace failure'):
        execution.write_json(destination, dict(version=2))
    assert json.loads(destination.read_text(encoding='utf8')) == dict(version=1)
    assert list(tmp_path.iterdir()) == [destination]

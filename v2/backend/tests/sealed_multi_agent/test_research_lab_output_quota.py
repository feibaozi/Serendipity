from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.research_lab.execution import _output_bytes


def test_quota_survives_atomic_stage_rename():
    temp = Mock()
    temp.stat.side_effect = FileNotFoundError("atomic rename completed")
    final = Mock()
    final.stat.return_value = SimpleNamespace(st_mode=0o100644, st_size=8192)
    folder = Mock()
    folder.stat.return_value = SimpleNamespace(st_mode=0o040755, st_size=4096)
    output = Mock()
    output.rglob.return_value = [temp, final, folder]
    assert _output_bytes(output) == 8192


def test_quota_does_not_hide_unreadable_paths():
    path = Mock()
    path.stat.side_effect = PermissionError("cannot verify quota")
    output = Mock()
    output.rglob.return_value = [path]
    with pytest.raises(PermissionError):
        _output_bytes(output)

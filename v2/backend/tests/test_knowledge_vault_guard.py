from pathlib import Path

import pytest

from app.knowledge.affected_pages import _vault_root as affected_vault_root
from app.knowledge.change_set_repository import register_knowledge_change_set
from app.knowledge.knowledge_patch import _vault_root as patch_vault_root
from app.knowledge.knowledge_rollback import _vault_root as rollback_vault_root
from app.knowledge.obsidian_impact_summary import _vault_root as impact_vault_root
from app.knowledge.obsidian_source import export_obsidian_source
from app.knowledge.vault_guard import assert_managed_vault_path, assert_not_personal_vault_path
from app.knowledge.vault_lint import _vault_root as lint_vault_root


@pytest.mark.parametrize(
    "blocked_path",
    [
        r"D:/个人知识库",
        r"D:\个人知识库",
        r"d:/个人知识库/分区/Serendipity",
        r"D:\个人知识库\入口区\Serendipity",
    ],
)
def test_blocks_personal_main_vault_paths(blocked_path):
    with pytest.raises(ValueError, match="personal main vault"):
        assert_not_personal_vault_path(blocked_path)
    with pytest.raises(ValueError, match="personal main vault"):
        assert_managed_vault_path(blocked_path)
    with pytest.raises(ValueError, match="personal main vault"):
        patch_vault_root(blocked_path)
    with pytest.raises(ValueError, match="personal main vault"):
        affected_vault_root(blocked_path)
    with pytest.raises(ValueError, match="personal main vault"):
        rollback_vault_root(blocked_path)
    with pytest.raises(ValueError, match="personal main vault"):
        impact_vault_root(blocked_path)
    with pytest.raises(ValueError, match="personal main vault"):
        lint_vault_root(blocked_path)
    with pytest.raises(ValueError, match="personal main vault"):
        export_obsidian_source(relation_id="rel_dummy", vault_path=blocked_path)


def test_blocks_private_directory_and_partitioned_personal_vault(tmp_path):
    private_dir = tmp_path / "vault" / "private"
    private_dir.mkdir(parents=True)
    with pytest.raises(ValueError, match="private"):
        assert_managed_vault_path(private_dir)

    partitioned = tmp_path / "partitioned_personal_vault"
    (partitioned / "入口区").mkdir(parents=True)
    (partitioned / "vault.json").write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="partitioned personal knowledge vault"):
        assert_managed_vault_path(partitioned)


def test_allows_ordinary_managed_vault_directory(tmp_path):
    managed = tmp_path / "managed_vault"
    (managed / "01_Sources").mkdir(parents=True)
    assert assert_managed_vault_path(managed) == managed.resolve()
    assert patch_vault_root(str(managed)) == managed.resolve()


def test_register_change_set_blocks_personal_main_vault():
    preview = {
        "change_set_id": "kb_test_guard",
        "status": "previewed",
        "operations": [{"operation_id": "op1", "relative_path": "index.md", "action": "update"}],
    }
    with pytest.raises(ValueError, match="personal main vault"):
        register_knowledge_change_set(preview, r"D:\个人知识库")

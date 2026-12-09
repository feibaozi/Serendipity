"""Path guardrail preventing legacy managed-vault exporters from targeting the personal main vault."""

from __future__ import annotations

import os
from pathlib import Path

_BLOCKED_PERSONAL_MAIN_VAULTS = (Path("D:/个人知识库"),)


def _norm(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


def assert_not_personal_vault_path(vault_path: str | Path) -> Path:
    """Reject paths pointing to the personal main vault or any private directory without requiring disk existence."""
    raw = Path(str(vault_path or "").strip()).expanduser()
    if not raw.is_absolute():
        raise ValueError("vault_path must be an absolute path")

    candidate_norm = _norm(raw)
    for blocked in _BLOCKED_PERSONAL_MAIN_VAULTS:
        blocked_norm = _norm(blocked)
        if candidate_norm == blocked_norm or candidate_norm.startswith(blocked_norm + os.sep):
            raise ValueError(
                "legacy managed knowledge exporter must not target personal main vault (D:/个人知识库); "
                "use scripts.obsidian_market instead"
            )

    if any(part.lower() == "private" for part in raw.parts):
        raise ValueError("vault_path must not target a private directory")

    return raw


def assert_managed_vault_path(vault_path: str | Path) -> Path:
    """Validate that a legacy managed-vault path does not point to the personal main vault or private area."""
    raw = assert_not_personal_vault_path(vault_path)

    if not raw.exists() or not raw.is_dir():
        raise ValueError("vault_path must be an existing directory")

    resolved = raw.resolve()
    resolved_norm = _norm(resolved)
    for blocked in _BLOCKED_PERSONAL_MAIN_VAULTS:
        blocked_resolved = blocked.resolve() if blocked.exists() else blocked
        blocked_norm = _norm(blocked_resolved)
        if resolved_norm == blocked_norm or resolved_norm.startswith(blocked_norm + os.sep):
            raise ValueError(
                "legacy managed knowledge exporter must not target personal main vault (D:/个人知识库); "
                "use scripts.obsidian_market instead"
            )

    if any(part.lower() == "private" for part in resolved.parts):
        raise ValueError("vault_path must not target a private directory")

    if (resolved / "vault.json").is_file() and (
        (resolved / "入口区").is_dir() or (resolved / "分区").is_dir()
    ):
        raise ValueError(
            "legacy managed knowledge exporter must not target a partitioned personal knowledge vault; "
            "use scripts.obsidian_market instead"
        )

    return resolved

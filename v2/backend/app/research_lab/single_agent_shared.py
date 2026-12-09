"""Shared ordinary research files and deterministic caches."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4] / 'data/single_agent/shared'


def library():
    root = ROOT / 'library'
    for name in ('data-notes', 'methods'):
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def cache():
    return ROOT / 'cache'

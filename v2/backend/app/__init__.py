"""Serendipity V2 backend package."""
import sys
from pathlib import Path

# Shared core modules must resolve identically in workers and standalone tests.
_root = str(Path(__file__).resolve().parents[3])
if _root not in sys.path:
    sys.path.insert(0, _root)

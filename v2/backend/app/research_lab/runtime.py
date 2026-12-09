"""Fail before a research worker claims work when its SDK is not deployed."""
from functools import lru_cache
from importlib import import_module, metadata
import json
import os
import sys


class ResearchRuntimeUnavailable(RuntimeError):
    """A deployment failure, never a role decision or research rejection."""


@lru_cache(maxsize=1)
def require_runtime():
    # Research material may only reach its explicitly authorized model transport.
    os.environ['LANGSMITH_TRACING'] = 'false'
    os.environ['LANGCHAIN_TRACING_V2'] = 'false'
    expected = {'deepagents': '0.7.43', 'langchain': '1.5.2', 'langgraph': '1.2.24',
                'langgraph-checkpoint-sqlite': '3.1.3', 'pydantic': '2.13.4', 'pyarrow': '24.0.0'}
    try:
        for package, version in expected.items():
            if metadata.version(package) != version:
                raise ImportError(f'{package} must be {version}')
        imports = [('langchain.tools', 'ToolRuntime'), ('deepagents', 'create_deep_agent'),
                   ('deepagents.backends', 'StateBackend'), ('langgraph.checkpoint.sqlite', 'SqliteSaver')]
        for module, name in imports:
            getattr(import_module(module), name)
        import_module('app.research_lab.method_harness')
    except (ImportError, AttributeError, metadata.PackageNotFoundError) as error:
        raise ResearchRuntimeUnavailable(
            'Research SDK deployment blocked before claim/send. Install v2/backend/requirements-research.txt '
            'into the project .venv and use start_research_lab.ps1. ' + str(error)) from error
    return {'executable': sys.executable, 'pydantic': metadata.version('pydantic'),
            'deepagents': metadata.version('deepagents')}


if __name__ == '__main__':
    print(json.dumps(require_runtime()))

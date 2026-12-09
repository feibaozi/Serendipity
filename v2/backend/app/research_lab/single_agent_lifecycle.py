"""Current artifact checks and loaded implementation identity."""
import hashlib
import json
from pathlib import Path
from .single_agent_execution import current_review


def implementation_version():
    root = Path(__file__).parent
    paths = sorted(root.glob('single_agent*.py')) + [root / 'method_harness.py']
    return hashlib.sha256(b''.join(path.name.encode() + path.read_bytes()
                                   for path in paths)).hexdigest()


LOADED_VERSION = implementation_version()


def diagnostic(directory):
    plan_path = directory / 'plan.json'
    if plan_path.exists():
        plan = json.loads(plan_path.read_text(encoding='utf-8'))
        identity = plan['plan_id']
        execution_path = directory / ('execution-' + identity + '.json')
        if execution_path.exists():
            execution = json.loads(execution_path.read_text(encoding='utf-8'))
            if execution.get('state') == 'succeeded':
                if current_review(directory) is None:
                    return '正式执行已成功，当前缺少成果结构核对。请调用 review_execution；这不代表独立算法验证。'
        return None
    return None

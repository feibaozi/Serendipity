"""Approved Python execution: read-only input copies and saved results."""
import base64
import hashlib
import json
import os
from pathlib import Path

from . import single_agent_dataset as datasets
from .execution import write_json
from .planning import seal
from .method_sandbox import DockerSandbox, SandboxLimits, connect_local_engine
from .single_agent_project import Project, put_tree, tree, _text


def publish(directory, project, dataset_handle, research_purpose, limitations):
    method, trial = project.sync(), project.current_trial()
    if not research_purpose.strip() or method is None or trial is None:
        raise ValueError('Current Python method needs a successful synthetic trial and research purpose')
    dataset = datasets.read(directory, dataset_handle)
    if set(dataset['inputs']) != set(trial['inputs']):
        raise ValueError('Prepared dataset aliases must match the successful synthetic trial')
    plan = dict(method=method, dataset_handle=dataset_handle, dataset=dataset,
        runtime=project.environment, resource_budgets=vars(project.backend.limits), research_purpose=research_purpose, limitations=limitations,
        outputs=trial['response']['output_files'], synthetic_trial={key: trial['response'][key]
            for key in ('status', 'sample_scope', 'assertions_run')}, source_version=dataset['source_version'])
    plan['plan_id'] = seal(plan)
    write_json(Path(directory) / 'plan.json', plan)
    return dict(status='awaiting_review', plan_id=plan['plan_id'], formal_execution_authorized=False)


def read_plan(directory):
    plan = json.loads((Path(directory) / 'plan.json').read_text(encoding='utf-8'))
    if plan.get('plan_id') != seal({key: value for key, value in plan.items() if key != 'plan_id'}):
        raise ValueError('Plan changed; review current version')
    return plan


def plan_current(directory, plan):
    path = Path(directory) / 'method.json'
    current = json.loads(path.read_text(encoding='utf-8')) if path.is_file() else None
    return current is not None and current['version'] == plan['method']['version']


def execute(directory, plan_id, *, approved, start, client=None):
    if approved is not True or start is not True:
        raise PermissionError('Approve this plan and explicitly authorize start')
    directory = Path(directory)
    plan = read_plan(directory)
    if plan['plan_id'] != plan_id or not plan_current(directory, plan):
        raise ValueError('Current method or plan changed; review current version')
    path = directory / ('execution-' + plan_id + '.json')
    if path.exists():
        previous = json.loads(path.read_text(encoding='utf-8'))
        if previous['state'] == 'succeeded': return previous
        raise RuntimeError('Original execution incomplete; reconcile before retrying')
    owned_client = client is None
    client = client or connect_local_engine()
    private = None
    try:
        project = Project(directory, client, plan['runtime'])
        if project.sync()['version'] != plan['method']['version']:
            raise ValueError('Current code changed; submit current plan')
        if datasets.read(directory, plan['dataset_handle']) != plan['dataset']:
            raise ValueError('Plan input changed')
        with path.open('x', encoding='utf-8') as stream:
            json.dump(dict(state='running', plan_id=plan_id, approved=True, start=True), stream)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            inputs = datasets.materialize(directory, plan['dataset_handle'])
            copy_root = directory / 'datasets' / (plan['dataset_handle'] + '-files')
            if any(not value.resolve().is_relative_to(copy_root.resolve()) for value in inputs.values()):
                raise ValueError('Only the current derived input copy may enter private execution')
            private = DockerSandbox(client, plan['method']['image_id'], read_only_inputs=copy_root,
                                    limits=SandboxLimits(**plan['resource_budgets']))
            put_tree(private, '/workspace/method', plan['method']['files'])
            mapping = {alias: '/inputs/' + value.relative_to(copy_root).as_posix() for alias, value in inputs.items()}
            runner = '''from pathlib import Path
import json, sys
sys.path.insert(0, '/workspace/method')
output_dir = '/workspace/output'
Path(output_dir).mkdir()
from method import run
run(json.loads(Path('/workspace/inputs.json').read_text()), output_dir)
Path('/workspace/completed.json').write_text('completed')
'''
            put_tree(private, '/workspace', {'runner.py': _text(runner), 'inputs.json': _text(json.dumps(mapping))})
            outcome = private.execute('python /workspace/runner.py')
            (directory / ('execution-log-' + plan_id + '.txt')).write_text(outcome.output, encoding='utf-8')
            if outcome.exit_code != 0:
                raise RuntimeError('Private execution failed; diagnostic is available only on the local page')
            completed = private.download_files(['/workspace/completed.json'])[0]
            if completed.content != b'completed': raise RuntimeError('Private execution completion is unconfirmed')
            files = tree(private, '/workspace/output')
            if not files: raise ValueError('Method produced no result files')
            output_root = directory / 'outputs' / plan_id
            output_root.mkdir(parents=True, exist_ok=False)
            artifacts = []
            for name, value in files.items():
                relative = name.removeprefix('output/')
                target = output_root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                content = base64.b64decode(value['data'], validate=True)
                target.write_bytes(content)
                artifacts.append(dict(path=relative, bytes=len(content), sha256=hashlib.sha256(content).hexdigest()))
            record = dict(state='succeeded', plan_id=plan_id, approved=True, start=True,
                inputs=list(inputs), method_version=plan['method']['version'], artifacts=artifacts)
            write_json(path, record)
            return record
        except Exception as error:
            write_json(path, dict(state='failed', plan_id=plan_id, error=type(error).__name__, approved=True, start=True))
            raise
    finally:
        if private is not None: private.close()
        if owned_client: client.close()


def review_inputs(directory):
    """Current local files only: no source values or algorithm recomputation."""
    directory = Path(directory)
    plan = read_plan(directory)
    identity = plan['plan_id']
    record = json.loads((directory / ('execution-' + identity + '.json')).read_text(encoding='utf-8'))
    if record['state'] != 'succeeded': raise ValueError('Execution has not succeeded')
    for artifact in record['artifacts']:
        path = directory / 'outputs' / identity / artifact['path']
        if (not path.resolve().is_relative_to((directory / 'outputs' / identity).resolve()) or path.is_symlink()
                or hashlib.sha256(path.read_bytes()).hexdigest() != artifact['sha256']):
            raise ValueError('Saved result changed')
    return plan, record, seal(record)


def current_review(directory):
    plan, _, binding = review_inputs(directory)
    path = Path(directory) / ('review-' + plan['plan_id'] + '.json')
    if path.exists():
        proof = json.loads(path.read_text(encoding='utf-8'))
        if proof.get('binding') == binding and proof.get('passed') is True: return proof
    return None


def review(directory):
    plan, record, binding = review_inputs(directory)
    previous = current_review(directory)
    if previous is not None: return dict(previous, reused=True)
    checks = dict(input_aliases=set(record['inputs']) == set(plan['dataset']['inputs']),
        approved_code=record['method_version'] == plan['method']['version'],
        saved_output_integrity=bool(record['artifacts']))
    proof = dict(plan_id=plan['plan_id'], binding=binding, checks=checks, passed=all(checks.values()),
        verification='local saved-output integrity and approved-code checks; no algorithm recomputation',
        calendar_verified=False, closed=False)
    write_json(Path(directory) / ('review-' + plan['plan_id'] + '.json'), proof)
    return proof

"""Current synthetic Python project, isolated trials and reusable current evidence."""
import base64
import io
import json
from pathlib import Path, PurePosixPath
import shlex
import tarfile

from docker.errors import NotFound

from .execution import write_json
from .planning import seal
from .method_sandbox import DockerSandbox
from . import single_agent_shared as shared


RUNTIME_FILE = Path(__file__).resolve().parents[2] / 'research-runtime/image.json'


def environment():
    return json.loads(RUNTIME_FILE.read_text(encoding='utf-8'))


def _workspace_path(path):
    target = PurePosixPath(path)
    if not target.is_absolute():
        target = PurePosixPath('/workspace') / target
    if (not path or '\x00' in path or '\\' in path or '..' in target.parts or len(target.parts) < 3
            or target.parts[1] not in {'workspace', 'tmp'}):
        raise ValueError('Use a file under /workspace/ or /tmp/; relative paths start at /workspace. Parent traversal is not allowed')
    return target


def tree(sandbox, path):
    """Copy a bounded ordinary-file tree, using the native command working directory."""
    target = _workspace_path(path)
    try:
        stream, _ = sandbox.container.get_archive(str(target), chunk_size=65536)
    except NotFound as error:
        sandbox.container.reload()  # A lost container is a runtime fault, not a missing user file.
        raise FileNotFoundError(f'Workspace path not found: {target}') from error
    data = bytearray()
    try:
        for chunk in stream:
            if len(data) + len(chunk) > sandbox.limits.output_bytes + 65536:
                raise ValueError('Project transfer exceeds its byte budget')
            data.extend(chunk)
    finally:
        if hasattr(stream, 'close'):
            stream.close()
    files = {}
    total = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:') as archive:
        for member in archive:
            name = PurePosixPath(member.name)
            if (name.is_absolute() or '..' in name.parts or not name.parts
                    or name.parts[0] != target.name):
                raise ValueError('Archive escaped the requested synthetic tree')
            if member.isdir():
                continue
            if not member.isreg():
                raise ValueError('Project files cannot be links or devices')
            total += member.size
            if total > sandbox.limits.output_bytes:
                raise ValueError('Project files exceed their byte budget')
            files[str(name)] = dict(data=base64.b64encode(archive.extractfile(member).read()).decode('ascii'),
                                    mode=member.mode & 0o777)
    return files


def put_tree(sandbox, root, files):
    result = sandbox.execute('mkdir -p -- ' + shlex.quote(root))
    if result.exit_code != 0:
        raise RuntimeError('Synthetic workspace directory could not be prepared')
    data = io.BytesIO()
    directories = set()
    total = 0
    with tarfile.open(fileobj=data, mode='w') as archive:
        for filename, value in sorted(files.items()):
            name = PurePosixPath(filename)
            if name.is_absolute() or '..' in name.parts:
                raise ValueError('Project path must stay within its destination')
            for parent in reversed(name.parents):
                if str(parent) != '.' and str(parent) not in directories:
                    member = tarfile.TarInfo(str(parent))
                    member.type, member.mode, member.uid, member.gid = tarfile.DIRTYPE, 0o700, 1000, 1000
                    archive.addfile(member)
                    directories.add(str(parent))
            content = base64.b64decode(value['data'], validate=True)
            total += len(content)
            if total > sandbox.limits.output_bytes:
                raise ValueError('Project transfer exceeds its byte budget')
            member = tarfile.TarInfo(str(name))
            member.size, member.mode, member.uid, member.gid = len(content), value['mode'] & 0o777, 1000, 1000
            archive.addfile(member, io.BytesIO(content))
    if not sandbox.container.put_archive(root, data.getvalue()):
        raise RuntimeError('Synthetic project transfer failed')


def _text(value):
    return dict(data=base64.b64encode(value.encode('utf-8')).decode('ascii'), mode=0o600)


class Project:
    def __init__(self, directory, client, runtime):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.client, self.environment = client, runtime
        state_path = self.directory / 'workspace.json'
        state = json.loads(state_path.read_text(encoding='utf-8')) if state_path.exists() else {}
        for name in ('datasets', 'outputs', 'context'):
            (self.directory / name).mkdir(exist_ok=True)
        self.backend = DockerSandbox(client, runtime['image_id'], container_id=state.get('container_id'),
            read_only_results=self.directory / 'outputs', read_only_context=self.directory / 'context',
            library=shared.library())
        if not state:
            try:
                result = self.backend.execute('mkdir -p /workspace/method /workspace/samples')
                if result.exit_code != 0:
                    raise RuntimeError('Synthetic project initialization failed')
                write_json(state_path, dict(container_id=self.backend.id))
            except Exception:
                self.backend.close()
                raise

    def dispose(self):
        self.backend.close()
        path = self.directory / 'workspace.json'
        if path.exists() and json.loads(path.read_text(encoding='utf-8'))['container_id'] == self.backend.id:
            path.unlink()

    def current_method(self):
        files = {name.removeprefix('method/'): value
                 for name, value in tree(self.backend, '/workspace/method').items()
                 if '__pycache__' not in PurePosixPath(name).parts and not name.endswith('.pyc')}
        if 'method.py' not in files:
            return None
        body = dict(image_id=self.backend.image_id, files=files)
        return dict(body, version=seal(body))

    def current_trial(self):
        path = self.directory / 'trial.json'
        current = self.current_method()
        if not path.exists() or current is None:
            return None
        trial = json.loads(path.read_text(encoding='utf-8'))
        return trial if (trial['method_version'] == current['version']
                         and trial['response']['status'] == 'passed') else None

    def _expose_outputs(self, files):
        result = self.backend.execute('rm -rf -- /workspace/trial-output')
        if result.exit_code != 0:
            raise RuntimeError('Previous synthetic trial outputs could not be replaced')
        put_tree(self.backend, '/workspace/trial-output', files)

    def sync(self):
        """Publish current code automatically, without Agent bookkeeping."""
        method = self.current_method()
        write_json(self.directory / 'method.json', method)
        return method

    def trial(self, inputs, assertions=None):
        method = self.current_method()
        if method is None:
            raise ValueError('Write /workspace/method/method.py defining run(inputs, output_dir) first')
        if not isinstance(inputs, dict) or not inputs or any(not isinstance(k, str) or not k for k in inputs):
            raise ValueError('Synthetic inputs map nonempty aliases to workspace files or directories')
        inputs = {alias: str(_workspace_path(path)) for alias, path in inputs.items()}
        assertions = str(_workspace_path(assertions)) if assertions is not None else None
        samples = {alias: tree(self.backend, inputs[alias]) for alias in sorted(inputs)}
        checks = tree(self.backend, assertions) if assertions else {}
        if assertions and PurePosixPath(assertions).name not in checks:
            raise ValueError('Assertions must name a synthetic Python file')
        request_id = seal(dict(method=method['version'], samples=samples, checks=checks))
        previous_path = self.directory / 'trial.json'
        cache_folder = shared.cache() / 'trials'
        cache_folder.mkdir(parents=True, exist_ok=True)
        cached_path = cache_folder / (request_id + '.json')
        for candidate in (previous_path, cached_path):
            if not candidate.exists():
                continue
            previous = json.loads(candidate.read_text(encoding='utf-8'))
            if previous['request_id'] == request_id and previous['response']['status'] == 'passed':
                self._expose_outputs(previous['outputs'])
                response = dict(previous['response'], reused=True, executed=False)
                write_json(previous_path, dict(previous, response=response))
                if not cached_path.exists():
                    write_json(cached_path, previous)
                return response
        self.sync()
        private = DockerSandbox(self.client, method['image_id'])
        try:
            put_tree(private, '/workspace/method', method['files'])
            mapping = {}
            for index, (alias, files) in enumerate(samples.items()):
                root = f'/workspace/inputs/{index}'
                put_tree(private, root, files)
                mapping[alias] = root + '/' + PurePosixPath(inputs[alias]).name
            if checks:
                put_tree(private, '/workspace/checks', checks)
            assertion_path = '/workspace/checks/' + PurePosixPath(assertions).name if assertions else None
            runner = """from pathlib import Path
import json, sys, runpy
sys.path.insert(0, '/workspace/method')
inputs = json.loads(Path('/workspace/inputs.json').read_text())
output_dir = '/workspace/output'
Path(output_dir).mkdir()
from method import run
run(inputs, output_dir)
assertions = json.loads(Path('/workspace/assertions.json').read_text())
if assertions:
    runpy.run_path(assertions, init_globals={'inputs': inputs, 'output_dir': output_dir})
Path('/workspace/completed.json').write_text('{"passed":true}')
"""
            put_tree(private, '/workspace', {'runner.py': _text(runner),
                'inputs.json': _text(json.dumps(mapping)), 'assertions.json': _text(json.dumps(assertion_path))})
            result = private.execute('python /workspace/runner.py')
            complete = private.download_files(['/workspace/completed.json'])[0] if result.exit_code == 0 else None
            output_files = (tree(private, '/workspace/output')
                            if result.exit_code not in {None, 124, 125} else {})
            outputs = {name.removeprefix('output/'): value for name, value in output_files.items()}
            passed = result.exit_code == 0 and complete is not None and complete.content is not None and bool(outputs)
            self._expose_outputs(outputs)
            response = dict(status='passed' if passed else 'failed', executed=True, reused=False,
                stdout=result.output, exit_code=result.exit_code, assertions_run=bool(assertions),
                output_files=['/workspace/trial-output/' + name for name in outputs],
                sample_scope='synthetic_only', formal_execution_authorized=False)
            if result.exit_code == 0 and not outputs:
                response['reason'] = 'Method must write result files under output_dir'
            record = dict(method_version=method['version'], inputs=list(inputs), request_id=request_id,
                          response=response, outputs=outputs)
            write_json(previous_path, record)
            if passed:
                write_json(cached_path, record)
            return response
        finally:
            private.close()

"""Linux research sandbox with read-only public data and result mounts."""
from dataclasses import dataclass
from contextlib import ExitStack
import io
import os
from pathlib import Path, PurePosixPath
import tarfile
import threading

from deepagents.backends.sandbox import BaseSandbox
from deepagents.backends.protocol import ExecuteResponse, FileDownloadResponse, FileUploadResponse


def connect_local_engine():
    """Connect explicitly to the local engine, rejecting remote endpoints first."""
    host = os.environ.get('DOCKER_HOST', '')
    if host and not host.startswith(('unix:///', 'npipe:////./pipe/')):
        raise ValueError('Use a local Unix socket or Windows named pipe, not a remote Docker Engine')
    import docker
    return docker.from_env()


@dataclass(frozen=True)
class SandboxLimits:
    memory_bytes: int = 2 * 1024**3
    workspace_bytes: int = 768 * 1024**2
    temporary_bytes: int = 128 * 1024**2
    output_bytes: int = 8 * 1024**2
    cpus: float = 2
    pids: int = 128
    timeout_seconds: float = 120

    def __post_init__(self):
        for value in vars(self).values():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 < value < float('inf'):
                raise ValueError('Sandbox resource budgets must be positive and finite')
        for name in ('memory_bytes', 'workspace_bytes', 'temporary_bytes', 'output_bytes', 'pids'):
            if type(getattr(self, name)) is not int:
                raise ValueError('Byte and process budgets must be integers')
        if self.workspace_bytes + self.temporary_bytes >= self.memory_bytes:
            raise ValueError('Writable tmpfs must leave memory available to the program')


def _transfer_path(path, *, writable=False):
    value = PurePosixPath(path)
    if ('\x00' in path or '\\' in path or '..' in value.parts
            or not value.is_absolute() or len(value.parts) < 3
            or value.parts[1] not in ({'workspace', 'tmp', 'library'} if writable else {'workspace', 'tmp', 'inputs', 'results', 'context', 'library'})):
        raise ValueError('File transfer requires a private workspace or tmp file')
    return value


def _mount_source(source):
    # Docker Desktop reports Windows bind sources using its Linux VM path.
    prefix = '/run/desktop/mnt/host/'
    if os.name == 'nt' and source.startswith(prefix):
        drive, tail = source[len(prefix):].split('/', 1)
        source = drive + ':/' + tail
    return Path(source).resolve()


class DockerSandbox(BaseSandbox):
    """An explicitly supplied Docker Engine, without a host-shell fallback."""

    def __init__(self, client, image: str, *, limits: SandboxLimits = SandboxLimits(),
                 container_id: str | None = None, read_only_inputs: Path | None = None,
                 read_only_results: Path | None = None, read_only_context: Path | None = None,
                 library: Path | None = None):
        self.bind_roots = {target: (path.resolve(), writable) for target, path, writable in
            (('/inputs', read_only_inputs, False), ('/results', read_only_results, False),
             ('/context', read_only_context, False),
             ('/library', library, True)) if path is not None}
        for path in (read_only_inputs, read_only_results, read_only_context, library):
            if path is not None and (not path.is_dir() or path.is_symlink()):
                raise ValueError('Read-only mount requires an existing ordinary directory')
        if client.info().get('OSType') != 'linux':
            raise ValueError('Research sandbox requires a Linux Docker Engine')
        self.client = client
        self.limits = limits
        self.image_id = client.images.get(image).id
        self._terminated = None
        self._termination_confirmed = False
        self._execution_lock = threading.Lock()
        self._cleanup = ExitStack()
        if container_id is not None:
            self.container, volumes = self._current_workspace(container_id)
            for volume in volumes:
                self._cleanup.callback(volume.remove)
            self._cleanup.callback(self.container.remove, force=True)
            return
        try:
            # Docker archive APIs reject read-only rootfs + HostConfig.Tmpfs.
            # Managed tmpfs volumes keep byte quotas and work with the native
            # copy APIs; they never bind a host directory into the container.
            volumes = {}
            for target, size in (('/workspace', limits.workspace_bytes), ('/tmp', limits.temporary_bytes)):
                volume = client.volumes.create(driver='local', driver_opts={
                    'type': 'tmpfs', 'device': 'tmpfs',
                    'o': f'nosuid,nodev,size={size},uid=1000,gid=1000,mode=0700'},
                    labels={'serendipity-purpose': 'research-method-workspace'})
                self._cleanup.callback(volume.remove)
                volumes[volume.name] = {'bind': target, 'mode': 'rw'}
            for target, (path, writable) in self.bind_roots.items():
                volumes[str(path)] = {'bind': target, 'mode': 'rw' if writable else 'ro'}
            self.container = client.containers.create(
                self.image_id, command=['sleep', 'infinity'], user='1000:1000',
                working_dir='/workspace', environment={'HOME': '/workspace', 'TMPDIR': '/tmp'},
                read_only=True, network_mode='none', cap_drop=['ALL'],
                security_opt=['no-new-privileges:true'], ipc_mode='none', init=True,
                mem_limit=limits.memory_bytes, memswap_limit=limits.memory_bytes,
                nano_cpus=int(limits.cpus * 1_000_000_000), pids_limit=limits.pids,
                volumes=volumes, log_config={'type': 'none'},
                labels={'serendipity-purpose': 'research-method-workspace'},
            )
            self._cleanup.callback(self.container.remove, force=True)
            self.container.start()
        except Exception:
            self._cleanup.close()
            raise

    def _current_workspace(self, identity):
        """Reopen only this runtime's current sandbox, without restart or fallback."""
        container = self.client.containers.get(identity)
        container.reload()
        config, host = container.attrs['Config'], container.attrs['HostConfig']
        expected = {'ReadonlyRootfs': True, 'NetworkMode': 'none', 'Privileged': False,
                    'IpcMode': 'none', 'Memory': self.limits.memory_bytes,
                    'MemorySwap': self.limits.memory_bytes,
                    'NanoCpus': int(self.limits.cpus * 1_000_000_000), 'PidsLimit': self.limits.pids}
        if (not container.attrs['State']['Running'] or config['Image'] != self.image_id
                or config.get('User') != '1000:1000'
                or config.get('Labels', {}).get('serendipity-purpose') != 'research-method-workspace'
                or any(host.get(key) != value for key, value in expected.items())
                or host.get('PidMode') == 'host' or host.get('Devices')
                or 'ALL' not in host.get('CapDrop', [])
                or 'no-new-privileges:true' not in host.get('SecurityOpt', [])):
            raise ValueError('Current synthetic workspace is stopped or its runtime permissions changed')
        mounts = container.attrs['Mounts']
        if (len(mounts) != 2 + len(self.bind_roots)
                or {m['Destination'] for m in mounts} != {'/workspace', '/tmp', *self.bind_roots}
                or any(m['Type'] != 'bind' or m.get('RW') is not self.bind_roots[m['Destination']][1]
                       or _mount_source(m['Source']) != self.bind_roots[m['Destination']][0]
                       for m in mounts if m['Destination'] in self.bind_roots)
                or any(m['Type'] != 'volume' for m in mounts
                       if m['Destination'] in {'/workspace', '/tmp'})):
            raise ValueError('Current workspace has unexpected mounts')
        volumes = []
        for mount in mounts:
            if mount['Destination'] in self.bind_roots:
                continue
            volume = self.client.volumes.get(mount['Name'])
            size = self.limits.workspace_bytes if mount['Destination'] == '/workspace' else self.limits.temporary_bytes
            expected_options = {'type': 'tmpfs', 'device': 'tmpfs',
                                'o': f'nosuid,nodev,size={size},uid=1000,gid=1000,mode=0700'}
            if (volume.attrs['Driver'] != 'local' or volume.attrs['Options'] != expected_options
                    or volume.attrs.get('Labels', {}).get('serendipity-purpose') != 'research-method-workspace'):
                raise ValueError('Current synthetic workspace volume permissions changed')
            volumes.append(volume)
        return container, volumes

    @property
    def id(self):
        return self.container.id

    def close(self):
        self._cleanup.close()

    def _terminate(self, reason):
        self._terminated = reason
        try:
            self.container.kill()
            self._termination_confirmed = True
        except Exception:
            # A failed kill is unknown, never permission to start another command.
            self._termination_confirmed = False

    def execute(self, command: str, *, timeout: int | None = None) -> ExecuteResponse:
        """Stream bounded output; a runaway command terminates its whole container.

        A terminated instance cannot execute further commands. Its volatile files
        are not advertised as preserved; the method lifecycle must save its
        current project before dispatching an actual trial.
        """
        with self._execution_lock:
            if self._terminated:
                state = 'terminated' if self._termination_confirmed else 'termination unconfirmed'
                return ExecuteResponse(output=f'Sandbox {state}: {self._terminated}; do not retry',
                                       exit_code=125 if self._termination_confirmed else None)
            duration = self.limits.timeout_seconds
            if timeout is not None:
                if type(timeout) is not int or timeout <= 0:
                    return ExecuteResponse(output='timeout must be a positive integer', exit_code=125)
                duration = min(duration, timeout)
            timer = threading.Timer(duration, self._terminate, args=('timeout',))
            timer.daemon = True
            output = bytearray()
            stream = None
            exit_code = 125
            diagnostic = None
            timer.start()
            try:
                created = self.client.api.exec_create(self.id, ['/bin/sh', '-c', command],
                    user='1000:1000', workdir='/workspace')
                stream = self.client.api.exec_start(created['Id'], stream=True)
                for chunk in stream:
                    remaining = self.limits.output_bytes - len(output)
                    output.extend(chunk[:remaining])
                    if len(chunk) > remaining:
                        self._terminate('output_limit')
                        break
                if not self._terminated:
                    exit_code = self.client.api.exec_inspect(created['Id'])['ExitCode']
            except Exception as error:
                # Never put SDK exceptions containing host endpoints in model input.
                diagnostic = f'Container transport failed: {type(error).__name__}'
                if not self._terminated:
                    self._terminate('transport_error')
            finally:
                timer.cancel()
                # The exec stream may close before Docker acknowledges kill.
                # Wait for this command's timer callback before reporting state.
                timer.join()
                if stream is not None and hasattr(stream, 'close'):
                    stream.close()
            if self._terminated:
                termination = (f'Sandbox terminated: {self._terminated}' if self._termination_confirmed
                               else f'Sandbox termination unconfirmed: {self._terminated}; do not retry')
                diagnostic = '\n'.join(part for part in (diagnostic, termination) if part)
                exit_code = (124 if self._terminated == 'timeout' else 125) if self._termination_confirmed else None
            text = output.decode('utf-8', errors='replace')
            if diagnostic:
                text += '\n' + diagnostic
            return ExecuteResponse(output=text, exit_code=exit_code,
                                   truncated=self._terminated == 'output_limit')

    def upload_files(self, files):
        responses = []
        for path, content in files:
            try:
                target = _transfer_path(path, writable=True)
                if len(content) > self.limits.output_bytes:
                    raise ValueError('File transfer exceeds byte budget')
                data = io.BytesIO()
                with tarfile.open(fileobj=data, mode='w') as archive:
                    member = tarfile.TarInfo(target.name)
                    member.size, member.mode, member.uid, member.gid = len(content), 0o600, 1000, 1000
                    archive.addfile(member, io.BytesIO(content))
                if not self.container.put_archive(str(target.parent), data.getvalue()):
                    raise ValueError('Container did not accept the file')
                response = FileUploadResponse(path=path)
            except Exception as error:
                response = FileUploadResponse(path=path, error=f'File transfer failed: {type(error).__name__}')
            responses.append(response)
        return responses

    def download_files(self, paths):
        responses = []
        for path in paths:
            try:
                target = _transfer_path(path)
                stream, _ = self.container.get_archive(str(target), chunk_size=65536)
                data = bytearray()
                try:
                    for chunk in stream:
                        if len(data) + len(chunk) > self.limits.output_bytes + 65536:
                            raise ValueError('File archive exceeds byte budget')
                        data.extend(chunk)
                finally:
                    if hasattr(stream, 'close'):
                        stream.close()
                with tarfile.open(fileobj=io.BytesIO(data), mode='r:') as archive:
                    members = archive.getmembers()
                    if (len(members) != 1 or not members[0].isreg()
                            or members[0].name != target.name
                            or members[0].size > self.limits.output_bytes):
                        raise ValueError('Expected one regular file within byte budget')
                    content = archive.extractfile(members[0]).read()
                response = FileDownloadResponse(path=path, content=content)
            except Exception as error:
                response = FileDownloadResponse(path=path, error=f'File transfer failed: {type(error).__name__}')
            responses.append(response)
        return responses

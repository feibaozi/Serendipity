"""Local Windows process transactions. OS releases the byte lock on process death."""
from contextlib import contextmanager
import errno
from functools import wraps
import os
if os.name == 'nt':
    import msvcrt
else:
    import fcntl
from pathlib import Path
import re
import threading
import time

_entries = {}
_registry_lock = threading.Lock()


@contextmanager
def zone_lock(root, name='zone'):
    if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,31}', name):
        raise ValueError('invalid_lock_name')
    # Delayed import avoids a delivery -> locking -> delivery import cycle.
    from scripts.obsidian_market.delivery import safe_path, check_write
    path = safe_path(root, f'state/locks/{name}.lock')
    check_write(path)
    key = os.path.normcase(str(Path(root).resolve())), name
    with _registry_lock:
        mutex, local = _entries.setdefault(key, (threading.RLock(), threading.local()))
    with mutex:
        if getattr(local, 'depth', 0):
            local.depth += 1
            try:
                yield
            finally:
                local.depth -= 1
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        path = safe_path(root, f'state/locks/{name}.lock')
        with path.open('a+b', buffering=0) as stream:
            if os.fstat(stream.fileno()).st_size == 0:
                stream.write(b'\0')
            while True:
                stream.seek(0)
                try:
                    if os.name == 'nt':
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK, getattr(errno, 'EWOULDBLOCK', errno.EAGAIN)) and getattr(error, 'winerror', None) not in (33, 36):
                        raise
                    time.sleep(.01)
            local.depth = 1
            try:
                yield
            finally:
                local.depth = 0
                stream.seek(0)
                if os.name == 'nt':
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def serialized(function):
    @wraps(function)
    def transaction(root, *args, **kwargs):
        with zone_lock(root):
            return function(root, *args, **kwargs)
    return transaction

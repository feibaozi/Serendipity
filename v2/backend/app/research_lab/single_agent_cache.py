"""Shared reuse of complete deterministic tool results."""
import json
from threading import Lock
from .execution import write_json
from .planning import seal


class ToolResults:
    lock = Lock()
    def __init__(self, directory):
        self.directory = directory

    def invoke(self, operation, parameters, version, authorize, compute):
        # Check present authority even on hits; no cached result grants read permission.
        authorize()
        normalized = dict(parameters)
        if normalized.get('symbols') is not None:
            normalized['symbols'] = sorted(set(normalized['symbols']))
        key = seal(dict(operation=operation, parameters=normalized, version=version))
        with self.lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            path = self.directory / (key + '.json')
            if path.is_file():
                cached = json.loads(path.read_text(encoding='utf-8'))
                self.record(operation, key, 'reused')
                return dict(cached, reused=True)
            value = compute()
            self.record(operation, key, 'executed')
            if value.get('status') in (None, 'available') and value.get('scan_complete', True):
                write_json(path, value)
            return value

    def record(self, operation, key, outcome):
        with (self.directory / 'events.jsonl').open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(dict(operation=operation, key=key, outcome=outcome))+'\n')

"""Independent, atomic source-file delivery. No V2 imports or target selection."""
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
import hashlib
import json
import os
from pathlib import Path, PureWindowsPath
import re
import sys
import stat
import uuid
from contextlib import contextmanager
from contextvars import ContextVar

if __package__ in (None, ''):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.obsidian_market.locking import serialized

TOKEN = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]{0,95}\Z')
KINDS = {'news', 'research', 'interval', 'notice', 'tool'}
REQUIRED = {'id', 'version', 'kind', 'zone', 'title', 'time', 'body', 'references', 'status', 'synthetic'}
_WRITE_SCOPE = ContextVar('vault_write_scope', default=None)


@contextmanager
def restrict_writes(root, allowed):
    token = _WRITE_SCOPE.set((Path(root).resolve(), tuple(allowed)))
    try:
        yield
    finally:
        _WRITE_SCOPE.reset(token)


def check_write(path):
    scope = _WRITE_SCOPE.get()
    if scope is None:
        return
    root, allowed = scope
    # vault.safe_path uses Windows extended-length paths; normalize the same
    # physical path before comparing it with the approved root.
    path = Path(str(path).removeprefix('\\\\?\\')).resolve()
    if not path.is_relative_to(root):
        raise SourceError('write_outside_approved_scope')
    relative = path.relative_to(root).as_posix()
    if not any(relative == item or (item.endswith('/') and relative.startswith(item)) for item in allowed):
        raise SourceError('write_outside_approved_scope')


class SourceError(ValueError):
    """Only fixed program-defined codes may appear in public rejection records."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _reparse(path):
    if path.is_symlink():
        return True
    return (os.name == 'nt' and path.exists()
            and bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def safe_path(root, relative):
    """Validate every path component before any content read/write."""
    root = Path(root).absolute()
    relative = str(relative).replace('\\', '/')
    if (not relative or Path(relative).is_absolute() or PureWindowsPath(relative).is_absolute()
            or ':' in relative or any(part in {'', '.', '..'} for part in relative.split('/'))):
        raise SourceError('path_outside_zone')
    for ancestor in [*reversed(root.parents), root]:
        if _reparse(ancestor):
            raise SourceError('reparse_path_forbidden')
    current = root
    for part in relative.split('/'):
        current = current / part
        if _reparse(current):
            raise SourceError('reparse_path_forbidden')
    if not current.resolve().is_relative_to(root.resolve()):
        raise SourceError('path_outside_zone')
    return current


def atomic_json(path, value):
    path = Path(path)
    check_write(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + '.' + uuid.uuid4().hex + '.part')
    try:
        with temp.open('x', encoding='utf-8', newline='\n') as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write('\n')
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def validate_material(material):
    if not isinstance(material, dict) or not REQUIRED.issubset(material):
        raise SourceError('source_fields_missing')
    if any(not isinstance(material[name], str) or not TOKEN.fullmatch(material[name])
           for name in ('id', 'version', 'zone')):
        raise SourceError('source_identity_invalid')
    if material['kind'] not in KINDS or material['status'] != 'succeeded':
        raise SourceError('source_not_deliverable')
    if (not isinstance(material['title'], str) or not material['title'].strip()
            or not isinstance(material['body'], str) or not material['body'].strip()
            or not isinstance(material['synthetic'], bool)):
        raise SourceError('source_content_invalid')
    timing = material.get('metadata', {}).get('publication_time', {})
    if timing.get('precision') == 'day':
        try:
            day = date.fromisoformat(material['time'])
            if material['time'] != day.isoformat() or timing['normalized'] != material['time']:
                raise ValueError('date_mismatch')
            if timing['source_timezone'] is None:
                if (timing.get('contract') != 'manual-source-date-v1'
                        or not isinstance(timing.get('evidence'), str) or not timing['evidence'].strip()
                        or timing.get('interval_start') is not None or timing.get('interval_end') is not None):
                    raise ValueError('unknown_timezone_has_no_instant_interval')
            else:
                start = datetime.combine(day, time(), ZoneInfo('Asia/Shanghai'))
                if (timing['source_timezone'] != 'Asia/Shanghai'
                        or timing['interval_start'] != start.isoformat()
                        or timing['interval_end'] != (start + timedelta(days=1)).isoformat()):
                    raise ValueError('interval_mismatch')
        except (ValueError, TypeError, KeyError):
            raise SourceError('source_day_precision_invalid') from None
    else:
        try:
            instant = datetime.fromisoformat(material['time'])
        except (ValueError, TypeError):
            raise SourceError('source_time_invalid') from None
        if instant.tzinfo is None:
            raise SourceError('source_timezone_required')
    if not isinstance(material['references'], list):
        raise SourceError('references_invalid')
    for reference in material['references']:
        if (not isinstance(reference, dict) or set(reference) != {'id', 'version'}
                or any(not isinstance(reference[name], str) or not TOKEN.fullmatch(reference[name])
                       for name in ('id', 'version'))):
            raise SourceError('reference_identity_invalid')
    return material


def encode_material(material):
    validate_material(material)
    metadata = {name: material[name] for name in sorted(REQUIRED - {'body'})}
    if 'metadata' in material:
        metadata['metadata'] = material['metadata']
    metadata['body_sha256'] = digest(material['body'])
    return ('<!-- market-source ' + json.dumps(metadata, ensure_ascii=False, sort_keys=True) + ' -->\n'
            + material['body'] + '\n<!-- complete -->\n')


def read_material(path):
    return read_material_text(Path(path).read_text(encoding='utf-8'))


def read_material_text(text):
    """Parse the exact text snapshot used for stability and review fingerprints."""
    header, separator, tail = text.partition('\n')
    if (not separator or not header.startswith('<!-- market-source ') or not header.endswith(' -->')
            or not tail.endswith('\n<!-- complete -->\n')):
        raise SourceError('source_incomplete')
    metadata = json.loads(header[len('<!-- market-source '):-len(' -->')])
    if not isinstance(metadata, dict):
        raise SourceError('source_metadata_invalid')
    body = tail[:-len('\n<!-- complete -->\n')]
    if metadata.get('body_sha256') != digest(body):
        raise SourceError('source_body_changed')
    result = {**metadata, 'body': body}
    validate_material(result)
    return result


@serialized
def publish(root, material):
    """One immutable item/version per file; retry never overwrites a different version."""
    content = encode_material(material)
    destination = safe_path(root, f'inbox/{material["id"]}--{material["version"]}.md')
    check_write(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        if destination.read_text(encoding='utf-8') != content:
            raise SourceError('version_collision')
        return destination
    temporary = safe_path(root, f'inbox/{destination.name}.{uuid.uuid4().hex}.part')
    try:
        with temporary.open('x', encoding='utf-8', newline='\n') as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        # Hard-link publication is atomic and cannot overwrite a concurrent publisher.
        try:
            os.link(temporary, destination)
        except FileExistsError:
            if destination.read_text(encoding='utf-8') != content:
                raise SourceError('version_collision')
    finally:
        temporary.unlink(missing_ok=True)
    return destination

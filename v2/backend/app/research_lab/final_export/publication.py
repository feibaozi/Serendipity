"""Local publication in an application-owned directory; readers never take a writer lock."""
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
from uuid import uuid4

from ..planning import canonical, seal


_KEY_FIELDS = ("project_id", "epoch", "receipt_hash", "format", "template_version")
_BINDING_FIELDS = {*_KEY_FIELDS, "manifest_hash"}
_REPORT = "report.html"
_RECEIPT = "receipt.json"


class RecoveryBusy(RuntimeError):
    pass


def _binding(value):
    if not isinstance(value, dict) or set(value) != _BINDING_FIELDS:
        raise ValueError("invalid export binding fields")
    b = value.copy()
    if (type(b["epoch"]) is not int or b["epoch"] < 0 or b["format"] != "html"
            or any(not isinstance(b[k], str) or not b[k].strip() for k in ("project_id", "template_version"))
            or any(not isinstance(b[k], str) or not re.fullmatch("[0-9a-f]{64}", b[k])
                   for k in ("manifest_hash", "receipt_hash"))):
        raise ValueError("invalid export binding")
    return b, seal({k: b[k] for k in _KEY_FIELDS})


def _plain(path, *, directory=False):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))
            or (not directory and info.st_nlink != 1)):
        raise ValueError(f"unsafe publication entry: {path.name}")
    return True


def _slot(root, key):
    root = Path(root)
    if ".." in root.parts:
        raise ValueError("invalid export root")
    root = root.absolute()
    if os.name == "nt":
        drive = root.drive.removeprefix("\\\\?\\")
        if not re.fullmatch("[A-Za-z]:", drive):
            raise ValueError("local export volume required")
        if not str(root).startswith("\\\\?\\"):
            root = Path("\\\\?\\" + str(root))
    slot = root / key
    # Do not resolve first: that would erase evidence of a junction in an ancestor.
    for path in (*reversed(slot.parents), slot):
        _plain(path, directory=True)
    return slot


def _receipt(binding, key, data, timestamp):
    receipt = dict(binding, export_key=key, report_sha256=hashlib.sha256(data).hexdigest(),
                   byte_count=len(data), published_at=timestamp)
    return dict(receipt, export_receipt_hash=seal(receipt))


def _bundle(folder, binding, key):
    if not _plain(folder, directory=True):
        return None
    if {p.name for p in folder.iterdir()} != {_REPORT, _RECEIPT}:
        raise ValueError("incomplete or unexpected published bundle")
    for name in (_RECEIPT, _REPORT):
        if not _plain(folder / name):
            raise ValueError("missing published file")
    raw = (folder / _RECEIPT).read_bytes()
    receipt = json.loads(raw.decode("utf-8"))
    report = (folder / _REPORT).read_bytes()
    if not isinstance(receipt, dict) or not isinstance(receipt.get("published_at"), str):
        raise ValueError("invalid export receipt")
    if datetime.fromisoformat(receipt["published_at"]).tzinfo is None:
        raise ValueError("publication timestamp requires timezone")
    expected = _receipt(binding, key, report, receipt["published_at"])
    if not report or raw != canonical(expected).encode("utf-8"):
        raise ValueError("export binding, receipt or report integrity conflict")
    return expected, report


def read_published(export_root, binding):
    b, key = _binding(binding)
    return _bundle(_slot(export_root, key) / "published", b, key)


def _has_stage(slot, binding):
    prefix = "stage-" + binding["manifest_hash"] + "-"
    found = False
    for entry in slot.iterdir():
        if entry.name.startswith("stage-") and _plain(entry, directory=True):
            if not entry.name.startswith(prefix):
                raise ValueError("staged manifest binding conflict")
            found = True
    return found


def publication_status(export_root, binding):
    b, key = _binding(binding)
    slot = _slot(export_root, key)
    final = slot / "published"
    if not _plain(slot, directory=True):
        return "unpublished", None
    existing = _bundle(final, b, key)
    if existing is not None:
        return "published", existing[0]
    staged = _has_stage(slot, b)
    # A writer may have renamed the stage while we were reading the directory.
    existing = _bundle(final, b, key)
    if existing is not None:
        return "published", existing[0]
    return ("pending_verification" if staged else "unpublished"), None


def _writer_connection(slot, *, existing_only, timeout=5):
    lock = slot / "writer.sqlite"
    present = _plain(lock)
    for suffix in ("-journal", "-shm", "-wal"):
        _plain(slot / (lock.name + suffix))
    if existing_only:
        if not present:
            raise ValueError("recovery lock unavailable")
        address = Path(str(lock).removeprefix("\\\\?\\")).as_uri()
        return sqlite3.connect(address+"?mode=rw", uri=True, timeout=timeout, isolation_level=None)
    return sqlite3.connect(lock, timeout=timeout, isolation_level=None)


def check_recovery(export_root, binding, verify):
    b, key = _binding(binding)
    slot = _slot(export_root, key)
    final = slot / "published"
    existing = _bundle(final, b, key)
    if existing is not None:
        return "published", existing[0]
    # This is an explicit operation, not a GET: probe the same writer lock
    # without initializing state, rendering or publishing anything.
    with closing(_writer_connection(slot, existing_only=True, timeout=0)) as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as ex:
            if ex.sqlite_errorcode in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise RecoveryBusy from ex
            raise
        existing = _bundle(final, b, key)
        if existing is not None:
            return "published", existing[0]
        if not _has_stage(slot, b):
            raise ValueError("no unpublished stage to recover")
        verify()
        return "recovery_ready", None


def _write(path, data):
    with path.open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())


def _sync_dir(path):
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def publish(export_root, binding, render, *, recover=False, prepare=None):
    b, key = _binding(binding)
    slot = _slot(export_root, key)
    final = slot / "published"
    existing = _bundle(final, b, key)
    if existing is not None:
        return existing
    if recover is True and not _plain(slot, directory=True):
        raise ValueError("no unpublished stage to recover")
    slot.mkdir(mode=0o700, parents=True, exist_ok=True)
    with closing(_writer_connection(slot, existing_only=recover is True or _has_stage(slot, b))) as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = _bundle(final, b, key)
        if existing is not None:
            return existing
        prefix = "stage-" + b["manifest_hash"] + "-"
        staged = _has_stage(slot, b)
        if staged and recover is not True:
            raise ValueError("unpublished stage requires explicit recovery")
        if not staged and recover is True:
            raise ValueError("no unpublished stage to recover")
        if prepare is not None:
            render = prepare()
        # Even a crash inside render leaves an unambiguous, manifest-bound stage.
        stage = slot / (prefix + uuid4().hex[:12])
        stage.mkdir(mode=0o700)
        data = render()
        if type(data) is not bytes or not data:
            raise ValueError("renderer must return nonempty report bytes")
        _slot(export_root, key)
        if not _plain(stage, directory=True):
            raise ValueError("export stage disappeared")
        receipt = _receipt(b, key, data, datetime.now(timezone.utc).isoformat())
        _write(stage / _REPORT, data)
        _write(stage / _RECEIPT, canonical(receipt).encode("utf-8"))
        if _bundle(stage, b, key) != (receipt, data):
            raise ValueError("staged output does not match rendered report")
        _sync_dir(stage)
        if _plain(final, directory=True):
            raise ValueError("published destination already exists")
        stage.rename(final)
        _sync_dir(slot)
        return receipt, data

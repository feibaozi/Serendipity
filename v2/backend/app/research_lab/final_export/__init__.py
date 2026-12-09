"""Project report service boundary; reads never initialize export storage."""
from pathlib import Path

from .publication import RecoveryBusy, check_recovery, publication_status, publish, read_published
from .report import collect, render, resolve


class EvidenceConflict(RuntimeError):
    pass


def _collect(root, locked, project, receipt_hash):
    try:
        return collect(root, locked, project, receipt_hash)
    except (OSError, ValueError, KeyError, TypeError) as ex:
        raise EvidenceConflict from ex


def read_export(root, project, receipt_hash, format, template_version):
    _, binding = resolve(root, project, receipt_hash, format, template_version)
    return read_published(Path(root)/'final_exports', binding)


def export_status(root, project, receipt_hash, format, template_version):
    _, binding = resolve(root, project, receipt_hash, format, template_version)
    state, receipt = publication_status(Path(root)/'final_exports', binding)
    return dict(binding, state=state, receipt=receipt)


def verify_export_recovery(root, project, receipt_hash, format, template_version):
    locked, binding = resolve(root, project, receipt_hash, format, template_version)
    state, receipt = check_recovery(Path(root)/'final_exports', binding,
                                    lambda: _collect(root, locked, project, receipt_hash))
    return dict(binding, state=state, receipt=receipt)


def create_export(root, project, receipt_hash, format, template_version, *, recover=False):
    locked, binding = resolve(root, project, receipt_hash, format, template_version)
    def prepare():
        document = _collect(root, locked, project, receipt_hash)
        return lambda: render(document)
    return publish(Path(root)/'final_exports', binding, None, recover=recover, prepare=prepare)

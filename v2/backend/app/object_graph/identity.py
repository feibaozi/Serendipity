"""Exact registered identity reuse; not a semantic entity-resolution model."""

import hashlib
import json
import unicodedata

from app.object_graph.models import ObjectDraft


def normalize_identity(draft: ObjectDraft) -> dict[str, str]:
    return {key: ' '.join(unicodedata.normalize('NFKC', value).casefold().split())
            for key, value in draft.identity.items()}


def identity_fingerprint(draft: ObjectDraft) -> str:
    payload = json.dumps([draft.kind, normalize_identity(draft)], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()

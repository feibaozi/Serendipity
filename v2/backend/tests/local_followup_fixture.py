"""Verified lossless local-only source fixture; no model or reviewer invocation."""
import hashlib
import json
from pathlib import Path
import zipfile


def unpack(root):
    directory=Path(__file__).parent/'fixtures'/'local_followup_returned_source'
    manifest=json.loads((directory/'manifest.json').read_text(encoding='utf8'))
    archive=directory/'source.zip'
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=manifest['archive_sha256']:
        raise ValueError('frozen local followup archive changed')
    root=Path(root).resolve()
    root.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as records:
        if set(records.namelist())!=set(manifest['files']):
            raise ValueError('frozen local followup archive membership changed')
        for name,digest in manifest['files'].items():
            target=(root/name).resolve()
            if not target.is_relative_to(root) or target==root:
                raise ValueError('invalid frozen source extraction path')
            value=records.read(name)
            if hashlib.sha256(value).hexdigest()!=digest:
                raise ValueError('frozen local followup source bytes changed')
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(value)
    return manifest

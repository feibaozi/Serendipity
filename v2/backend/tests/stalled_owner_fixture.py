"""Pinned local fixture; never recreate the original seven supplier receipts."""
import hashlib
import json
from pathlib import Path
import zipfile


def unpack(root):
    directory=Path(__file__).parent/'fixtures'/'stalled_owner_returned_source'
    manifest=json.loads((directory/'manifest.json').read_text(encoding='utf8'))
    archive=directory/'source.zip'
    if hashlib.sha256(archive.read_bytes()).hexdigest()!=manifest['archive_sha256']:
        raise ValueError('stalled owner fixture archive changed')
    root=Path(root).resolve()
    if root.exists() and any(root.iterdir()):
        raise FileExistsError('fixture destination must be empty')
    root.mkdir(parents=True,exist_ok=True)
    with zipfile.ZipFile(archive) as records:
        names=records.namelist()
        if len(names)!=len(set(names)) or set(names)!=set(manifest['files']):
            raise ValueError('stalled owner fixture membership changed')
        for name,digest in manifest['files'].items():
            target=(root/name).resolve()
            if not target.is_relative_to(root) or target==root:
                raise ValueError('unsafe fixture extraction path')
            value=records.read(name)
            if hashlib.sha256(value).hexdigest()!=digest:
                raise ValueError('stalled owner fixture source bytes changed')
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(value)
    return manifest

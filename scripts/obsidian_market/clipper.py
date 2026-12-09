"""Manual, local-file clipping import into explicitly isolated knowledge vaults."""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from urllib.parse import urlsplit, urlunsplit

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from . import vault
from .delivery import TOKEN, safe_path, validate_material
from .locking import zone_lock
from .selection import existing


PROJECT = Path(__file__).resolve().parents[2]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def public_file(path):
    path = Path(path).absolute()
    if any(part.casefold() == 'private' for part in path.parts):
        raise ValueError('private_forbidden')
    if not path.is_relative_to(PROJECT):
        raise ValueError('input_outside_isolation_workspace')
    return safe_path(PROJECT, path.relative_to(PROJECT).as_posix())


def source_url(value):
    parsed = urlsplit(value)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('public_source_url_required')
    return urlunsplit((parsed.scheme.lower(), parsed.netloc.lower(), parsed.path, parsed.query, ''))


def prepare(root, request):
    if not isinstance(request, dict):
        raise ValueError('request_object_required')
    for key in ('title', 'source_url', 'published_at', 'collected_at', 'clip_file'):
        if not isinstance(request.get(key), str) or not request[key].strip():
            raise ValueError('required_field_' + key)
    if type(request.get('synthetic')) is not bool:
        raise ValueError('synthetic_flag_required')
    # Validate collection time independently; never substitute it for publication.
    from datetime import datetime
    if datetime.fromisoformat(request['collected_at']).tzinfo is None:
        raise ValueError('collection_timezone_required')
    url = source_url(request['source_url'])
    identifier = request.get('source_id', 'clip-' + digest(url.encode()))
    if not isinstance(identifier, str) or not TOKEN.fullmatch(identifier):
        raise ValueError('source_identity_invalid')
    clip = public_file(request['clip_file']).read_bytes()
    text = clip.decode('utf-8-sig').replace('\r\n', '\n').replace('\r', '\n')
    if not text.strip():
        raise ValueError('empty_clipping')
    files = {'原始剪藏.md': clip}
    pdf_text = ''
    pdf_url = None
    if request.get('pdf_file'):
        pdf_url = source_url(request.get('pdf_url', ''))
        pdf = public_file(request['pdf_file']).read_bytes()
        if not pdf.startswith(b'%PDF-'):
            raise ValueError('invalid_pdf_header')
        reader = PdfReader(io.BytesIO(pdf), strict=True)
        if reader.is_encrypted or not reader.pages:
            raise ValueError('pdf_not_readable')
        pdf_text = '\n\n'.join('## PDF 第 ' + str(i + 1) + ' 页\n\n' + (page.extract_text() or '')
                                for i, page in enumerate(reader.pages))
        files['原件.pdf'] = pdf
        files['PDF文字核对.md'] = ('# PDF 辅助抽取\n\n' + pdf_text).encode()
    relation = request.get('correction')
    if relation is not None:
        if (not isinstance(relation, dict) or set(relation) != {'id', 'version', 'quote'}
                or not isinstance(relation['quote'], str) or not relation['quote'].strip()
                or relation['quote'] not in text + '\n' + pdf_text):
            raise ValueError('correction_evidence_required')
        if existing(root, {key: relation[key] for key in ('id', 'version')}) is None:
            raise ValueError('correction_original_missing')
    metadata = dict(source_url=url, collected=True, retention='permanent',
                    collected_at=request['collected_at'], capture_scope=request.get('capture_scope', 'unverified'),
                    clipper_sha256=digest(clip))
    if pdf_url:
        metadata.update(pdf_url=pdf_url, pdf_sha256=digest(files['原件.pdf']),
                        pdf_pages=len(reader.pages), pdf_text_available=any(page.extract_text() for page in reader.pages))
    if relation:
        metadata['supersedes'] = {key: relation[key] for key in ('id', 'version')}
        metadata['correction_evidence'] = relation['quote']
    if len(request['published_at']) == 10:
        from datetime import date
        day = date.fromisoformat(request['published_at'])
        evidence = request.get('publication_evidence')
        if (request['published_at'] != day.isoformat() or not isinstance(evidence, str)
                or not evidence.strip() or evidence not in text + '\n' + pdf_text):
            raise ValueError('publication_date_evidence_required')
        metadata['publication_time'] = dict(precision='day', raw=request['published_at'],
                                          normalized=day.isoformat(), source_timezone=None,
                                          contract='manual-source-date-v1', evidence=evidence)
    identity = dict(id=identifier, title=request['title'], time=request['published_at'],
                    synthetic=request['synthetic'],
                    metadata={key: value for key, value in metadata.items() if key != 'collected_at'})
    version = digest(json.dumps(identity, ensure_ascii=False, sort_keys=True).encode())
    folder = '分区/Serendipity/来源/手动收藏/' + identifier + '/' + version
    frozen = vault.safe_path(root, folder + '/材料.json')
    if frozen.exists():
        metadata['collected_at'] = json.loads(frozen.read_text('utf-8'))['metadata']['collected_at']
    metadata['archive'] = folder
    links = '[[' + folder + '/原始剪藏|原始剪藏]]'
    if pdf_url:
        links += ' · [[' + folder + '/原件.pdf#page=1|固定 PDF]]'
    body = '# ' + request['title'] + '\n\n' + links + '\n\n' + text
    if pdf_text:
        body += '\n\n# PDF 辅助抽取\n\n' + pdf_text
    material = dict(id=identifier, version=version, kind='news', zone='market', title=request['title'],
                    time=request['published_at'], body=body, metadata=metadata,
                    synthetic=request['synthetic'], references=[], status='succeeded')
    validate_material(material)
    files['材料.json'] = json.dumps(material, ensure_ascii=False, sort_keys=True, indent=2).encode()
    return folder, files, material


def import_clipping(root, request_file):
    root = public_file(root)
    if not any(root.is_relative_to(PROJECT / prefix) for prefix in ('v2/docs/audits', '_tmp')):
        raise ValueError('isolated_vault_required')
    vault.config(root)
    raw = public_file(request_file).read_bytes()
    attempt_path = 'state/clipper-imports/' + digest(raw) + '.json'
    with zone_lock(root):
        prior = vault.load(root, attempt_path) if vault.safe_path(root, attempt_path).exists() else {}
        record = dict(attempts=prior.get('attempts', 0) + 1, errors=prior.get('errors', []))
        try:
            request = json.loads(raw.decode('utf-8-sig'))
            folder, files, material = prepare(root, request)
            record['observed_collected_at'] = request['collected_at']
            destination = vault.safe_path(root, folder)
            archived = destination.exists()
            if archived:
                for name, data in files.items():
                    if vault.safe_path(root, folder + '/' + name).read_bytes() != data:
                        raise ValueError('immutable_archive_mismatch')
            else:
                temporary_root = safe_path(PROJECT, '_tmp')
                temporary_root.mkdir(exist_ok=True)
                with tempfile.TemporaryDirectory(prefix='clipper-', dir=temporary_root) as temporary:
                    stage = Path(temporary) / 'bundle'
                    stage.mkdir()
                    for name, data in files.items():
                        with (stage / name).open('xb') as stream:
                            stream.write(data)
                            stream.flush()
                            os.fsync(stream.fileno())
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    stage.rename(destination)
            delivery = vault.publish(root, material)
            record.update(status='delivered', id=material['id'], version=material['version'],
                          archive=folder, archive_reused=archived, delivery=delivery)
        except (ValueError, OSError, PdfReadError, KeyError, TypeError) as error:
            code = str(error) if isinstance(error, ValueError) else type(error).__name__
            record['errors'] = record['errors'] + [code]
            record.update(status='failed', error=code)
        vault.atomic_json(vault.safe_path(root, attempt_path), record)
        return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root')
    parser.add_argument('request')
    args = parser.parse_args()
    try:
        result = import_clipping(args.root, args.request)
    except (ValueError, OSError) as error:
        result = dict(status='failed', error=str(error) if isinstance(error, ValueError) else type(error).__name__)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result['status'] == 'delivered' else 1)


if __name__ == '__main__':
    main()

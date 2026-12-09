"""Personal Collection manual intake. The default target is the isolated pilot."""
import argparse
import ctypes
import io
import json
import re
import uuid
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlsplit

import win32con
import win32file
import yaml
from pywintypes import error as WindowsFileError
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from .clipper import PROJECT, digest, public_file, source_url
from .locking import zone_lock
from .vault import atomic_json, safe_path, write

ROOT = PROJECT / 'v2/docs/audits/2026-12-03-personal-collection/隔离库'
FORMAL = Path('D:/个人知识库')
INBOX = '入口区/个人收藏/手动收件'
SOURCES = '分区/个人收藏/来源'
PENDING = 'state/personal-collection/cleanup.json'


def path(relative):
    if 'private' in Path(relative).as_posix().casefold().split('/'):
        raise ValueError('private_forbidden')
    return safe_path(ROOT, relative)


def finished_bytes(file):
    # A Chrome or sync writer holding this file makes the open fail.
    with closing(win32file.CreateFile(str(file), win32con.GENERIC_READ, win32con.FILE_SHARE_READ,
                              None, win32con.OPEN_EXISTING, win32con.FILE_ATTRIBUTE_NORMAL, None)) as h:
        size = win32file.GetFileSize(h)
        return win32file.ReadFile(h, size)[1] if size else b''


def read_clip(raw):
    text = raw.decode('utf-8-sig').replace('\r\n', '\n')
    header, sep, body = text.removeprefix('---\n').partition('\n---\n')
    if not text.startswith('---\n') or not sep or not body.strip():
        raise ValueError('缺少剪藏属性或正文')
    meta = yaml.safe_load(header)
    if not isinstance(meta, dict) or not isinstance(meta.get('title'), str) or not meta['title'].strip():
        raise ValueError('缺少标题')
    url = source_url(str(meta.get('source', '')))
    links = re.findall(r'\]\((https?://[^\s)]+)\)', body)
    pdfs = sorted({source_url(link) for link in links if urlsplit(link).path.lower().endswith('.pdf')})
    return meta['title'].strip(), url, body, pdfs


def words(text):
    return re.findall(r'[\u3400-\u9fff]|(?:(?![\u3400-\u9fff])[^\W_])+', text.casefold())


def matches(body, pdf_text):
    # Match two disjoint text passages; filenames alone cannot establish provenance.
    tokens = words(body)
    pdf = ' ' + ' '.join(words(pdf_text)) + ' '
    hits = 0
    for start in range(0, len(tokens)-15, 16):
        if ' ' + ' '.join(tokens[start:start+16]) + ' ' in pdf:
            hits += 1
    return hits >= 2


def version_path(raw_files, url, pdf_url):
    hashes = {name:digest(raw) for name,raw in raw_files.items()}
    version = digest(json.dumps([url, pdf_url, hashes], sort_keys=True).encode())
    rel = f'{SOURCES}/{digest(url.encode())[:20]}/{version}'
    return hashes, version, rel


def archive(raw_files, title, url, pdf_url):
    hashes, version, rel = version_path(raw_files, url, pdf_url)
    folder = path(rel)
    folder.parent.mkdir(parents=True, exist_ok=True)
    if not folder.exists():
        stage = str(Path(rel).parent.as_posix()) + '/.stage-' + uuid.uuid4().hex
        atomic_json(path(PENDING), dict(stage=stage, names=list(raw_files)))
        path(stage).mkdir()
        for name, raw in raw_files.items():
            with path(stage+'/'+name).open('xb') as out:
                out.write(raw)
        path(stage).rename(folder)
        path(PENDING).unlink()
    for name,h in hashes.items():
        if digest(path(rel+'/'+name).read_bytes()) != h:
            raise ValueError('固定原件指纹不符')
    entry = '入口区/个人收藏/'+version+'.md'
    links = [f'[[{rel}/原始剪藏|网页剪藏]]']
    if pdf_url:
        links.append(f'[[{rel}/原件.pdf|固定 PDF]]')
    note = f'# {title}\n\n[发布页]({url}) · '+' · '.join(links)+'\n'
    if pdf_url:
        note += f'\n[发布方附件]({pdf_url})\n'
    duplicate = path(entry).exists()
    if duplicate and path(entry).read_bytes() != note.encode():
        raise ValueError('入口记录有差异，保留现场')
    if not duplicate:
        write(ROOT,entry,note)
    return dict(entry=entry,archive=rel,hashes=hashes,entry_hash=digest(note.encode()),duplicate=duplicate)


def release_copy(name, expected):
    # Bind comparison and deletion to the same exclusive Windows file handle.
    if Path(name).name != name or Path(name).suffix.lower() not in {'.pdf','.md'}:
        raise ValueError('收件文件名无效')
    target = path(INBOX+'/'+name)
    if not target.exists():
        return
    with closing(win32file.CreateFile(str(target),win32con.GENERIC_READ|win32con.DELETE,0,None,
                              win32con.OPEN_EXISTING,win32con.FILE_ATTRIBUTE_NORMAL,None)) as handle:
        size = win32file.GetFileSize(handle)
        if size and digest(win32file.ReadFile(handle,size)[1]) == expected:
            flag = ctypes.c_ubyte(1)
            kernel = ctypes.WinDLL('kernel32',use_last_error=True)
            if not kernel.SetFileInformationByHandle(ctypes.c_void_p(int(handle)),4,ctypes.byref(flag),1):
                raise ctypes.WinError(ctypes.get_last_error())


def finish_cleanup():
    journal = path(PENDING)
    if journal.exists():
        task = json.loads(journal.read_bytes())
        if 'stage' in task:
            stage = task['stage']
            if (not re.fullmatch(SOURCES+r'/[0-9a-f]{20}/\.stage-[0-9a-f]{32}', stage)
                    or set(task['names']) not in ({'原始剪藏.md'}, {'原始剪藏.md','原件.pdf'})):
                raise ValueError('暂存恢复路径无效')
            if path(stage).exists():
                for name in task['names']:
                    path(stage+'/'+name).unlink(missing_ok=True)
                path(stage).rmdir()
            journal.unlink()
            return
        version = Path(task['entry']).stem
        if (not re.fullmatch('[0-9a-f]{64}',version)
                or task['entry'] != f'入口区/个人收藏/{version}.md'
                or not re.fullmatch(SOURCES+r'/[0-9a-f]{20}/'+version,task['archive'])
                or set(task['hashes']) not in ({'原始剪藏.md'}, {'原始剪藏.md','原件.pdf'})
                or set(task['copies'].values()) != set(task['hashes'])):
            raise ValueError('收件恢复记录超出范围')
        if digest(path(task['entry']).read_bytes()) != task['entry_hash']:
            raise ValueError('入口记录未通过回读')
        for dest,h in task['hashes'].items():
            if digest(path(task['archive']+'/'+dest).read_bytes()) != h:
                raise ValueError('原件未通过回读')
        for name,dest in task['copies'].items():
            release_copy(name,task['hashes'][dest])
        journal.unlink()


def process():
    if ROOT != FORMAL:
        public_file(ROOT)
    with zone_lock(ROOT,'personal-collection'):
        finish_cleanup()
        clips, pdfs, pending, results = {}, {}, {}, []
        aliases = {}
        for item in sorted(path(INBOX).iterdir()):
            if item.name.casefold()=='private':
                continue
            ext = item.suffix.lower()
            if ext not in {'.md','.pdf'}:
                if ext=='.crdownload':
                    pending[item.name]='下载未完成'
                continue
            try:
                file = path(INBOX+'/'+item.name)
                if not file.is_file():
                    continue
                raw = finished_bytes(file)
                identity = (ext, digest(raw))
                if identity in aliases:
                    aliases[identity].append(item.name)
                    continue
                if ext=='.md':
                    clips[item.name]=(raw,*read_clip(raw))
                else:
                    reader = PdfReader(io.BytesIO(raw),strict=True)
                    pdfs[item.name]=(raw,'\n'.join(p.extract_text() or '' for p in reader.pages))
                aliases[identity] = [item.name]
            except (ValueError, OSError, WindowsFileError, PyPdfError, yaml.YAMLError) as exc:
                pending[item.name]=str(exc)
        candidates = {name:[n for n,(_,text) in pdfs.items() if matches(body,text)]
                      for name,(_,_,_,body,_) in clips.items()}
        for name,(raw,title,url,body,links) in clips.items():
            hits=candidates[name]
            files={'原始剪藏.md':raw}
            copies=dict.fromkeys(aliases[('.md',digest(raw))],'原始剪藏.md')
            if links or hits:
                if len(links)!=1 or len(hits)!=1 or sum(hits[0] in v for v in candidates.values())!=1:
                    pending[name]='附件链接或正文配对未唯一确认'
                    continue
                pdf=hits[0]
                files['原件.pdf']=pdfs[pdf][0]
                names=aliases[('.pdf',digest(files['原件.pdf']))]
                linked_name=Path(unquote(urlsplit(links[0]).path)).name.casefold()
                filenames={re.sub(r' \(\d+\)(?=\.pdf$)','',n.casefold()) for n in names}
                if linked_name not in filenames:
                    # Shared boilerplate across releases can match different PDFs.
                    _, _, known=version_path(files,url,links[0])
                    if not path(known+'/原件.pdf').is_file():
                        pending[name]='正文重合但附件名与发布链接不同，首次配对待核'
                        continue
                copies.update(dict.fromkeys(names,'原件.pdf'))
            result=archive(files,title,url,links[0] if links else None)
            atomic_json(path(PENDING),dict(**result,copies=copies))
            finish_cleanup()
            results.append(dict(**result,inputs=list(copies)))
        used={n for record in results for n in record['inputs']}
        pending.update({n:'待核发布页或附件关联' for n in pdfs if n not in used})
        return dict(processed=results,pending=pending)


if __name__=='__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--formal', action='store_true', help='手动处理已部署的 D 盘个人收藏')
    if parser.parse_args().formal:
        ROOT = FORMAL
    print(json.dumps(process(),ensure_ascii=False,indent=2))

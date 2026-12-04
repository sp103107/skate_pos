"""Verify local controlled masters and copy them without overwriting existing files."""
import hashlib
import json
import shutil
from pathlib import Path

def verified_master(root, record):
    root=Path(root).resolve()
    name=record.get('file')
    if not isinstance(name,str) or not name or '/' in name or '\\' in name or name in ('.','..') or Path(name).name!=name:
        raise ValueError('Invalid master path')
    folder=root/'documents'
    candidate=folder/name
    if folder.is_symlink() or candidate.is_symlink() or not candidate.is_file() or candidate.resolve().parent!=folder.resolve():
        raise ValueError('Missing or unsafe master: '+name)
    data=candidate.read_bytes()
    if len(data)!=record.get('bytes') or hashlib.sha256(data).hexdigest()!=record.get('sha256'):
        raise ValueError('Master integrity mismatch: '+name)
    return candidate

def load_index(root):
    root=Path(root).resolve()
    rows=json.loads((root/'document_index.json').read_text(encoding='utf-8'))
    if not isinstance(rows,list) or not rows:raise ValueError('Empty or invalid index')
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get('name'),str):raise ValueError('Malformed record')
        p=verified_master(root,row)
        if p.name.casefold() in seen:raise ValueError('Duplicate master')
        seen.add(p.name.casefold())
    return rows

def working_copy(root, record, destination):
    root=Path(root).resolve();src=verified_master(root,record);dest=Path(destination)
    resolved=dest.resolve()
    if resolved==root or root in resolved.parents:raise ValueError('Working copy must be outside packaged application')
    # No overwrite of existing documents, including symlinks; user selects a new path.
    with dest.open('xb') as f:
        with src.open('rb') as source:shutil.copyfileobj(source,f)
    return dest

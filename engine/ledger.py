"""Append-only record. Each row carries a fingerprint of the row before it, so edits or deletions show up in verify()."""
import json, hashlib, os, pathlib
ROOT = pathlib.Path(os.environ.get('STRICKS_LEDGER', pathlib.Path(__file__).parent.parent / 'ledger'))
def _h(prev, row): return hashlib.sha256((prev + json.dumps(row, separators=(',', ':'), sort_keys=True)).encode()).hexdigest()[:16]
def read(name):
    p = ROOT / name; return [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x] if p.exists() else []
def append(name, rows):
    if not rows: return
    p = ROOT / name; p.parent.mkdir(parents=True, exist_ok=True); old = read(name); prev = old[-1]['h'] if old else 'start'
    with p.open('a', encoding='utf-8', newline='\n') as f:
        for r in rows: r = {k: v for k, v in r.items() if k != 'h'}; prev = _h(prev, r); f.write(json.dumps({**r, 'h': prev}, separators=(',', ':'), sort_keys=True) + '\n')
def verify(name):
    prev = 'start'
    for i, r in enumerate(read(name)):
        h = r.pop('h'); 
        if _h(prev, r) != h: return f'{name}: row {i+1} was changed or a row before it was removed'
        prev = h
    return None
def files(prefix): return sorted(str(p.relative_to(ROOT)).replace('\\', '/') for p in ROOT.glob(prefix + '*.jsonl'))

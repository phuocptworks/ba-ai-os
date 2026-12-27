# SPDX-License-Identifier: MIT
"""Dựng model tĩnh xác định; numpy chỉ cần ở bước bảo trì."""
import argparse
import hashlib
import json
from pathlib import Path
import pickle
import re
import struct
import unicodedata
import zlib

PIN = '73908c3438cf03b6a01bcb9611d62b23d0726f08'
VI = set('àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ')


def fold(t):
    return ''.join(c for c in unicodedata.normalize('NFD', t.lower().replace('đ', 'd')) if not unicodedata.combining(c))


def build(source, output):
    import numpy as np
    tj = json.loads((source / 'potion/tokenizer.json').read_text(encoding='utf-8'))['model']['vocab']
    # Chỉ đọc cache tần suất tin cậy do scripts/freq.py của lab tạo.
    with (source / 'data/freq.pkl').open('rb') as stream:
        fr = pickle.load(stream)
    with (source / 'potion/model.safetensors').open('rb') as stream:
        n = struct.unpack('<Q', stream.read(8))[0]
        h = json.loads(stream.read(n))['embeddings']
    matrix = np.memmap(source / 'potion/model.safetensors', dtype='<f4', mode='r',
                       offset=8+n+h['data_offsets'][0], shape=tuple(h['shape']))
    wv = fr['en'].total() / fr['vi'].total()
    sc = {i: fr['vi'].get(i, 0)*wv+fr['en'].get(i, 0) for i in sorted(set(fr['vi']) | set(fr['en']))}
    lat = lambda t: len(t) <= 24 and all(c in '▁–—→“”‘’…•×' or 32 < ord(c) < 128 or c in VI for c in t.lower())
    order = [i for i in sorted(sc, key=lambda i: (-sc[i], i)) if i > 1 and lat(tj[i][0])]
    single = [i for i, (t, _) in enumerate(tj) if i > 1 and lat(t) and len(t.replace('▁', '')) <= 1]
    ids = list(dict.fromkeys(order[:30000]+single))
    entries = [[tj[i][0], tj[i][1]] for i in ids]
    lookup = {t: j for j, (t, _) in enumerate(entries)}
    e = np.array(matrix[ids]).astype('f4')
    scale = np.quantile(np.abs(e), .995)
    y = np.round(e / scale * 7).clip(-7, 7)
    groups = {}
    for j, i in enumerate(ids):
        t = tj[i][0]; u = fold(t)
        if t.startswith('▁') and u != t.lower() and any(c in VI for c in t.lower()):
            groups.setdefault('▁'+u.lstrip('▁'), []).append(j)
    extra = []
    for u, js in groups.items():
        w = np.array([fr['vi'].get(ids[j], 0)+1. for j in js])
        if w.sum() < 60:
            continue
        if u in lookup and fr['en'].get(ids[lookup[u]], 0)/wv > w.sum():
            continue
        v = (e[js]*w[:, None]).sum(0)/w.sum()
        entries.append(['~'+u, max(float(np.log(w.sum()/fr['vi'].total())), -14)])
        extra.append(np.round(v/scale*7).clip(-7, 7))
    y = np.vstack([y, extra]).astype('i1')
    packed = ((y[:, 0::2] & 15) | ((y[:, 1::2] & 15) << 4)).astype('u1').tobytes()
    header = json.dumps({'upstream': PIN, 'dimensions': 256, 'entries': entries}, ensure_ascii=False, separators=(',', ':')).encode()
    payload = struct.pack('<I', len(header))+header+packed
    data = b'BAM2\x00'+hashlib.sha256(payload).digest()+zlib.compress(payload, 9)
    if len(data) > 5_000_000:
        raise ValueError('Model vượt 5 MB')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(data)
    print(json.dumps({'bytes': len(data), 'tokens': len(entries), 'sha256': hashlib.sha256(data).hexdigest()}, sort_keys=True))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--output', type=Path, default=Path(__file__).resolve().parents[1]/'packs/tools/local-memory/memory_model.bin')
    a = p.parse_args()
    build(a.source, a.output)

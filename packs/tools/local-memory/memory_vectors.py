# SPDX-License-Identifier: MIT
"""Unigram Viterbi và vector tĩnh 256 chiều, Python stdlib."""
import array
from functools import lru_cache
import hashlib
import json
import math
from operator import mul
from pathlib import Path
import re
import struct
import unicodedata
import zlib

VI = set('àáảãạăằắẳẵặâầấẩẫậđèéẻẽẹêềếểễệìíỉĩịòóỏõọôồốổỗộơờớởỡợùúủũụưừứửữựỳýỷỹỵ')
PUN = re.compile(r'([!"#$%&\'()*+,\-./:;<=>?@\[\\\]^_`{|}~])')
STOP = set('la gi cua va co cac nhung nao bao nhieu the o tai trong cho duoc khong mot nay do khi voi ve tu den ra vao thi ma boi nhu ai dau sao a an of to in is was what which who when where how did do does for on at by with and or from that this it be are were has have'.split())


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.lower().replace('đ', 'd')) if not unicodedata.combining(c))


def words(text):
    return re.findall(r'\w+', fold(text))


def query_words(text):
    w = words(text)
    return [v for v in w if v not in STOP] or w


class Model:
    def __init__(self, path=None, rule='sentence'):
        data = Path(path or Path(__file__).with_name('memory_model.bin')).read_bytes()
        self.size = len(data)
        if data[:5] != b'BAM2\x00' or len(data) > 5_000_000:
            raise ValueError('Model sai định dạng')
        obj = zlib.decompressobj()
        try:
            payload = obj.decompress(data[37:], 12_000_000)
        except zlib.error:
            raise ValueError('Model nén bị hỏng') from None
        if not obj.eof or hashlib.sha256(payload).digest() != data[5:37]:
            raise ValueError('Model sai SHA')
        n, = struct.unpack_from('<I', payload)
        header = json.loads(payload[4:4+n])
        entries = header['entries']
        self.packed = payload[4+n:]
        if header['dimensions'] != 256 or len(self.packed) != len(entries)*128:
            raise ValueError('Model sai kích thước')
        self.d = {t: (i, score) for i, (t, score) in enumerate(entries)}
        self.sha = hashlib.sha256(data).hexdigest()
        self.rule = rule
        self.cache = {}

    def segment(self, x):
        n = len(x); best = [-1e18]*(n+1); best[0] = 0.
        back = [(0, -1)]*(n+1); d = self.d
        for i in range(n):
            bi = best[i]
            for j in range(i+1, min(n, i+24)+1):
                t = x[i:j]; r = d.get(t)
                if r is None and any(c.isupper() for c in t):
                    r = d.get(t.lower())
                if r is not None and bi+r[1] > best[j]:
                    best[j] = bi+r[1]; back[j] = (i, r[0])
            if bi-30.4 > best[i+1]:
                best[i+1] = bi-30.4; back[i+1] = (i, -1)
        out = []
        while n:
            n, t = back[n]
            if t >= 0:
                out.append(t)
        return out[::-1]

    def tokens(self, text):
        text = unicodedata.normalize('NFKC', text[:12000])
        x = '▁'+' '.join(PUN.sub(r' \1 ', text).split()).replace(' ', '▁')
        ws = x.split('▁')[1:]
        if not any(c in VI for c in text.lower()):
            lexical_words = [w for w in ws if re.search(r'\w', w)]
            hit = sum(('~▁'+w.lower()) in self.d for w in lexical_words)/max(1, len(lexical_words))
            if self.rule == 'word' or hit >= .6:
                out = []
                for w in ws:
                    r = self.d.get('~▁'+w.lower())
                    out.extend([r[0]] if r else self.segment('▁'+w))
                return out
        return self.segment(x)

    def vector(self, text):
        total = [0]*256
        for t in self.tokens(text):
            v = self.cache.get(t)
            if v is None:
                packed = self.packed[t*128:(t+1)*128]
                v = []
                for b in packed:
                    a, c = b & 15, b >> 4
                    v.extend((a-16 if a > 7 else a, c-16 if c > 7 else c))
                self.cache[t] = v
            total = [a+b for a, b in zip(total, v)]
        norm = math.sqrt(sum(v*v for v in total)) or 1
        return array.array('b', (round(v/norm*127) for v in total)).tobytes()


@lru_cache(maxsize=20000)
def unpack(vector):
    values = array.array('b', vector)
    return values, sum(map(mul, values, values))


def cosine(left, right):
    (a, x), (b, y) = unpack(left), unpack(right)
    return sum(map(mul, a, b))/(math.sqrt(x*y) or 1)

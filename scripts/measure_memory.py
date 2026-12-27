# SPDX-License-Identifier: MIT
"""Đo model đóng gói bằng runtime thật; không đọc bộ golden/full."""
import argparse
import ast
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'packs/tools/local-memory'))
from local_memory import LocalMemory
from memory_store import MIN_SCORE, Store, validate
from memory_vectors import fold


# Tự viết trước khi đo; gồm câu gần miền BA và câu ngoài miền, không có đáp án.
UNANSWERABLE = (
    'Ngân sách quảng cáo tháng này là bao nhiêu?',
    'Ai chịu trách nhiệm mua máy in cho văn phòng?',
    'Hợp đồng thuê kho hết hạn ngày nào?',
    'Quy trình tuyển thực tập sinh gồm những bước nào?',
    'Mức lương thử việc của nhân viên mới là bao nhiêu?',
    'Công thức tính lợi nhuận sau thuế là gì?',
    'Báo cáo kiểm toán gửi cơ quan nào?',
    'Hệ thống dùng cơ sở dữ liệu phiên bản nào?',
    'API thời tiết trả về những trường nào?',
    'Dự án có hỗ trợ xác thực bằng vân tay không?',
    'Đăng ký nhãn hiệu sản phẩm ở đâu?',
    'Kho hàng được kiểm kê theo chu kỳ nào?',
    'Nhiệt độ bảo quản vaccine là bao nhiêu?',
    'Vì sao lá cây chuyển màu vào mùa thu?',
    'cach nau canh chua ca loc',
    'khoang cach tu trai dat den mat trang',
    'lich trinh du lich tren sao hoa',
    'cach cham soc hoa lan mua dong',
    'vi sao nui lua phun trao',
    'cong thuc tinh dien tich hinh thang',
    'vat lieu nao lam vo tau ngam',
    'cac buoc trong rau thuy canh',
    'lam sao dieu chinh kinh thien van',
    'toc do boi cua ca heo',
    'mua ve xem kich o dau',
    'tieu chuan chat luong nuoc uong',
    'phep do do sau dai duong',
    'nguon goc chu viet tuong hinh',
    'How do penguins stay warm?',
    'What is the boiling point of ethanol?',
    'Which telescope studies distant galaxies?',
    'How are ceramic bowls manufactured?',
    'Why do tectonic plates move?',
    'What causes a lunar eclipse?',
    'How many bones does a giraffe have?',
    'What ingredients go into sourdough bread?',
    'How does photosynthesis store energy?',
    'Where do monarch butterflies migrate?',
    'What instruments measure atmospheric pressure?',
    'How is recycled glass sorted?',
    'When did the first steam locomotive run?',
    'What determines ocean salinity?',
)


def corpus(store, texts):
    store.records = [dict(validate({'text': t, 'source': 'benchmark'}), id=f'20260101-{i:08x}', created='2026-01-01T00:00:00+00:00') for i, t in enumerate(texts)]
    store.vectors = [store.model.vector(t) for t in texts]
    store.derive()
    store.c.execute("insert into fts(fts) values('delete-all')")
    store.c.executemany('insert into fts(rowid,text) values(?,?)', ((i+1, fold(t)) for i, t in enumerate(texts)))
    store.c.commit()


def run(a):
    import pyarrow.parquet as pq
    tree = ast.parse((a.lab/'t.py').read_text())
    items = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name) and n.targets[0].id in ('F', 'Q')}
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        os.environ['BA_MEMORY_HOME'] = str(Path(tmp)/'cache')
        s = Store(LocalMemory(Path(tmp)/'project'))
        for rule in ('sentence', 'word'):
            s.model.rule = rule
            corpus(s, items['F'])
            correct = 0; weak = 0
            for q, expected in items['Q']:
                hits = s.search([q], limit=3)
                weak += bool(hits and hits[0]['weak'])
                correct += f'20260101-{expected:08x}' in [r['id'] for r in hits]
            out[rule] = {'ba_top3': correct, 'ba_total': len(items['Q']), 'weak': weak}
        s.model.rule = 'sentence'
        empty = [q for q in UNANSWERABLE if not s.search([q])]
        out['unanswerable'] = {'empty': len(empty), 'total': len(UNANSWERABLE),
                               'weak': sum(bool(hits and hits[0]['weak']) for q in UNANSWERABLE for hits in [s.search([q])]),
                               'empty_percent': round(100*len(empty)/len(UNANSWERABLE), 2),
                               'nonempty_queries': [q for q in UNANSWERABLE if q not in empty]}
        vi = pq.read_table(a.source/'data/xq_vi.parquet').to_pylist()
        en = pq.read_table(a.source/'data/xq_en.parquet').to_pylist()
        contexts = list(dict.fromkeys(r['context'] for r in vi))
        own = {t: i for i, t in enumerate(contexts)}
        sentences = [(i, s) for i, c in enumerate(contexts) for s in re.split(r'(?<=[.!?]) ', c) if len(s) > 20]
        sample = random.Random(3).sample(range(len(vi)), 400)
        for rule in ('sentence', 'word'):
            s.model.rule = rule
            # XQuAD sentences are read-only docs (some exceed the fact length cap).
            texts = [t for _, t in sentences]
            corpus(s, [t[:2000] for t in texts])
            for i, t in enumerate(texts):
                s.records[i]['text'] = t
            s.vectors = [s.model.vector(t) for t in texts]
            s.c.execute("insert into fts(fts) values('delete-all')")
            s.c.executemany('insert into fts(rowid,text) values(?,?)', ((i+1, fold(t)) for i, t in enumerate(texts)))
            s.c.commit()
            s.derive()
            result = {}
            for name in ('vi', 'en', 'unaccented'):
                counts = {'zero': 0, 'default': 0}
                start = time.perf_counter()
                for i in sample:
                    q = en[i]['question'] if name == 'en' else vi[i]['question']
                    if name == 'unaccented':
                        q = fold(q)
                    for mode in counts:
                        hits = s.search([q], limit=60, **({'threshold': 0} if mode == 'zero' else {}))
                        owners = list(dict.fromkeys(sentences[int(r['id'].split('-')[1], 16)][0] for r in hits))[:3]
                        counts[mode] += own[vi[i]['context']] in owners
                result[name] = {mode: count/4 for mode, count in counts.items()}
                print(json.dumps({'rule': rule, 'set': name, 'top3_percent': result[name],
                                  'default_threshold': MIN_SCORE,
                                  'seconds': round(time.perf_counter()-start, 3)}), flush=True)
            out[rule]['xquad'] = result
        # Đo dữ liệu 1.000 fact, gồm cả lập chỉ mục từ đầu.
        s.close()
        perf = LocalMemory(Path(tmp)/'perf')
        s = Store(perf)
        for i in range(1000):
            s.save(validate({'text': f'API đặt lịch nhóm {i} trả lỗi 409 khi trùng khung giờ.', 'source': 'synthetic'}))
        s.close()
        start = time.perf_counter(); s = Store(perf)
        out['index_1000_seconds'] = time.perf_counter()-start
        out['index_bytes'] = s.index_path.stat().st_size
        s.close()
        command = [sys.executable, '-B', str(ROOT/'packs/tools/local-memory/local_memory.py'), str(perf.project_root), 'search', 'trùng lịch']
        timings = []
        for _ in range(5):
            start = time.perf_counter(); r = subprocess.run(command, capture_output=True, check=True)
            timings.append(time.perf_counter()-start)
        out['search_1000_seconds'] = timings
        out['model_bytes'] = (ROOT/'packs/tools/local-memory/memory_model.bin').stat().st_size
    print(json.dumps(out, ensure_ascii=False, indent=2), flush=True)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--lab', type=Path, required=True)
    run(p.parse_args())

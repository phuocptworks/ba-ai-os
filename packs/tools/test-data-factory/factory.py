# SPDX-License-Identifier: MIT
"""Fixture tiếng Việt xác định theo seed, được SQLite kiểm tra trước khi xuất."""
import argparse
import csv
import json
import random
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

SAMPLE_DDL = """
CREATE TABLE customers (
 id INTEGER PRIMARY KEY, name TEXT NOT NULL, phone TEXT NOT NULL,
 email TEXT UNIQUE NOT NULL, address TEXT NOT NULL
);
CREATE TABLE orders (
 id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customers(id),
 amount_vnd INTEGER NOT NULL CHECK(amount_vnd >= 0), created_at TEXT NOT NULL
);
"""


def connect(ddl=SAMPLE_DDL):
    connection = sqlite3.connect(':memory:')
    connection.execute('PRAGMA foreign_keys = ON')
    if connection.execute('PRAGMA foreign_keys').fetchone()[0] != 1:
        connection.close()
        raise ValueError('Không bật được foreign_keys')
    try:
        connection.executescript(ddl)
        connection.commit()
        connection.execute('PRAGMA foreign_keys = ON')
        if connection.execute('PRAGMA foreign_keys').fetchone()[0] != 1:
            raise ValueError('DDL không được vô hiệu hóa foreign_keys')
    except sqlite3.Error as exc:
        connection.close()
        raise ValueError('DDL không hợp lệ: ' + str(exc)) from None
    return connection


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', value):
        raise ValueError('Tên bảng/cột không hợp lệ')
    return '"' + value + '"'


def validate_rows(rows, ddl=SAMPLE_DDL):
    connection = connect(ddl)
    try:
        with connection:
            # Giữ thứ tự bảng của người gọi để bảng cha có thể đứng trước bảng con.
            for table, items in rows.items():
                for item in items:
                    columns = list(item)
                    if not columns:
                        raise ValueError('Row phải có cột')
                    statement = ('INSERT INTO ' + identifier(table) + ' (' + ','.join(map(identifier, columns))
                                 + ') VALUES (' + ','.join('?' for _ in columns) + ')')
                    connection.execute(statement, [item[c] for c in columns])
            if connection.execute('PRAGMA foreign_key_check').fetchall():
                raise ValueError('Vi phạm foreign key')
        return True
    except sqlite3.Error as exc:
        raise ValueError('Dữ liệu vi phạm schema/FK: ' + str(exc)) from None
    finally:
        connection.close()


def generate(count=10, seed=0, locale='vi_VN', use_faker=False):
    if type(count) is not int or count < 0 or locale != 'vi_VN':
        raise ValueError('count không âm; locale phải là vi_VN')
    rng = random.Random(seed)
    fake = None
    if use_faker:
        try:
            from faker import Faker
            fake = Faker(locale)
            fake.seed_instance(seed)
        except ImportError:
            pass
    surnames = ['Nguyễn', 'Trần', 'Lê', 'Phạm', 'Đặng', 'Vũ']
    names = ['Thị Hà', 'Minh Đức', 'Ngọc Ánh', 'Hoàng Long', 'Thanh Thảo', 'Quốc Bảo']
    streets = ['Nguyễn Trãi', 'Lê Lợi', 'Hai Bà Trưng', 'Trần Hưng Đạo']
    cities = ['Hà Nội', 'Đà Nẵng', 'Huế', 'Cần Thơ']
    customers, orders = [], []
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for index in range(1, count + 1):
        customers.append({'id': index,
                          'name': fake.name() if fake else rng.choice(surnames) + ' ' + rng.choice(names),
                          'phone': '09' + f'{rng.randrange(100000000):08d}',
                          'email': f'khach{index}@example.test',
                          'address': f'{rng.randint(1, 999)} {rng.choice(streets)}, {rng.choice(cities)}'})
        orders.append({'id': index, 'customer_id': index, 'amount_vnd': rng.randint(0, 100000000),
                       'created_at': (start + timedelta(seconds=rng.randrange(31536000))).isoformat()})
    result = {'customers': customers, 'orders': orders}
    validate_rows(result)
    return result


def edge_case_fixtures():
    return {'boundary_values': [0, 1, 2147483647], 'empty': '', 'null': None,
            'long_unicode': 'Tiếng Việt có dấu: Nguyễn Thị Ánh. ' * 512,
            'duplicate_keys': [{'id': 1}, {'id': 1}], 'broken_fk': {'customer_id': 999999}}


def sql_value(value):
    if value is None:
        return 'NULL'
    if isinstance(value, bool):
        return '1' if value else '0'
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


def export(rows, output, ddl=SAMPLE_DDL):
    validate_rows(rows, ddl)
    output = Path(output)
    # Xác minh tên trước khi tạo output.
    for table in rows:
        identifier(table)
    output.mkdir(parents=True, exist_ok=True)
    (output / 'data.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    lines = ['-- SPDX-License-Identifier: MIT', 'PRAGMA foreign_keys = ON;']
    for table, items in rows.items():
        for item in items:
            columns = list(item)
            lines.append('INSERT INTO ' + identifier(table) + ' (' + ', '.join(map(identifier, columns))
                         + ') VALUES (' + ', '.join(sql_value(item[c]) for c in columns) + ');')
        fields = list(dict.fromkeys(key for item in items for key in item))
        with (output / (table + '.csv')).open('w', encoding='utf-8-sig', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(items)
    (output / 'data.sql').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return output


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--count', type=int, default=10)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--faker', action='store_true')
    parser.add_argument('--ddl', type=Path, help='DDL tùy chỉnh; cần --rows')
    parser.add_argument('--rows', type=Path, help='JSON mapping bảng sang list[dict] theo thứ tự FK')
    args = parser.parse_args()
    try:
        if args.ddl and not args.rows:
            raise ValueError('--ddl cần --rows phù hợp schema')
        rows = json.loads(args.rows.read_text(encoding='utf-8-sig')) if args.rows else generate(args.count, args.seed, use_faker=args.faker)
        export(rows, args.output, args.ddl.read_text(encoding='utf-8') if args.ddl else SAMPLE_DDL)
        print('OK: SQLite đã xác minh FK/constraints; đã xuất SQL, CSV BOM và JSON.')
        return 0
    except (OSError, ValueError) as exc:
        print('LỖI: ' + str(exc))
        return 1

if __name__ == '__main__':
    raise SystemExit(main())

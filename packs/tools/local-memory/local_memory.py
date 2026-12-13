# SPDX-License-Identifier: MIT
"""Bộ nhớ trong dự án; không đọc hoặc ghi qua symlink."""
import argparse
from pathlib import Path


class LocalMemory:
    def __init__(self, project_root):
        self.project_root = Path(project_root).resolve()
        self.root = self.project_root / '.ba-os'
        if self.root.is_symlink():
            raise ValueError('.ba-os không được là symlink')
        self.root.resolve().relative_to(self.project_root)

    def path(self, relative):
        rel = Path(relative)
        if rel.is_absolute() or '..' in rel.parts or '\\' in str(relative):
            raise ValueError('Đường dẫn vượt .ba-os')
        target = self.root / rel
        try:
            target.resolve().relative_to(self.root.resolve())
        except ValueError:
            raise ValueError('Đường dẫn vượt .ba-os') from None
        for current in [self.root, target, *target.parents]:
            if current == self.project_root:
                break
            if current.is_symlink():
                raise ValueError('Không truy cập qua symlink')
        return target

    def initialize(self):
        for relative, content in [('STATUS.md', '# Trạng thái\n\nChưa xác định.\n'),
                                  ('facts.md', '# Facts\n\nChưa có bằng chứng được ghi.\n')]:
            target = self.path(relative)
            if not target.exists():
                self.write(relative, content)
        self.path('decisions').mkdir(parents=True, exist_ok=True)

    def read(self, relative):
        return self.path(relative).read_text(encoding='utf-8')

    def write(self, relative, content):
        target = self.path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
        return target

    def write_decision(self, number, content):
        if type(number) is not int or number < 1:
            raise ValueError('Số ADR phải là số nguyên dương')
        return self.write(f'decisions/ADR-{number:03d}.md', content)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('project_root', type=Path)
    parser.add_argument('action', choices=['init', 'read', 'write'])
    parser.add_argument('--path', default='STATUS.md')
    parser.add_argument('--text', default='')
    args = parser.parse_args()
    memory = LocalMemory(args.project_root)
    if args.action == 'init':
        memory.initialize()
    elif args.action == 'read':
        print(memory.read(args.path))
    else:
        memory.write(args.path, args.text)

if __name__ == '__main__':
    main()

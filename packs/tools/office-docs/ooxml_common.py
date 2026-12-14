# SPDX-License-Identifier: MIT
"""Hàm tạo package và namespace dùng chung, không truy cập mạng."""
import io
import os
import posixpath
import tempfile
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET

from ooxml_security import ZIP_FIXED_TIME, clean_xml_text

NS = {'w': 'http://schemas.openxmlformats.org/wordprocessingml/2006/main',
      's': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
      'p': 'http://schemas.openxmlformats.org/presentationml/2006/main',
      'a': 'http://schemas.openxmlformats.org/drawingml/2006/main',
      'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships',
      'rel': 'http://schemas.openxmlformats.org/package/2006/relationships',
      'ct': 'http://schemas.openxmlformats.org/package/2006/content-types'}
for prefix in ('w', 's', 'p', 'a', 'r'):
    ET.register_namespace(prefix, NS[prefix])
REL = NS['r'] + '/'


def q(name):
    prefix, local = name.split(':')
    return '{' + NS[prefix] + '}' + local


def el(name, attrs=None, text=None):
    node = ET.Element(q(name), {q(k) if ':' in k else k: str(v) for k, v in (attrs or {}).items()})
    if text is not None:
        node.text = clean_xml_text(text)
    return node


def sub(parent, name, attrs=None, text=None):
    node = el(name, attrs, text)
    parent.append(node)
    return node


def xml(node):
    raw = ET.tostring(node, encoding='utf-8', xml_declaration=True)
    if node.tag.startswith('{' + NS['s'] + '}'):
        raw = (raw.replace(b'xmlns:s="' + NS['s'].encode() + b'"', b'xmlns="' + NS['s'].encode() + b'"')
                  .replace(b'<s:', b'<').replace(b'</s:', b'</'))
    return raw


def relationships(items):
    root = ET.Element('Relationships', {'xmlns': NS['rel']})
    for rid, kind, target in items:
        ET.SubElement(root, 'Relationship', {'Id': str(rid), 'Type': REL + kind, 'Target': str(target)})
    return xml(root)


def resolve_target(source, target):
    parsed = urlsplit(target)
    decoded = unquote(parsed.path)
    if parsed.scheme or parsed.netloc or '\\' in decoded or '\x00' in decoded:
        raise ValueError('Relationship nội bộ không an toàn')
    result = posixpath.normpath(decoded.lstrip('/') if decoded.startswith('/') else
                                posixpath.join(posixpath.dirname(source), decoded))
    if result in {'.', '..'} or result.startswith('../'):
        raise ValueError('Relationship vượt phạm vi package')
    return result


def rels_source(name):
    if name == '_rels/.rels':
        return ''
    directory, filename = name.rsplit('/_rels/', 1)
    return directory + '/' + filename.removesuffix('.rels')


def rels_name(source):
    directory, filename = posixpath.split(source)
    return directory + '/_rels/' + filename + '.rels'


def package(parts, overrides, title='', timestamp=None):
    root = ET.Element('Types', {'xmlns': NS['ct']})
    ET.SubElement(root, 'Default', {'Extension': 'rels', 'ContentType': 'application/vnd.openxmlformats-package.relationships+xml'})
    ET.SubElement(root, 'Default', {'Extension': 'xml', 'ContentType': 'application/xml'})
    for name, content_type in sorted(overrides.items()):
        ET.SubElement(root, 'Override', {'PartName': '/' + name, 'ContentType': content_type})
    parts = dict(parts)
    stamp = clean_xml_text(timestamp or '2000-01-01T00:00:00Z')
    cp = ET.Element('cp:coreProperties', {'xmlns:cp': 'http://schemas.openxmlformats.org/package/2006/metadata/core-properties',
                                        'xmlns:dc': 'http://purl.org/dc/elements/1.1/',
                                        'xmlns:dcterms': 'http://purl.org/dc/terms/',
                                        'xmlns:xsi': 'http://www.w3.org/2001/XMLSchema-instance'})
    ET.SubElement(cp, 'dc:title').text = clean_xml_text(title)
    for field in ('created', 'modified'):
        ET.SubElement(cp, 'dcterms:' + field, {'xsi:type': 'dcterms:W3CDTF'}).text = stamp
    parts['docProps/core.xml'] = xml(cp)
    app = ET.Element('Properties', {'xmlns': 'http://schemas.openxmlformats.org/officeDocument/2006/extended-properties'})
    ET.SubElement(app, 'Application').text = 'Office Documents'
    parts['docProps/app.xml'] = xml(app)
    for name, kind in [('docProps/core.xml', 'application/vnd.openxmlformats-package.core-properties+xml'),
                       ('docProps/app.xml', 'application/vnd.openxmlformats-officedocument.extended-properties+xml')]:
        ET.SubElement(root, 'Override', {'PartName': '/' + name, 'ContentType': kind})
    parts['[Content_Types].xml'] = xml(root)
    target = next(name for name in overrides if name in {'word/document.xml', 'xl/workbook.xml', 'ppt/presentation.xml'})
    parts['_rels/.rels'] = relationships([('rId1', 'officeDocument', target),
                                          ('rId2', 'metadata/core-properties', 'docProps/core.xml'),
                                          ('rId3', 'extended-properties', 'docProps/app.xml')])
    # core-properties dùng package relationship namespace riêng.
    parts['_rels/.rels'] = parts['_rels/.rels'].replace((REL + 'metadata/core-properties').encode(),
        b'http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties')
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
        for name, data in sorted(parts.items()):
            info = zipfile.ZipInfo(name, ZIP_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data)
    return output.getvalue()


def atomic_output(path, data, force=False):
    path = Path(path)
    if path.exists() and not force:
        raise ValueError('File đã tồn tại; dùng --force để ghi đè')
    if path.is_symlink():
        raise ValueError('Không ghi qua symlink')
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(prefix='.office-', dir=path.parent)
    try:
        with os.fdopen(descriptor, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        if not force and path.exists():
            raise ValueError('File đích vừa xuất hiện; từ chối ghi đè')
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def column_name(index):
    result = ''
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result

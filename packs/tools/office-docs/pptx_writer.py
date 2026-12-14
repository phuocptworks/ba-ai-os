# SPDX-License-Identifier: MIT
"""Sinh slide 16:9 với chuỗi layout/master/theme đầy đủ và phân trang."""
import textwrap

from ooxml_common import el, sub, xml, package, relationships
from ooxml_security import clean_xml_text

PPT_TYPE = 'application/vnd.openxmlformats-officedocument.presentationml.'
WIDTH, HEIGHT = 12192000, 6858000


def wrapped(value, width):
    lines = []
    for line in clean_xml_text(value).split('\n'):
        lines.extend(textwrap.wrap(line, width=max(1, width), break_long_words=True,
                                   break_on_hyphens=False, replace_whitespace=False) or [''])
    return lines


def tree(parent):
    cs = sub(parent, 'p:cSld')
    sp = sub(cs, 'p:spTree')
    nv = sub(sp, 'p:nvGrpSpPr')
    sub(nv, 'p:cNvPr', {'id': 1, 'name': ''})
    sub(nv, 'p:cNvGrpSpPr')
    sub(nv, 'p:nvPr')
    transform = sub(sub(sp, 'p:grpSpPr'), 'a:xfrm')
    for name, attrs in [('off', {'x': 0, 'y': 0}), ('ext', {'cx': 0, 'cy': 0}),
                        ('chOff', {'x': 0, 'y': 0}), ('chExt', {'cx': 0, 'cy': 0})]:
        sub(transform, 'a:' + name, attrs)
    return sp


def text_body(parent, tag, lines, size=2000, color='0F172A', bold=False):
    tx = sub(parent, tag)
    bp = sub(tx, 'a:bodyPr', {'wrap': 'square', 'anchor': 't'})
    sub(bp, 'a:normAutofit')
    sub(tx, 'a:lstStyle')
    for line in lines or ['']:
        paragraph = sub(tx, 'a:p')
        pp = sub(paragraph, 'a:pPr')
        spacing = sub(pp, 'a:lnSpc')
        sub(spacing, 'a:spcPct', {'val': 110000})
        r = sub(paragraph, 'a:r')
        rp = sub(r, 'a:rPr', {'lang': 'vi-VN', 'sz': size, 'b': int(bold)})
        sub(sub(rp, 'a:solidFill'), 'a:srgbClr', {'val': color})
        for font in ('latin', 'ea', 'cs'):
            sub(rp, 'a:' + font, {'typeface': 'Calibri'})
        sub(r, 'a:t', text=line)
        sub(paragraph, 'a:endParaRPr', {'lang': 'vi-VN', 'sz': size})
    return tx


def textbox(parent, lines, x, y, width, height, title=False, size=2000, fill=None):
    shape = sub(parent, 'p:sp')
    nv = sub(shape, 'p:nvSpPr')
    identifier = len(parent)
    sub(nv, 'p:cNvPr', {'id': identifier, 'name': 'Text ' + str(identifier)})
    sub(nv, 'p:cNvSpPr', {'txBox': 1})
    props = sub(nv, 'p:nvPr')
    if title:
        sub(props, 'p:ph', {'type': 'title'})
    sp = sub(shape, 'p:spPr')
    tr = sub(sp, 'a:xfrm')
    sub(tr, 'a:off', {'x': x, 'y': y})
    sub(tr, 'a:ext', {'cx': width, 'cy': height})
    sub(sub(sp, 'a:prstGeom', {'prst': 'rect'}), 'a:avLst')
    if fill:
        sub(sub(sp, 'a:solidFill'), 'a:srgbClr', {'val': fill})
    text_body(shape, 'p:txBody', lines, size=size, bold=title)


def _table(parent, headers, rows, widths):
    gf = sub(parent, 'p:graphicFrame')
    nv = sub(gf, 'p:nvGraphicFramePr')
    sub(nv, 'p:cNvPr', {'id': len(parent), 'name': 'Table'})
    sub(nv, 'p:cNvGraphicFramePr')
    sub(nv, 'p:nvPr')
    transform = sub(gf, 'p:xfrm')
    row_heights = [max(len(wrapped(v, widths[i])) for i, v in enumerate(row)) * 260000 + 100000
                   for row in [headers] + rows]
    sub(transform, 'a:off', {'x': 600000, 'y': 1450000})
    sub(transform, 'a:ext', {'cx': 10992000, 'cy': sum(row_heights)})
    graphic = sub(gf, 'a:graphic')
    gd = sub(graphic, 'a:graphicData', {'uri': 'http://schemas.openxmlformats.org/drawingml/2006/table'})
    tbl = sub(gd, 'a:tbl')
    sub(tbl, 'a:tblPr', {'firstRow': 1, 'bandRow': 1})
    grid = sub(tbl, 'a:tblGrid')
    for _ in headers:
        sub(grid, 'a:gridCol', {'w': 10992000 // len(headers)})
    for ri, row in enumerate([headers] + rows):
        tr = sub(tbl, 'a:tr', {'h': row_heights[ri]})
        for ci, value in enumerate(row):
            tc = sub(tr, 'a:tc')
            text_body(tc, 'a:txBody', wrapped(value, widths[ci]), size=1600, bold=ri == 0)
            sub(tc, 'a:tcPr')


def paginate(spec):
    slides = []
    for item in spec.get('slides', []):
        layout = item.get('layout', 'bullets')
        title = clean_xml_text(item.get('title', ''))
        if len(wrapped(title, 65)) > 2:
            raise ValueError('Tiêu đề slide quá dài; tối đa hai dòng 65 ký tự')
        if layout in {'title', 'kpi_summary'}:
            if layout == 'kpi_summary' and len(item.get('kpis', [])) > 4:
                raise ValueError('kpi_summary hỗ trợ tối đa 4 KPI')
            slides.append(dict(item, layout=layout))
        elif layout == 'bullets':
            lines = []
            for bullet in item.get('bullets', item.get('key_points', [])):
                block = wrapped(bullet, 85)
                lines.extend([('• ' if i == 0 else '  ') + line for i, line in enumerate(block)])
            for i in range(0, max(1, len(lines)), 12):
                slides.append({'layout': layout, 'title': title + (' (tiếp)' if i else ''), '_lines': lines[i:i + 12]})
        elif layout == 'table':
            table = item.get('table', item)
            headers, rows = table.get('headers', []), table.get('rows', [])
            if not headers or len(headers) > 8 or any(len(r) != len(headers) for r in rows):
                raise ValueError('Slide table cần 1..8 cột và hàng cùng số cột')
            widths = [max(8, 115 // len(headers))] * len(headers)
            head_lines = max(len(wrapped(h, widths[i])) for i, h in enumerate(headers))
            budget = 16 - head_lines
            if budget < 2:
                raise ValueError('Header table quá dài')
            pages, page, used = [], [], 0
            for row in rows:
                chunks = [wrapped(v, widths[i]) for i, v in enumerate(row)]
                count = max(map(len, chunks))
                for start in range(0, count, budget - 1):
                    segment = ['\n'.join(c[start:start + budget - 1]) for c in chunks]
                    cost = max(1, min(budget - 1, count - start)) + 1
                    if page and used + cost > budget:
                        pages.append(page)
                        page, used = [], 0
                    page.append(segment)
                    used += cost
            pages.append(page)
            for i, page in enumerate(pages):
                slides.append({'layout': layout, 'title': title + (' (tiếp)' if i else ''),
                               '_headers': headers, '_rows': page, '_widths': widths})
        else:
            raise ValueError('Layout không hỗ trợ: ' + str(layout))
    if not slides or len(slides) > 500:
        raise ValueError('Presentation cần 1..500 slide sau phân trang')
    return slides


def _theme():
    root = el('a:theme', {'name': 'Office Documents'})
    elements = sub(root, 'a:themeElements')
    colors = sub(elements, 'a:clrScheme', {'name': 'Neutral'})
    for name, color in [('dk1', '000000'), ('lt1', 'FFFFFF'), ('dk2', '0F172A'), ('lt2', 'F8FAFC'),
                        ('accent1', '1D4ED8'), ('accent2', '15803D'), ('accent3', 'B45309'), ('accent4', '64748B'),
                        ('accent5', '7C3AED'), ('accent6', '0891B2'), ('hlink', '1D4ED8'), ('folHlink', '7C3AED')]:
        sub(sub(colors, 'a:' + name), 'a:srgbClr', {'val': color})
    fonts = sub(elements, 'a:fontScheme', {'name': 'Calibri'})
    for kind in ('majorFont', 'minorFont'):
        font = sub(fonts, 'a:' + kind)
        for tag in ('latin', 'ea', 'cs'):
            sub(font, 'a:' + tag, {'typeface': 'Calibri'})
    formats = sub(elements, 'a:fmtScheme', {'name': 'Simple'})
    fills = sub(formats, 'a:fillStyleLst')
    for _ in range(3):
        sub(sub(fills, 'a:solidFill'), 'a:schemeClr', {'val': 'phClr'})
    lines = sub(formats, 'a:lnStyleLst')
    for width in (6350, 12700, 19050):
        line = sub(lines, 'a:ln', {'w': width, 'cap': 'flat', 'cmpd': 'sng', 'algn': 'ctr'})
        sub(sub(line, 'a:solidFill'), 'a:schemeClr', {'val': 'phClr'})
        sub(line, 'a:prstDash', {'val': 'solid'})
    effects = sub(formats, 'a:effectStyleLst')
    for _ in range(3):
        sub(sub(effects, 'a:effectStyle'), 'a:effectLst')
    backgrounds = sub(formats, 'a:bgFillStyleLst')
    for _ in range(3):
        sub(sub(backgrounds, 'a:solidFill'), 'a:schemeClr', {'val': 'phClr'})
    return xml(root)


def write_pptx(spec):
    if not isinstance(spec, dict) or not isinstance(spec.get('slides'), list):
        raise ValueError('PPTX spec cần slides dạng list')
    slides = paginate(spec)
    root = el('p:presentation')
    sub(sub(root, 'p:sldMasterIdLst'), 'p:sldMasterId', {'id': 2147483648, 'r:id': 'rIdMaster'})
    ids = sub(root, 'p:sldIdLst')
    for i in range(1, len(slides) + 1):
        sub(ids, 'p:sldId', {'id': 255 + i, 'r:id': 'rId' + str(i)})
    sub(root, 'p:sldSz', {'cx': WIDTH, 'cy': HEIGHT, 'type': 'screen16x9'})
    sub(root, 'p:notesSz', {'cx': HEIGHT, 'cy': WIDTH})
    master = el('p:sldMaster')
    tree(master)
    sub(master, 'p:clrMap', {k: v for k, v in [('bg1', 'lt1'), ('tx1', 'dk1'), ('bg2', 'lt2'), ('tx2', 'dk2')]} |
        {k: k for k in ['accent1', 'accent2', 'accent3', 'accent4', 'accent5', 'accent6', 'hlink', 'folHlink']})
    sub(sub(master, 'p:sldLayoutIdLst'), 'p:sldLayoutId', {'id': 2147483648, 'r:id': 'rIdLayout'})
    layout = el('p:sldLayout', {'type': 'blank', 'preserve': 1})
    tree(layout)
    sub(sub(layout, 'p:clrMapOvr'), 'a:masterClrMapping')
    parts = {'ppt/presentation.xml': xml(root), 'ppt/slideMasters/slideMaster1.xml': xml(master),
             'ppt/slideLayouts/slideLayout1.xml': xml(layout), 'ppt/theme/theme1.xml': _theme(),
             'ppt/_rels/presentation.xml.rels': relationships([('rIdMaster', 'slideMaster', 'slideMasters/slideMaster1.xml')] +
                 [('rId' + str(i), 'slide', f'slides/slide{i}.xml') for i in range(1, len(slides) + 1)]),
             'ppt/slideMasters/_rels/slideMaster1.xml.rels': relationships([('rIdLayout', 'slideLayout', '../slideLayouts/slideLayout1.xml'),
                 ('rIdTheme', 'theme', '../theme/theme1.xml')]),
             'ppt/slideLayouts/_rels/slideLayout1.xml.rels': relationships([('rIdMaster', 'slideMaster', '../slideMasters/slideMaster1.xml')])}
    overrides = {name: PPT_TYPE + kind + '+xml' for name, kind in [('ppt/presentation.xml', 'presentation.main'),
        ('ppt/slideMasters/slideMaster1.xml', 'slideMaster'), ('ppt/slideLayouts/slideLayout1.xml', 'slideLayout')]}
    overrides['ppt/theme/theme1.xml'] = 'application/vnd.openxmlformats-officedocument.theme+xml'
    for i, item in enumerate(slides, 1):
        slide = el('p:sld')
        sp = tree(slide)
        textbox(sp, wrapped(item.get('title', ''), 65), 600000, 250000, 10992000, 1100000, title=True, size=2800)
        kind = item['layout']
        if kind == 'title':
            lines = wrapped(item.get('subtitle', ''), 85)
            if len(lines) > 10:
                raise ValueError('Subtitle quá dài cho title slide')
            textbox(sp, lines, 600000, 2000000, 10992000, 4000000, size=2400)
        elif kind == 'bullets':
            textbox(sp, item['_lines'], 600000, 1450000, 10992000, 4800000)
        elif kind == 'kpi_summary':
            for j, kpi in enumerate(item.get('kpis', [])):
                lines = wrapped(kpi.get('label', ''), 21) + wrapped(kpi.get('value', ''), 21)
                if kpi.get('note'):
                    lines += wrapped(kpi.get('note', ''), 21)
                if len(lines) > 6:
                    raise ValueError('KPI quá dài cho card')
                textbox(sp, lines, 600000 + j * 2760000, 1450000, 2580000, 1900000, size=1800, fill='F1F5F9')
            points = item.get('key_points', item.get('bullets', []))
            lines = [line for point in points for line in wrapped('• ' + clean_xml_text(point), 90)]
            if len(lines) > 7:
                raise ValueError('Key points quá dài; dùng bullets để tự phân trang')
            if lines:
                textbox(sp, lines, 600000, 3600000, 10992000, 2500000, size=1800)
        else:
            _table(sp, item['_headers'], item['_rows'], item['_widths'])
        sub(sub(slide, 'p:clrMapOvr'), 'a:masterClrMapping')
        name = f'ppt/slides/slide{i}.xml'
        parts[name] = xml(slide)
        parts[f'ppt/slides/_rels/slide{i}.xml.rels'] = relationships([('rIdLayout', 'slideLayout', '../slideLayouts/slideLayout1.xml')])
        overrides[name] = PPT_TYPE + 'slide+xml'
    return package(parts, overrides, spec.get('title', ''), spec.get('timestamp'))

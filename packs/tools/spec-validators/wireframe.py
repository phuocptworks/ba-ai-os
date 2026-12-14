# SPDX-License-Identifier: MIT
"""Wireframe offline: schema đóng, DOM textContent, dữ liệu mẫu rõ ràng."""
import html
import json
import math
import re

from mermaid_tools import CSP

MAX_HTML_BYTES = 200 * 1024
COMPONENT_KEYS = {'nav': {'type', 'title', 'items'}, 'kpi': {'type', 'title', 'items'},
                  'filter': {'type', 'title', 'fields'}, 'table': {'type', 'title', 'headers', 'rows'},
                  'form': {'type', 'title', 'fields', 'submit_label'},
                  'modal': {'type', 'title', 'body', 'button_label'}, 'badge': {'type', 'label', 'status'}}


def _object(value, allowed, required=()):
    if not isinstance(value, dict) or set(value) - set(allowed) or set(required) - set(value):
        raise ValueError('Wireframe schema: object thiếu/thừa key')


def _string(value):
    if not isinstance(value, str) or len(value) > 8000:
        raise ValueError('Wireframe cần chuỗi tối đa 8000 ký tự')


def _list(value, limit):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError('Wireframe list vượt giới hạn ' + str(limit))


def validate_wireframe(spec):
    _object(spec, {'title', 'screens'}, {'screens'})
    _list(spec['screens'], 8)
    if not spec['screens']:
        raise ValueError('Wireframe cần ít nhất một screen')
    if 'title' in spec:
        _string(spec['title'])
    identifiers = set()
    def strings(node, depth=0):
        if depth > 32:
            raise ValueError('Wireframe vượt độ sâu 32')
        if isinstance(node, str):
            _string(node)
            normalized = re.sub(r'[\x00-\x20\x7f]', '', node).casefold()
            if re.search(r'(?:javascript|data|vbscript):', normalized):
                raise ValueError('URL scheme bị chặn')
        elif isinstance(node, dict):
            for key, value in node.items():
                strings(key, depth + 1)
                strings(value, depth + 1)
        elif isinstance(node, list):
            for value in node:
                strings(value, depth + 1)
        elif node is not None and not isinstance(node, (int, float, bool)):
            raise ValueError('Giá trị wireframe không hỗ trợ')
        elif isinstance(node, float) and not math.isfinite(node):
            raise ValueError('Số wireframe phải hữu hạn')
    strings(spec)
    for screen in spec['screens']:
        _object(screen, {'id', 'title', 'components'}, {'id', 'title', 'components'})
        _string(screen['id'])
        _string(screen['title'])
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}', screen['id']) or screen['id'] in identifiers:
            raise ValueError('Screen id không hợp lệ hoặc trùng')
        identifiers.add(screen['id'])
        _list(screen['components'], 30)
        for component in screen['components']:
            if not isinstance(component, dict) or component.get('type') not in COMPONENT_KEYS:
                raise ValueError('Component không hỗ trợ')
            kind = component['type']
            _object(component, COMPONENT_KEYS[kind], {'type'})
            for key in ('title', 'label', 'body', 'button_label', 'submit_label', 'status'):
                if key in component:
                    _string(component[key])
            if kind == 'table':
                _list(component.get('headers'), 20)
                if not component['headers']:
                    raise ValueError('Table cần headers')
                for header in component['headers']:
                    _string(header)
                _list(component.get('rows'), 50)
                for row in component['rows']:
                    if not isinstance(row, list) or len(row) != len(component['headers']) or any(isinstance(v, (list, dict)) for v in row):
                        raise ValueError('Table row phải khớp headers và chỉ có scalar')
            if kind in {'nav', 'kpi'}:
                _list(component.get('items'), 12)
                for item in component['items']:
                    keys = {'label', 'screen'} if kind == 'nav' else {'label', 'value'}
                    _object(item, keys, keys)
                    for value in item.values():
                        _string(value)
            if kind in {'form', 'filter'}:
                _list(component.get('fields'), 30)
                fieldnames = set()
                for field in component['fields']:
                    _object(field, {'name', 'label', 'type', 'required', 'placeholder', 'options', 'value'}, {'name', 'label'})
                    for key in ('name', 'label', 'type', 'placeholder', 'value'):
                        if key in field:
                            _string(field[key])
                    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,63}', field['name']) or field['name'] in fieldnames:
                        raise ValueError('Field name không hợp lệ hoặc trùng')
                    fieldnames.add(field['name'])
                    if 'required' in field and type(field['required']) is not bool:
                        raise ValueError('required phải là boolean')
                    if field.get('type', 'text') not in {'text', 'email', 'number', 'date', 'select', 'textarea'}:
                        raise ValueError('Field type không hỗ trợ')
                    if 'options' in field:
                        _list(field['options'], 50)
                        for option in field['options']:
                            _string(option)
            if kind == 'badge' and component.get('status', 'neutral') not in {'neutral', 'success', 'warning', 'danger'}:
                raise ValueError('Badge status không hỗ trợ')
    for screen in spec['screens']:
        for component in screen['components']:
            if component['type'] == 'nav' and any(i['screen'] not in identifiers for i in component['items']):
                raise ValueError('Nav trỏ tới screen không tồn tại')
    return spec


STYLE = """body{margin:0;background:#F8FAFC;color:#0F172A;font:15px system-ui}header{padding:20px 32px;background:#0F172A;color:#FFFFFF}main{max-width:1180px;margin:24px auto;padding:0 20px}.banner{padding:12px;background:#DBEAFE;color:#1D4ED8;font-weight:700}nav,.cards,.filter{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}.panel,.card{background:#FFFFFF;border:1px solid #E2E8F0;border-radius:10px;padding:20px;margin:16px 0}.card{min-width:160px}.metric{font-size:28px;font-weight:700}button{border:0;border-radius:6px;background:#1D4ED8;color:#FFFFFF;padding:10px 16px;cursor:pointer}label{display:grid;gap:6px;margin:10px 0}input,select,textarea{font:inherit;border:1px solid #CBD5E1;padding:9px;border-radius:6px}table{width:100%;border-collapse:collapse}td,th{text-align:left;padding:12px;border-bottom:1px solid #E2E8F0;overflow-wrap:anywhere}th{background:#F1F5F9}.table-scroll{overflow:auto}.badge{border-radius:20px;padding:6px 12px;background:#E2E8F0;display:inline-block}.success{background:#DCFCE7}.warning{background:#FEF3C7}.danger{background:#FEE2E2}dialog{border:1px solid #CBD5E1;border-radius:12px;max-width:600px}dialog::backdrop{background:#0F172A88}[hidden]{display:none!important}.message{color:#15803D}*{box-sizing:border-box}"""
SCRIPT = """'use strict';
const spec=JSON.parse(document.getElementById('wireframe-data').textContent);
const root=document.getElementById('app');
function element(tag,text,cls){const node=document.createElement(tag);if(text!==undefined){node.textContent=String(text??'');}if(cls){node.className=cls;}return node;}
const screens=new Map();
function show(id){screens.forEach((screen,key)=>{screen.hidden=key!==id;});}
function button(label,action){const node=element('button',label);node.type='button';node.addEventListener('click',action);return node;}
function fields(container,list,prefix){list.forEach(field=>{const label=element('label',field.label);let input;if(field.type==='select'){input=element('select');input.append(element('option',''));(field.options||[]).forEach(option=>{const item=element('option',option);item.value=option;input.append(item);});}else if(field.type==='textarea'){input=element('textarea');}else{input=element('input');input.type=field.type||'text';}input.name=field.name;input.id=prefix+'-'+field.name;input.required=field.required===true;if(field.placeholder){input.placeholder=field.placeholder;}if(field.value){input.value=field.value;}label.append(input);container.append(label);});}
const nav=element('nav');spec.screens.forEach(screen=>nav.append(button(screen.title,()=>show(screen.id))));root.append(nav);
spec.screens.forEach((screen,screenIndex)=>{const page=element('section');page.hidden=screenIndex!==0;screens.set(screen.id,page);page.append(element('h1',screen.title));screen.components.forEach((component,index)=>{const kind=component.type;const panel=element('section',undefined,kind==='filter'?'panel filter':'panel');if(component.title){panel.append(element('h2',component.title));}
if(kind==='nav'){const group=element('nav');component.items.forEach(item=>group.append(button(item.label,()=>show(item.screen))));panel.append(group);}
if(kind==='kpi'){const group=element('div',undefined,'cards');component.items.forEach(item=>{const card=element('article',undefined,'card');card.append(element('p',item.label),element('p',item.value,'metric'));group.append(card);});panel.append(group);}
if(kind==='badge'){panel.append(element('span',component.label,'badge '+(component.status||'neutral')));}
if(kind==='table'){const wrap=element('div',undefined,'table-scroll');const table=element('table');const head=element('thead');const hr=element('tr');component.headers.forEach(text=>hr.append(element('th',text)));head.append(hr);table.append(head);const body=element('tbody');component.rows.forEach(row=>{const tr=element('tr');row.forEach(text=>tr.append(element('td',text)));body.append(tr);});table.append(body);wrap.append(table);panel.append(wrap);}
if(kind==='filter'){fields(panel,component.fields,screen.id+'-'+index);panel.addEventListener('input',()=>{const terms=Array.from(panel.querySelectorAll('input,select,textarea')).map(node=>node.value.toLowerCase()).filter(Boolean);page.querySelectorAll('tbody tr').forEach(row=>{const text=row.textContent.toLowerCase();row.hidden=!terms.every(term=>text.includes(term));});});}
if(kind==='form'){const form=element('form');fields(form,component.fields,screen.id+'-'+index);const submit=element('button',component.submit_label||'Kiểm tra');submit.type='submit';const message=element('p','','message');message.setAttribute('role','status');form.append(submit,message);form.addEventListener('submit',event=>{event.preventDefault();if(form.reportValidity()){message.textContent='Dữ liệu mẫu hợp lệ; chưa gửi tới hệ thống.';}});panel.append(form);}
if(kind==='modal'){const dialog=element('dialog');dialog.append(element('h2',component.title||'Chi tiết'),element('p',component.body||''));dialog.append(button('Đóng',()=>dialog.close()));panel.append(button(component.button_label||'Mở chi tiết',()=>dialog.showModal()),dialog);}
page.append(panel);});root.append(page);});"""


def build_wireframe(spec):
    validate_wireframe(spec)
    serialized = json.dumps(spec, ensure_ascii=False, separators=(',', ':'), allow_nan=False)
    serialized = (serialized.replace('</', '<\\/').replace('<', '\\u003c').replace('>', '\\u003e')
                  .replace('&', '\\u0026').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029'))
    title = html.escape(spec.get('title', 'Wireframe'), quote=True)
    content = '<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="' + html.escape(CSP, quote=True) + '"><title>' + title + '</title><style>' + STYLE + '</style><header>' + title + '</header><div class="banner">Interactive Wireframe Prototype — Sample Data</div><main id="app"></main><noscript>Cần bật JavaScript để xem prototype offline.</noscript><script id="wireframe-data" type="application/json">' + serialized + '</script><script>' + SCRIPT + '</script></html>'
    if len(content.encode('utf-8')) > MAX_HTML_BYTES:
        raise ValueError('Output HTML vượt 200 KB')
    return content

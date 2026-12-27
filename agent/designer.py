"""Native project jobs for the session-owned SPC6 editor, using its design panels."""
from __future__ import annotations

import json
from pathlib import Path
import re
import threading
import time
import xml.etree.ElementTree as ET

from design_plan import (ACTIONS, CLASSES, EVENTS, MODES, TOOLS, asset_name, check,
                         color, safe_child, validate)


def step(op, **kwargs):
    return dict(op=op, **kwargs)


def guard_output(path):
    check(not path.parent.exists() and not path.parent.is_symlink(), 'Use a new project directory')
    picker_path = path.parent.with_suffix('.hmiproj')
    check(not picker_path.exists() and not picker_path.is_symlink(), 'Save As name is taken')
    return picker_path


def save_dialog(pid, target):
    """Confirm only the editor-owned SPC6 Save As picker for a fresh absolute path."""
    import ctypes as c
    from ctypes import wintypes as w
    u = c.windll.user32
    callback = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    send = u.SendMessageTimeoutW
    send.argtypes = (w.HWND, w.UINT, w.WPARAM, w.LPARAM, w.UINT, w.UINT, c.POINTER(c.c_size_t))
    send.restype = c.c_ssize_t
    u.GetDlgItem.restype = w.HWND
    u.GetParent.restype = w.HWND

    def title(hwnd):
        buf = c.create_unicode_buffer(160)
        u.GetWindowTextW(w.HWND(hwnd), buf, len(buf))
        return buf.value

    def kind(hwnd):
        buf = c.create_unicode_buffer(100)
        u.GetClassNameW(w.HWND(hwnd), buf, len(buf))
        return buf.value

    def own(hwnd):
        process = w.DWORD()
        u.GetWindowThreadProcessId(w.HWND(hwnd), c.byref(process))
        return process.value == pid and u.IsWindowVisible(w.HWND(hwnd)) and u.IsWindowEnabled(w.HWND(hwnd))

    windows, edits = [], []

    @callback
    def window(hwnd, unused):
        if own(hwnd) and kind(hwnd) == '#32770' and title(hwnd) == '将工程另存为':
            windows.append(hwnd)
        return True

    @callback
    def edit(hwnd, unused):
        if (own(hwnd) and kind(hwnd) == 'Edit' and u.GetDlgCtrlID(w.HWND(hwnd)) == 1001
                and kind(u.GetParent(w.HWND(hwnd))) == 'ComboBox'):
            edits.append(hwnd)
        return True

    u.EnumWindows(window, 0)
    if len(windows) != 1:
        return False
    dlg = windows[0]
    u.EnumChildWindows(w.HWND(dlg), edit, 0)
    ok = u.GetDlgItem(w.HWND(dlg), 1)
    if len(edits) != 1 or not ok or not own(ok) or kind(ok) != 'Button' or title(ok) != '保存(&S)':
        return False
    if not target.is_absolute() or target.exists() or not target.parent.is_dir() or target.with_suffix("").exists():
        raise ValueError('Save As requires a new name inside the workspace')
    name = c.create_unicode_buffer(str(target))
    back = c.create_unicode_buffer(len(name) + 1)
    result = c.c_size_t()
    def message(code, wp, buf):
        if not send(edits[0], code, wp, c.addressof(buf), 2, 4000, c.byref(result)) or not result.value:
            raise RuntimeError('Filename control did not respond')
    message(12, 0, name)
    message(13, len(back), back)
    if back.value != str(target) or not own(ok) or not own(dlg) or target.exists() or target.with_suffix("").exists():
        raise RuntimeError('Save As target changed')
    if not u.PostMessageW(w.HWND(ok), 0x00F5, 0, 0):
        raise RuntimeError('Could not submit Save As')
    return True

def image_file(workspace, project, basename):
    name = asset_name(basename)
    src, dst = workspace / 'assets' / name, project.parent / 'images' / name
    check(src.resolve() == src and dst.resolve() == dst and not src.is_symlink() and
          not dst.is_symlink(), 'Redirected asset path')
    check(src.is_file() and src.stat().st_size <= 4 * 1024 ** 2, 'Missing or oversized asset')
    data = src.read_bytes()
    if name.endswith('.svg'):
        check(b'<!' not in data and b'\0' not in data, 'Use a static UTF-8 SVG')
        root = ET.fromstring(data.decode('utf-8-sig'))
        check(root.tag == '{http://www.w3.org/2000/svg}svg', 'Expected an SVG')
        for el in root.iter():
            check(el.tag.rsplit('}', 1)[-1] in {'svg', 'g', 'path', 'line', 'rect', 'circle',
                  'ellipse', 'polygon', 'polyline', 'title', 'desc'}, 'Only vector primitives are supported')
            for k, v in el.attrib.items():
                key = k.rsplit('}', 1)[-1].lower()
                check(not key.startswith('on') and key not in ('src', 'href', 'style') and
                      'url' not in v.lower(), 'External content is not supported')
    else:
        check(data.startswith(b'\x89PNG\r\n\x1a\n'), 'Expected PNG data')
    if dst.exists():
        check(dst.is_file() and dst.stat().st_size == len(data) and dst.read_bytes() == data,
              'Use a unique asset name. Existing project resources are retained')
    return dst, data


def label(page):
    return f"{page['number']:05d}:{page['name']}"


def group():
    return step('go', text='变量组_2', delay=230)


def columns():
    return step('grid', limit=1024, cols=[0, 1, 2, 3, 6, 7])


def verify_tags(info, connection=None):
    check(len(info['rows']) == info['r'], 'Too many tags for one request')
    result = {}
    for _, name, source, dtype, node, cycle in info['rows']:
        check(name and name not in result, 'Ambiguous variable name')
        if connection:
            expected = connection['tags'].get(name)
            address = '|var|CODESYS SoftMotion Win V3.Application.' + connection['program'] + '.' + name
            check(source == '标签通讯_301' and dtype == ('Bool' if expected == 'Boolean' else expected)
                  and re.fullmatch(r'ns=\d+;s=' + re.escape(address), node) and cycle == '100ms',
                  'Unexpected local OPC UA binding for ' + name)
        else:
            check(source == '<内部变量>', 'External binding requires an explicit connection')
        result[name] = dtype
    if connection:
        check(result.keys() == connection['tags'].keys(), 'External variable list differs from the request')
    return result


def event_list(control, key):
    value = control.get(key, [])
    return value if isinstance(value, list) else [value]


def controls(pages):
    return (obj for page in pages for obj in page['controls'])


def check_internal(pages, tags):
    for obj in controls(pages):
        bindings = [obj['tag']] if 'tag' in obj else []
        for key in EVENTS:
            bindings.extend(e['tag'] for e in event_list(obj, key) if 'tag' in e)
        check(all(tags.get(t) == 'Int16' for t in bindings), 'Expected an internal Int16 binding')


def build_style(kind, style):
    selector = {'text': 'QSSLabel', 'number': 'QSSLineEdit', 'button': 'QSSButton'}[kind]
    css = []
    for field, prop in (('color', 'color'), ('fill', 'background-color')):
        if field in style:
            css.append(f'{prop}: {color(style[field])};')
    if 'border' in style:
        css.append(f"border: 1px solid {color(style['border'])};")
    elif 'fill' in style or kind != 'button':
        css.append('border: 0px;')
    if 'radius' in style:
        css.append(f"border-radius: {style['radius']}px;")
    if 'fill' not in style and kind == 'text':
        css.append('background: transparent;')
    result = selector + ' { ' + ' '.join(css) + ' }'
    if kind == 'button' and 'fill' in style:
        value = style['fill']
        pressed = '#' + ''.join(f'{int(int(value[i:i+2], 16)*0.72):02x}' for i in (1, 3, 5))
        result += ' QSSButton:pressed { background-color: ' + pressed + '; }'
        result += ' QSSButton:disabled { color: #647684; background-color: #dfe7eb; }'
    return result


def appearance(kind, style):
    steps = []
    if kind == 'rect':
        return [step('select', cat='外观'),
                step('paint', fill=style['fill'], stroke=style.get('border', style['fill']))]
    if {'size', 'bold', 'align'} & style.keys():
        steps.append(step('select', cat='文本'))
        if 'size' in style or 'bold' in style:
            steps.extend([step('font-dialog', delay=190), step('set-font', size=style.get('size', 16),
                          bold=style.get('bold', False), delay=180)])
        if 'align' in style and kind != 'button':
            align = {'left': '居左', 'center': '居中', 'right': '居右'}
            steps.append(step('option', cls='FontEditor', option=align[style['align']]))
    if {'fill', 'border', 'color', 'radius'} & style.keys():
        steps.extend([step('select', cat='样式'), step('focus', enter=True),
                      step('qss', value=build_style(kind, style)), step('focus', enter=False, delay=120)])
    return steps


def trend_steps(control, prefix):
    def cell(row, column):
        return step('cell', cls='TrendTable', at=[row, column], delay=100)

    seconds = control['seconds']
    steps = [step('select', cat='常规'), step('plot-only'), step('select', cat='X轴'),
             step('axis-time', seconds=seconds)]
    for key, side in (('left', '数值轴左边'), ('right', '数值轴右边')):
        low, high, _ = control[key]
        steps.extend([step('select', cat=side), step('axis-range', low=low, high=high, side=side)])
    steps.extend([step('select', cat='轴'),
                  step('axis-ticks', intervals=[max(1, seconds // 5), control['left'][2], control['right'][2]]),
                  step('select', cat='趋势')])
    for i, curve in enumerate(control['curves']):
        steps.extend([step('trend-add', delay=160), cell(i, 0),
                      step('enter', cls='TrendTable', value=curve['text']),
                      cell(i, 3), step('trend-int', value=curve.get('width', 2)),
                      cell(i, 4), step('trend-int', value=seconds * 10 + 40),
                      cell(i, 7), step('trend-dialog', delay=275),
                      step('cycle', tag=prefix + curve['tag'], interval=1, delay=260)])
        if curve['axis'] == 'right':
            steps.extend([cell(i, 8), step('enter', cls='TrendTable', value='右侧Y2轴', mode='combo')])
        steps.extend([cell(i, 9), step('trend-color', color=curve['color'])])
    steps.extend([step('verify-curves', curves=control['curves']), step('select', cat='外观'),
                  step('plot-appearance', fill='#ffffff', ink='#4b6278', secondary='#914c12')])
    return steps


def binding(control, prefix, page_names):
    kind = control['type']
    steps = []
    if kind == 'trend' and 'curves' in control:
        return trend_steps(control, prefix)
    if kind == 'number' and {'tag', 'mode', 'digits', 'decimals'} & control.keys():
        steps.append(step('select', cat='常规'))
        if 'mode' in control or not control.get('update') or prefix:
            steps.append(step('option', cls='NumberIOFieldEditor', option=MODES[control.get('mode', 'display')]))
        if 'tag' in control:
            steps.append(step('option', cls='NumberIOFieldEditor', option=(control['tag'] if control['tag'].startswith('$') else prefix + control['tag'])))
        if 'digits' in control or 'decimals' in control:
            steps.append(step('precision', width=control.get('digits', 8), places=control.get('decimals', 0)))
    if kind == 'button':
        for key, cat in zip(EVENTS, ['单击', '按下', '释放']):
            events = event_list(control, key)
            if not events:
                continue
            steps.append(step('select', cat=cat))
            args = []
            for i, event in enumerate(events):
                func = ACTIONS[event['action']]
                arg = page_names[event['page']] if 'page' in event else prefix + event['tag']
                steps.extend([step('new-function', name=func), step('arg', path=[i, 0]),
                              step('enter', cls='FuncView', mode='combo', value=arg)])
                args.append([func, arg])
            steps.append(step('check-events', events=args))
        if 'gate' in control:
            gate = control['gate']
            steps.extend([step('select', cat='启用对象'), step('access-check'),
                          step('option', cls='EnableObjectEditor', option=prefix + gate['tag'])])
            if gate.get('invert'):
                steps.append(step('gate-invert'))
    if kind in ('bit', 'word') and 'states' in control:
        states = control['states']
        steps.extend([step('select', cat='常规'),
                      step('option', cls=CLASSES[kind] + 'Editor', option=prefix + control['tag']),
                      step('select', cat='状态')])
        if kind == 'word':
            steps.extend(step('state-cell', y=i, cmd='add', delay=60) for i in range(4, len(states)))
            # The SPC6 default row uses a separate image editor.
            steps.extend([step('cell', cls='StatusTable', at=[0, 1]), step('default-image')])
        for y, state in enumerate(states, int(kind == 'word')):
            steps.extend([step('state-cell', y=y, cmd='clear', delay=60),
                          step('cell', cls='StatusTable', at=[y, 2]), step('state-text', text=state['text']),
                          step('cell', cls='StatusTable', at=[y, 5]), step('state-color', color=state['color'])])
            if 'size' in state or 'bold' in state:
                steps.extend([step('status-font', row=y, delay=210),
                              step('set-font', size=state.get('size', 16), bold=state.get('bold', False), delay=210)])
        steps.append(step('verify-states', states=states, word=kind == 'word'))
    return steps


def control_steps(item, before, prefix, pages):
    kind, name = item['type'], item['name']
    style = item.get('style', {})
    changes = {}
    props = dict(name=name, kind=CLASSES[kind])
    steps = []
    edit = step('edit', kind=CLASSES[kind], set=changes)
    if before:
        edit.update(name=name, expect=name)
        if style or {'mode', 'tag', 'digits', 'decimals', 'nonzero'} & item.keys():
            x, y, w, h = before['r']
            steps.extend([step('pick', at=[x+w/2, y+h/2], delay=110), step('selected', **props)])
    else:
        # Start the drag away from the viewport edge, then set exact geometry.
        steps.append(step('draw', kind=TOOLS[kind], rect=[32, 32, 140, 45], delay=105))
        edit['add'] = True
        changes['objectName'] = name
        if kind == 'text':
            changes['autoResize'] = False
    if 'asset' in item:
        changes['pixmapName'] = item['asset']
    if 'rect' in item:
        x, y, w, h = item['rect']
        edit['pos'] = [x, y]
        changes['rect' if kind == 'rect' else 'geometry'] = [0, 0, w, h]
    if 'text' in item:
        changes['text'] = item['text']
    if kind in ('button', 'text', 'number') and {'fill', 'border', 'color', 'radius'} & style.keys():
        changes['isSystemStyle'] = False
    steps.append(edit)
    steps.extend(binding(item, prefix, pages))
    if style:
        steps.extend(appearance(kind, style))
    if 'link' in item:
        steps.extend([step('select', cat='可见性'), step('show-check'),
                      step('option', cls='VisibilityEditor', option='$TCPConnectionStatus'),
                      step('visibility', up=item['link'] == 'up')])
    if 'nonzero' in item:
        steps.extend([step('select', cat='可见性'), step('show-check'),
                      step('option', cls='VisibilityEditor', option=prefix + item['nonzero']),
                      step('visibility', up=False)])
    return steps


class Designer:
    """Run one trusted job in a serialized, owned native session."""
    def __init__(self, session, args, job, timeout):
        self.session, self.pid = session, int(args.pid)
        self.workspace = args.workspace.resolve(strict=True)
        self.job = job
        self.path = safe_child(self.workspace, job['project'])
        self.deadline = time.monotonic() + timeout
        self.changed = False
        self.source = Path(__file__).with_name('native_design.js').read_text(encoding='utf-8')

    def remaining(self):
        seconds = self.deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError('Native design deadline reached. Inspect the editor before continuing')
        return seconds

    def run(self, steps, *, expected=True, **context):
        if not steps:
            return []
        payload = dict(steps=steps, workspace=self.workspace.as_posix(), **context)
        if expected:
            payload['expected'] = self.path.as_posix()
        done = threading.Event()
        messages = []

        def event(message, _data):
            payload = message.get('payload', message)
            if 'progress' in payload:
                return
            messages.append(payload)
            done.set()

        def detached(reason, *_):
            messages.append({'error': 'Editor session lost ' + str(reason), 'changed': True})
            done.set()

        self.remaining()
        script = self.session.create_script('const spec=' + json.dumps(payload) + ';\n' + self.source)
        script.on('message', event)
        self.session.on('detached', detached)
        try:
            script.load()
            if not done.wait(self.remaining()):
                raise TimeoutError('Native step did not return before the deadline')
        except Exception:
            self.changed = True
            raise
        finally:
            self.session.off('detached', detached)
            try:
                script.unload()
            except Exception:
                self.changed = True
                raise
        out = messages[-1]
        if 'value' not in out:
            self.changed |= out.get('changed', True)
            raise RuntimeError(out.get('error') or out.get('description') or 'No native result')
        self.changed |= out.get('changed', False)
        return out['value']

    def wait_project(self, target):
        time.sleep(.45)
        path = target.as_posix() if target else ''
        self.run([step('wait-state', expect=path)], expected=False)
        if target:
            self.path = target
            check(self.path.is_file(), 'Editor did not create the requested .hmiproj file')
            self.run([step('model')])

    def new(self):
        guard_output(self.path)
        fields = dict(name=self.job['project'], model=self.job['model'])
        self.run([step('new-dialog', delay=700), step('fill-new', **fields),
                  # A tree selection alone can leave the 800 x 480 default active.
                  step('pick-model', model='ITS7070E', delay=150),
                  step('pick-model', model=fields['model'], delay=150),
                  step('create-now', **fields)], expected=False)
        self.wait_project(self.path)
        return self.read(1)

    def change_file(self, operation, state):
        if operation == 'save':
            self.run([step('save')])
            time.sleep(.55)
            check(not self.run([step('state')])[0]['modified'] and self.path.is_file(),
                  'Editor still reports unsaved changes')
            return {'saved': True}
        check(not state['modified'], 'Save changes before close or Save As')
        if operation == 'close':
            self.run([step('close-project')])
            self.wait_project(None)
            return {'closed': True}
        target = safe_child(self.workspace, self.job['as'])
        picker_path = guard_output(target)
        self.run([step('save-as')])
        until = min(self.deadline, time.monotonic() + 30)
        while not save_dialog(self.pid, picker_path):
            if time.monotonic() > until:
                raise TimeoutError('The SPC6 Save As picker is not available. Inspect the editor')
            time.sleep(.15)
        self.wait_project(target)
        return {'saved_as': target.as_posix()}

    def pages(self):
        items = self.run([step('pages')])[0]
        check(items and len({p['number'] for p in items}) == len(items), 'Ambiguous native pages')
        return {p['number']: p for p in items}

    def view(self, page):
        data = self.run([step('go', text=label(page), delay=230), step('snapshot')], page=page)[-1]
        check(data['canvas'] == [0, 0, 1024, 600], 'Unexpected canvas')
        return dict(page, **data)

    def read(self, number=None):
        pages = self.pages()
        check(not number or number in pages, 'Page does not exist')
        selected = [pages[number]] if number else pages.values()
        return {'pages': [self.view(p) for p in selected]}

    def diagnostics(self, create=False):
        steps = [step('go', text='工程设置', delay=220), step('settings-other', delay=140),
                 step('loss-settings', apply=create), step('go', text='系统变量', delay=260)]
        if create:
            steps.append(step('system-tags', apply=True, delay=210))
        return self.run([*steps, step('system-tags', apply=False)])[-1]

    def audit(self, conn=None):
        steps = [step('go', text='连接', delay=320)]
        for index in range(4):
            steps += [step('connect-tab', index=index, delay=65),
                      step('driver-table', count=int(bool(conn) and index == 3))]
        if conn:
            steps += [step('choose-opc', delay=150), step('assert-local', port=conn['port'])]
        steps += [group(), columns()]
        return self.run(steps)[-1]

    def connect(self):
        j = self.job
        check(self.audit()['r'] == 0, 'Import requires an empty group with no drivers')
        details = {k: j[k] for k in ('program', 'route', 'tags', 'port')}
        steps = [step('go', text='连接', delay=260), step('connect-tab', index=3, delay=130),
                 step('add-driver', driver='OPCUA Tags 协议', delay=350),
                 step('local-opc', port=j['port']), step('assert-local', port=j['port']),
                 step('browse-opc', port=j['port'], delay=1500)]
        steps += [step('opc-folder', name=part, delay=380) for part in j['route'][1:]]
        steps += [step('collect-local', **details, delay=950), step('confirm-local', **details, delay=1200),
                  step('import-empty-group', delay=1750), group(), columns()]
        count = len(j['tags'])
        check(self.run(steps)[-1]['r'] == count, 'Tag import incomplete')
        aliases = [step('tag-alias', row=i) for i in range(count)]
        info = self.run(aliases + [columns()], **details)[-1]
        tags = verify_tags(info, j)
        self.diagnostics(create=True)
        return {'port': j['port'], 'program': j['program'], 'imported': len(tags), 'tags': tags}

    def apply(self):
        j = self.job
        edits = j.get('pages', [])
        pages = self.pages()
        conn = j.get('connection')
        assets = {}
        known = set(pages)
        for p in edits:
            num = p['number']
            if p.get('create'):
                check(num == max(known) + 1, 'Append pages in sequence')
                known.add(num)
            else:
                check(num in known, 'Page does not exist')
        for it in controls(edits):
            for key in EVENTS:
                for event in event_list(it, key):
                    check('page' not in event or event['page'] in known, 'Unknown navigation target')
            if 'asset' in it:
                f, data = image_file(self.workspace, self.path, it['asset'])
                assets[f] = data
        before = {}
        for p in edits:
            num = p['number']
            existing = [] if p.get('create') else self.view(pages[num])['items']
            by_name = {o['p']['objectName'].casefold(): o for o in existing}
            check(len(by_name) == len(existing), 'Ambiguous object names')
            for it in p['controls']:
                found = by_name.get(it['name'].casefold())
                if it.get('update'):
                    check(found and found['c'] == CLASSES[it['type']] and found['p']['objectName'] == it['name'],
                          'Cannot locate update target ' + it['name'])
                    # Retain existing format unless the corresponding field was requested.
                    if it['type'] == 'number' and ('digits' in it or 'decimals' in it):
                        it.setdefault('digits', int(found['p']['maxLength']))
                        it.setdefault('decimals', int(found['p']['decimals']))
                    style = it.get('style', {})
                    if 'size' in style or 'bold' in style:
                        font = found['p']['font'].split(',')
                        style.setdefault('size', int(font[2]))
                        style.setdefault('bold', int(font[4]) > 50)
                else:
                    check(not found, 'Control already exists ' + it['name'])
                before[num, it['name']] = found
        validate(j)
        tags = verify_tags(self.audit(conn), conn)
        if conn and any('link' in it or it.get('tag', '').startswith('$') for it in controls(edits)):
            self.diagnostics()
        new_tags = j.get('tags', [])
        if not conn:
            check(not ({t['name'].casefold() for t in new_tags} & {t.casefold() for t in tags}),
                  'Duplicate internal variable')
            check_internal(edits, {**tags, **{t['name']: t['type'] for t in new_tags}})
        if new_tags:
            steps = []
            for i, t in enumerate(new_tags, len(tags)):
                steps.extend([step('tag-add', delay=140), step('cell', at=[i, 1]), step('enter', value=t['name'])])
            tags = verify_tags(self.run(steps + [columns()])[-1])
            check(all(tags.get(t['name']) == t['type'] for t in new_tags), 'Tag creation mismatch')
        for p in edits:
            if p.get('create'):
                self.run([step('go', text='添加画面', delay=450)])
                pages = self.pages()
                check(p['number'] in pages, 'New page number mismatch')
        for path, data in assets.items():
            if not path.exists():
                self.changed = True
                path.parent.mkdir(exist_ok=True)
                with path.open('xb') as output:
                    output.write(data)
        output = []
        names = {num: page['name'] for num, page in pages.items()}
        for p in edits:
            num = p['number']
            steps = [step('go', text=label(pages[num]), delay=250)]
            for obj in p['controls']:
                steps += control_steps(obj, before[num, obj['name']], '标签通讯_301.' if conn else '', names)
                if len(steps) >= 130:
                    self.run(steps, page=pages[num])
                    steps = []
            view = self.run(steps + [step('snapshot')], page=pages[num])[-1]
            verify_controls(p['controls'], view)
            output.append(dict(pages[num], **view))
        return {'pages': output, 'tags': tags, 'saved': False}

    def execute(self):
        operation = self.job['operation']
        if operation == 'new':
            return self.new()
        check(self.path.is_file(), 'Project file not found')
        state, _ = self.run([step('state'), step('model')])
        if operation == 'apply':
            return self.apply()
        if operation == 'read':
            extra = {}
            if 'connection' in self.job:
                # Actual driver selection, address and tag grid are checked in
                # the editor. No network connection or new driver is created.
                connection = self.job['connection']
                info = self.audit(connection)
                tags = verify_tags(info, connection)
                self.diagnostics()
                extra['local'] = {
                    'port': connection['port'], 'program': connection['program'], 'tags': tags,
                    'rows': [{'index': row[0], 'name': row[1], 'node': row[4], 'cycle': row[5]}
                             for row in info['rows']]
                }
            return dict(self.read(self.job.get('page')), **extra)
        if operation == 'connect-local':
            return self.connect()
        return self.change_file(operation, state)


def verify_controls(controls_spec, view):
    for obj in controls_spec:
        name = obj['name']
        items = [it for it in view['items'] if it['p']['objectName'] == name]
        check(len(items) == 1 and items[0]['c'] == CLASSES[obj['type']], 'Missing object ' + name)
        item, p = items[0], items[0]['p']
        if 'text' in obj:
            check(p['text'] == obj['text'], 'Text mismatch ' + name)
        if 'rect' in obj:
            check(item['r'] == obj['rect'], f"Unexpected bounds for {name} {item['r']}")
        if 'tag' in obj:
            check(p['tagId'].isdigit(), 'No variable binding for ' + name)
        if obj['type'] == 'number' and ('mode' in obj or not obj.get('update')):
            edit_mode = '2' if obj.get('mode', 'display') == 'display' else '1'
            check(p['editMode'] == edit_mode, 'Mode mismatch ' + name)
        style = obj.get('style', {})
        if 'size' in style or 'bold' in style:
            font = p['font'].split(',')
            check(len(font) > 4 and int(font[2]) == style.get('size', 16)
                  and (int(font[4]) > 50) == style.get('bold', False), 'Font mismatch ' + name)
        if 'align' in style:
            flag = {'left': 1, 'right': 2, 'center': 4}[style['align']]
            check(int(p['alignment']) & 15 == flag, 'Alignment mismatch ' + name)
        if obj['type'] in ('button', 'text', 'number') and {'fill', 'border', 'color', 'radius'} & style.keys():
            check(build_style(obj['type'], style) == p['styleSheet'], 'Style mismatch ' + name)
        if obj['type'] == 'number':
            for key, attr in [('decimals', 'decimals'), ('digits', 'maxLength')]:
                if key in obj:
                    check(p[attr] == str(obj[key]), 'Precision mismatch ' + name)
        if 'curves' in obj:
            expected = {'timeInterval': obj['seconds'], 'leftYMin': obj['left'][0],
                        'leftYMax': obj['left'][1], 'rightYMin': obj['right'][0],
                        'rightYMax': obj['right'][1]}
            check(all(p[k] == str(v) for k, v in expected.items()), 'Trend ranges were rejected')
        if 'asset' in obj:
            check(p['pixmapName'] == obj['asset'], 'Missing image ' + name)


def native_design(session, args, request, timeout):
    check(getattr(args, 'owns_editor', False), 'Design requires a session-owned editor')
    job = validate(request.get('design'))
    runner = Designer(session, args, job, timeout)
    try:
        result = runner.execute()
    except Exception as exc:
        return {'action': 'design', 'operation': job['operation'], 'error': str(exc),
                'native_operation': 'unknown' if runner.changed else 'not_started'}
    return dict(result, action='design', operation=job['operation'],
                project=runner.path.as_posix(), native_operation='finished')

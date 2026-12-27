"""Validate design requests before submitting them and again inside the owned editor."""
from __future__ import annotations

import re
from pathlib import Path

NAME = re.compile(r'[a-zA-Z][a-zA-Z0-9_]{0,47}')
PROJECT = re.compile(r'[a-zA-Z][a-zA-Z0-9_-]{0,44}')
ASSET = re.compile(r'[a-zA-Z][a-zA-Z0-9_-]{0,63}\.(svg|png)')
DEVICE = re.compile(r'CON|PRN|AUX|NUL|(?:COM|LPT)[0-9]', re.IGNORECASE)
RGB = re.compile(r'#[0-9a-fA-F]{6}')
TOOLS = {'text': '文本域', 'number': '数值IO域', 'button': '按钮', 'rect': '矩形',
         'trend': '趋势', 'image': '图片', 'bit': '位指示灯', 'word': '字指示灯'}
CLASSES = {'text': 'TextField', 'number': 'NumberIOField', 'button': 'Button', 'rect': 'RectItem',
           'trend': 'TrendView', 'image': 'SimpleGraphicsView', 'bit': 'BitIndicator', 'word': 'WordIndicator'}
MODES = {'display': '输出', 'input': '输入/输出'}
ACTIONS = {'increase': 'IncreaseValue', 'navigate': 'ActivateScreen', 'set': 'SetBit', 'reset': 'ResetBit'}
OPS = {'new', 'read', 'apply', 'save', 'close', 'save-as', 'connect-local'}
CONNECTION = ('port', 'program', 'route', 'tags', 'writable')
OPC_ROOT = ['Root', 'Objects', 'DeviceSet', 'CODESYS SoftMotion Win V3', 'Resources', 'Application', 'Programs']
EVENTS = ('click', 'press', 'release')
DIAGNOSTICS = ('$TCPConnectionStatus', '$TCPErrorCode', '$TCPErrorCount')


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def keys(obj, required, optional=()):
    check(type(obj) is dict and all(type(k) is str for k in obj), 'Expected a JSON object')
    missing = set(required) - obj.keys()
    extra = obj.keys() - set(required) - set(optional)
    check(not missing, 'Missing fields ' + str(sorted(missing)))
    check(not extra, 'Unsupported fields ' + str(sorted(extra)))


def name(value):
    check(type(value) is str and NAME.fullmatch(value), 'Invalid object or tag name')
    return value


def number(value, lo, hi):
    check(type(value) is int and lo <= value <= hi, f'Expected an integer in [{lo}, {hi}]')
    return value


def project_name(value):
    check(type(value) is str and PROJECT.fullmatch(value) and not DEVICE.fullmatch(value),
          'Invalid project name')
    return value


def asset_name(value):
    check(type(value) is str and ASSET.fullmatch(value) and not DEVICE.fullmatch(value.split('.')[0]),
          'Expected a simple .svg or .png filename')
    return value


def color(value):
    check(type(value) is str and RGB.fullmatch(value), 'Use #RRGGBB colors')
    return value


def plain(value, limit=120):
    check(type(value) is str and 0 < len(value) <= limit and
          not any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in value), 'Invalid text')
    return value


def rect(value):
    check(type(value) is list and len(value) == 4, 'Use [x, y, width, height]')
    # ITS7100E is the only model verified by this adapter.
    for start, extent, maximum in ((value[0], value[2], 1024), (value[1], value[3], 600)):
        number(start, 0, maximum - 1)
        number(extent, 1, maximum - start)
    return value


def unique(values):
    check(len(values) == len({s.casefold() for s in values}), 'Duplicate name')


def safe_child(workspace, project):
    root = Path(workspace).resolve(strict=True)
    path = root / project_name(project)
    file = path / (project + '.hmiproj')
    check(path.resolve() == path and file.resolve() == file, 'Redirected project path')
    return file


def validate_connection(connection):
    """The adapter supplies the loopback host and checks the selected native driver."""
    keys(connection, CONNECTION)
    number(connection['port'], 1024, 65535)
    program = name(connection['program'])
    check(connection['route'] == [*OPC_ROOT, program], 'Unexpected local program route')
    tags = connection['tags']
    check(type(tags) is dict and 1 <= len(tags) <= 128, 'Expected a local tag map with 1 to 128 entries')
    for tag, data_type in tags.items():
        name(tag)
        check(data_type in ('Boolean', 'Int32', 'UInt32', 'Double'), 'Unsupported local tag type')
    unique(tags)
    allowed = connection['writable']
    check(type(allowed) is list and len(allowed) <= 4, 'List up to four writable Boolean tags')
    for tag in allowed:
        check(tags.get(name(tag)) == 'Boolean', 'Write permission requires a declared Boolean tag')
    unique(allowed)
    return connection


def validate_style(style):
    keys(style, (), ('color', 'fill', 'size', 'bold', 'border', 'radius', 'align'))
    check(style, 'Empty style')
    for k in ('color', 'fill', 'border'):
        if k in style:
            color(style[k])
    if 'size' in style:
        number(style['size'], 10, 96)
    if 'radius' in style:
        number(style['radius'], 0, 80)
    if 'bold' in style:
        check(type(style['bold']) is bool, 'bold is boolean')
    if 'align' in style:
        check(style['align'] in ('left', 'center', 'right'), 'Invalid alignment')


def validate_event(event, connection):
    keys(event, ('action',), ('page', 'tag'))
    action = plain(event['action'])
    check(action in ACTIONS, 'Unsupported event')
    if action == 'navigate':
        keys(event, ('action', 'page'))
        number(event['page'], 1, 512)
        return
    keys(event, ('action', 'tag'))
    tag = name(event['tag'])
    if action == 'increase':
        check(connection is None, 'Increase requires an internal Int16 tag')
    else:
        check(connection is not None and tag in connection['writable'],
              'Set and reset require an explicitly writable local Boolean tag')


def validate_button(it, connection):
    check('align' not in it.get('style', {}), 'Button text alignment is fixed by the editor')
    for kind in EVENTS:
        if kind not in it:
            continue
        events = it[kind] if type(it[kind]) is list else [it[kind]]
        check(1 <= len(events) <= 4, 'Expected one to four actions per event')
        for event in events:
            validate_event(event, connection)
        targets = [event['tag'] for event in events if 'tag' in event]
        unique(targets)
        check(len(events) - len(targets) <= 1, 'Multiple navigation targets in one event')
    if 'gate' in it:
        gate = it['gate']
        keys(gate, ('tag',), ('invert',))
        tag = name(gate['tag'])
        check(connection is not None and connection['tags'].get(tag) == 'Boolean'
              and tag not in connection['writable'], 'Gate requires a read-only local Boolean tag')
        check(type(gate.get('invert', False)) is bool, 'invert is boolean')


def validate_number(it, connection):
    if 'tag' in it:
        tag = it['tag']
        if connection is not None and tag in DIAGNOSTICS:
            check(not it.get('update'), 'System bindings are assigned when a control is created')
        elif connection is not None:
            check(connection['tags'].get(name(tag)) in ('Double', 'Int32', 'UInt32'),
                  'Expected a numeric local tag')
        else:
            name(tag)
    mode = plain(it.get('mode', 'display'))
    check(mode in MODES, 'Invalid number mode')
    check(connection is None or mode == 'display', 'Local PLC number fields are read-only')
    digits = number(it.get('digits', 8), 1, 16)
    number(it.get('decimals', 0), 0, min(6, digits - 1))


def validate_indicator(it, connection):
    tag = name(it['tag'])
    bit = it['type'] == 'bit'
    data_type = connection['tags'].get(tag) if connection is not None else 'Int16'
    check(data_type in (('Boolean',) if bit else ('Int16', 'Int32', 'UInt32')),
          'Indicator tag type mismatch')
    states = it['states']
    check(type(states) is list and (len(states) == 2 if bit else 4 <= len(states) <= 16),
          'Expected two bit states or four to sixteen consecutive word states')
    for state in states:
        keys(state, ('text', 'color'), ('size', 'bold'))
        if 'size' in state:
            number(state['size'], 10, 64)
        if 'bold' in state:
            check(type(state['bold']) is bool, 'Indicator font weight must be boolean')
        check(plain(state['text']).strip(), 'Use a visible state label')
        color(state['color'])


def validate_trend(control, connection):
    check(connection, 'Real-time charts require a local variable map')
    number(control['seconds'], 5, 60)
    for axis in ('left', 'right'):
        values = control[axis]
        check(type(values) is list and len(values) == 3, 'Axis needs [minimum, maximum, interval]')
        lo, hi, inc = values
        number(lo, -100000, 100000)
        number(hi, lo + 1, 100000)
        number(inc, 1, hi - lo)
        check((hi - lo) % inc == 0 and (hi - lo) // inc <= 20, 'Choose equal, legible increments')
    curves = control['curves']
    check(type(curves) is list and 1 <= len(curves) <= 4, 'Use one to four curves')
    for curve in curves:
        keys(curve, ('tag', 'text', 'axis', 'color'), ('width',))
        check(connection['tags'].get(name(curve['tag'])) in ('Double', 'Int32', 'UInt32'),
              'Trend needs a numeric tag')
        check(curve['axis'] in ('left', 'right'), 'Unknown axis')
        number(curve.get('width', 2), 1, 5)
        color(curve['color'])
        check(not any(c in plain(curve['text'], 24) for c in (',', ';')), 'Use a plain curve name')
    unique([c['text'] for c in curves])


def validate_control(it, connection=None):
    check(type(it) is dict, 'Expected a control object')
    kind = plain(it.get('type'))
    check(kind in TOOLS, 'Unsupported native control')
    update = it.get('update', False)
    check(type(update) is bool, 'update is boolean')
    required = ['name', 'type']
    allowed = ['update', 'rect']
    if not update:
        required.append('rect')
        if connection is not None:
            allowed.append('link')
            if 'link' in it:
                check(it['link'] in ('up', 'down'), 'Link visibility must be up or down')
    if kind in ('text', 'button'):
        allowed.extend(('text', 'style'))
        if kind == 'button' and not update:
            allowed.extend((*EVENTS, 'gate'))
    elif kind == 'number':
        allowed.extend(('tag', 'mode', 'digits', 'decimals', 'style'))
        if 'nonzero' in it:
            allowed.append('nonzero')
            check(connection is not None and 'link' not in it
                  and connection['tags'].get(name(it['nonzero'])) in ('Int32', 'UInt32'),
                  'Use one integer feedback tag for numeric visibility')
        if not update:
            required.append('tag')
    elif kind == 'rect':
        if update:
            allowed.append('style')
        else:
            required.append('style')
    elif kind == 'image' and update:
        allowed.append('asset')
    elif kind == 'trend' and not update:
        required.extend(('left', 'right', 'curves', 'seconds'))
    elif not update:
        required.extend(('asset',) if kind == 'image' else ('tag', 'states'))
    keys(it, required, allowed)
    name(it['name'])
    check(not update or it.keys() - {'name', 'type', 'update'}, 'Missing control edits')
    if 'rect' in it:
        rect(it['rect'])
    if 'text' in it:
        plain(it['text'])
    if 'style' in it:
        if kind == 'rect':
            keys(it['style'], ('fill',), ('border',))
        validate_style(it['style'])
    if kind == 'number':
        validate_number(it, connection)
    elif kind == 'button':
        validate_button(it, connection)
    elif not update and kind == 'trend':
        validate_trend(it, connection)
    elif kind == 'image' and 'asset' in it:
        asset_name(it['asset'])
    elif not update and kind in ('bit', 'word'):
        validate_indicator(it, connection)


def validate_edits(job):
    pages, tags = job.get('pages', []), job.get('tags', [])
    check(type(pages) is list and type(tags) is list and (pages or tags), 'Missing edits')
    check(len(tags) <= 128 and len(pages) <= 16, 'Split the work into smaller requests')
    connection = None
    if 'connection' in job:
        check('tags' not in job, 'Use either internal tags or a local connection')
        connection = validate_connection(job['connection'])
    for t in tags:
        keys(t, ('name', 'type'))
        name(t['name'])
        check(t['type'] == 'Int16', 'Expected internal Int16 tag')
    unique([t['name'] for t in tags])
    seen = set()
    for page in pages:
        keys(page, ('number', 'controls'), ('create',))
        create = page.get('create', False)
        check(type(create) is bool, 'create is boolean')
        check(number(page['number'], 1, 512) not in seen, 'Repeated page')
        seen.add(page['number'])
        controls = page['controls']
        check(type(controls) is list and len(controls) <= 128, 'Invalid controls')
        check(create or controls, 'Missing controls to edit')
        for item in controls:
            validate_control(item, connection)
            check(not (create and item.get('update')), 'Cannot update a control on a new page')
        unique([x['name'] for x in controls])


def validate(job):
    fields = ('operation', 'project')
    check(type(job) is dict, 'Expected a design request')
    operation = plain(job.get('operation'))
    check(operation in OPS, 'Unknown native operation')
    project_name(job.get('project'))
    if operation == 'new':
        keys(job, (*fields, 'model'))
        check(job['model'] == 'ITS7100E', 'Unverified display model')
    elif operation == 'save-as':
        keys(job, (*fields, 'as'))
        check(project_name(job['as']).lower() != job['project'].lower(), 'Use a new name')
    elif operation == 'read':
        keys(job, fields, ('page', 'connection'))
        if 'connection' in job:
            validate_connection(job['connection'])
        if 'page' in job:
            number(job['page'], 1, 512)
    elif operation == 'connect-local':
        keys(job, (*fields, *CONNECTION))
        validate_connection({key: job[key] for key in CONNECTION})
    elif operation == 'apply':
        keys(job, fields, ('pages', 'tags', 'connection'))
        validate_edits(job)
    else:
        keys(job, fields)
    return job

"""Portable, offline tests. None of these jobs are submitted to the editor."""
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
from design_plan import safe_child, validate


def connection():
    return {
        'port': 4855,
        'program': 'FlyingShearDemo',
        'route': ['Root', 'Objects', 'DeviceSet', 'CODESYS SoftMotion Win V3',
                  'Resources', 'Application', 'Programs', 'FlyingShearDemo'],
        'tags': {'Prepare': 'Boolean', 'Execute': 'Boolean', 'Ready': 'Boolean',
                 'FeedActual': 'Double', 'CutCount': 'UInt32', 'CutState': 'Int32'},
        'writable': ['Prepare', 'Execute'],
    }


def job(operation, **kwargs):
    return {'operation': operation, 'project': 'Demo', **kwargs}


def control(kind, **kwargs):
    return {'name': 'Widget', 'type': kind, 'rect': [10, 20, 200, 46], **kwargs}


def apply(*items, **kwargs):
    return job('apply', pages=[{'number': 1, 'controls': list(items)}], **kwargs)


def states(count):
    return [{'text': str(i), 'color': '#3b4650'} for i in range(count)]


def test_native_counter_and_lifecycle():
    counter = Path(__file__).parents[2] / 'examples' / 'counter-native.json'
    for request in (job('new', model='ITS7100E'), json.loads(counter.read_text(encoding='utf-8-sig')),
                    job('save'), job('read', page=2), job('save-as', **{'as': 'Demo2'}), job('close')):
        assert validate(request) == request
    root = Path(__file__).resolve().parent
    assert safe_child(root, 'Demo') == root / 'Demo' / 'Demo.hmiproj'


def test_connect_and_apply_do_not_mutate_input():
    local = connection()
    assert validate(job('connect-local', **local))['writable'] == local['writable']
    request = apply(
        control('rect', name='Bg', rect=[0, 0, 1024, 600], style={'fill': '#1d293A'}),
        control('image', name='Machine', asset='machine_4.svg'),
        control('number', name='Position', tag='FeedActual', digits=9, decimals=2),
        control('number', name='Count', tag='CutCount'),
        control('bit', name='Lamp', tag='Ready', states=states(2)),
        control('word', name='Phase', tag='CutState', states=states(7)),
        control('button', name='Start', press={'action': 'set', 'tag': 'Execute'},
                release=[{'action': 'reset', 'tag': 'Execute'}, {'action': 'reset', 'tag': 'Prepare'}],
                gate={'tag': 'Ready', 'invert': False}),
        control('button', name='Next', click={'action': 'navigate', 'page': 2}),
        connection=local)
    before = json.dumps(request)
    assert validate(request) is request
    assert json.dumps(request) == before


def test_edit_only_requested_fields_and_create_blank_page():
    validate(apply({'type': 'text', 'name': 'Title', 'text': '新标题', 'update': True},
                   {'type': 'button', 'name': 'Next', 'style': {'bold': True}, 'update': True},
                   control('image', update=True, rect=[1023, 599, 1, 1])))
    validate(job('apply', pages=[{'number': 2, 'controls': [], 'create': True}]))
    validate(job('apply', tags=[{'name': 'Count', 'type': 'Int16'}]))


@pytest.mark.parametrize('name', ['NUL', 'lpt2', 'CON', 'Aux', 'prn', 'COM9', '../Demo', 'X:/App', 'X '])
def test_invalid_project_name(name):
    with pytest.raises(ValueError):
        validate({'operation': 'save', 'project': name})


@pytest.mark.parametrize('parameter,value', [
    ('host', 'localhost'), ('password', 'unused'), ('port', 1023), ('port', 65536),
    ('port', True), ('port', '4855'), ('route', ['Root', 'Objects', 'FlyingShearDemo']),
    ('program', 'Other'), ('tags', {}), ('tags', {'A': 'String'}),
    ('tags', {'A': 'Boolean', 'a': 'Boolean'}), ('tags', {'A.B': 'Boolean'}),
    ('writable', ['Execute', 'Execute']), ('writable', ['NoSuchTag']), ('writable', ['CutCount']),
    ('writable', 'Execute'), ('writable', None), ('writable', [None]),
])
def test_invalid_connection_in_both_forms(parameter, value):
    local = {**connection(), parameter: value}
    for request in (job('connect-local', **local), apply(control('image', asset='X.png'), connection=local)):
        with pytest.raises(ValueError):
            validate(request)


def test_write_subset_must_be_explicit_and_bounded():
    local = connection()
    del local['writable']
    with pytest.raises(ValueError):
        validate(job('connect-local', **local))
    local['tags'] = {f'Value{i}': 'Boolean' for i in range(5)}
    validate(job('connect-local', **local, writable=[]))
    validate(job('connect-local', **local, writable=list(local['tags'])[:4]))
    with pytest.raises(ValueError):
        validate(job('connect-local', **local, writable=list(local['tags'])))


@pytest.mark.parametrize('item', [
    control('number', tag='FeedActual', mode='input'), control('number', tag='Prepare'),
    control('number', tag='missing'), control('number', tag='CutCount', digits=2, decimals=2),
    control('word', tag='CutState', states=states(3)), control('word', tag='CutCount', states=states(17)),
    control('word', tag='FeedActual', states=states(4)), control('bit', tag='CutState', states=states(2)),
    control('bit', tag='Ready', states=states(3)), control('bit', tag='Ready', states=[{}, {}]),
    control('button', click={'action': 'set', 'tag': 'Ready'}),
    control('button', release={'action': 'reset', 'tag': 'Ready'}),
    control('button', press={'action': 'increase', 'tag': 'CutCount'}),
    control('button', click={'action': 'set', 'tag': 'Prepare', 'page': 2}),
    control('button', click=[{'action': 'set', 'tag': 'Execute'}, {'action': 'reset', 'tag': 'Execute'}]),
    control('button', press=[]), control('button', release=[{'action': 'reset', 'tag': 'Execute'}] * 5),
    control('button', gate={'tag': 'Execute'}), control('button', gate={'tag': 'Ready', 'invert': 1}),
    control('button', gate={'tag': 'CutCount'}), control('button', gate={'tag': 'Ready'}, update=True),
])
def test_invalid_binding_or_action(item):
    with pytest.raises(ValueError):
        validate(apply(item, connection=connection()))


@pytest.mark.parametrize('asset', ['../a.png', r'x\foo.svg', 'X:/foo.png', 'X.svg.exe', 'com1.png',
                                   'a.svg:alt', '.svg', 'ü.png', 'file.jpg', 'X..png', 'X.svg '])
def test_asset_must_be_a_local_filename(asset):
    with pytest.raises(ValueError):
        validate(apply(control('image', asset=asset)))


@pytest.mark.parametrize('request_data', [
    None, [], {}, job('read', page=True), job('save', steps=[]), job('new', model='ITS7070E'),
    job('save-as', **{'as': 'demo'}), job('close', password='unused'), job('apply'),
    job('apply', tags=[{'name': 'A', 'type': 'Int16'}, {'name': 'a', 'type': 'Int16'}]),
    apply(control('number', tag='FeedActual'), connection=connection(), tags=[]),
    apply(control('number', tag='N'), connection=None), apply(control('number')),
    apply(control('text'), control('image', name='widget', asset='a.png')),
    apply(control('image', asset='../a.png', update=True)), apply(control('rect')),
    apply(control('rect', style={'fill': '#00665F', 'color': '#ffffff'})),
    apply(control('button', style={'align': 'right'})),
    apply(control('button', click={'action': 'set', 'tag': 'Prepare'})),
    apply(control('button', click={'action': 'increase', 'tag': 'X'}, update=True)),
    apply(control('button', press={'action': 'run'})), apply(control('button', click=None)),
    apply(control('text', text='A\0B')), apply(control('text', style={'color': 'url(foo)'})),
    apply(control('text', rect=[1023, 599, 1, 2])), apply(control('text', rect=[0, 0, 1025, 1])),
    apply(control('text', rect=[0, False, 1, 1])), apply(control('text', rect=[-1, 0, 1, 1])),
    apply(control('text', rect=[1, 2, 0, 0])), apply(control('text', tag='X')),
    apply({'name': 'X', 'type': 'text', 'update': True}), apply(None),
])
def test_invalid_jobs_are_rejected_before_submission(request_data):
    with pytest.raises(ValueError):
        validate(request_data)


def native_steps(item, local=None):
    """Only compile validated JSON into steps, without creating an editor session."""
    from designer import control_steps

    validate(apply(item, connection=connection() if local is None else local))
    return control_steps(item, None, '标签通讯_301.', {})


@pytest.mark.parametrize('tag', ['$TCPConnectionStatus', '$TCPErrorCode', '$TCPErrorCount'])
def test_diagnostic_fields_are_unprefixed_displays_only(tag):
    steps = native_steps(control('number', tag=tag))
    assert [s['option'] for s in steps if s['op'] == 'option'] == ['输出', tag]
    for item in (control('number', tag=tag, mode='input'), control('number', tag=tag, update=True),
                 control('button', click={'action': 'set', 'tag': tag}),
                 control('button', gate={'tag': tag}), control('word', tag=tag, states=states(4))):
        with pytest.raises(ValueError):
            validate(apply(item, connection=connection()))
    with pytest.raises(ValueError):
        validate(apply(control('number', tag=tag)))


@pytest.mark.parametrize('direction,up', [('up', True), ('down', False)])
def test_link_visibility_uses_the_connection_status(direction, up):
    steps = native_steps(control('text', text='状态', link=direction))
    assert [s['option'] for s in steps if s.get('cls') == 'VisibilityEditor'] == ['$TCPConnectionStatus']
    assert [s['up'] for s in steps if s['op'] == 'visibility'] == [up]


def test_link_conditions_cannot_expand_write_permissions():
    local = connection()
    local['tags'].update(Enable='Boolean', StopCommand='Boolean')
    local['writable'] += ['Enable', 'StopCommand']
    # The four command bits remain the only permitted destinations in this local map.
    events = [{'action': action, 'tag': tag} for action, tag in
              [('set', 'StopCommand'), ('reset', 'Execute'), ('reset', 'Prepare')]]
    steps = native_steps(control('button', link='up', gate={'tag': 'Ready'}, click=events), local)
    assert [s['events'] for s in steps if s['op'] == 'check-events'] == [[
        ['SetBit', '标签通讯_301.StopCommand'], ['ResetBit', '标签通讯_301.Execute'],
        ['ResetBit', '标签通讯_301.Prepare']]]
    for item in (control('button', link='down', click={'action': 'set', 'tag': 'Ready'}),
                 control('text', text='A', link=True), control('text', link='active'),
                 control('text', link='up', update=True), control('number', tag='$TCPUnknown')):
        with pytest.raises(ValueError):
            validate(apply(item, connection=local))
    with pytest.raises(ValueError):
        validate(apply(control('text', link='up')))


@pytest.mark.parametrize('kind,tag,count,offset', [('bit', 'Ready', 2, 0), ('word', 'CutState', 7, 1)])
def test_indicator_fonts_are_attached_to_the_correct_rows(kind, tag, count, offset):
    labels = states(count)
    labels[0].update(size=10, bold=False)
    labels[-1].update(size=64, bold=True)
    steps = native_steps(control(kind, tag=tag, states=labels))
    assert [s['row'] for s in steps if s['op'] == 'status-font'] == [offset, offset + count - 1]
    assert [(s['size'], s['bold']) for s in steps if s['op'] == 'set-font'] == [(10, False), (64, True)]


@pytest.mark.parametrize('style', [
    {'size': 9}, {'size': 65}, {'size': 16.0}, {'bold': 1}, {'bold': 'true'}, {'font': 'unlisted'},
])
def test_indicator_font_restrictions(style):
    labels = states(2)
    labels[1].update(style)
    with pytest.raises(ValueError):
        validate(apply(control('bit', tag='Ready', states=labels), connection=connection()))


def trend(**overrides):
    chart = control('trend', seconds=15, left=[-20, 20, 5], right=[0, 100, 10],
                    curves=[{'tag': 'FeedActual', 'text': '送料', 'axis': 'left', 'color': '#007C91'},
                            {'tag': 'CutCount', 'text': '刀数', 'axis': 'right', 'color': '#C65C00', 'width': 3}])
    return {**chart, **overrides}


def test_trend_uses_local_numeric_sources_and_two_axes_without_write_actions():
    chart = trend(link='up')
    steps = native_steps(chart)
    assert [s['seconds'] for s in steps if s['op'] == 'axis-time'] == [15]
    assert [(s['low'], s['high']) for s in steps if s['op'] == 'axis-range'] == [(-20, 20), (0, 100)]
    assert [s['intervals'] for s in steps if s['op'] == 'axis-ticks'] == [[3, 5, 10]]
    assert [s['tag'] for s in steps if s['op'] == 'cycle'] == [
        '标签通讯_301.FeedActual', '标签通讯_301.CutCount']
    assert [s['value'] for s in steps if s.get('mode') == 'combo'] == ['右侧Y2轴']
    assert not any(s['op'] == 'new-function' for s in steps)
    with pytest.raises(ValueError):
        validate(apply(chart))


@pytest.mark.parametrize('params', [
    {'seconds': 4}, {'seconds': 61}, {'seconds': 5.0}, {'left': [0, 1]}, {'left': [0, 5, 0]},
    {'left': [-100001, 0, 1]}, {'right': [2, 1, 1]}, {'right': [0, 100001, 50]},
    {'right': [0, 10, 3]}, {'right': [0, 21, 1]}, {'curves': []}, {'update': True},
    {'curves': [{**trend()['curves'][0], 'text': str(i)} for i in range(5)]},
    {'curves': [{**c, 'text': t} for c, t in zip(trend()['curves'], ('Speed', 'speed'))]},
    {'click': {'action': 'set', 'tag': 'Prepare'}},
])
def test_trend_range_and_curve_count_constraints(params):
    with pytest.raises(ValueError):
        validate(apply(trend(**params), connection=connection()))


@pytest.mark.parametrize('fields', [
    {'tag': 'Ready'}, {'tag': 'Unknown'}, {'tag': '$TCPErrorCount'}, {'axis': 'Y1'},
    {'width': True}, {'width': 0}, {'width': 6}, {'color': 'red'}, {'text': 'a,b'},
    {'text': 'x;y'}, {'text': 'A' * 25}, {'mode': 'input'},
])
def test_trend_series_constraints(fields):
    chart = trend()
    chart['curves'][1].update(fields)
    with pytest.raises(ValueError):
        validate(apply(chart, connection=connection()))

def test_edit_picture_without_redrawing():
    from designer import control_steps
    picture = dict(name='Diagram', type='image', asset='Revision.png', update=True)
    validate(apply(picture))
    steps = control_steps(picture, {'r': [10, 10, 80, 20]}, '', {})
    assert len(steps) == 1
    assert steps[0]['set'] == {'pixmapName':'Revision.png'}
    assert steps[0]['name'] == steps[0]['expect'] == 'Diagram'


def test_last_value_only_when_counter_nonzero():
    steps = native_steps(control('number', tag='FeedActual', nonzero='CutCount'))
    assert [s['option'] for s in steps if s.get('cls') == 'VisibilityEditor'] == ['标签通讯_301.CutCount']
    assert steps[-1] == {'op': 'visibility', 'up': False}
    for item in (control('number', tag='FeedActual', nonzero='Prepare'),
                 control('number', tag='FeedActual', nonzero='CutCount', link='up'),
                 control('button', nonzero='CutCount')):
        with pytest.raises(ValueError):
            validate(apply(item, connection=connection()))
    with pytest.raises(ValueError):
        validate(apply(control('number', tag='Internal', nonzero='CutCount')))


def test_read_can_audit_an_expected_loopback():
    contract = connection()
    validate(job('read', connection=contract))
    contract['port'] = 123
    with pytest.raises(ValueError):
        validate(job('read', page=1, connection=contract))
    with pytest.raises(ValueError):
        validate(apply(control('bit', tag='Ready',
                                states=[{'text': t, 'color':'#245044'} for t in ('　','On')]),
                       connection=connection()))



def test_visible_canvas_context_in_reads_and_every_write_batch(monkeypatch):
    import designer
    target = {'number': 2, 'name': 'Second'}
    runner = object.__new__(designer.Designer)
    runner.job = job('apply', pages=[dict(number=2, controls=[
        control('text', name='Label%d' % n, text='Caption') for n in range(2)
    ])])
    # The public schema is tested separately. Isolate how the editor is called
    # when a complete control crosses the internal batch threshold.
    seen = []
    def capture(steps, **context):
        seen.append((steps[0]['op'], steps[-1]['op'], context.get('page')))
        return [{'canvas':[0,0,1024,600], 'items':[]}]
    monkeypatch.setattr(runner, 'pages', lambda: {2: target})
    monkeypatch.setattr(runner, 'run', capture)
    monkeypatch.setattr(runner, 'audit', lambda conn: {})
    monkeypatch.setattr(designer, 'verify_tags', lambda *args: {})
    monkeypatch.setattr(designer, 'control_steps', lambda *args: [{'op':'edit'}] * 130)
    monkeypatch.setattr(designer, 'verify_controls', lambda *args: None)
    runner.apply()
    assert seen == [('go','snapshot',target), ('go','edit',target),
                    ('edit','edit',target), ('snapshot','snapshot',target)]

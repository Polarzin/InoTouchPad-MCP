"""C6 operator display. Originals remain editable ITP objects, including navigation."""
from __future__ import annotations

INK = '#243137'
TEXT = '#45565f'
SUBTLE = '#5a6a72'
LINE = '#dde4e6'
MINT = '#58a99a'
TEAL = '#11695f'
PAPER = '#ffffff'
PALE = '#eff2f3'
RED = '#a8342b'
BLUE = '#2b5f9d'
ORANGE = '#a54b0f'
NAMES = ('运行总览', '轴监控', '运动趋势', '设备诊断')


def box(name, x, y, w, h, fill):
    return dict(name=name, type='rect', rect=[x, y, w, h], style=dict(fill=fill))


def label(name, text, rect, size=16, color=TEXT, bold=False, align='left', fill=None, **kw):
    style = dict(size=size, color=color, bold=bold, align=align)
    if fill:
        style['fill'] = fill
    return dict(name=name, type='text', text=text, rect=rect, style=style, **kw)


def state(text, color, size=16, bold=False):
    return dict(text=text, color=color, size=size, bold=bold)


def bit(tag, rect, off, on, size=16, bold=False, colors=(SUBTLE, TEAL), name=None):
    return dict(name=name or tag+'Mark', type='bit', tag=tag, rect=rect, link='up',
                states=[state(s, c, size, bold) for s, c in zip((off, on), colors)])


def value(name, tag, rect, size=24, decimals=2, color=INK, fill=PAPER, align='right', bold=True):
    return dict(name=name, type='number', tag=tag, rect=rect, digits=10, decimals=decimals,
                style=dict(size=size, bold=bold, align=align, color=color, fill=fill))


def image(name, asset, rect):
    return dict(name=name, type='image', asset=asset, rect=rect)


def button(name, text, rect, fill, color, size=20, border=None, **kw):
    style = dict(size=size, bold=True, fill=fill, color=color, radius=6)
    if border:
        style['border'] = border
    return dict(name=name, type='button', rect=rect, text=text, style=style, **kw)


def header(active=1, navigation=False):
    controls = [
        box('Canvas', 0, 0, 1024, 600, PALE),
        box('TopBar', 0, 0, 1024, 68, PAPER),
        label('Machine', 'C6  三轴追剪', [26, 12, 222, 43], 24, INK, True),
        box('HeaderLine', 0, 67, 1024, 1, LINE),
    ]
    for i, name in enumerate(NAMES, 1):
        left = 265 + (i-1) * 117
        bounds = [left, 6, 113, 56]
        color = TEAL if i == active else SUBTLE
        if i == active or not navigation:
            controls.append(label('Nav'+str(i), name, bounds, 18, color, i == active, 'center'))
        else:
            controls.append(button('Nav'+str(i), name, bounds, PAPER, color, 18,
                                   click=dict(action='navigate', page=i)))
        if i == active:
            controls.append(box('CurrentPage', left+16, 64, 81, 3, MINT))
    controls.extend([
        box('MetaDivider', 748, 20, 1, 28, LINE),
        label('Simulation', '软件仿真', [759, 14, 87, 40], 15, SUBTLE, False, 'center'),
        label('LinkUp', 'OPC UA  已连接', [854, 14, 154, 40], 16, TEAL, True, 'center', link='up'),
        label('LinkDown', '通信中断', [854, 14, 154, 40], 17, RED, True, 'center', link='down'),
    ])
    return controls


def action(kind, tag):
    return {'action': kind, 'tag': tag}


def footer():
    return [
        box('CommandBar', 0, 510, 1024, 90, PAPER),
        box('BarTop', 0, 510, 1024, 1, LINE),
        bit('Ready', [12, 519, 190, 34], '等待使能', '驱动已就绪', 18, True),
        bit('Prepared', [12, 551, 190, 34], '准备许可   —', '准备完成   可启动', 15),
        box('CommandDivider', 205, 529, 1, 52, LINE),
        button('EnableDrive', '使能 / 解停', [229, 526, 174, 58], '#f3f6f7', INK, 19, '#cfd9dc',
               click=[action('reset', s) for s in ('Execute', 'Prepare', 'StopCommand')]+[action('set', 'Enable')],
               gate=dict(tag='Running', invert=True), link='up'),
        button('PrepareDrive', '准备', [419, 526, 152, 58], '#eff7f5', TEAL, 20, '#bed9d3',
               press=action('set', 'Prepare'), release=action('reset', 'Prepare'),
               gate=dict(tag='Ready'), link='up'),
        button('RunDrive', '启动追剪', [587, 526, 190, 58], '#d7eee9', TEAL, 20, '#98c9bf',
               press=action('set', 'Execute'), release=action('reset', 'Execute'),
               gate=dict(tag='Ready'), link='up'),
        box('StopDivider', 798, 531, 1, 48, LINE),
        button('StopDrive', '停止', [819, 526, 183, 58], '#fceae5', RED, 21, '#e1b2a9', link='up',
               click=[action('set', 'StopCommand'), action('reset', 'Execute'), action('reset', 'Prepare')]),
        label('LinkLost', '通信中断   /   数据无效，请在恢复连接后重新确认状态',
              [20, 523, 984, 61], 21, RED, True, 'center', '#fff1eb', link='down')
    ]


PHASES = [('待机', SUBTLE), ('小车追赶', BLUE), ('同步随动', TEAL),
          ('切刀下行', ORANGE), ('到达切深', ORANGE), ('切刀抬升', ORANGE), ('小车回程', BLUE)]


def overview():
    return [
        box('MainSurface', 20, 86, 984, 296, PAPER),
        box('SummaryDivider', 655, 106, 1, 256, LINE),
        box('StatusBack', 40, 102, 104, 36, '#e7f6f3'),
        bit('Running', [40, 102, 104, 36], '未运行', '运行中', 19, True),
        dict(name='StepName', type='word', tag='CutState', rect=[151, 101, 122, 38], link='up',
             states=[state(s, c, 19, True) for s, c in PHASES]),
        bit('Stopped', [276, 102, 101, 36], '·', '停止完成', 16, True, (SUBTLE, TEXT)),
        bit('Coupled', [376, 102, 154, 36], '凸轮未接合', '凸轮已接合', 16),
        bit('Error', [539, 102, 97, 36], '无故障', '故障报警', 16, False, (SUBTLE, RED)),
        image('MachineView', 'shear.png', [44, 140, 576, 230]),
    ]


def quality():
    return [
        label('CountCaption', '本次切割', [682, 105, 175, 33], 19, INK, True),
        dict(value('BatchCount', 'CutCount', [682, 137, 241, 68], 52, 0, INK), link='up'),
        label('CountUnit', '刀', [943, 154, 39, 47], 20, TEXT),
        box('QualityLine', 682, 217, 293, 1, LINE),
        label('PosCaption', '最大同步偏差', [682, 232, 136, 34], 16),
        dict(value('DeltaMax', 'MaxSyncError', [809, 224, 112, 49], 24, 3), link='up'),
        label('PosUnit', 'mm', [935, 232, 51, 34], 15),
        label('VelCaption', '最大同步速度差', [682, 276, 136, 34], 16),
        dict(value('VelocityMax', 'MaxSyncVelocityError', [809, 268, 112, 49], 24, 3), link='up'),
        label('VelUnit', 'mm/s', [935, 276, 58, 34], 15),
        label('DepthCaption', '上一刀切深', [682, 320, 136, 34], 16),
        label('DepthEmpty', '—', [809, 312, 112, 49], 20, SUBTLE, False, 'right', link='up'),
        dict(value('LastDepth', 'LastCutDepth', [809, 312, 112, 49], 24, 2), nonzero='CutCount'),
        label('DepthUnit', 'mm', [935, 320, 51, 34], 15),
    ]


AXES = [('Feed', '送料轴', 'feed.svg', BLUE),
        ('Carriage', '小车轴', 'cart.svg', TEAL), ('Knife', '切刀轴', 'knife.svg', ORANGE)]


def positions():
    items = [box('AxisBar', 20, 398, 984, 94, PAPER)]
    for i, (axis, title, pic, color) in enumerate(AXES):
        x = 20 + 328*i
        if i:
            items.append(box(axis+'Divider', x, 416, 1, 58, LINE))
        items.extend([
            image(axis+'Sign', pic, [x+24, 422, 46, 46]),
            label(axis+'Title', title+'位置', [x+89, 405, 200, 32], 16, color, True),
            dict(value(axis+'Position', axis+'Actual', [x+87, 436, 188, 44], 31, 2, align='left'), link='up'),
            label(axis+'Unit', 'mm', [x+270, 442, 48, 35], 16, TEXT),
        ])
    return items

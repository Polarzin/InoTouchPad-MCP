"""Native read-only C6 views. The common header and controls live in layout."""
from layout import (AXES, BLUE, INK, LINE, ORANGE, PAPER, RED, SUBTLE, TEAL,
                    bit, box, image, label, value)


def _live(tag, rect, size=24, decimals=2, bold=True):
    return dict(value(tag+'Value', tag, rect, size, decimals, bold=bold), link='up')


def axes():
    items = [
        box('Feedback', 20, 86, 984, 252, PAPER),
        label('AxisCaption', '运动轴', [44, 94, 145, 36], 18, INK, True),
        box('CaptionLine', 44, 135, 936, 1, LINE),
    ]
    for key, caption, left, width in (
        ('Actual', '实际位置   mm', 202, 180),
        ('Velocity', '实际速度   mm/s', 402, 182),
        ('Expected', '凸轮参考   mm', 604, 166),
        ('MaxError', '最大跟随偏差   mm', 790, 190),
    ):
        items.append(label(key+'Caption', caption, [left, 94, width, 36], 16, align='right'))

    for idx, (axis, title, icon, color) in enumerate(AXES):
        cy = 169 + idx * 67
        if idx:
            items.append(box(axis+'Line', 44, cy-34, 936, 1, LINE))
        items.extend([
            image(axis+'Sign', icon, [44, cy-21, 42, 42]),
            label(axis+'Title', title, [100, cy-20, 94, 40], 19, color, True),
            _live(axis+'Actual', [202, cy-23, 180, 46], 27),
            _live(axis+'Velocity', [402, cy-23, 182, 46], 27),
        ])
        # Feed is the cam master. The public program only exposes reference
        # and following-error feedback for the two slaves.
        if axis == 'Feed':
            items.extend([
                label('MasterRef', '主轴', [604, cy-20, 166, 40], 17, SUBTLE, align='right'),
                label('MasterError', '—', [790, cy-20, 190, 40], 18, SUBTLE, align='right'),
            ])
        else:
            items.extend([
                _live(axis+'Expected', [604, cy-23, 166, 46], 24, 2, False),
                _live('Max'+axis+'Error', [790, cy-23, 190, 46], 24, 3, False),
            ])

    # The two raw differences update outside SyncWindow too. The PLC checks
    # synchronization and accumulates the absolute peaks only inside it.
    items.extend([
        box('SyncPanel', 20, 354, 984, 138, PAPER),
        label('SyncTitle', '同步判定', [44, 365, 118, 36], 19, INK, True),
        bit('SyncWindow', [168, 365, 128, 36], '窗口外', '窗口内', 17),
        label('SyncPhase', '送料相位   mm', [44, 404, 135, 33], 16),
        _live('Phase', [181, 402, 115, 38], 21),
        label('SyncCheck', '窗口内同步', [44, 443, 135, 34], 16),
        bit('Synchronized', [181, 443, 115, 34], '未确认', '已达标', 17, True),
        box('SyncDivider', 320, 374, 1, 98, LINE),
        label('DeltaTitle', '同步偏差', [350, 365, 198, 34], 19, INK, True),
        label('NowCaption', '当前差值', [550, 365, 164, 34], 16, align='right'),
        label('PeakCaption', '窗口内绝对峰值', [744, 365, 236, 34], 16, align='right'),
        label('PositionDiff', '位置偏差   mm', [350, 404, 198, 33], 16),
        _live('SyncError', [550, 400, 164, 40], 22, 3),
        _live('MaxSyncError', [744, 400, 236, 40], 22, 3, False),
        label('SpeedDiff', '速度差   mm/s', [350, 443, 198, 34], 16),
        _live('SyncVelocityError', [550, 441, 164, 40], 22, 3),
        _live('MaxSyncVelocityError', [744, 441, 236, 40], 22, 3, False),
    ])
    return items


def trend():
    items = [box('TrendPanel', 20, 86, 984, 406, PAPER)]
    curves = []
    # Leave the outer edges of the feed stroke visible under the carriage
    # during synchronous motion. Both are on the left velocity scale.
    for idx, (tag, title, axis, units, color, width) in enumerate((
        ('FeedVelocity', '送料速度', 'left', '左轴   mm/s', BLUE, 4),
        ('CarriageVelocity', '小车速度', 'left', '左轴   mm/s', TEAL, 2),
        ('KnifeActual', '切刀位置', 'right', '右轴   mm', ORANGE, 3),
    )):
        x = 44 + idx * 328
        if idx:
            items.append(box(tag+'Divider', x-24, 103, 1, 44, LINE))
        items.extend([
            box(tag+'Stroke', x, 111, 30, width, color),
            label(tag+'Title', title, [x+40, 96, 116, 29], 18, color, True),
            label(tag+'Units', units, [x+40, 125, 116, 27], 15, SUBTLE),
            _live(tag, [x+156, 101, 124, 46], 25),
        ])
        curves.append(dict(tag=tag, text=title, axis=axis, color=color, width=width))
    items.extend([
        box('LegendLine', 44, 159, 936, 1, LINE),
        dict(name='MotionPlot', type='trend', rect=[36, 172, 952, 312], seconds=20, link='up',
             left=[-100, 40, 20], right=[-2, 12, 2], curves=curves),
    ])
    return items


def diagnostics():
    items = [
        box('ControllerPanel', 20, 86, 484, 406, PAPER),
        label('ControllerTitle', '运动控制', [44, 102, 200, 40], 20, INK, True),
        bit('Error', [304, 102, 176, 40], '无故障', '故障报警', 20, True, (TEAL, RED)),
        label('ControllerOffline', '数据无效', [304, 102, 176, 40],
              18, RED, True, 'center', link='down'),
        label('CodeCaption', '控制器故障码', [44, 151, 200, 38], 17),
        _live('ErrorID', [250, 146, 230, 48], 25, 0),
        box('StopLine', 44, 205, 436, 1, LINE),
        label('StopCommandCaption', '停止请求', [44, 222, 200, 40], 17),
        bit('StopCommand', [304, 222, 176, 40], '未请求', '已请求', 19, True, (SUBTLE, ORANGE)),
        label('StoppedCaption', '三轴停止反馈', [44, 269, 200, 40], 17),
        bit('Stopped', [304, 269, 176, 40], '未确认', '停止完成', 19, True),
        box('CountersLine', 44, 325, 436, 1, LINE),
        label('AcceptedTitle', '指令受理次数', [44, 338, 310, 38], 19, INK, True),
        box('NetworkPanel', 520, 86, 484, 222, PAPER),
        label('NetworkTitle', 'OPC UA 通信', [544, 102, 265, 40], 20, INK, True),
        label('NetworkUp', '已连接', [816, 102, 164, 40], 18, TEAL, True, 'right', link='up'),
        label('NetworkDown', '通信中断', [816, 102, 164, 40], 18, RED, True, 'right', link='down'),
        box('ScanPanel', 520, 324, 484, 168, PAPER),
        label('ScanTitle', '本次运行扫描数', [544, 338, 310, 38], 19, INK, True),
    ]
    # System values belong to the HMI driver. Keep them visible on link
    # failure while hiding the PLC data, including the two acceptance counts.
    for tag, caption, y in (
        ('TCPConnectionStatus', '连接状态字', 148),
        ('TCPErrorCode', '通信错误码', 197),
        ('TCPErrorCount', '通信错误次数', 246),
    ):
        items.extend([
            label(tag+'Caption', caption, [544, y+3, 200, 38], 17),
            dict(value(tag+'Value', '$'+tag, [750, y, 230, 44], 23, 0),
                 digits=11 if tag == 'TCPErrorCode' else 10),
        ])
    for tag, caption, x, y in (
        ('PrepareCount', '准备', 44, 381),
        ('CommandCount', '启动', 44, 428),
        ('CheckedScans', '运行总计', 544, 381),
        ('SyncScans', '同步窗口内', 544, 428),
    ):
        items.extend([
            label(tag+'Caption', caption, [x, y+3, 200, 38], 17),
            _live(tag, [x+206, y, 230, 44], 23, 0),
        ])
    return items

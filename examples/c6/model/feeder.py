# SPDX-FileCopyrightText: 2026 InoTouchPad MCP contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Entry pinch stand for the C6 illustration. Dimensions are in millimetres."""


def build(m):
    """Fit the entry rolls between the fixed beams, driving the upper roll."""
    cx = -307
    lower_r, upper_r = 22, 21
    lower, upper = 154 - lower_r, 158 + upper_r

    def box(name, x, y, z, size, finish, r=1.2):
        m.box(name, (cx + x, y, z), size, finish, r=r)

    def roll(name, x, y, z, radius, length, finish, r=0.5):
        m.cyl(name, (cx + x, y, z), radius, length, 'Y', finish, r=r)

    def post(name, x, y, z, radius, length, finish, n=32):
        m.cyl(name, (cx + x, y, z), radius, length, 'Z', finish, r=0.35, n=n)

    # The idler journals terminate inside the side beams. The driven shaft is
    # above both beams, so the gearhead needs no opening in the conveyor frame.
    roll('Anvil journal', 0, 0, lower, 7.5, 146, 'steel')
    roll('Ground anvil', 0, 0, lower, lower_r, 118, 'chrome', 0.8)
    roll('Drive shaft', 0, 0, upper, 8, 206, 'steel')
    roll('Pinch hub', 0, 0, upper, 18, 118, 'alloy')
    for y in (-36, 0, 36):
        roll('Traction sleeve', 0, y, upper, upper_r, 34, 'rubber', 0.7)
    for x in (-54, 54):
        roll('Transfer journal', x, 0, 144, 4, 146, 'steel')
        roll('Transfer roller', x, 0, 144, 10, 124, 'steel')

    for side in (-1, 1):
        y = 86 * side
        box('Anvil bearing', 0, 71 * side, 130, (46, 16, 44), 'dark', 2.5)
        box('Bed plate', 0, y, 155.5, (146, 28, 7), 'grey')
        box('Sliding bearing', 0, y, 181, (48, 30, 44), 'alloy', 2.8)
        roll('Shaft shoulder', 0, 65 * side, upper, 13, 10, 'steel')
        roll('Bearing seal', 0, 102 * side, upper, 16.5, 2, 'black')
        # Paired edge guides clear the 84 mm strip by 1.5 mm per side.
        for dx in (-1, 1):
            x = 54 * dx
            box('Idler support', x, 71 * side, 144, (18, 16, 16), 'dark')
            box('Guide finger', x, 58 * side, 157, (13, 28, 5.6), 'alloy')
            post('Edge roller', x, 48 * side, 166, 4.5, 12.4, 'chrome')
            post('Guide pin', x, 48 * side, 172.8, 3.6, 1.2, 'dark', 6)
            m.bolt((cx + 60 * dx, y, 159), '+Z', radius=3)
            post('Slide rod', 31 * dx, y, 182.5, 4.6, 47, 'chrome')
            post('Guide socket', 31 * dx, y, 166, 7, 14, 'dark')
        box('Pressure bridge', 0, y, 211.5, (86, 30, 11), 'paint', 2.5)
        post('Preload screw', 0, y, 214, 5.5, 22, 'steel')
        post('Adjuster locknut', 0, y, 220, 10, 6, 'dark', 6)
        post('Preload collar', 0, y, 226, 9, 4, 'steel')
        post('Adjuster cap', 0, y, 231, 12, 6, 'dark')
        for x in (-31, 31):
            m.bolt((cx + x, y, 217), '+Z', radius=3.3)
    roll('Rear bearing cover', 0, 105, upper, 14, 4, 'grey')
    roll('Inspection cap', 0, 108, upper, 9, 2, 'dark')

    # Coaxial planetary reduction, finned servo and encoder enclosure.
    roll('Output spigot', 0, -105, upper, 15, 4, 'chrome')
    box('Reducer flange', 0, -110, upper, (41, 6, 40), 'alloy', 2.4)
    roll('Reduction stage', 0, -124, upper, 17.5, 22, 'grey', 1)
    roll('Reducer split line', 0, -132, upper, 17.8, 1.4, 'inset', 0.2)
    box('Servo flange', 0, -138, upper, (39, 6, 39), 'steel', 2)
    box('Stator', 0, -161, upper, (32, 40, 32), 'dark', 3.5)
    for side in (-1, 1):
        for z in (-9, -3, 3, 9):
            box('Axial fin', side * 17, -161, upper + z, (2.4, 38, 2.1), 'dark', 0.55)
        for dz in (-1, 1):
            m.bolt((cx + 16 * side, -113, upper + 15 * dz), '-Y', radius=2.2)
    box('Motor band', 0, -182, upper, (33, 2, 33), 'teal', 0.9)
    box('Encoder housing', 0, -187, upper, (32, 8, 32), 'dark', 3)
    roll('End bell', 0, -192, upper, 12, 2, 'black')
    roll('Encoder plate', 0, -193.5, upper, 9, 1, 'steel', 0.25)
    box('Connector foot', 0, -169, upper + 18, (15, 13, 4), 'black')
    post('Cable gland', 0, -169, upper + 23, 6, 6, 'steel', 6)
    m.hose('Servo cable', [(cx, -169, upper + 26), (cx, -169, 216),
                           (cx + 13, -166, 222), (cx + 32, -148, 207),
                           (cx + 43, -123, 162), (cx + 43, -105, 134),
                           (cx + 43, -92, 134)], 2.8)

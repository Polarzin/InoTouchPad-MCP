# SPDX-FileCopyrightText: 2026 InoTouchPad MCP contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Flying shear for the C6 visualization. Coordinates are in display millimetres.

The caller positions cart and knife. All centres below are in the neutral frame
of their respective parent. The blade edge travels from 178 to 154 along -Z.
This is an illustrative assembly for the virtual axes, not fabrication data.
"""

from functools import partial
from math import cos, radians, sin


def build(m, cart, knife):
    """Assemble a guided ram with a moving bolster and a right-angle drive."""
    body = partial(m.box, parent=cart)
    shaft = partial(m.cyl, parent=cart)
    screw = partial(m.bolt, parent=cart)
    ram = partial(m.box, parent=knife)
    spindle = partial(m.cyl, parent=knife)
    sides = (-1, 1)

    # The bolster passes under the stationary conveyor beams. Only the returns
    # at |Y| >= 128 reach up past the linear rails to the shoe mounting plates.
    body("Bolster tie", (0, 0, 75), (52, 272, 18), "dark", r=1.8)
    for s in sides:
        face = "-Y" if s < 0 else "+Y"
        for x in (-23, 23):
            body("Guide shoe", (x, s*110, 120.5), (29, 30, 15), "steel")
            for end in (-1, 1):
                body("Guide wiper", (x+end*15.25, s*110, 120.5),
                     (1.5, 29, 14), "black", r=.35)
        body("Return link", (0, s*132, 106), (52, 8, 44), "grey")
        body("Truck deck", (0, s*115, 133), (86, 42, 10), "dark", r=1.8)
        for x in (-16, 16):
            screw((x, s*136, 76), face, 2.6)
        body("Bolster web", (s*15, 0, 105), (12, 116, 42), "dark")
    body("Die carrier", (0, 0, 134.5), (44, 120, 17), "grey")
    body("Die plate", (0, 0, 146.5), (46, 122, 7), "alloy")
    body("Counter blade", (-8.25, 0, 152), (15.5, 108, 4), "chrome", r=.25)
    body("Exit support", (12.5, 0, 152), (13, 108, 4), "steel", r=.35)

    # Deep section columns, cover panels and machined ram guides. The towers
    # and the bearing seats are outside the swept width of the metal strip.
    for s in sides:
        face = "-Y" if s < 0 else "+Y"
        body("Column foot", (0, s*114, 143), (80, 40, 10), "grey", r=1.4)
        body("Column", (0, s*111, 193), (66, 34, 90), "paint", r=3.4)
        body("Cover rebate", (0, s*128.5, 193), (53, 2, 75), "inset", r=.8)
        body("Access door", (0, s*131, 193), (50, 4, 72), "grey", r=1.6)
        # The split between the recessed cover and handle reads even at HMI size.
        body("Recessed latch", (12, s*133.5, 196), (7, 1.5, 28), "black", r=.7)
        body("Latch pull", (12, s*135, 196), (4, 2, 20), "alloy", r=.8)
        for x in (-18, 18):
            for z in (163, 223):
                screw((x, s*133, z), face, 1.9)
        body("Cap saddle", (0, s*113, 242.5), (77, 40, 9), "dark", r=1.3)
        body("Guide foot", (0, s*66, 147), (31, 20, 16), "steel", r=1.5)
        shaft("Lower collar", (0, s*66, 157), 9, 4, "Z", "dark")
        shaft("Ram guide", (0, s*66, 200), 5.5, 82, "Z", "chrome")
        shaft("Upper collar", (0, s*66, 244), 10, 6, "Z", "steel")
        spindle("Linear bushing", (0, s*66, 218), 12.5, 26, "Z", "alloy", r=1)
        for z in (204, 232):
            spindle("Ram seal", (0, s*66, z), 10, 2, "Z", "black", r=.35)

    # The centre of the head is open for the rod. Cover seams and end plates
    # define the upper mass without widening the uprights across the cutting gap.
    for s in sides:
        body("Head cheek", (s*29, 0, 266.5), (28, 262, 39), "paint", r=3.4)
        body("Head guide seat", (0, s*73, 266.5), (31, 116, 39), "paint", r=1)
        face = "-Y" if s < 0 else "+Y"
        body("Head end", (0, s*132, 266.5), (82, 4, 34), "grey", r=1.9)
        for x in (-32, 32):
            screw((x, s*134, 266.5), face, 2.8)
        for y in (-107, 107):
            screw((s*29, y, 286), "+Z", 2.8)
    body("Proximity sensor", (44, -100, 266), (5, 32, 14), "dark", r=1.4)
    body("Sensor lens", (47, -104, 266), (2, 18, 6), "teal", r=.8)
    shaft("Rod seal housing", (0, 0, 243), 22, 8, "Z", "grey", r=.9)
    shaft("Rod seal", (0, 0, 238), 14, 2, "Z", "black", r=.35)

    # The rod reaches the gland at both limits. The blade descends between
    # the counter blade and exit support. Its honed face finishes at Z=178.
    spindle("Piston rod", (0, 0, 250), 10, 32, "Z", "chrome")
    spindle("Clevis boss", (0, 0, 231.5), 19, 5, "Z", "steel", r=.9)
    ram("Crosshead", (0, 0, 218), (43, 116, 22), "dark", r=2)
    ram("Blade holder", (-6, 0, 202), (12, 112, 10), "alloy", r=1)
    ram("Blade clamp", (8, 0, 202), (8, 111, 10), "steel", r=.9)
    for y in (-45, -15, 15, 45):
        m.bolt((12, y, 202), "+X", 2, parent=knife)
    ram("Tool steel", (2, 0, 195), (4, 104, 24), "steel", r=.35)
    # Short vertical land behind the single bevel maintains a square shear edge.
    ram("Cutting land", (.35, 0, 180.5), (.7, 104, 5), "chrome", r=.08)
    a = radians(33)
    bevel_h = (5 - .6*sin(a)) / cos(a)
    ram("Ground face", (2, 0, 180.5), (.6, 104, bevel_h), "chrome",
        r=.08, rot=(0, a, 0))

    # Right-angle gearbox with a transverse servo and separate encoder cover.
    body("Reducer base", (0, 0, 290), (82, 84, 8), "dark", r=1.5)
    for x in (-33, 33):
        for y in (-34, 34):
            screw((x, y, 294), "+Z", 2.5)
    body("Reducer", (0, -4, 321), (62, 58, 54), "grey", r=5)
    shaft("Input bearing", (0, -35, 321), 22, 5, "Y", "steel", r=1)
    shaft("Input gasket", (0, -38, 321), 17, 1, "Y", "inset", r=.2)
    shaft("Bearing cover", (0, -39.5, 321), 15, 2, "Y", "alloy", r=.7)
    for x in (-17, 17):
        for z in (304, 338):
            screw((x, -33, z), "-Y", 2)
    shaft("Fill plug", (12, -14, 350), 4.3, 4, "Z", "amber", r=.45, n=6)
    body("Servo flange", (0, 29, 321), (52, 8, 52), "steel", r=2.5)
    body("Servo case", (0, 60, 321), (43, 54, 43), "dark", r=4)
    for s in sides:
        for i in (-12, -4, 4, 12):
            body("Cooling rib", (s*22.5, 60, 321+i), (2.5, 49, 3), "grey", r=.75)
    for x in (-11, 0, 11):
        body("Cooling rib", (x, 60, 343.5), (3, 49, 2.5), "grey", r=.65)
    body("Servo end bell", (0, 90, 321), (45, 6, 45), "black", r=2.5)
    shaft("Encoder cover", (0, 102, 321), 19, 18, "Y", "dark", r=2)
    shaft("Cable gland", (22, 101, 321), 5.4, 10, "X", "steel", n=12)
    body("Junction box", (27, 103, 295), (25, 38, 18), "grey", r=2)
    shaft("Cable entry", (42.5, 103, 295), 5, 6, "X", "black", n=12)
    m.hose("Servo lead", [(27, 101, 321), (51, 101, 321), (61, 102, 315),
                          (61, 103, 302), (56, 103, 295), (45.5, 103, 295)],
           3.1, parent=cart)

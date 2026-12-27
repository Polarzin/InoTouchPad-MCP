# SPDX-FileCopyrightText: 2026 InoTouchPad MCP contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Parametric C6 display model. Run with a fresh background Blender process only.

Dimensions are illustrative, in mm. The motion display uses 3 mm per software
position unit (90 units of shuttle travel and 8 of blade travel). No plant I/O.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys
from math import pi, sin, cos, tau

import bmesh
import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import feeder
import gantry


# Painted cabinet, machined edges, satin steel and elastomers react differently
# to the same broad light source. No texture images or vendor assets.
FINISHES = {
    'paint': ('d4d6d8', .19, .28),
    'grey': ('818a90', .28, .32),
    'dark': ('384045', .37, .30),
    'black': ('24292e', .32, .38),
    'steel': ('a5aeb6', .81, .28),
    'chrome': ('e2e3e2', .86, .18),
    'rubber': ('252a2f', .0, .61),
    'teal': ('287e7a', .19, .33),
    'amber': ('edac3e', .16, .35),
    'inset': ('15191d', .08, .48),
    'alloy': ('bfc4c7', .58, .27),
    'strip': ('c5ae85', .63, .31),
    'ink': ('686157', .28, .45),
}


def linear(rgb):
    def channel(x):
        f = int(x, 16)/255
        return f/12.92 if f <= .04045 else ((f+.055)/1.055)**2.4
    return tuple(channel(rgb[i:i+2]) for i in (0, 2, 4)) + (1.,)


def finish(name, rgb, metal, rough):
    material = bpy.data.materials.new(name)
    material.diffuse_color = linear(rgb)
    material.metallic, material.roughness = metal, rough
    if not material.node_tree:
        material.use_nodes = True
    p = material.node_tree.nodes.get('Principled BSDF')
    for key, v in [('Base Color', linear(rgb)), ('Metallic', metal), ('Roughness', rough)]:
        p.inputs[key].default_value = v
    return material


def mesh_of(name, verts, faces, radius=0):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    if radius > 0:
        bm = bmesh.new()
        bm.from_mesh(mesh)
        bm.normal_update()
        bmesh.ops.bevel(bm, geom=list(bm.edges), offset=radius, segments=3,
                        profile=.5, affect='EDGES', clamp_overlap=True)
        bm.to_mesh(mesh)
        bm.free()
    mesh.update()
    return mesh


def revolved(name, rings, n, socket=False):
    # Each ring is radius, height, radial subdivision of a hexagon (or 0).
    verts, faces = [], []
    smooth = []
    for i, (r, z, hexagon) in enumerate(rings):
        for j in range(n):
            a = j*tau/n
            if hexagon:
                rr = r*cos(pi/6)/cos(a % (pi/3) - pi/6)
            else:
                rr = r
            verts.append((rr*cos(a), rr*sin(a), z))
        if i == 0:
            faces.append(tuple(range(n-1, -1, -1)))
            continue
        a, b = (i-1)*n, i*n
        for j in range(n):
            k = (j+1) % n
            if not hexagon and n > 12 and abs(rings[i-1][1]-z) > 1e-4:
                smooth.append(len(faces))
            faces.append((a+j, a+k, b+k, b+j))
    faces.append(tuple(range(len(verts)-n, len(verts))))
    result = mesh_of(name, verts, faces)
    for k in smooth:
        result.polygons[k].use_smooth = True
    if socket:
        for k in range(len(faces)-n-1, len(faces)):
            result.polygons[k].material_index = 1
    return result


ROT = {'Z': (0, 0, 0), 'Y': (-pi/2, 0, 0), 'X': (0, pi/2, 0)}


class Machine:
    def __init__(self, scene):
        self.scene = scene
        self.materials = {k: finish(k, *data) for k, data in FINISHES.items()}
        self.cache = {}
        self.collection = None

    def group(self, name):
        self.collection = bpy.data.collections.new(name)
        self.scene.collection.children.link(self.collection)

    def add(self, name, center, data, parent=None, rot=(0, 0, 0)):
        obj = bpy.data.objects.new(name, data)
        self.collection.objects.link(obj)
        obj.parent = parent
        obj.location, obj.rotation_euler = center, rot
        if data is None:
            obj.empty_display_type = 'PLAIN_AXES'
            obj.empty_display_size = 14
        return obj

    def shared(self, key, material, factory):
        if key not in self.cache:
            data = factory()
            data.materials.append(self.materials[material])
            if key[0] == 'bolt':
                data.materials.append(self.materials['inset'])
            self.cache[key] = data
        return self.cache[key]

    def box(self, name, center, size, material, r=1.2, rot=(0, 0, 0), parent=None):
        assert min(size) > 0
        bevel = min(.42*min(size), r)
        def factory():
            x, y, z = [d/2 for d in size]
            pts = [(a, b, c) for c in (-z, z) for a, b in ((-x,-y),(x,-y),(x,y),(-x,y))]
            faces = [(3,2,1,0), (4,5,6,7), (0,1,5,4), (1,2,6,5), (2,3,7,6), (3,0,4,7)]
            return mesh_of(name, pts, faces, bevel)
        mesh = self.shared(('box', *size, material, bevel), material, factory)
        return self.add(name, center, mesh, parent, rot)

    def cyl(self, name, center, radius, length, axis, material, r=.5, n=32, parent=None):
        assert length > 0 and radius > 0
        h = length*.5
        b = min(r, radius*.24, h*.72)
        def factory():
            rings = [(radius, -h, 0), (radius, h, 0)]
            if b > .001:
                rings = [(radius-b,-h,0),(radius,-h+b,0),(radius,h-b,0),(radius-b,h,0)]
            return revolved(name, rings, n)
        mesh = self.shared(('cyl', radius, length, material, b, n), material, factory)
        return self.add(name, center, mesh, parent, ROT[axis])

    def bolt(self, center, axis, radius=2.3, parent=None):
        def factory():
            spec = [(1.,0,0), (1.,.5,0), (.88,.61,0), (.52,.61,1), (.52,.25,1)]
            return revolved('Socket screw', [(r*radius,z*radius,k) for r,z,k in spec], 18, True)
        mesh = self.shared(('bolt', radius), 'steel', factory)
        rot = ROT[axis[1]] if axis[0]=='+' else dict(X=(0,-pi/2,0),Y=(pi/2,0,0),Z=(pi,0,0))[axis[1]]
        return self.add('Socket M', center, mesh, parent, rot)

    def hose(self, name, points, radius, material='rubber', parent=None):
        path = bpy.data.curves.new(name, 'CURVE')
        path.dimensions = '3D'
        path.resolution_u = 8
        path.bevel_depth, path.bevel_resolution = radius, 2
        path.use_fill_caps = True
        path.materials.append(self.materials[material])
        spline = path.splines.new('BEZIER')
        spline.bezier_points.add(len(points)-1)
        for v, co in zip(spline.bezier_points, points):
            v.co = co
            v.handle_left_type = v.handle_right_type = 'AUTO'
        return self.add(name, (0,0,0), path, parent)


def bed(m):
    """Welded base, independent guide rails and two banks of free rolls."""
    m.group('10  |  Bed and levelling')
    for s in (-1, 1):
        side = '+Y' if s > 0 else '-Y'
        y = 78*s
        # Capped profiles run below the swept space of the moving tie.
        m.box('Lower stringer', (105,y,45), (1074,26,31), 'dark', 2.2)
        for x in (-412,-179,-75,345,456,616):
            m.box('Foot plate', (x,y,26.5), (49,43,6), 'grey')
            m.cyl('Isolation pad', (x,y,4.5), 18, 9, 'Z', 'rubber', 1.7)
            m.cyl('Zinc cup', (x,y,10), 16, 3, 'Z', 'steel')
            m.cyl('Leveller', (x,y,17.5), 6, 12, 'Z', 'chrome')
            m.cyl('Locknut', (x,y,20), 11, 7, 'Z', 'steel', n=6)
        for x in (-413,-291,-172,-75,345,485,616):
            m.box('Pedestal', (x, y, 76.25), (32,26,31.5), 'grey')
            m.box('Base weld', (x,y,63), (46,30,5), 'steel')
            m.box('End plate', (x,s*92,76), (25,2,22), 'dark', .7)
            m.bolt((x,s*93,76), side, 3.7)
        # Side panels leave the roller ends exposed. The support extends over
        # both side frames, outside the travel envelope of the bolster.
        m.box('Long beam', (105,86*s,122), (1080,12,60), 'grey', 1.5)
        m.box('Brushed cap', (105,s*76,106), (1078,8,24), 'steel', .85)
        for mid, span in ((-253,360),(491,302)):
            m.box('Apron', (mid,94*s,119), (span,4,49), 'paint')
            m.box('Apron seam', (mid,96.2*s,105), (span-4,.7,2), 'dark', .25)
            for x in (mid-span*.5+10,mid+span*.5-10):
                for z in (111,136):
                    m.bolt((x,s*96,z), side, 2.5)
        for x in (-435,645):
            m.box('Bus end', (x,s*86,120), (3,22,58), 'dark')
    for x in (-423,-203,332,627):
        m.box('Cross beam', (x,0,47), (23,130,22), 'dark')
    # Lateral linear guides supported off the fixed side rails. Do not bridge
    # underneath the cutting die. The tie moves in 66 <= z <= 84.
    m.group('20  |  Linear guides')
    for s in (-1,1):
        side = '+Y' if s>0 else '-Y'
        m.box('Machined saddle', (135,s*108,97), (394,32,14), 'dark')
        m.box('Linear profile', (135,s*110,108.5), (390,16,9), 'chrome', .7)
        m.box('Ball track', (135,s*118,108), (360,.8,2), 'dark', .12)
        for x in range(-32,316,23):
            m.cyl('Rail recess',(x,s*110,113),2.1,.45,'Z','inset',.12,16)
        for x in (-54,324):
            m.box('Limit block', (x,s*110,121), (14,30,16), 'grey')
            m.bolt((x,s*110,129), '+Z', 3)
            m.box('Bumper', (x+(1 if x<0 else -1)*8, s*110,121), (3,27,9), 'rubber')
        for x in range(-50,321,40):
            m.bolt((x,s*124,97), side,2.7)
    m.group('30  |  Roller banks')
    # Moving die spans x=-43…313. The stock bridges only that central span.
    locations = [-419,-394,-222,-197,-172,-147,-122,-97,-74,-51] + list(range(322,641,24))
    for i, x in enumerate(locations):
        pivot = m.add('Idler %02d'%i, (x,0,144), None)
        pivot['roller_radius'] = 10.
        m.cyl('Roller', (0,0,0),10,133,'Y','steel',.8,parent=pivot)
        m.cyl('Spindle', (0,0,0),4.8,161,'Y','dark',.2,parent=pivot)
        for s in (-1,1):
            m.cyl('Bush', (x,s*73,144), 7.5,14,'Y','alloy',.65)
            m.cyl('Sealed bearing',(x,s*93,144),6.6,2.6,'Y','dark',.35,n=24)
            m.cyl('Outer stub', (x,s*95,144),4.1,3.4,'Y','chrome',.4,n=18)
        m.cyl('Witness ring', (0,-57,0),10.03,3,'Y','dark',.15,parent=pivot)
    # Outfeed roller guard plates and inspection cover.
    for s in (-1,1):
        y = s*97
        for x in (367,385,403,421,439,457):
            m.box('Vent', (x,y,124), (7,2,17), 'dark', .65, (0,.29,0))
        m.box('Inspection plate', (549,y,124), (99,2.4,29), 'grey', .75)
        m.box('Latch pocket', (549,s*98.8,124), (32,2,9), 'inset', .8)
        m.box('Latch', (549,s*100,125), (26,1.6,3), 'steel', .5)
        for x in (507,591):
            m.bolt((x,s*98.2,124), '+Y' if s>0 else '-Y', 2.2)
    for x in (-400,-155,357,589):
        for s in (-1,1):
            m.box('Guide bracket', (x,s*68,157), (16,46,6), 'dark')
            m.cyl('Edge guide', (x, s*51, 168), 8, 16, 'Z', 'alloy', .9)
            m.cyl('Guide shoulder', (x,s*51,176),5,2,'Z','dark', .2)
            m.bolt((x,s*51,177), '+Z', 2.8)
            m.bolt((x,s*83,160), '+Z', 2.8)


def make_machine(scene):
    m = Machine(scene)
    bed(m)
    m.group('40  |  Feed drive')
    feeder.build(m)
    m.group('50  |  Carriage and knife')
    cart = m.add('Carriage', (115,0,0), None)
    knife = m.add('Knife', (0,0,0), None, cart)
    cart['source'] = 'CarriageActual'
    knife['source'] = 'KnifeActual'
    gantry.build(m, cart, knife)
    # A functional sync light on the guard. The controller state is displayed
    # by a separate native indicator, independent of this illustration.
    m.box('Sensor bezel', (0,-135,266), (46,3,12), 'dark', 1.3, parent=cart)
    m.box('Sync lens', (0,-137,266), (36,1.3,6), 'teal', .55, parent=cart)
    # Interleaved dark markings on the leading edge of the tool clamp.
    m.box('Contrasting edge', (21.85,0,218), (1.1,106,13), 'amber', .3, parent=knife)
    for y in range(-42,43,14):
        m.box('Diagonal bar', (22.6,y,218), (.5,6.2,14.2), 'black', .16, (.48,0,0), parent=knife)
    # The rear raceway carries power to the actuator through a flexible lead.
    m.box('Supply tray', (127,168,85), (482,36,20), 'dark', 2)
    for x in (-84,354):
        m.box('Rear support', (x,129,81), (18,88,14), 'grey')
    m.box('Harness post', (-13,148,165.5), (16,32,55), 'dark', 2, parent=cart)
    m.hose('Motor feed', [(29,119,294),(34,156,295),(28,167,256),(-9,165,231),
                          (-13,151,194)], 4.1, 'rubber', parent=cart)
    m.hose('Flexible feed', [(-13,156,155),(-30,166,153),(-77,168,152),(-135,168,149),
                             (-157,168,127),(-143,168,104),(-103,168,101),(35,168,101)],
           5.5, 'rubber', parent=cart)
    m.box('Terminal', (19,168,100), (38,30,14), 'grey', parent=cart)
    for x in range(-126,-40,12):
        m.box('Harness clip', (x,168,151.5), (4,14,14), 'dark', 2, parent=cart)
    m.group('60  |  Strip')
    stock = m.add('Material', (0,0,0), None)
    stock['source'] = 'FeedActual'
    m.box('Coil strip', (105,0,156), (1114,84,4), 'strip', .38, parent=stock)
    for x in range(-406,650,120):
        m.box('Registration tab', (x,-34,158.08), (3,10,.16), 'ink', .04, parent=stock)
    return m


def camera_and_lights(m, azimuth, elevation):
    scene = m.scene
    m.group('90  |  Studio')
    phi, theta = math.radians(azimuth), math.radians(elevation)
    eye = Vector((sin(phi)*cos(theta), -cos(phi)*cos(theta), sin(theta)))
    target = Vector((105,0,144))
    right = Vector((cos(phi),sin(phi),0))
    up = eye.cross(right)
    # Size the camera from the assembled silhouette, including the drive leads.
    bpy.context.view_layer.update()
    pts = [obj.matrix_world @ Vector(co) for obj in scene.objects
           if obj.type in {'MESH','CURVE'} for co in obj.bound_box]
    px, py = [[v.dot(p-target) for p in pts] for v in (right, up)]
    dx, dy = max(px)-min(px), max(py)-min(py)
    target += right*((min(px)+max(px))/2) + up*((min(py)+max(py))/2-2)
    cam = bpy.data.cameras.new('Product orthographic')
    cam.type = 'ORTHO'
    cam.ortho_scale = max(dx, dy*576/230)*1.055
    cam.clip_start, cam.clip_end = 5, 6000
    camera = m.add('Sheet line', target+eye*2500, cam)
    camera.rotation_euler = (-eye).to_track_quat('-Z','Y').to_euler()
    scene.camera = camera

    world = bpy.data.worlds.new('Neutral ambient')
    scene.world = world
    if not world.node_tree:
        world.use_nodes = True
    background = world.node_tree.nodes['Background']
    background.inputs[0].default_value = (.86,.91,1.,1.)
    background.inputs[1].default_value = .34

    def light(name, pos, w, h, power, color):
        data = bpy.data.lights.new(name, 'AREA')
        data.energy = power
        data.shape, data.size, data.size_y = 'RECTANGLE', w, h
        data.color = color
        emitter = m.add(name, pos, data)
        emitter.rotation_euler = (target - Vector(pos)).to_track_quat('-Z','Y').to_euler()

    light('Key softbox',(-330,-605,865),850,540,6.2e6,(1.,.954,.90))
    light('Silver rim',(330,430,760),1280,190,6.5e6,(.89,.935,1.))
    light('Fill',(880,-300,550),480,630,3.0e6,(.90,.95,1.))
    light('End strip',(-570,70,400),115,630,1.8e6,(1.,.986,.94))
    ground = m.box('Contact shadow', (100,0,-5.01), (4500,3500,10), 'paint', 0)
    ground.is_shadow_catcher = True
    return {'horizontal':round(dx,1),'vertical':round(dy,1),'camera_width':round(cam.ortho_scale,1)}


def build(args):
    if not bpy.app.background or bpy.data.filepath:
        raise RuntimeError('Use a fresh --background --factory-startup Blender process')
    paths = [args.blend, args.report]
    if args.image:
        paths.append(args.image)
    if len(set(p.resolve() for p in paths)) != len(paths) or any(p.exists() for p in paths):
        raise FileExistsError('Choose new filenames')
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.name = 'C6 | Travelling shear'
    scene.unit_settings.system = 'METRIC'
    scene.unit_settings.scale_length = .001
    scene.unit_settings.length_unit = 'MILLIMETERS'
    scene.render.engine = 'CYCLES'
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 1
    scene.cycles.device = 'CPU'
    scene.cycles.samples = args.samples
    scene.cycles.max_bounces = 5
    scene.cycles.diffuse_bounces = 2
    scene.cycles.glossy_bounces = 3
    scene.cycles.use_adaptive_sampling = True
    scene.cycles.adaptive_threshold = .04
    scene.cycles.use_denoising = True
    scene.cycles.seed = 21
    scene.render.resolution_x, scene.render.resolution_y = 576*args.scale, 230*args.scale
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.image_settings.color_depth = '8'
    scene.render.use_file_extension = True
    scene.render.filepath = '//shear.png'
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    model = make_machine(scene)
    frame = camera_and_lights(model, args.azimuth, args.elevation)
    bpy.context.view_layer.update()
    report = dict(version=bpy.app.version_string, camera=frame,
                  materials=list(FINISHES), objects=len(scene.objects),
                  meshes=len(model.cache), groups={col.name:len(col.objects) for col in scene.collection.children},
                  faces=sum(len(o.data.polygons) for o in scene.objects if o.type=='MESH'),
                  blade_clearance=178-158, travel=[270,24], threads=scene.render.threads)
    assert scene.objects['Knife'].parent == scene.objects['Carriage']
    assert not scene.objects['Carriage'].parent
    assert not any(x.library for x in scene.objects)
    for area in bpy.context.screen.areas if bpy.context.screen else ():
        if area.type == 'VIEW_3D':
            space = area.spaces.active
            space.clip_start, space.clip_end = 1, 6000
            space.region_3d.view_distance = 1100
            space.region_3d.view_location = (105,0,145)
            space.region_3d.view_perspective = 'CAMERA'
            space.shading.color_type = 'MATERIAL'
            space.overlay.show_overlays = False
    for p in paths:
        p.parent.mkdir(exist_ok=True,parents=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()),compress=True,check_existing=True)
    print('C6 assembled',json.dumps(report),flush=True)
    if args.image:
        scene.render.filepath = str(args.image.resolve())
        bpy.ops.render.render(write_still=True)
        report['render'] = dict(width=scene.render.resolution_x,height=scene.render.resolution_y,
                                samples=args.samples, bytes=args.image.stat().st_size)
    args.report.write_text(json.dumps(report,indent=2), encoding='utf8')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--blend', type=Path, required=True)
    cli.add_argument('--report', type=Path, required=True)
    cli.add_argument('--image', type=Path, help='Optional studio PNG. Default is model only.')
    cli.add_argument('--scale', type=int, choices=[1,2,3], default=2)
    cli.add_argument('--samples', type=int, default=24)
    cli.add_argument('--azimuth', type=float, default=30.)
    cli.add_argument('--elevation', type=float, default=16.)
    build(cli.parse_args(sys.argv[sys.argv.index('--')+1:]))

# SPDX-FileCopyrightText: 2026 InoTouchPad MCP contributors
# SPDX-License-Identifier: GPL-3.0-or-later

"""Export the evaluated C6 studio mesh for the read-only position replay."""
import argparse
import json
from pathlib import Path
import sys

import bpy
from mathutils import Matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from assembly import FINISHES


def export(dest):
    if not bpy.app.background or not bpy.data.filepath:
        raise RuntimeError('Open the C6 studio file in a new background process')
    scene = bpy.context.scene
    cart, knife, strip = (scene.objects[s] for s in ('Carriage','Knife','Material'))
    if knife.parent != cart or cart.get('source') != 'CarriageActual' or knife.get('source') != 'KnifeActual':
        raise ValueError('Expected the original C6 axes')
    bpy.context.view_layer.update()
    depsgraph = bpy.context.evaluated_depsgraph_get()
    groups = {}
    for obj in scene.objects:
        if (obj.type not in ('MESH', 'CURVE') or obj.is_shadow_catcher
                or obj.parent == strip or obj.hide_render):
            continue
        group, local = 'bed', Matrix.Identity(4)
        if obj.parent == cart:
            group = 'lens' if obj.name == 'Sync lens' else 'cart'
            local = cart.matrix_world.inverted()
        if obj.parent == knife:
            group, local = 'knife', knife.matrix_world.inverted()
        current = obj.evaluated_get(depsgraph)
        mesh = current.to_mesh()
        try:
            mesh.calc_loop_triangles()
            matrix = local @ current.matrix_world
            normal = matrix.to_3x3().inverted().transposed()
            corners = mesh.corner_normals
            for tri in mesh.loop_triangles:
                name = mesh.materials[tri.material_index].name
                if name not in FINISHES:
                    raise ValueError('Unknown surface '+name)
                points, normals = groups.setdefault((group, name), ([], []))
                for vi, li in zip(tri.vertices, tri.loops):
                    point = matrix @ mesh.vertices[vi].co
                    unit = (normal @ corners[li].vector).normalized()
                    points.extend(round(v, 4) for v in point)
                    normals.extend(round(v, 5) for v in unit)
        finally:
            current.to_mesh_clear()
    assert {k[0] for k in groups} == {'cart','knife','bed','lens'}
    data = dict(version=1, materials={name: dict(color='#'+color,metalness=metal,
                                                roughness=rough)
                         for name,(color,metal,rough) in FINISHES.items()},
                meshes=[dict(group=k[0],material=k[1],positions=p,normals=n)
                        for k,(p,n) in groups.items()])
    for geom in data['meshes']:
        assert len(geom['positions']) == len(geom['normals']) and not len(geom['positions']) % 9
    with dest.open('x',encoding='utf8') as f:
        json.dump(data, f, separators=(',',':'), allow_nan=False)
    print('C6 geometry', len(groups),'meshes',sum(len(p)//9 for p,n in groups.values()),
          'triangles',dest.stat().st_size,'bytes')


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    export(parser.parse_args(sys.argv[sys.argv.index('--')+1:]).output)

"""Replay C6 feedback offline into scene-only frames. No PLC client or bridge."""
from __future__ import annotations

import argparse
from array import array
import hashlib
import json
import math
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import re
import secrets
import sys
import subprocess
import tempfile
import threading


SCENE_FIELDS = ('FeedActual', 'CarriageActual', 'KnifeActual', 'Synchronized',
                'CommandCount', 'PrepareCount', 'CutCount', 'Preparing', 'Prepared',
                'LastCutPosition', 'CutState')
STALE_S = 0.5  # Original C6 feedback timeout
HERE = Path(__file__).resolve().parent
THREE = HERE / 'node_modules/three'
HTML = b"""<!doctype html><meta charset="utf-8"><link rel="icon" href="data:,">
<script type="importmap">{"imports":{"three":"./three.module.js",
"three/addons/controls/OrbitControls.js":"./OrbitControls.js"}}</script>
<main></main><script type="module" src="capture.mjs"></script>"""


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def timeline(args):
    types = json.loads((args.public / 'examples/c6/interface.json').read_text('utf-8-sig'))['fields']
    samples, records, previous, session = [], [], -math.inf, 'recording'
    with args.samples.open(encoding='utf-8-sig') as rows:
        for line_no, line in enumerate(rows, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            t = row['t']
            if not finite(t) or t <= previous or type(row.get('valid', True)) is not bool:
                raise ValueError(f'Invalid timestamp or validity at line {line_no}')
            previous = t
            if not row.get('valid', True):
                records.append((t, False, len(samples) - 1))
                continue
            session = str(row.get('session', session))
            state = {key: row['values'][key] for key in SCENE_FIELDS}
            for key, val in state.items():
                kind = types[key]['ua']
                if not {'Boolean': type(val) is bool, 'Double': finite(val),
                        'Int32': type(val) is int, 'UInt32': type(val) is int and val >= 0}[kind]:
                    raise ValueError(f'Invalid {key} at line {line_no}')
            samples.append(dict(t=t, sequence=line_no, session=session, state=state))
            records.append((t, True, len(samples) - 1))
    if not samples:
        raise ValueError('Need at least one valid feedback sample')
    first = samples[0]['t']
    if args.times is not None:
        if args.start is not None or args.end is not None:
            raise ValueError('Use either --times or --start/--end')
        times = json.loads(args.times.read_text('utf-8-sig'))
    else:
        start = first if args.start is None else args.start
        end = previous if args.end is None else args.end
        if not (1 <= args.fps <= 60 and first <= start <= end):
            raise ValueError('Check FPS and range')
        times = [start + i / args.fps for i in range(1 + math.floor((end - start) * args.fps + 1e-9))]
    if not isinstance(times, list) or not times:
        raise ValueError('Expected a nonempty array of frame times')
    cursor, frames, minimum = 0, [], first
    for t in times:
        if not finite(t) or t < minimum:
            raise ValueError('Frame times must be sorted and start on or after first feedback')
        minimum = t
        while cursor + 1 < len(records) and records[cursor + 1][0] <= t:
            cursor += 1
        _, valid, i = records[cursor]
        source = samples[i]
        age = t - source['t']
        frames.append(dict(t=t, sample=i, line=source['sequence'], sample_t=source['t'],
                           age_ms=round(age * 1000, 3), valid=valid and age <= STALE_S))
    return dict(samples=samples, frames=frames, width=args.width, height=args.height,
                top=args.top, format=args.format)


def pack_machine(path):
    """Collapse the exported mesh by rigid body and finish. Only one mesh's
    Python float lists are live at a time. The browser receives Float32 arrays.
    """
    groups = {'bed', 'cart', 'knife', 'lens'}
    batches = {}
    count = 0

    def consume(obj):
        nonlocal count
        if not ('positions' in obj or 'normals' in obj):
            return obj
        group, material = obj.get('group'), obj.get('material')
        xyz, normals = obj.get('positions'), obj.get('normals')
        if (group not in groups or not isinstance(material, str) or
                not isinstance(xyz, list) or not isinstance(normals, list) or
                not xyz or len(xyz) % 9 or len(xyz) != len(normals)):
            raise ValueError(f'Bad mesh in {group}/{material}. Need a normal per triangle vertex')
        pair = group, material
        if pair not in batches:
            batches[pair] = array('f'), array('f')
        positions, directions = batches[pair]
        positions.extend(xyz)
        directions.extend(normals)
        count += 1
        return None

    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    text = raw.decode('utf-8-sig')
    del raw
    model = json.loads(text, object_hook=consume)
    del text
    if (model.get('version') != 1 or model.get('meshes') != [None] * count or
            {group for group, _ in batches} != groups):
        raise ValueError('Expected machine version 1 with bed, cart, knife and lens groups')
    finishes = {}
    for name, material in model['materials'].items():
        color = material.get('color')
        metal, rough = material.get('metalness'), material.get('roughness')
        if (not isinstance(color, str) or not re.fullmatch(r'#[0-9a-fA-F]{6}', color)
                or not all(finite(v) and 0 <= v <= 1 for v in (metal, rough))):
            raise ValueError(f'Invalid machine material {name}')
        finishes[name] = dict(color=color, metalness=metal, roughness=rough)
    payload, meshes = bytearray(), []
    for group, material in sorted(batches):
        if material not in finishes:
            raise ValueError(f'Missing material {material}')
        pos, nor = batches.pop((group, material))
        meshes.append(dict(group=group, material=material, offset=len(payload), length=len(pos)))
        for block in (pos, nor):
            if block.itemsize != 4 or not all(map(math.isfinite, block)):
                raise ValueError(f'Invalid float data in {group}/{material}')
            if sys.byteorder != 'little':
                block.byteswap()
            payload.extend(memoryview(block).cast('B'))
    return dict(materials=finishes, meshes=meshes), payload, digest


def assets(data):
    if not THREE.is_dir():
        raise FileNotFoundError(f'Run npm ci --ignore-scripts in {HERE} before replay')
    if 'machine' in data:
        original = (HERE / 'machine-scene.mjs').read_bytes()
        scene = original.decode('utf-8-sig')
    else:
        original = (HERE / 'flying-shear-scene.mjs').read_bytes()
        scene = original.decode('utf-8-sig')
        # In-memory adaptation only. Leave the original geometry and update() unchanged.
        for old, new in (
            ('renderer.setAnimationLoop(()=>renderer.render(scene,camera));',
             'function draw(){if(renderer.getContext().isContextLost()) throw Error("WebGL context lost");'
             'renderer.render(scene,camera);}'),
            ('return {update,view};', 'return {update,view,draw};')
        ):
            if scene.count(old) != 1:
                raise ValueError('Check upstream scene render-loop compatibility')
            scene = scene.replace(old, new)
    files = {p.name: p.read_bytes() for p in (
        HERE / 'capture.mjs', HERE / 'shear-state.mjs',
        THREE / 'build/three.module.js', THREE / 'build/three.core.js',
        THREE / 'examples/jsm/controls/OrbitControls.js')}
    files.update({'': HTML, 'timeline': json.dumps(data, separators=(',', ':')).encode(),
                  'flying-shear-scene.mjs': scene.encode()})
    return files, hashlib.sha256(original).hexdigest()


def browser_path():
    for location in ('ProgramFiles(x86)', 'ProgramFiles', 'LOCALAPPDATA'):
        for rel in ('Microsoft/Edge/Application/msedge.exe', 'Google/Chrome/Application/chrome.exe'):
            if location in os.environ and (path := Path(os.environ[location]) / rel).is_file():
                return path
    raise ValueError('Specify a Chromium executable with --browser')


def capture(args, files, data, report):
    browser = args.browser or browser_path()
    args.out.mkdir(parents=True, exist_ok=False)
    prefix = '/' + secrets.token_hex(20) + '/'
    frames = data['frames']
    suffix, magic = ('jpg', b'\xff\xd8\xff') if args.format == 'jpeg' else ('png', b'\x89PNG')
    finished, failure, progress = threading.Event(), [], threading.Event()
    completed = 0

    class Endpoint(BaseHTTPRequestHandler):
        def log_message(self, *unused):
            pass

        def reply(self, mime, body=b''):
            self.send_response(200)
            self.send_header('Content-Type', mime)
            self.send_header('Content-Length', str(len(body)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('Content-Security-Policy',
                             "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                             "style-src 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'")
            self.end_headers()
            if body:
                self.wfile.write(body)

        def do_GET(self):
            name = self.path[len(prefix):]
            if not self.path.startswith(prefix) or name not in files:
                return self.send_error(404)
            mime = {'': 'text/html', 'timeline': 'application/json',
                    'machine.bin': 'application/octet-stream'}.get(name, 'text/javascript')
            self.reply(mime, files[name])

        def do_POST(self):
            nonlocal completed
            if not self.path.startswith(prefix) or self.headers.get('Origin') != origin:
                return self.send_error(403)
            try:
                size = int(self.headers['Content-Length'])
                if not 0 < size <= 4 * args.width * args.height + 65536:
                    raise ValueError('Invalid body size')
                body = self.rfile.read(size)
                name = self.path[len(prefix):]
                if name == 'error':
                    raise RuntimeError(body[:350].decode('utf-8', 'replace'))
                if name == 'complete' and completed == len(frames):
                    self.reply('text/plain')
                    finished.set()
                elif (name == f'frame/{completed}' and completed < len(frames)
                      and len(body) == size and body.startswith(magic)):
                    filename = f'{completed:06}.{suffix}'
                    with (args.out / filename).open('xb') as stream:
                        stream.write(body)
                    frames[completed]['file'] = filename
                    completed += 1
                    self.reply('text/plain')
                else:
                    raise ValueError('Unexpected frame response')
            except Exception as exc:
                failure.append(exc)
                finished.set()
                self.send_error(400)
            finally:
                progress.set()

    with (ThreadingHTTPServer(('127.0.0.1', 0), Endpoint) as server,
          tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as profile):
        origin = f'http://127.0.0.1:{server.server_port}'
        command = [str(browser), '--headless=new', '--no-first-run', '--disable-extensions',
                   '--disable-background-networking', '--disable-sync', '--no-default-browser-check',
                   '--force-device-scale-factor=1', '--user-data-dir=' + profile, origin + prefix]
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            child = subprocess.Popen(command, creationflags=getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0))
            try:
                while not finished.is_set():
                    if not progress.wait(120):
                        raise TimeoutError('No frame for 120 s. Check the browser and WebGL.')
                    progress.clear()
                if failure:
                    raise failure[0]
            finally:
                try:
                    child.wait(2)
                except subprocess.TimeoutExpired:
                    child.terminate()
                    child.wait(10)
        finally:
            server.shutdown()
            worker.join()
    report['frames'] = frames
    with (args.out / 'frames.json').open('x', encoding='utf8') as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--public', type=Path, required=True,
                        help='InoProShop MCP repository containing examples/c6/interface.json')
    parser.add_argument('--samples', type=Path, required=True)
    parser.add_argument('--machine', type=Path, help='Optional C6 Blender mesh export (JSON v1)')
    parser.add_argument('--out', type=Path, help='Fresh output directory')
    parser.add_argument('--browser', type=Path)
    parser.add_argument('--check', action='store_true', help='Check inputs without launching anything')
    clock = parser.add_mutually_exclusive_group()
    clock.add_argument('--times', type=Path, help='A JSON array of frame times in seconds')
    clock.add_argument('--fps', type=float, default=12)
    parser.add_argument('--start', type=float)
    parser.add_argument('--end', type=float)
    parser.add_argument('--width', type=int, default=1024)
    parser.add_argument('--height', type=int, default=600)
    parser.add_argument('--top', action='store_true')
    parser.add_argument('--format', choices=('jpeg', 'png'), default='jpeg')
    args = parser.parse_args()
    if not args.check and not args.out:
        parser.error('--out is required unless checking')
    if not (320 <= args.width <= 3840 and 180 <= args.height <= 2160):
        parser.error('Check frame dimensions')
    data = timeline(args)
    if args.machine:
        data['machine'], geometry, model_digest = pack_machine(args.machine)
    files, digest = assets(data)
    report = dict(scene_sha256=digest, samples_sha256=hashlib.sha256(args.samples.read_bytes()).hexdigest(),
                  samples=len(data['samples']), count=len(data['frames']), width=args.width, height=args.height,
                  top=args.top, stale=sum(not f['valid'] for f in data['frames']))
    if args.machine:
        files['machine.bin'] = geometry
        report.update(machine_sha256=model_digest, triangles=len(geometry) // 72,
                      history_sha256=hashlib.sha256(files['shear-state.mjs']).hexdigest())
    print(json.dumps(report), flush=True)
    if not args.check:
        capture(args, files, data, report)


if __name__ == '__main__':
    main()

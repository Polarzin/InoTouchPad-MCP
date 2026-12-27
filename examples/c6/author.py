"""Generate validated native design jobs from the public C6 software binding."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'agent'))
import design_plan as api
from designer import verify_controls
import layout
from observe import _load

WRITES = ('Enable', 'Prepare', 'Execute', 'StopCommand')


def contract(public_root, binding):
    _, discovery, fields = _load(binding, public_root)
    spec = json.loads((public_root / 'examples/c6/interface.json').read_text(encoding='utf8'))
    api.check(spec['units']['display_mm_per_u'] == 1 and spec['parameters']['task_ms'] == 10,
              'Review units and task period before using this demo')
    api.check({k for k,v in fields.items() if v.get('write')} == set(WRITES),
              'Unexpected command interface')
    program = spec['program']
    return api.validate_connection(dict(port=urlsplit(discovery['endpoint']).port,
        program=program, route=[*api.OPC_ROOT, program],
        tags={k: f['ua'] for k, f in fields.items()}, writable=list(WRITES)))


def display():
    import detail
    pages = []
    bodies = (layout.overview() + layout.quality() + layout.positions(),
              detail.axes(), detail.trend(), detail.diagnostics())
    for index, body in enumerate(bodies, 1):
        group = layout.header(index, navigation=True) + body + layout.footer()
        if index > 1:
            for obj in group:
                obj['name'] = f"P{index}_" + obj['name']
        pages.append(group)
    return pages


def generate(project, connection):
    def make(operation, **extra):
        return api.validate(dict(project=project, operation=operation, **extra))

    pages = display()
    for index, controls in enumerate(pages, 1):
        make('apply', connection=connection, pages=[dict(number=index, controls=controls)])
    steps = []
    # Each action has a separate ticket. Splitting pages limits exposure to
    # slow font dialogs, and keeps the native editor's save points small.
    if len(pages) > 1:
        steps.append(make('apply', connection=connection,
                          pages=[dict(number=n, create=True, controls=[]) for n in range(2,len(pages)+1)]))
    for n, controls in enumerate(pages, 1):
        for begin in range(0, len(controls), 16):
            steps.append(make('apply', connection=connection,
                              pages=[dict(number=n, controls=controls[begin:begin+16])]))
    return dict(create=make('new', model='ITS7100E'), connect=make('connect-local', **connection),
                assets=sorted({item['asset'] for group in pages for item in group if 'asset' in item}),
                steps=steps, audit=make('read',connection=connection), save=make('save'),
                close=make('close'), first=make('read',page=1))


def check_readback(reply, project, conn):
    api.check(reply['state'] == 'succeeded' and reply['terminal'], 'Unconfirmed read')
    result = reply['result']
    api.check(result['operation']=='read' and result['native_operation']=='finished' and
              Path(result['project']).stem==project, 'Expected a read of the current project')
    source = result['local']
    api.check(source['port']==conn['port'] and source['program']==conn['program']
              and set(source['tags'])==set(conn['tags']), 'Reopened driver or symbols changed')
    # This comparison is valid for the fresh, single-import C6 example only.
    indices = {row['name']: row['index'] for row in source['rows']}
    api.check(len(indices)==len(set(indices.values()))==48, 'Invalid tag grid')
    pages = display()
    views = {x['number']:x for x in result['pages']}
    api.check(set(views)==set(range(1,len(pages)+1)), 'Page set changed')
    for n, controls in enumerate(pages,1):
        view = views[n]
        api.check(view['canvas']==[0,0,1024,600] and len(view['items'])==len(controls),
                  f'Unexpected size or object count on page {n}')
        verify_controls(controls,view)
        props = {x['p']['objectName']:x['p'] for x in view['items']}
        for obj in controls:
            if obj.get('tag') in indices:
                api.check(props[obj['name']]['tagId']==indices[obj['tag']],
                          'Unexpected tag reference '+obj['name'])
    return dict(pages=len(pages),controls=sum(map(len,pages)),tags=len(indices),port=source['port'])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('public_root', type=Path)
    cli.add_argument('binding', type=Path)
    cli.add_argument('project')
    cli.add_argument('--check', type=Path)
    a = cli.parse_args()
    conn = contract(a.public_root.resolve(), a.binding)
    if a.check:
        data = check_readback(json.loads(a.check.read_text(encoding='utf8')),a.project,conn)
    else:
        data = generate(a.project,conn)
    print(json.dumps(data,ensure_ascii=False,separators=(',',':')))


if __name__ == '__main__':
    main()

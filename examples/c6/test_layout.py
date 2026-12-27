"""Offline checks for the public C6 display and the four-command boundary."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import author

class Display(unittest.TestCase):
    def setUp(self):
        self.pages = author.display()

    def test_unique_addressable_controls(self):
        self.assertEqual(len(self.pages), 4)
        names = set()
        for i, page in enumerate(self.pages, 1):
            prefix = '' if i == 1 else f'P{i}_'
            for item in page:
                name = item['name']
                self.assertTrue(name.startswith(prefix), name)
                self.assertNotIn(name.casefold(), names)
                names.add(name.casefold())
                x, y, w, h = item['rect']
                self.assertTrue(x >= 0 and y >= 0 and w > 0 and h > 0 and
                                x + w <= 1024 and y + h <= 600, name)
                if item.get('asset'):
                    self.assertTrue((Path(__file__).parent / item['asset']).is_file())
                if item['type'] == 'number':
                    self.assertEqual(item.get('mode', 'display'), 'display')
            tabs = [c for c in page if c['name'].startswith(prefix+'Nav')]
            self.assertEqual(len(tabs), 4)
            self.assertEqual({c['click']['page'] for c in tabs if c['type']=='button'},
                             {1,2,3,4} - {i})

    def test_command_edges(self):
        for page in self.pages:
            writes = {}
            for item in page:
                for event in ('press','release','click'):
                    steps = item.get(event, [])
                    if isinstance(steps, dict):
                        steps = [steps]
                    for step in steps:
                        if step['action']=='navigate':
                            continue
                        self.assertEqual(item['link'], 'up')
                        self.assertEqual(item['type'], 'button')
                        name = item['name'].split('_')[-1]
                        writes.setdefault((name,event), []).append((step['action'],step['tag']))
            self.assertEqual(writes, {
                ('EnableDrive','click'): [('reset','Execute'),('reset','Prepare'),
                                          ('reset','StopCommand'),('set','Enable')],
                ('PrepareDrive','press'): [('set','Prepare')],
                ('PrepareDrive','release'): [('reset','Prepare')],
                ('RunDrive','press'): [('set','Execute')],
                ('RunDrive','release'): [('reset','Execute')],
                ('StopDrive','click'): [('set','StopCommand'),('reset','Execute'),('reset','Prepare')],
            })

    def test_trend_and_connection_states(self):
        for page in self.pages:
            by_name = {c['name'].split('_')[-1]:c for c in page}
            for name in ['LinkLost', 'LinkDown']:
                self.assertEqual(by_name[name]['link'],'down')
            self.assertEqual(by_name['LinkUp']['link'], 'up')
            for obj in page:
                if obj['type'] == 'number' and not obj['tag'].startswith('$') and 'nonzero' not in obj:
                    self.assertEqual(obj['link'], 'up')
                if obj['type'] in ('bit','word','trend'):
                    self.assertEqual(obj['link'],'up')
        self.assertEqual(next(c for c in self.pages[0] if c['name']=='LastDepth')['nonzero'], 'CutCount')
        trend, = (c for c in self.pages[2] if c['type']=='trend')
        self.assertEqual({v['tag']:v['axis'] for v in trend['curves']},
                         dict(FeedVelocity='left', CarriageVelocity='left', KnifeActual='right'))
        self.assertLessEqual(trend['left'][0], -85)
        self.assertGreaterEqual(trend['left'][1], 25)
        self.assertLessEqual(trend['right'][0], 0)
        self.assertGreaterEqual(trend['right'][1], 8)

if __name__ == '__main__':
    unittest.main()

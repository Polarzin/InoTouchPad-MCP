import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { counterExample } from '../examples/counter-text.mjs';

const example = name => new URL('../examples/' + name, import.meta.url);
const spec = async name => JSON.parse(await readFile(example(name), 'utf8'));

test('English SQLite edits differ only in the caption of button 103', async () => {
  const original = await spec('counter.json');
  const translated = await spec('counter.en.json');
  assert.equal(original.edits[2].id, 103);
  assert.equal(original.edits[2].text, '计数加一');
  original.edits[2].text = 'Add one';
  assert.deepEqual(translated, original);
});

test('native counter defaults to Chinese and keeps the same controls, tags and actions in English', async () => {
  const args = ['workspace', 'ipc'];
  const original = await spec('counter-native.json');
  const zh = await counterExample(args);
  assert.deepEqual(zh, { workspace: 'workspace', ipcDir: 'ipc', source: 'CounterLab',
    revision: 'CounterRev', spec: original, revisionTitle: '计数器 · 副本验证' });
  assert.deepEqual(await counterExample(['--lang', 'zh', ...args]), zh);

  const en = await counterExample([...args, 'CounterEn', 'CounterEnRev', '--lang', 'en']);
  assert.deepEqual([en.source, en.revision, en.revisionTitle], ['CounterEn', 'CounterEnRev', 'Counter copy test']);
  const captions = Object.fromEntries(en.spec.pages.flatMap(page =>
    page.controls.filter(c => 'text' in c).map(c => [c.name, c.text])));
  assert.deepEqual(captions, {
    CounterTitle: 'Counter test', AddOne: 'Add one', ToEntry: 'Input page',
    EntryTitle: 'Input and readback', ToCounter: 'Back to counter',
  });
  for (const { controls } of original.pages) {
    for (const control of controls) {
      if ('text' in control) control.text = captions[control.name];
    }
  }
  assert.deepEqual(en.spec, original);
  assert.deepEqual(await counterExample(args), zh);
});

test('invalid options fail before loading the native session', async () => {
  for (const invalid of [['--lang'], ['--lang', 'de'], ['--lang', 'zh', '--lang', 'en'], ['--language', 'en']]) {
    await assert.rejects(counterExample(['workspace', 'ipc', ...invalid]), /lang/);
  }
  await assert.rejects(counterExample(['workspace', 'ipc', 'Demo', 'DEMO', '--lang', 'en']), /Usage/);
  const result = spawnSync(process.execPath, [fileURLToPath(example('native-counter.mjs')),
    'workspace', 'ipc', '--lang', 'de'], { windowsHide: true, encoding: 'utf8' });
  assert.equal(result.status, 1);
  assert.match(result.stderr, /Use --lang once with zh or en/);
});

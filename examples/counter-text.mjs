// Only the example's on-screen text changes. The editor and its bindings stay the same.
import { readFile } from 'node:fs/promises';
import { parseArgs } from 'node:util';

const english = {
  CounterTitle: 'Counter test',
  AddOne: 'Add one',
  ToEntry: 'Input page',
  EntryTitle: 'Input and readback',
  ToCounter: 'Back to counter',
};

export async function counterExample(args) {
  const { values, positionals } = parseArgs({
    args, allowPositionals: true, options: { lang: { type: 'string', multiple: true } },
  });
  const [lang = 'zh', ...duplicates] = values.lang ?? [];
  if (duplicates.length || !['zh', 'en'].includes(lang)) {
    throw new Error('Use --lang once with zh or en.');
  }
  const [workspace, ipcDir, source = 'CounterLab', revision = 'CounterRev', ...extra] = positionals;
  if (!ipcDir || extra.length || source.toLowerCase() === revision.toLowerCase()) {
    throw new Error('Usage: node examples/native-counter.mjs WORKSPACE IPC_DIR [SOURCE REVISION] [--lang zh|en]');
  }

  const spec = JSON.parse(await readFile(new URL('./counter-native.json', import.meta.url), 'utf8'));
  if (lang === 'en') {
    for (const page of spec.pages) {
      for (const control of page.controls) {
        if (Object.hasOwn(english, control.name)) control.text = english[control.name];
      }
    }
  }
  const revisionTitle = lang === 'en' ? 'Counter copy test' : '计数器 · 副本验证';
  return { workspace, ipcDir, source, revision, spec, revisionTitle };
}

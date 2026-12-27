// Run only with an idle, owned editor and a fresh pair of project names.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { cp, lstat, mkdtemp, readFile } from 'node:fs/promises';
import path from 'node:path';
import { counterExample } from './counter-text.mjs';

const { workspace, ipcDir, source, revision, spec, revisionTitle } = await counterExample(process.argv.slice(2));
const { connectSession } = await import('./native-session.mjs');
const sha256 = async file => createHash('sha256').update(await readFile(file)).digest('hex');
const session = await connectSession(workspace, ipcDir);
const edit = (project, operation, fields = {}) => session.send({ operation, project, ...fields });
async function saveAndClose(project) {
  await edit(project, 'save');
  await edit(project, 'close');
}

async function readControls(project) {
  const controls = {};
  for (const page of [1, 2]) {
    const { result } = await edit(project, 'read', { page });
    const view = result.pages.find(item => item.number === page);
    assert.ok(view, 'Missing native page ' + page);
    for (const { c, r, p } of view.items) {
      if (!p.objectName) continue;
      assert.ok(!Object.hasOwn(controls, p.objectName), 'Duplicate ' + p.objectName);
      controls[p.objectName] = { page, type: c, rect: r, text: p.text, tag: p.tagId };
    }
  }
  return controls;
}

try {
  const original = session.file(source);
  const updated = session.file(revision);
  for (const file of [original, updated]) {
    await assert.rejects(lstat(path.dirname(file)), { code: 'ENOENT' }, 'Use a fresh directory for ' + file);
  }
  await edit(source, 'new', { model: 'ITS7100E' });
  await session.send({ ...spec, project: source });
  await saveAndClose(source);

  // Opening a project can rewrite native metadata. Preserve the entire closed
  // directory first, and never open the snapshot during this run.
  const initialHash = await sha256(original);
  const backup = await mkdtemp(path.join(workspace, 'snapshot-'));
  const snapshot = path.join(backup, source, path.basename(original));
  await cp(path.dirname(original), path.dirname(snapshot), { recursive: true, force: false, errorOnExist: true });
  const snapshotHash = await sha256(snapshot);
  assert.equal(snapshotHash, initialHash, 'Snapshot mismatch');

  await session.open(source);
  const before = await readControls(source);
  for (const page of spec.pages) {
    for (const control of page.controls) {
      assert.equal(before[control.name]?.page, page.number, 'Missing object ' + control.name);
      if (control.text) assert.equal(before[control.name].text, control.text);
    }
  }
  assert.match(String(before.CounterValue.tag), /^\d+$/);
  assert.match(String(before.EntryInput.tag), /^\d+$/);
  assert.equal(before.ValueEcho.tag, before.CounterValue.tag);
  assert.notEqual(before.EntryInput.tag, before.CounterValue.tag);

  await edit(source, 'save-as', { as: revision });
  const afterSaveAsHash = await sha256(original);
  const change = { name: 'CounterTitle', type: 'text', update: true,
    text: revisionTitle, rect: [70, 54, 470, 50] };
  await edit(revision, 'apply', { pages: [{ number: 1, controls: [change] }] });
  await saveAndClose(revision);
  await session.open(revision);
  const after = await readControls(revision);
  assert.deepEqual(after, { ...before, CounterTitle: {
    ...before.CounterTitle, text: change.text, rect: change.rect,
  } }, 'Unexpected changes after reopening the revision');
  const { request_id, result } = await session.compile(revision);
  const compiled = result.compile_result;
  assert.equal(compiled?.target, 'win32');
  assert.equal(compiled.finished, true);
  assert.equal(compiled.errors, 0);

  const finalHash = await sha256(original);
  assert.equal(finalHash, afterSaveAsHash, 'The revision changed the working source after Save As');
  assert.equal(await sha256(snapshot), initialHash, 'The preserved original changed');
  console.log(JSON.stringify({
    source: original, snapshot, revision: updated,
    sha256: { initial: initialHash, snapshot: snapshotHash, afterSaveAs: afterSaveAsHash, final: finalHash },
    pages: 2, controls: Object.keys(after).length, changed: after.CounterTitle,
    preserved: Object.keys(before).filter(name => name !== change.name),
    compile: { request_id, ...compiled },
  }));
} finally {
  await session.close();
}

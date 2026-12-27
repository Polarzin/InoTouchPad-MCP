// The caller owns the editor and software PLC. This program never starts
// an HMI runtime, connects to a controller, or issues a motion command.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {mkdir, mkdtemp, readFile, realpath, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {connectSession} from '../native-session.mjs';

const [stage, workspace, ipc, checkout, binding, project = 'C6Demo', ...rest] = process.argv.slice(2);
if (!['plan','connect','draw','verify'].includes(stage) || !binding || rest.length) {
  throw Error('Usage: node examples/c6/build.mjs (plan|connect|draw|verify) WORKSPACE IPC PUBLIC_ROOT BINDING.json [PROJECT]');
}
const here = fileURLToPath(new URL('.', import.meta.url));
const python = process.env.HMI_PYTHON || 'python';
function spec(...check) {
  const command = ['-B','-X','utf8', path.join(here,'author.py'),
                   path.resolve(checkout), path.resolve(binding), project, ...check];
  return JSON.parse(execFileSync(python, command, {
    encoding:'utf8', windowsHide: true, maxBuffer: 4 * 1024 * 1024,
  }));
}
const job = spec();
if (stage === 'plan') {
  console.log(JSON.stringify(job));
} else {
  const root = await realpath(workspace);
  const log = await mkdtemp(path.join(root, 'receipts-' + stage + '-'));
  console.log(log);
  const session = await connectSession(workspace, ipc);
  const expectedFile = session.file(project);
  let index = 0;
  async function run(action) {
    const receipt = typeof action === 'string'
      ? (action === 'open' ? await session.open(project) : await session.compile(project, action))
      : await session.send(action);
    const label = action.operation || action;
    const target = path.join(log, String(++index).padStart(3, '0') + '-' + label + '.json');
    await writeFile(target,JSON.stringify(receipt),{flag:'wx'});
    const r = receipt.result;
    assert.equal(path.relative(expectedFile, r.project), '', 'Unexpected native project');
    console.log(index,label,receipt.request_id);
    if (typeof action === 'object') assert.equal(r.operation, action.operation);
    if (label === 'save') assert.equal(r.saved, true);
    if (label === 'close') assert.equal(r.closed, true);
    if (label === 'open') assert(r.events.some(e => e.event === 'opened'));
    if (label === 'connect-local') {
      assert.equal(r.imported, 48);
      assert.equal(r.program, job.connect.program);
      assert.equal(r.port, job.connect.port);
    }
    if (label === 'panel' || label === 'win32') {
      const c = r.compile_result;
      console.log(label,c.errors,'errors,',c.warnings,'warnings');
      assert.equal(c.target, label);
      assert.equal(c.finished,true);
      assert.equal(c.errors,0);
      assert.equal(c.warnings,0,'Review warnings before running the demo');
    }
    return target;
  }

  try {
    if (stage === 'connect') {
      await run(job.create);
      await run(job.connect);
      await run(job.save);
    } else if (stage === 'draw') {
      const assets = path.join(root, 'assets');
      await mkdir(assets, {recursive:true});
      assert.equal(path.relative(assets, await realpath(assets)), '', 'Unexpected assets directory');
      for (const name of job.assets) {
        const data = await readFile(path.join(here, name));
        const dest = path.join(assets, name);
        try { await writeFile(dest,data,{flag:'wx'}); }
        catch (err) {
          if (err.code !== 'EEXIST') throw err;
          assert.equal(path.relative(dest,await realpath(dest)),'');
          assert.deepEqual(data, await readFile(dest), 'Conflicting asset ' + name);
        }
      }
      for (const part of job.steps) {
        await run(part);
        await run(job.save);
      }
    } else {
      await run(job.close);
      await run('open');
      const read = await run(job.audit);
      console.log(spec('--check',read));
      await run(job.first);
      await run('panel');
      await run('win32');
    }
    console.log('Finished', stage, expectedFile);
  } finally {
    await session.close();
  }
}

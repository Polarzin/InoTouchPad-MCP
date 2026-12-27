import test from 'node:test';
import { execFileSync } from 'node:child_process';
import assert from 'node:assert/strict';
import { mkdtemp, cp, readFile, writeFile, readdir, mkdir, rm, symlink, realpath, unlink } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const root = path.dirname(path.dirname(fileURLToPath(import.meta.url)));
let python = process.env.HMI_PYTHON;
if (!python) {
  try { python = JSON.parse(await readFile(path.join(root, 'runtime.local.json'), 'utf8')).python; }
  catch { /* Explicit environment is used in a standalone checkout. */ }
}

test('relocated package serves real stdio MCP without external CLI configuration', async () => {
  assert.ok(python, 'Set HMI_PYTHON to the test Python executable.');
  const temporary = await mkdtemp(path.join(os.tmpdir(), 'hmi-package-'));
  const packageRoot = path.join(temporary, 'tool');
  await mkdir(packageRoot);
  for (const name of ['server.mjs', 'agent', 'package.json']) {
    await cp(path.join(root, name), path.join(packageRoot, name), { recursive: true });
  }
  // Only third-party dependencies are shared; source, config and data are isolated.
  await symlink(path.join(root, 'node_modules'), path.join(packageRoot, 'node_modules'), 'junction');
  const env = { ...process.env, HMI_PYTHON: python };
  // Even an inherited legacy override must never divert the standalone service.
  env.HMI_CLI = path.join(temporary, 'missing-external-cli.py');
  const client = new Client({ name: 'hmi-package-test', version: '1.0.0' });
  const transport = new StdioClientTransport({ command: process.execPath,
    args: [path.join(packageRoot, 'server.mjs')], env, stderr: 'pipe' });
  try {
    await client.connect(transport);
    const listed = await client.listTools();
    assert.equal(listed.tools[0].name, 'hmi_cli');
    for (const name of ['hmi_environment', 'hmi_session_start', 'hmi_session_close',
      'hmi_request', 'hmi_project_build', 'hmi_design', 'hmi_compile']) {
      assert.ok(listed.tools.some(tool => tool.name === name), name);
    }
    const call = argv => client.callTool({ name: 'hmi_cli', arguments: { argv } });
    const help = await call(['project', '--help']);
    assert.equal(help.isError, false);
    assert.match(JSON.parse(help.content[0].text).stdout, /summary/);
    const envCheck = await client.callTool({ name: 'hmi_environment', arguments: { install_dir: temporary } });
    assert.equal(envCheck.structuredContent.ready, false);
    assert.equal(envCheck.structuredContent.checks.editor.reason, 'Editor is missing');
    // Invalid designs must fail before any native request is submitted.
    const badSpec = path.join(temporary, 'bad-design.json');
    await writeFile(badSpec, JSON.stringify({
      operation: 'new', project: '../outside', model: 'ITS7100E',
    }));
    const rejectedDesign = await client.callTool({ name: 'hmi_design', arguments: {
      ipc_dir: path.join(temporary, 'unused-queue'), spec: badSpec, wait_seconds: 0,
    } });
    assert.equal(rejectedDesign.isError, true);
    assert.equal(rejectedDesign.structuredContent.exitCode, 2);
    assert.match(rejectedDesign.structuredContent.stderr, /Invalid project name/);
    assert.equal(rejectedDesign.structuredContent.request_id, undefined);
    assert.ok(!(await readdir(temporary)).includes('unused-queue'));
    const source = path.join(temporary, 'empty-project');
    const output = path.join(temporary, 'inventory');
    await mkdir(source);
    const inspected = await call(['inspect', '--source', source, '--output', output]);
    assert.equal(inspected.isError, false);
    const report = JSON.parse(await readFile(path.join(output, 'inventory.json'), 'utf8'));
    assert.equal(report.summary.file_count, 0);
    const refused = await call(['not-a-command']);
    assert.equal(refused.isError, true);
    assert.equal(JSON.parse(refused.content[0].text).exitCode, 2);
    const failed = await call(['project', 'summary', '--input', path.join(temporary, 'absent.db')]);
    assert.equal(failed.isError, true);
    assert.notEqual(JSON.parse(failed.content[0].text).exitCode, 0);

    // The sample is a plain SQLite fixture, without native binaries or a project template.
    const input = path.join(temporary, '计数 example.db');
    const outputDb = path.join(temporary, 'styled.db');
    const spec = path.join(temporary, 'spec.json');
    const specBytes = await readFile(path.join(root, 'examples', 'counter.json'));
    await writeFile(spec, specBytes);
    const reportPath = path.join(temporary, 'styled.json');
    execFileSync(python, ['-B', path.join(root, 'examples', 'counter.py'), input], { windowsHide: true });
    const original = await readFile(input);
    const build = (report = reportPath) => client.callTool({ name: 'hmi_project_build', arguments: {
      input, output: outputDb, spec, report,
    } });
    for (const occupied of [input, spec, outputDb]) {
      const rejected = await build(occupied);
      assert.equal(rejected.isError, true);
      assert.match(rejected.structuredContent.stderr, /Report must use a new path/);
      assert.deepEqual(await readFile(input), original);
      assert.deepEqual(await readFile(spec), specBytes);
      assert.ok(!(await readdir(temporary)).includes('styled.db'));
    }
    const result = await build();
    assert.equal(result.isError, false, result.content[0].text);
    assert.equal(result.structuredContent.quick_check, 'ok');
    assert.equal(result.structuredContent.pages, 1);
    assert.equal(result.structuredContent.objects, 3);
    const after = JSON.parse(await readFile(reportPath, 'utf8'));
    const [count, target, increment] = after.objects;
    assert.deepEqual([count.properties.tagId, count.properties.editMode, count.properties.decimals], [7, 2, 0]);
    assert.deepEqual([target.properties.tagId, target.properties.editMode, target.properties.decimals], [8, 1, 0]);
    assert.match(count.properties.styleSheet, /border: 0px/);
    assert.match(target.properties.styleSheet, /border: 2px/);
    assert.equal(increment.properties.text, '计数加一');
    assert.deepEqual(increment.events, [{ Id: 1, TableId: 1, Sender: 103, Signal: 'clicked()',
      Slot: 'IncreaseValue', Args: '(Count#7%1,1,0)' }]);
    const copy = await readFile(outputDb);
    const overwritten = await build(path.join(temporary, 'second-report.json'));
    assert.equal(overwritten.isError, true);
    assert.match(overwritten.structuredContent.stderr, /Output must be a new database path/);
    assert.deepEqual(await readFile(outputDb), copy);
    assert.deepEqual(await readFile(input), original);

    // A caller can resume waiting on the same native ticket after its wait expires.
    const ipc = path.join(temporary, 'ipc');
    await mkdir(ipc);
    await writeFile(path.join(ipc, 'original.request.json'), JSON.stringify({ action: 'compile' }));
    const request = action => client.callTool({ name: 'hmi_request', arguments: {
      action, ipc_dir: ipc, request_id: 'original', timeout: 0,
    } });
    const pending = (await request('wait')).structuredContent;
    assert.equal(pending.request_id, 'original');
    assert.equal(pending.state, 'queued');
    assert.equal(pending.wait_timed_out, true);
    const native = { native_operation: 'finished', events: [{ event: 'build_finish' }],
      compile_result: { finished: true, errors: 0, warnings: 0 } };
    await writeFile(path.join(ipc, 'original.response.json'), JSON.stringify(native));
    const finished = (await request('get')).structuredContent;
    assert.equal(finished.state, 'succeeded');
    assert.deepEqual(finished.result, native);
    assert.deepEqual((await readdir(ipc)).sort(), ['original.request.json', 'original.response.json']);
    await writeFile(path.join(ipc, 'original.response.json'), JSON.stringify({
      native_operation: 'unknown', error: 'write outcome unknown',
    }));
    const unknown = (await request('wait')).structuredContent;
    assert.equal(unknown.state, 'unknown');
    assert.equal(unknown.result.native_operation, 'unknown');
  } finally {
    await client.close();
    const cleanupRoot = await realpath(temporary);
    assert.equal(path.dirname(cleanupRoot), await realpath(os.tmpdir()));
    assert.match(path.basename(cleanupRoot), /^hmi-package-/);
    await unlink(path.join(packageRoot, 'node_modules'));
    await rm(cleanupRoot, { recursive: true, force: true });
  }
});

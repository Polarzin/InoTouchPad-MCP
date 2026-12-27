// Use a running, owned editor. Only the stdio client is closed by this example.
import { randomUUID } from 'node:crypto';
import { readFile, realpath, unlink, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StdioClientTransport } from '@modelcontextprotocol/sdk/client/stdio.js';

const server = fileURLToPath(new URL('../server.mjs', import.meta.url));
const limit = 300;

export async function connectSession(workspace, ipcDir) {
  if (!path.isAbsolute(workspace) || !path.isAbsolute(ipcDir)) {
    throw new Error('Use absolute workspace and IPC directory paths.');
  }
  const root = await realpath(workspace);
  const status = JSON.parse(await readFile(path.join(ipcDir, 'status.json'), 'utf8'));
  if (status.state !== 'ready' || !status.editor_owned || path.relative(root, status.workspace)) {
    throw new Error('Expected a ready, session-owned editor in this workspace.');
  }
  const client = new Client({ name: 'native-design-example', version: '1.0.0' });
  await client.connect(new StdioClientTransport({
    command: process.execPath, args: [server],
    env: process.env.HMI_PYTHON ? { HMI_PYTHON: process.env.HMI_PYTHON } : {},
  }));

  const file = project => {
    if (typeof project !== 'string' || !/^[A-Za-z][A-Za-z0-9_-]{0,44}$/.test(project)
        || /^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$/i.test(project)) {
      throw new Error('Invalid project name.');
    }
    return path.join(root, project, project + '.hmiproj');
  };

  async function call(name, args) {
    const reply = await client.callTool({ name, arguments: args });
    const body = reply.structuredContent ?? JSON.parse(reply.content[0].text);
    if (reply.isError || body.exitCode !== 0) {
      throw new Error([name, body.request_id, body.state,
        body.stderr || body.reason || body.result?.error || body.result?.compile_result?.summary,
      ].filter(Boolean).join(' '));
    }
    return name === 'hmi_cli' ? JSON.parse(body.stdout) : body;
  }

  // Submit once. Poll only the same ticket. A timeout does not cancel the operation.
  async function run(name, args) {
    const deadline = performance.now() + limit * 1000;
    let receipt = await call(name, args);
    const id = receipt.request_id;
    if (!id) throw new Error(name + ' returned no request ID. Inspect the editor before proceeding.');
    try {
      while (!receipt.terminal) {
        if (receipt.state && !['queued', 'running'].includes(receipt.state)) throw new Error(receipt.state);
        const remaining = Math.ceil((deadline - performance.now()) / 1000);
        if (remaining <= 0) throw new Error('Timed out. Check the ticket before proceeding.');
        receipt = await call('hmi_request', {
          ipc_dir: ipcDir, request_id: id, action: 'wait', timeout: Math.min(30, remaining),
        });
        if (receipt.request_id !== id) throw new Error('Mismatched receipt.');
      }
      if (receipt.state !== 'succeeded' || receipt.result?.native_operation !== 'finished') {
        const detail = receipt.result?.error || receipt.reason || 'No confirmed native completion.';
        throw new Error(receipt.state + ' ' + detail);
      }
      return receipt;
    } catch (error) {
      throw new Error(name + ' ' + id + ' ' + error.message);
    }
  }

  async function send(job) {
    const ephemeral = typeof job !== 'string';
    const spec = ephemeral ? path.join(os.tmpdir(), 'hmi-' + randomUUID() + '.json') : path.resolve(job);
    if (ephemeral) await writeFile(spec, JSON.stringify(job), { flag: 'wx', mode: 0o600 });
    try {
      return await run('hmi_design', { ipc_dir: ipcDir, spec, timeout: limit, wait_seconds: 0 });
    } finally {
      if (ephemeral) await unlink(spec);
    }
  }

  return {
    file, send,
    open: project => run('hmi_cli', { argv: ['editor', 'submit', '--request-action', 'open',
      '--ipc-dir', ipcDir, '--project', file(project), '--timeout', String(limit)] }),
    compile: (project, target = 'win32') => run('hmi_compile', {
      ipc_dir: ipcDir, project: file(project), compile_target: target, timeout: limit, wait_seconds: 0,
    }),
    close: () => client.close(),
  };
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const [workspace, ipcDir, input, project, ...extra] = process.argv.slice(2);
  const command = ['open', 'compile'].includes(input);
  if (!input || command !== Boolean(project) || extra.length) {
    throw new Error('Usage: node examples/native-session.mjs WORKSPACE IPC_DIR (SPEC.json | open NAME | compile NAME)');
  }
  const session = await connectSession(workspace, ipcDir);
  try {
    const receipt = command ? await session[input](project) : await session.send(input);
    console.log(JSON.stringify(receipt));
  } finally {
    await session.close();
  }
}
